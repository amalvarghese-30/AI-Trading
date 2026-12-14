"""Phase 6 Asynchronous Research Engine, Collectors, News Persistence & Quant Validation tests."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

import numpy as np
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common import timeutil
from packages.common.ids import new_id
from packages.common.settings import Settings
from packages.db.base import Database
from packages.db.models import MarketCandle, NewsEventRow, ResearchJobRow
from packages.schemas.enums import DataStatus, InstrumentRoot, OptionType, TradingMode
from packages.schemas.market import Candle, OptionChain, OptionLeg, Provenance
from services.research.jobs import (
    claim_next_job,
    enqueue_job,
    execute_research_job,
    get_job,
    heartbeat_job,
    request_cancel,
)
from services.research.lab import OptionsSnapshotCollector, build_daily_data_quality_report, compare_strategies
from services.strategies.ml_baseline import evaluate_walk_forward


def _settings(tmp_path) -> Settings:
    db_path = tmp_path / "phase6.db"
    return Settings(
        _env_file=None,
        app_env="test",
        market_data_mode="synthetic",
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        llm_enabled=False,
        news_collection_enabled=False,
        auth_enabled=False,
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        capture_dir=str(tmp_path / "captures"),
        tick_recorder_enabled=False,
    )


def _seed_candles(db: Database, count: int = 80) -> list[Candle]:
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    candles: list[Candle] = []
    with db.session() as s:
        for i in range(count):
            ts = t0 + timedelta(minutes=15 * i)
            px = 7000.0 + math.sin(i / 4.0) * 15.0 + i * 0.2 if "math" in globals() else 7000.0 + i * 0.5
            s.add(
                MarketCandle(
                    id=new_id("cdl"),
                    symbol="CRUDEOIL",
                    canonical_symbol="CRUDEOIL@2026-12-18",
                    security_id="576264",
                    timeframe="15m",
                    open_time=ts,
                    open=px,
                    high=px + 5.0,
                    low=px - 4.0,
                    close=px + 1.0,
                    volume=120 + i,
                    closed=True,
                )
            )
            candles.append(
                Candle(
                    time_ms=int(ts.timestamp() * 1000),
                    timestamp=ts,
                    timestamp_ist=timeutil.to_ist(ts),
                    open=px,
                    high=px + 5.0,
                    low=px - 4.0,
                    close=px + 1.0,
                    volume=120 + i,
                )
            )
    return candles


def test_async_job_enqueue_claim_concurrency_cancel_and_execute(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    _seed_candles(db, 80)

    j1 = enqueue_job(db, job_type="ml_evaluate", instrument="CRUDEOIL", timeframe="15m")
    j2 = enqueue_job(db, job_type="strategy_compare", instrument="CRUDEOIL", timeframe="15m")
    assert j1["status"] == "QUEUED"

    # Worker 1 claims j1
    c1 = claim_next_job(db, "worker-1", lease_seconds=60)
    assert c1 is not None
    assert c1["job_id"] == j1["job_id"]

    # Global concurrency=1 prevents Worker 2 from claiming j2 while j1 is active
    c2 = claim_next_job(db, "worker-2", lease_seconds=60)
    assert c2 is None

    # Execute j1 to completion
    done = execute_research_job(db, c1, "worker-1")
    assert done["status"] == "SUCCEEDED"
    assert done["result_summary"] is not None

    # Cancel j2 while still queued
    canc = request_cancel(db, j2["job_id"])
    assert canc is not None
    assert canc["status"] == "CANCELLED"

    # Cooperative cancel while running
    j3 = enqueue_job(db, job_type="monte_carlo", instrument="CRUDEOIL", timeframe="15m", params={"simulations": 100})
    c3 = claim_next_job(db, "worker-1", lease_seconds=60)
    assert c3 is not None
    assert heartbeat_job(db, c3["job_id"], "worker-1", progress_pct=25.0, stage="SIMULATING") is False
    request_cancel(db, c3["job_id"])
    assert heartbeat_job(db, c3["job_id"], "worker-1", progress_pct=50.0, stage="SIMULATING") is True


def test_lease_expiry_recovery(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    j = enqueue_job(db, job_type="ml_evaluate", instrument="CRUDEOIL", timeframe="15m")
    c = claim_next_job(db, "dead-worker", lease_seconds=60)
    assert c is not None

    # Force lease expiry
    with db.session() as sess:
        row = sess.get(ResearchJobRow, j["job_id"])
        assert row is not None
        row.lease_expires_at = timeutil.now_utc() - timedelta(seconds=10)

    reclaimed = claim_next_job(db, "live-worker", lease_seconds=60)
    assert reclaimed is not None
    assert reclaimed["job_id"] == j["job_id"]
    assert reclaimed["attempt"] == 2


def test_async_api_202_and_validation(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    client = TestClient(app)

    bad = client.post("/api/research/jobs", json={"job_type": "invalid_type", "instrument": "CRUDEOIL", "timeframe": "15m"})
    assert bad.status_code == 422

    ok = client.post("/api/research/jobs", json={"job_type": "strategy_compare", "instrument": "CRUDEOIL", "timeframe": "15m"})
    assert ok.status_code == 202
    data = ok.json()
    assert data["status"] == "QUEUED"
    assert data["worker_available"] is False

    st = client.get(f"/api/research/jobs/{data['job_id']}")
    assert st.status_code == 200
    assert st.json()["job_id"] == data["job_id"]

    ops = client.get("/api/system/operations")
    assert ops.status_code == 200
    assert ops.json()["trading_mode"] == "PAPER"
    assert ops.json()["live_trading_enabled"] is False


def test_options_restart_safe_dedup_and_news_persistence_separation(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    # Seed 2 persisted news events directly in DB (simulating prior process)
    with db.session() as sess:
        for idx in range(2):
            sess.add(
                NewsEventRow(
                    event_id=f"nev_{idx}",
                    headline=f"OPEC update {idx}",
                    category="opec_policy",
                    verification_status="confirmed",
                    independent_source_count=1,
                    ingested_at=timeutil.now_utc(),
                )
            )

    chain = OptionChain(
        root=InstrumentRoot.CRUDEOIL,
        expiry=date(2026, 12, 18),
        underlying_ltp=7100.0,
        data_status=DataStatus.LIVE,
        legs=[OptionLeg(strike_inr=7100.0, option_type=OptionType.CE, ltp=120.0, iv=0.35)],
        provenance=Provenance.live(provider="angelone"),
    )

    class MockClient:
        async def options_chain(self, symbol):
            return chain

    col1 = OptionsSnapshotCollector(db=db, market_port=MockClient(), enabled=True, interval_seconds=300)
    r1 = asyncio.run(col1.collect_once("CRUDEOIL", force=True))
    assert r1 is not None and r1["legs"] == 1
    assert col1.status()["operational"] is True

    # Simulate fresh process with empty in-memory news_archive
    app = create_app(s)
    client = TestClient(app)
    nh = client.get("/api/news/sources/health")
    assert nh.status_code == 200
    assert nh.json()["persisted_event_count"] == 2
    assert nh.json()["in_memory_loaded_count"] != nh.json()["persisted_event_count"]


def test_ml_ci_and_strategy_sample_adequacy(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    candles = _seed_candles(db, 60)

    rng = np.random.default_rng(7)
    X = rng.normal(size=(80, 5))
    y = (rng.random(80) > 0.5).astype(float)
    ev = evaluate_walk_forward(X, y)
    assert ev is not None
    assert "accuracy_ci_95" in ev
    assert len(ev["accuracy_ci_95"]) == 2
    assert "accuracy_block_bootstrap_ci_95" in ev
    assert len(ev["accuracy_block_bootstrap_ci_95"]) == 2
    assert "block_bootstrap_p_value_vs_baseline" in ev
    assert ev["model_status"] in ("NO_DEMONSTRATED_EDGE", "EDGE_DEMONSTRATED")

    cmp_no_cost = compare_strategies(candles, instrument="CRUDEOIL", timeframe="15m", use_cost_model=False)
    for row in cmp_no_cost["strategies"]:
        assert row["sample_adequacy"] == "COSTS_UNCONFIGURED"
        assert row["net_pnl_inr"] is None

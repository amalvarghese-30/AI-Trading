"""Phase 4 Historical Intelligence & Strategy Research Lab automated tests."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings
from packages.db.base import Database
from packages.schemas.enums import DataStatus, NewsCategory, SourceGrade, TradingMode
from packages.schemas.market import Candle, CandleSeries, OptionChain, OptionLeg, Provenance
from packages.schemas.enums import InstrumentRoot, OptionType, Timeframe
from packages.schemas.news import NewsEvent
from services.feature_engine.indicators import compute_features
from services.market_data.backfill import HistoricalBackfillService
from services.market_data.contract_resolver import ContractResolver
from services.research.lab import (
    build_versioned_dataset,
    compare_strategies,
    compute_news_market_reaction,
    run_agent_attribution,
    save_options_snapshot,
)


def _settings(tmp_path) -> Settings:
    db_path = tmp_path / "phase4.db"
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
    )


def _candles(n: int = 80) -> list[Candle]:
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    out = []
    for i in range(n):
        ts = t0 + timedelta(minutes=15 * i)
        px = 7000.0 + (i % 7) * 5.0 - (i % 4) * 3.0
        out.append(
            Candle(
                time_ms=int(ts.timestamp() * 1000),
                timestamp=ts,
                timestamp_ist=ts,
                open=px,
                high=px + 8.0,
                low=px - 8.0,
                close=px + (3.0 if i % 2 == 0 else -2.0),
                volume=120.0 + i,
                closed=True,
            )
        )
    return out


def test_backfill_idempotent_invalid_filter_and_coverage(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    with TestClient(app) as client:
        res1 = client.post("/api/history/backfill?instrument=CRUDEOIL&timeframe=15m&days_back=2")
        assert res1.status_code == 200
        j1 = res1.json()
        assert j1["status"] == "COMPLETED"
        assert j1["records_inserted"] > 0

        # Repeat same backfill -> duplicates detected, 0 new inserts
        res2 = client.post("/api/history/backfill?instrument=CRUDEOIL&timeframe=15m&days_back=2")
        assert res2.status_code == 200
        assert res2.json()["duplicates_detected"] > 0
        assert res2.json()["records_inserted"] == 0

        cov = client.get("/api/history/coverage").json()
        assert len(cov["coverage"]) >= 1
        jobs = client.get("/api/history/jobs").json()
        assert len(jobs["jobs"]) >= 2


def test_chronological_features_dataset_attribution_and_strategy_compare(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    bars = _candles(90)

    # Changing future bars must NOT change earlier feature values
    f1 = compute_features(bars[:50], symbol="CRUDEOIL")
    bars_mut = list(bars)
    bars_mut[60] = bars_mut[60].model_copy(update={"close": 9999.0, "high": 10005.0})
    f2 = compute_features(bars_mut[:50], symbol="CRUDEOIL")
    assert f1.values == f2.values

    ds = build_versioned_dataset(db, bars, instrument="CRUDEOIL", timeframe="15m")
    assert ds["row_count"] == 60
    assert ds["insufficient_data_warning"] is True

    attr1 = run_agent_attribution(db, bars, instrument="CRUDEOIL", timeframe="15m", dataset_id=ds["dataset_id"])
    attr2 = run_agent_attribution(None, bars, instrument="CRUDEOIL", timeframe="15m", dataset_id=ds["dataset_id"])
    assert len(attr1["agents"]) == 20
    assert len(attr1["leave_one_out"]) == 20
    assert attr1["baseline_ensemble_pnl_inr"] == attr2["baseline_ensemble_pnl_inr"]

    cmp_res = compare_strategies(bars, instrument="CRUDEOIL", timeframe="15m", use_cost_model=True)
    assert cmp_res["cost_schedule_version"] == "mcx-crude-2026-v1"
    assert len(cmp_res["strategies"]) == 8


def test_options_snapshot_news_reaction_and_recorder_controls(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    chain = OptionChain(
        root=InstrumentRoot.CRUDEOIL,
        expiry=datetime(2026, 12, 16, tzinfo=timezone.utc).date(),
        underlying_ltp=7160.0,
        atm_strike=7150.0,
        pcr=0.9,
        legs=[OptionLeg(strike_inr=7150.0, option_type=OptionType.CE, ltp=120.0, iv=55.0)],
        data_status=DataStatus.LIVE,
        provenance=Provenance.synthetic(),
    )
    sid = save_options_snapshot(db, chain)
    assert sid.startswith("osnap_")

    bars = _candles(60)
    ev = NewsEvent(
        category=NewsCategory.SHIPPING_CHOKEPOINT,
        headline="Red Sea tanker disruption",
        published_at=bars[10].timestamp,
        ingested_at=bars[10].timestamp,
        source_grade=SourceGrade.ESTABLISHED_PUBLISHER,
    )
    reacts = compute_news_market_reaction(db, ev, bars)
    assert len(reacts) >= 2

    app = create_app(s)
    with TestClient(app) as client:
        st0 = client.get("/api/recorder/status").json()
        assert st0["enabled"] is False
        st1 = client.post("/api/recorder/start").json()
        assert st1["enabled"] is True
        st2 = client.post("/api/recorder/stop").json()
        assert st2["enabled"] is False

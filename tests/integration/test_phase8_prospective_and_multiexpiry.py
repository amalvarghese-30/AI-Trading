"""Phase 8 tests: multi-expiry manifests, calendar roll, idempotent shadow, hypotheses & ML generalisation."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common import timeutil
from packages.common.ids import new_id
from packages.common.settings import Settings
from packages.db.base import Database
from packages.db.models import MarketCandle
from packages.schemas.enums import TradingMode
from packages.schemas.market import Candle
from services.market_data.contract_calendar import build_continuous_series, multi_expiry_readiness_report
from services.research.phase8_prospective import (
    holm_bonferroni_adjust,
    list_hypotheses,
    record_idempotent_shadow_decision,
    register_hypothesis,
    run_ml_generalisation_study,
    run_regime_robustness_study,
    run_strategy_generalisation,
    shadow_readiness_summary,
)


def _settings(tmp_path) -> Settings:
    db_path = tmp_path / "phase8.db"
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


def _seed_contract(db: Database, *, canonical_symbol: str, security_id: str, start: datetime, count: int, offset: float = 0.0) -> list[Candle]:
    candles: list[Candle] = []
    with db.session() as s:
        for i in range(count):
            ts = start + timedelta(minutes=15 * i)
            px = 7000.0 + offset + math.sin(i / 5.0) * 20.0 + i * 0.3
            s.add(
                MarketCandle(
                    id=new_id("cdl"),
                    symbol="CRUDEOIL",
                    canonical_symbol=canonical_symbol,
                    security_id=security_id,
                    timeframe="15m",
                    open_time=ts,
                    open=px,
                    high=px + 5.0,
                    low=px - 4.0,
                    close=px + 1.0,
                    volume=100 + i,
                    closed=True,
                    provider="angelone",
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
                    volume=100 + i,
                    security_id=security_id,
                    canonical_symbol=canonical_symbol,
                )
            )
    return candles


def test_gate1_and_gate2_multi_expiry_and_calendar_roll(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    _seed_contract(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=40, offset=0.0)

    r1 = multi_expiry_readiness_report(db, "CRUDEOIL", "15m")
    assert r1["distinct_expiry_count"] == 1
    assert r1["multi_expiry_readiness_tier"] == "SINGLE_CONTRACT_EXPLORATION"
    assert r1["cross_expiry_generalisation_status"] == "BLOCKED_BY_DATA_AVAILABILITY"

    cs1 = build_continuous_series(db, instrument="CRUDEOIL", timeframe="15m")
    assert cs1["status"] == "SINGLE_EXPIRY_ONLY"

    # Add second contract (next expiry) overlapping around Dec 16 -> calendar roll triggers
    t_roll = datetime(2026, 12, 15, 4, 0, tzinfo=timezone.utc)
    _seed_contract(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t_roll, count=20, offset=10.0)
    _seed_contract(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t_roll, count=20, offset=60.0)

    cs2 = build_continuous_series(db, instrument="CRUDEOIL", timeframe="15m", roll_days_before_expiry=3, adjustment_method="BACK_ADJUSTED")
    assert cs2["status"] == "DERIVED_MULTI_EXPIRY"
    assert len(cs2["roll_events"]) >= 1


def test_gate3_idempotent_shadow_and_readiness(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    ts = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    _seed_contract(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=ts - timedelta(minutes=30), count=3)

    first = record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="RANGE_BOUND",
        direction="NO_TRADE",
        entry_price=None,
        feature_cutoff_at=ts,
        no_trade_reason="Weak signal",
    )
    assert first["deduplicated"] is False
    assert first["status"] == "ABSTAINED"

    second = record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="RANGE_BOUND",
        direction="NO_TRADE",
        entry_price=None,
        feature_cutoff_at=ts,
        no_trade_reason="Weak signal",
    )
    assert second["deduplicated"] is True
    assert second["decision_id"] == first["decision_id"]

    rd = shadow_readiness_summary(db)
    assert rd["raw_decisions"] == 1
    assert rd["readiness_status"] == "COLLECTING"


def test_gate4_5_7_hypotheses_holm_and_ml_sensitivity(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    candles = _seed_contract(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc), count=140)

    hyp = register_hypothesis(db, family="trend", title="Trend follower OOS check", strategy_id="trend_follower")
    assert hyp["status"] == "REGISTERED"
    assert len(list_hypotheses(db)) == 1

    adj = holm_bonferroni_adjust([0.01, 0.04, 0.20])
    assert adj == [0.03, 0.08, 0.2]

    gen = run_strategy_generalisation(db, candles, instrument="CRUDEOIL", timeframe="15m", hypothesis_id=hyp["hypothesis_id"])
    assert gen["generalisation_status"] == "UNSEEN_EXPIRY_VALIDATION_PENDING"
    assert list_hypotheses(db)[0]["status"] == "EVALUATED"

    reg = run_regime_robustness_study(candles, instrument="CRUDEOIL", timeframe="15m")
    assert "flicker_rate" in reg and "unknown_coverage_pct" in reg

    ml = run_ml_generalisation_study(candles, instrument="CRUDEOIL", timeframe="15m")
    assert "block_size_sensitivity_ci_95" in ml
    assert set(ml["block_size_sensitivity_ci_95"].keys()) == {"block_6", "block_12", "block_24"}
    assert ml["governance_status"] == "RESEARCH_ONLY_NO_PROMOTION"


def test_phase8_api_routes(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    client = TestClient(app)

    assert client.get("/api/research/contracts").status_code == 200
    assert client.get("/api/research/datasets/coverage").status_code == 200
    assert client.get("/api/research/shadow/readiness").status_code == 200

    h = client.post("/api/research/hypotheses", json={"family": "mean_rev", "title": "MR test", "strategy_id": "mean_reversion"})
    assert h.status_code == 201
    assert len(client.get("/api/research/hypotheses").json()["hypotheses"]) == 1

    j1 = client.post("/api/research/jobs", json={"job_type": "continuous_series_build", "instrument": "CRUDEOIL", "timeframe": "15m"})
    assert j1.status_code == 202
    j2 = client.post("/api/research/jobs", json={"job_type": "strategy_generalisation_evaluation", "instrument": "CRUDEOIL", "timeframe": "15m"})
    assert j2.status_code == 202


def test_phase8_1_shadow_overlap_and_contract_validation(tmp_path):
    import pytest
    from services.research.phase7_validation import reconcile_shadow_outcomes

    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    c1 = _seed_contract(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=12, offset=0.0)
    c2 = _seed_contract(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0 + timedelta(hours=3), count=6, offset=50.0)

    # Unverified or missing security_id must be rejected when require_verified_contract=True
    with pytest.raises(ValueError):
        record_idempotent_shadow_decision(
            db,
            instrument="CRUDEOIL",
            timeframe="15m",
            security_id="999999",
            regime="TRENDING_UP",
            direction="BUY",
            entry_price=6000.0,
            feature_cutoff_at=t0,
        )

    # Record 4 consecutive 15m decisions with horizon_bars=4 (60-minute horizon) -> all 4 overlap!
    for i in range(4):
        record_idempotent_shadow_decision(
            db,
            instrument="CRUDEOIL",
            timeframe="15m",
            security_id="576264",
            regime="TRENDING_UP",
            direction="BUY",
            entry_price=6000.0 + i,
            feature_cutoff_at=t0 + timedelta(minutes=15 * i),
            horizon_bars=4,
        )

    # Record 5th decision at t0 + 60m (non-overlapping with t0's 4-bar window)
    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=6004.0,
        feature_cutoff_at=t0 + timedelta(minutes=60),
        horizon_bars=4,
    )

    # Record an ABSTAINED decision as well
    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="RANGE_BOUND",
        direction="NO_TRADE",
        entry_price=None,
        feature_cutoff_at=t0 + timedelta(minutes=75),
        no_trade_reason="Range bound abstention",
        horizon_bars=4,
    )

    # Record a decision on second contract
    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576999",
        regime="TRENDING_UP",
        direction="SELL",
        entry_price=6050.0,
        feature_cutoff_at=t0 + timedelta(hours=3),
        horizon_bars=4,
    )

    # Reconcile outcomes strictly from candles after feature_cutoff_at
    reconcile_shadow_outcomes(db, c1 + c2, horizon_bars=4)

    rd = shadow_readiness_summary(db)
    assert rd["raw_decisions"] == 7
    assert rd["abstained_or_no_trade"] == 1
    assert rd["reconciled_outcomes"] == 6
    # 576264 has 2 non-overlapping windows (t0 and t0+60m); 576999 has 1 -> total 3
    assert rd["non_overlapping_outcomes"] == 3
    assert rd["distinct_sessions_ist"] >= 1
    assert rd["sessions_with_reconciled_outcomes"] >= 1
    assert rd["thresholds"]["min_sessions"] == 60
    assert rd["thresholds"]["min_non_overlapping_outcomes"] == 100
    assert rd["readiness_status"] == "COLLECTING"


def test_phase8_1_prospective_shadow_observer(tmp_path):
    from packages.db.models import OrderRow

    s = _settings(tmp_path)
    assert s.shadow_observer_enabled is False
    app = create_app(s)
    client = TestClient(app)

    st0 = client.get("/api/research/shadow/observer/status")
    assert st0.status_code == 200
    assert st0.json()["enabled"] is False

    ops = client.get("/api/system/operations")
    assert ops.status_code == 200
    assert "shadow_observer" in ops.json()
    assert ops.json()["shadow_observer"]["enabled"] is False

    # Seed 60 candles so observer can classify regime & record decision
    container = app.state.container
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract(container.db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=60)

    # Unverified security_id via API returns 422
    bad = client.post("/api/research/shadow/record", json={"instrument": "CRUDEOIL", "timeframe": "15m", "security_id": "invalid_sec"})
    assert bad.status_code == 422

    # Start observer explicitly
    st1 = client.post("/api/research/shadow/observer/start")
    assert st1.status_code == 200
    assert st1.json()["enabled"] is True

    r1 = container.shadow_observer.observe_once("CRUDEOIL", force=True)
    assert r1["status"] in ("OPEN", "ABSTAINED")
    assert r1["deduplicated"] is False
    assert r1["security_id"] == "576264"

    # Running again on the same closed bar deduplicates idempotently
    r2 = container.shadow_observer.observe_once("CRUDEOIL", force=True)
    assert r2["status"] in ("OPEN", "ABSTAINED")
    assert r2["deduplicated"] is True

    # PaperBroker must never be invoked by the shadow observer
    with container.db.session() as ses:
        assert ses.query(OrderRow).count() == 0

    st2 = client.post("/api/research/shadow/observer/stop")
    assert st2.status_code == 200
    assert st2.json()["enabled"] is False

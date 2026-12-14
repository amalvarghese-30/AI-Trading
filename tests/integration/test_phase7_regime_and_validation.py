"""Phase 7 Gate 1-7 tests: contract manifest, causal regimes, strategy validation, agent independence, ML & shadow ledger."""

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
from services.market_data.contract_calendar import build_dataset_manifest, get_contract_spec, is_mcx_session_timestamp
from services.research.phase7_validation import (
    get_shadow_summary,
    reconcile_shadow_outcomes,
    record_shadow_decision,
    run_agent_independence_study,
    run_dependence_aware_ml_validation,
    run_regime_strategy_validation,
)
from services.research.regime import analyze_regimes, classify_regime_series


def _settings(tmp_path) -> Settings:
    db_path = tmp_path / "phase7.db"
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


def _seed_candles(db: Database, count: int = 160) -> list[Candle]:
    # Start during MCX weekday session: 2026-12-01 09:30 IST = 04:00 UTC
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    candles: list[Candle] = []
    with db.session() as s:
        for i in range(count):
            ts = t0 + timedelta(minutes=15 * i)
            px = 7000.0 + math.sin(i / 6.0) * 35.0 + i * 0.4
            s.add(
                MarketCandle(
                    id=new_id("cdl"),
                    symbol="CRUDEOIL",
                    canonical_symbol="CRUDEOIL@2026-12-18",
                    security_id="576264",
                    timeframe="15m",
                    open_time=ts,
                    open=px,
                    high=px + 6.0,
                    low=px - 5.0,
                    close=px + 1.5,
                    volume=150 + i,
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
                    high=px + 6.0,
                    low=px - 5.0,
                    close=px + 1.5,
                    volume=150 + i,
                    security_id="576264",
                    canonical_symbol="CRUDEOIL@2026-12-18",
                )
            )
    return candles


def test_gate1_contract_calendar_and_manifest(tmp_path):
    assert get_contract_spec("CRUDEOIL").multiplier_barrels == 100
    assert get_contract_spec("CRUDEOILM").multiplier_barrels == 10

    # Sunday in IST -> closed
    sun_utc = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)
    ok_sun, reason_sun = is_mcx_session_timestamp(sun_utc)
    assert ok_sun is False and reason_sun == "WEEKEND_CLOSED"

    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    _seed_candles(db, 60)

    mf = build_dataset_manifest(db, "CRUDEOIL", "15m")
    assert mf["bar_count"] == 60
    assert mf["continuous_series_status"] == "SINGLE_ACTIVE_SECURITY_ID_NO_ROLL_HISTORY"
    assert mf["oi_null_count"] == 60
    assert mf["manifest_hash"] is not None


def test_gate2_causal_regime_has_zero_future_leakage():
    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    base: list[Candle] = []
    for i in range(60):
        ts = t0 + timedelta(minutes=15 * i)
        px = 7000.0 + i * 2.0
        base.append(
            Candle(
                time_ms=int(ts.timestamp() * 1000),
                timestamp=ts,
                timestamp_ist=timeutil.to_ist(ts),
                open=px,
                high=px + 4.0,
                low=px - 3.0,
                close=px + 1.0,
                volume=100,
            )
        )
    r_short = classify_regime_series(base)
    assert r_short[0].regime == "UNKNOWN_OR_INSUFFICIENT_DATA"

    # Append 40 wildly volatile future candles; labels at indices 0..59 MUST be identical
    extended = list(base)
    for j in range(40):
        ts = t0 + timedelta(minutes=15 * (60 + j))
        px = 7120.0 + ((-1) ** j) * 250.0
        extended.append(
            Candle(
                time_ms=int(ts.timestamp() * 1000),
                timestamp=ts,
                timestamp_ist=timeutil.to_ist(ts),
                open=px,
                high=px + 50.0,
                low=px - 50.0,
                close=px + 10.0,
                volume=500,
            )
        )
    r_ext = classify_regime_series(extended)
    for idx in range(len(base)):
        assert r_short[idx].regime == r_ext[idx].regime
        assert r_short[idx].confidence == r_ext[idx].confidence

    summary = analyze_regimes(extended)
    assert summary["observations"] == 100
    assert "distribution" in summary and "transition_counts" in summary


def test_gate3_4_5_validation_attribution_and_ml(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    candles = _seed_candles(db, 160)

    val_ok = run_regime_strategy_validation(candles, instrument="CRUDEOIL", timeframe="15m", use_cost_model=True)
    assert val_ok["no_auto_promotion"] is True
    assert val_ok["splits"]["holdout"]["bars"] > 0
    assert len(val_ok["cost_stress_sensitivity"]) == 3

    val_nocost = run_regime_strategy_validation(candles, instrument="CRUDEOIL", timeframe="15m", use_cost_model=False)
    assert val_nocost["cost_schedule_version"] == "COSTS_UNCONFIGURED"
    for row in val_nocost["strategies"]:
        assert row["net_pnl_inr"] is None

    attr = run_agent_independence_study(db, candles, instrument="CRUDEOIL", timeframe="15m")
    assert attr["no_auto_weight_changes"] is True
    assert "high_correlation_pairs" in attr

    ml = run_dependence_aware_ml_validation(candles, instrument="CRUDEOIL", timeframe="15m")
    assert ml["promotion_decision"] == "RESEARCH_ONLY_NO_PROMOTION"
    assert "accuracy_block_bootstrap_ci_95" in ml["baseline"]
    assert "per_regime_challenger" in ml


def test_gate6_shadow_ledger_and_gate7_api(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    client = TestClient(app)

    db = app.state.container.db
    candles = _seed_candles(db, 100)

    # Record a shadow decision at candle 50; reconcile from strictly future candles 51..99
    sh = record_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TREND_UP",
        direction="BUY",
        entry_price=candles[50].close,
        feature_cutoff_at=candles[50].timestamp,
    )
    assert sh["status"] == "OPEN"

    rec = reconcile_shadow_outcomes(db, candles, horizon_bars=4)
    assert rec["reconciled_count"] == 1
    summary = get_shadow_summary(db)
    assert summary["decisions"][0]["status"] == "RECONCILED"
    assert summary["decisions"][0]["outcome_at"] > summary["decisions"][0]["feature_cutoff_at"]

    # Verify Phase 7 read & async enqueue endpoints
    mf = client.get("/api/research/datasets/CRUDEOIL/15m/manifest")
    assert mf.status_code == 200 and mf.json()["bar_count"] == 100

    rg = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m")
    assert rg.status_code == 200 and "current" in rg.json()

    sh_ep = client.get("/api/research/shadow/status")
    assert sh_ep.status_code == 200 and sh_ep.json()["count"] == 1

    j_reg = client.post("/api/research/jobs", json={"job_type": "regime_analysis", "instrument": "CRUDEOIL", "timeframe": "15m"})
    assert j_reg.status_code == 202
    j_val = client.post("/api/research/jobs", json={"job_type": "regime_strategy_evaluation", "instrument": "CRUDEOIL", "timeframe": "15m"})
    assert j_val.status_code == 202

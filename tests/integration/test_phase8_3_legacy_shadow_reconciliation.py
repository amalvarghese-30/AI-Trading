"""Phase 8.3 Workstream B tests: fail-closed legacy shadow reconciliation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import MarketCandle, ShadowDecisionRow
from packages.schemas.market import Candle
from services.research.phase7_validation import get_shadow_summary, reconcile_shadow_outcomes, record_shadow_decision
from services.research.phase8_prospective import record_idempotent_shadow_decision


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'p83_legacy.db'}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        risk_capital_inr=50000.0,
        risk_max_risk_per_trade_inr=1000.0,
        risk_max_daily_loss_inr=1000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=1,
    )


def _candles(*, security_id: str, canonical_symbol: str, start: datetime, count: int, base_price: float, closed: bool = True) -> list[Candle]:
    out: list[Candle] = []
    for i in range(count):
        ts = start + timedelta(minutes=15 * i)
        px = base_price + i * 2.0
        out.append(
            Candle(
                time_ms=int(ts.timestamp() * 1000),
                timestamp=ts,
                open=px,
                high=px + 5.0,
                low=px - 4.0,
                close=px + 1.0,
                volume=100 + i,
                closed=closed,
                security_id=security_id,
                canonical_symbol=canonical_symbol,
            )
        )
    return out


def _seed_verified_candle(db: Database, *, security_id: str, canonical_symbol: str, ts: datetime) -> None:
    with db.session() as s:
        s.add(
            MarketCandle(
                id=f"auth_{security_id}_{int(ts.timestamp())}",
                symbol="CRUDEOIL",
                canonical_symbol=canonical_symbol,
                security_id=security_id,
                timeframe="15m",
                open_time=ts,
                close_time=ts + timedelta(minutes=15),
                open=6000.0,
                high=6005.0,
                low=5995.0,
                close=6001.0,
                volume=100,
                closed=True,
                locally_built=False,
                data_status="HISTORICAL",
                data_mode="live",
                provider="test_fixture",
            )
        )


def test_legacy_null_and_placeholder_security_ids_never_reconcile(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)

    # Simulate pre-Phase-8 historical rows with NULL / empty / whitespace / placeholder IDs directly in DB
    ids = ["leg_null", "leg_empty", "leg_ws", "leg_ph"]
    with db.session() as s:
        for did, sec in zip(ids, [None, "", "   ", "unknown"]):
            s.add(
                ShadowDecisionRow(
                    decision_id=did,
                    instrument="CRUDEOIL",
                    security_id=sec,
                    timeframe="15m",
                    regime="TREND_UP",
                    regime_version="causal-regime-v1",
                    direction="BUY",
                    entry_price=6000.0,
                    cost_schedule_version="mcx-crude-2026-v1",
                    risk_verdict="NOT_EVALUATED",
                    feature_cutoff_at=t0,
                    created_at=t0,
                    status="OPEN",
                )
            )

    # Even with abundant future candles on another expiry, none of the legacy/placeholder rows may reconcile
    future_b = _candles(security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=t0, count=20, base_price=7000.0)
    res = reconcile_shadow_outcomes(db, future_b, horizon_bars=4)

    assert res["reconciled_count"] == 0
    assert res["skipped_missing_contract_id"] == 4
    assert res["open_missing_contract_id"] == 4
    assert res["open_with_verified_contract"] == 0
    assert all(d["reason"] == "MISSING_CONTRACT_ID" for d in res["diagnostics"])

    with db.session() as s:
        rows = s.query(ShadowDecisionRow).all()
        assert {r.decision_id for r in rows} == set(ids)
        for r in rows:
            assert r.status == "OPEN"
            assert r.outcome_at is None
            assert r.exit_price is None
            assert r.hypothetical_gross_pnl_inr is None
            assert r.hypothetical_net_pnl_inr is None


def test_verified_contract_reconciles_only_with_strictly_later_closed_same_contract_bars(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_verified_candle(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", ts=t0)

    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=6000.0,
        feature_cutoff_at=t0,
        require_verified_contract=False,
    )

    # Future bars only from B -> must stay OPEN
    cb = _candles(security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=t0, count=10, base_price=7100.0)
    r1 = reconcile_shadow_outcomes(db, cb, horizon_bars=4)
    assert r1["reconciled_count"] == 0
    assert r1["insufficient_same_contract_history"] == 1
    assert r1["open_with_verified_contract"] == 1

    # Insufficient closed A bars (only 2 strictly after cutoff + 1 unclosed) + many B bars -> must stay OPEN
    ca_short = _candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=3, base_price=6000.0)
    ca_unclosed = _candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0 + timedelta(minutes=45), count=3, base_price=6010.0, closed=False)
    r2 = reconcile_shadow_outcomes(db, cb + ca_short + ca_unclosed, horizon_bars=4)
    assert r2["reconciled_count"] == 0
    assert r2["insufficient_same_contract_history"] == 1

    # Full closed A series mixed with B -> reconciles using A[4] only, and repeated run does not reprocess
    ca_full = _candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=8, base_price=6000.0)
    r3 = reconcile_shadow_outcomes(db, cb + ca_full, horizon_bars=4)
    assert r3["reconciled_count"] == 1
    assert r3["open_with_verified_contract"] == 0

    with db.session() as s:
        row = s.query(ShadowDecisionRow).one()
        assert row.status == "RECONCILED"
        assert row.exit_price == ca_full[4].close
        assert row.outcome_at == ca_full[4].timestamp
        assert row.hypothetical_gross_pnl_inr is not None
        assert row.hypothetical_net_pnl_inr is not None
        saved_exit, saved_net = row.exit_price, row.hypothetical_net_pnl_inr

    # Repeated reconciliation must be a no-op
    r4 = reconcile_shadow_outcomes(db, cb + ca_full, horizon_bars=4)
    assert r4["reconciled_count"] == 0
    with db.session() as s:
        row = s.query(ShadowDecisionRow).one()
        assert row.exit_price == saved_exit
        assert row.hypothetical_net_pnl_inr == saved_net


def test_reconcile_rejects_non_positive_horizon_bars(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    for bad in (0, -1, -4):
        with pytest.raises(ValueError, match="horizon_bars"):
            reconcile_shadow_outcomes(db, [], horizon_bars=bad)


def test_shadow_status_api_exposes_legacy_diagnostics(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_verified_candle(app.state.container.db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", ts=t0)

    with app.state.container.db.session() as s:
        s.add(
            ShadowDecisionRow(
                decision_id="leg_null_diag",
                instrument="CRUDEOIL",
                security_id=None,
                timeframe="15m",
                regime="TREND_UP",
                regime_version="causal-regime-v1",
                direction="BUY",
                entry_price=6000.0,
                cost_schedule_version="mcx-crude-2026-v1",
                risk_verdict="NOT_EVALUATED",
                feature_cutoff_at=t0,
                created_at=t0,
                status="OPEN",
            )
        )
    record_shadow_decision(db=app.state.container.db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)

    r = client.get("/api/research/shadow/status")
    assert r.status_code == 200
    body = r.json()
    assert body["legacy_diagnostics"]["open_missing_contract_id"] == 1
    assert body["legacy_diagnostics"]["open_with_verified_contract"] == 1
    assert body["legacy_diagnostics"]["open_unverified_contract_id"] == 0
    assert get_shadow_summary(app.state.container.db)["count"] == 2

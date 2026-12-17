"""Phase 8.3.1 tests (Tests A-M): authoritative contract identity verification across writer, diagnostics & reconciliation."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import Contract as ContractRow, MarketCandle, OrderRow, ShadowDecisionRow
from packages.schemas.market import Candle
from services.research.contract_identity import resolve_verified_security_id
from services.research.phase7_validation import get_shadow_summary, reconcile_shadow_outcomes, record_shadow_decision


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'p831.db'}",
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


def _seed_contract_row(db: Database, *, security_id: str, canonical_symbol: str, cid: str = "cnt_1") -> None:
    with db.session() as s:
        s.add(
            ContractRow(
                id=cid,
                security_id=security_id,
                underlying_symbol="CRUDEOIL",
                trading_symbol=canonical_symbol.replace("@", ""),
                canonical_symbol=canonical_symbol,
                expiry_date=date(2026, 12, 18),
                expiry_month="2026-12",
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
            )
        )


def _seed_db_candle(db: Database, *, security_id: str, canonical_symbol: str, ts: datetime, price: float = 6000.0) -> None:
    with db.session() as s:
        s.add(
            MarketCandle(
                id=f"db_{security_id}_{int(ts.timestamp())}",
                symbol="CRUDEOIL",
                canonical_symbol=canonical_symbol,
                security_id=security_id,
                timeframe="15m",
                open_time=ts,
                close_time=ts + timedelta(minutes=15),
                open=price,
                high=price + 5.0,
                low=price - 4.0,
                close=price + 1.0,
                volume=100,
                closed=True,
                locally_built=False,
                data_status="HISTORICAL",
                data_mode="live",
                provider="test_fixture",
            )
        )


def _mem_candles(*, security_id: str, canonical_symbol: str, start: datetime, count: int, base_price: float) -> list[Candle]:
    return [
        Candle(
            time_ms=int((start + timedelta(minutes=15 * i)).timestamp() * 1000),
            timestamp=start + timedelta(minutes=15 * i),
            open=base_price + i,
            high=base_price + i + 5.0,
            low=base_price + i - 4.0,
            close=base_price + i + 1.0,
            volume=100 + i,
            closed=True,
            security_id=security_id,
            canonical_symbol=canonical_symbol,
        )
        for i in range(count)
    ]


def _insert_legacy_row(db: Database, *, decision_id: str, security_id: str | None, ts: datetime, status: str = "OPEN") -> None:
    # Directly insert historical pre-Phase-8 fixture row in isolated test DB
    with db.session() as s:
        s.add(
            ShadowDecisionRow(
                decision_id=decision_id,
                instrument="CRUDEOIL",
                security_id=security_id,
                timeframe="15m",
                regime="TREND_UP",
                regime_version="causal-regime-v1",
                direction="BUY",
                entry_price=6000.0,
                cost_schedule_version="mcx-crude-2026-v1",
                risk_verdict="NOT_EVALUATED",
                feature_cutoff_at=ts,
                created_at=ts,
                status=status,
            )
        )


def test_a_valid_contract_identity(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    _seed_db_candle(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", ts=t0)

    res = record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)
    assert res["security_id"] == "576264"
    assert res["canonical_symbol"] == "CRUDEOIL@2026-12-18"
    summary = get_shadow_summary(db)
    assert summary["legacy_diagnostics"]["open_with_verified_contract"] == 1
    assert summary["legacy_diagnostics"]["open_missing_contract_id"] == 0
    assert summary["legacy_diagnostics"]["open_unverified_contract_id"] == 0


def test_b_forged_non_empty_id_in_diagnostics(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    _insert_legacy_row(db, decision_id="forged_hist_1", security_id="FAKE123", ts=t0)

    summary = get_shadow_summary(db)
    assert summary["legacy_diagnostics"]["open_with_verified_contract"] == 0
    assert summary["legacy_diagnostics"]["open_unverified_contract_id"] == 1
    assert summary["legacy_diagnostics"]["open_missing_contract_id"] == 0


def test_c_forged_id_cannot_be_written_by_normal_helper(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")

    with pytest.raises(ValueError, match="Unverified security_id"):
        record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="FAKE123", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)
    with db.session() as s:
        assert s.query(ShadowDecisionRow).count() == 0


def test_d_missing_id_cannot_be_created_by_normal_writer(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")

    with pytest.raises(ValueError, match="MISSING_CONTRACT_ID"):
        record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)

    # Pre-Phase-8 null-ID row simulated via direct fixture insertion
    _insert_legacy_row(db, decision_id="hist_null_1", security_id=None, ts=t0)
    assert get_shadow_summary(db)["legacy_diagnostics"]["open_missing_contract_id"] == 1


def test_e_forged_id_with_matching_in_memory_candles_never_reconciles(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    _insert_legacy_row(db, decision_id="forged_mem_1", security_id="FAKE123", ts=t0)

    fake_candles = _mem_candles(security_id="FAKE123", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=10, base_price=6100.0)
    rec = reconcile_shadow_outcomes(db, fake_candles, horizon_bars=4)
    assert rec["reconciled_count"] == 0
    assert rec["skipped_unverified_contract_id"] == 1
    assert rec["open_unverified_contract_id"] == 1
    assert rec["diagnostics"] == [{"decision_id": "forged_mem_1", "reason": "UNVERIFIED_CONTRACT_ID"}]

    with db.session() as s:
        row = s.query(ShadowDecisionRow).one()
        assert row.status == "OPEN"
        assert row.exit_price is None
        assert row.outcome_at is None
        assert row.hypothetical_net_pnl_inr is None


def test_f_candle_table_metadata_alone_is_authoritative_when_consistent(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_db_candle(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", ts=t0)

    sec_id, can_sym = resolve_verified_security_id(db, "CRUDEOIL", "15m", "576264")
    assert sec_id == "576264"
    assert can_sym == "CRUDEOIL@2026-12-18"


def test_g_canonical_identity_conflict_fails_closed(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    _seed_db_candle(db, security_id="576264", canonical_symbol="CRUDEOIL@2027-01-19", ts=t0)
    _insert_legacy_row(db, decision_id="conflict_1", security_id="576264", ts=t0)

    with pytest.raises(ValueError, match="CANONICAL_CONFLICT"):
        resolve_verified_security_id(db, "CRUDEOIL", "15m", "576264")

    candles = _mem_candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=8, base_price=6000.0)
    rec = reconcile_shadow_outcomes(db, candles, horizon_bars=4)
    assert rec["reconciled_count"] == 0
    assert rec["skipped_unverified_contract_id"] == 1
    assert rec["diagnostics"] == [{"decision_id": "conflict_1", "reason": "CANONICAL_CONFLICT"}]


def test_h_legacy_missing_and_placeholder_ids_remain_untouched(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")

    vals = [None, "", "   ", "unknown", "none", "null", "placeholder"]
    for idx, val in enumerate(vals):
        _insert_legacy_row(db, decision_id=f"missing_{idx}", security_id=val, ts=t0)

    candles = _mem_candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=10, base_price=6000.0)
    rec = reconcile_shadow_outcomes(db, candles, horizon_bars=4)
    assert rec["reconciled_count"] == 0
    assert rec["skipped_missing_contract_id"] == len(vals)
    assert rec["open_missing_contract_id"] == len(vals)
    assert rec["open_with_verified_contract"] == 0
    assert rec["open_unverified_contract_id"] == 0


def test_i_valid_contract_reconciliation_isolates_expiries(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", cid="cnt_a")
    _seed_contract_row(db, security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", cid="cnt_b")

    record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)
    ca = _mem_candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=8, base_price=6000.0)
    cb = _mem_candles(security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=t0, count=8, base_price=7200.0)

    rec = reconcile_shadow_outcomes(db, cb + ca, horizon_bars=4)
    assert rec["reconciled_count"] == 1
    with db.session() as s:
        row = s.query(ShadowDecisionRow).one()
        assert row.exit_price == ca[4].close
        assert row.outcome_at == ca[4].timestamp


def test_j_insufficient_matching_contract_history(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)

    ca_short = _mem_candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=3, base_price=6000.0)
    cb_long = _mem_candles(security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=t0, count=15, base_price=7200.0)
    rec = reconcile_shadow_outcomes(db, cb_long + ca_short, horizon_bars=4)
    assert rec["reconciled_count"] == 0
    assert rec["insufficient_same_contract_history"] == 1


def test_k_reconciliation_idempotency(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)
    ca = _mem_candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=8, base_price=6000.0)

    r1 = reconcile_shadow_outcomes(db, ca, horizon_bars=4)
    assert r1["reconciled_count"] == 1
    with db.session() as s:
        row1 = s.query(ShadowDecisionRow).one()
        snap = (row1.exit_price, row1.hypothetical_net_pnl_inr, row1.outcome_at, row1.status)

    r2 = reconcile_shadow_outcomes(db, ca, horizon_bars=4)
    assert r2["reconciled_count"] == 0
    with db.session() as s:
        row2 = s.query(ShadowDecisionRow).one()
        assert (row2.exit_price, row2.hypothetical_net_pnl_inr, row2.outcome_at, row2.status) == snap


def test_l_status_api_and_dashboard_compatibility(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    db = app.state.container.db
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")

    record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)
    _insert_legacy_row(db, decision_id="miss_1", security_id=None, ts=t0)
    _insert_legacy_row(db, decision_id="forged_1", security_id="FAKE123", ts=t0)

    r = client.get("/api/research/shadow/status")
    assert r.status_code == 200
    diag = r.json()["legacy_diagnostics"]
    assert diag["open_with_verified_contract"] == 1
    assert diag["open_missing_contract_id"] == 1
    assert diag["open_unverified_contract_id"] == 1


def test_m_execution_isolation_never_creates_orders(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_contract_row(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18")
    record_shadow_decision(db, instrument="CRUDEOIL", timeframe="15m", security_id="576264", regime="TREND_UP", direction="BUY", entry_price=6000.0, feature_cutoff_at=t0)
    get_shadow_summary(db)
    reconcile_shadow_outcomes(db, _mem_candles(security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=t0, count=8, base_price=6000.0), horizon_bars=4)
    with db.session() as s:
        assert s.query(OrderRow).count() == 0

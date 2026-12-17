"""Phase 8.5 tests: deterministic multi-expiry readiness state machine & market-data inventory."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import Contract as ContractRow, MarketCandle, OrderRow
from services.market_data.contract_calendar import evaluate_multi_expiry_readiness


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'p85.db'}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        tick_recorder_enabled=False,
        options_collector_enabled=False,
        risk_capital_inr=50000.0,
        risk_max_risk_per_trade_inr=1000.0,
        risk_max_daily_loss_inr=1000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=1,
    )


def _add_contract(db: Database, *, cid: str, security_id: str, canonical_symbol: str, expiry: date) -> None:
    with db.session() as s:
        s.add(
            ContractRow(
                id=cid,
                security_id=security_id,
                underlying_symbol="CRUDEOIL",
                trading_symbol=canonical_symbol.replace("@", ""),
                canonical_symbol=canonical_symbol,
                expiry_date=expiry,
                expiry_month=expiry.strftime("%Y-%m"),
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
            )
        )


def _add_bars(
    db: Database,
    *,
    security_id: str,
    canonical_symbol: str,
    start: datetime,
    days: int,
    bars_per_day: int,
    provider: str = "angelone",
    data_mode: str = "LIVE_UPSTREAM",
    gap_after_first: bool = False,
) -> None:
    with db.session() as s:
        idx = 0
        for d in range(days):
            for b in range(bars_per_day):
                offset_min = 15 * b + (30 if (gap_after_first and d == 0 and b >= 1) else 0)
                ts = start + timedelta(days=d, minutes=offset_min)
                px = 6000.0 + idx
                s.add(
                    MarketCandle(
                        id=f"c_{security_id}_{int(ts.timestamp())}_{idx}",
                        symbol="CRUDEOIL",
                        canonical_symbol=canonical_symbol,
                        security_id=security_id,
                        timeframe="15m",
                        open_time=ts,
                        close_time=ts + timedelta(minutes=15),
                        open=px,
                        high=px + 5.0,
                        low=px - 4.0,
                        close=px + 1.0,
                        volume=100 + idx,
                        closed=True,
                        locally_built=False,
                        data_status="HISTORICAL",
                        data_mode=data_mode,
                        provider=provider,
                    )
                )
                idx += 1


def test_single_verified_contract_never_multi_expiry_ready(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _add_contract(db, cid="c1", security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", expiry=date(2026, 12, 18))
    _add_contract(db, cid="c2", security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", expiry=date(2027, 1, 19))
    # Only 576264 has candles; 576999 is only in ContractRow -> must remain BLOCKED_BY_DATA_AVAILABILITY
    _add_bars(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12)

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["distinct_real_security_ids"] == 1
    assert res["inventory"]["contract_metadata_rows"] == 2


def test_fixture_only_multi_contract_never_marked_ready(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _add_contract(db, cid="c1", security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", expiry=date(2026, 12, 18))
    _add_contract(db, cid="c2", security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", expiry=date(2027, 1, 19))
    _add_bars(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12, provider="test_fixture", data_mode="fixture")
    _add_bars(db, security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12, provider="test_fixture", data_mode="fixture")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["fixture_bars"] == 72
    assert res["inventory"]["distinct_real_security_ids"] == 0
    assert all(c["is_fixture_only"] for c in res["contracts"])


def test_missing_contract_metadata_fails_closed(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _add_contract(db, cid="c1", security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", expiry=date(2026, 12, 18))
    # 576999 has candles but NO ContractRow
    _add_bars(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12)
    _add_bars(db, security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12)

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "CONTRACT_METADATA_INCOMPLETE"


def test_canonical_conflict_fails_closed(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _add_contract(db, cid="c1", security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", expiry=date(2026, 12, 18))
    # Conflicting canonical symbol in MarketCandle
    _add_bars(db, security_id="576264", canonical_symbol="CRUDEOIL@2027-01-19", start=datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc), days=2, bars_per_day=5)

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "CONTRACT_IDENTITY_CONFLICT"


def test_insufficient_history_vs_ready_for_research_and_gap_placeholder_counts(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _add_contract(db, cid="c1", security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", expiry=date(2026, 12, 18))
    _add_contract(db, cid="c2", security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", expiry=date(2027, 1, 19))

    # 1 session / 10 bars each -> INSUFFICIENT_MULTI_EXPIRY_HISTORY
    _add_bars(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=datetime(2026, 11, 10, 4, 0, tzinfo=timezone.utc), days=1, bars_per_day=10, gap_after_first=True)
    _add_bars(db, security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc), days=1, bars_per_day=10)
    # Add 1 placeholder security_id bar
    with db.session() as s:
        s.add(
            MarketCandle(
                id="ph_1",
                symbol="CRUDEOIL",
                canonical_symbol=None,
                security_id="unknown",
                timeframe="15m",
                open_time=datetime(2026, 12, 11, 4, 0, tzinfo=timezone.utc),
                open=6000.0,
                high=6005.0,
                low=5995.0,
                close=6001.0,
                volume=10,
                closed=True,
                locally_built=False,
                data_status="HISTORICAL",
                data_mode="LIVE_UPSTREAM",
                provider="angelone",
            )
        )

    r_insuff = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert r_insuff["readiness_state"] == "INSUFFICIENT_MULTI_EXPIRY_HISTORY"
    assert r_insuff["inventory"]["missing_identity_bars"] == 1
    assert r_insuff["inventory"]["intraday_gap_bars"] == 2

    # Add 3 days x 12 bars each -> READY_FOR_RESEARCH_VALIDATION
    _add_bars(db, security_id="576264", canonical_symbol="CRUDEOIL@2026-12-18", start=datetime(2026, 11, 12, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12)
    _add_bars(db, security_id="576999", canonical_symbol="CRUDEOIL@2027-01-19", start=datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc), days=3, bars_per_day=12)
    r_ready = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert r_ready["readiness_state"] == "READY_FOR_RESEARCH_VALIDATION"


def test_api_route_and_safety_invariants_unchanged(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    with TestClient(app) as client:
        r = client.get("/api/research/datasets/CRUDEOIL/15m/multi-expiry-readiness")
        assert r.status_code == 200
        assert r.json()["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
        assert app.state.container.shadow_observer.enabled is False
        assert app.state.container.tick_recorder.enabled is False
        assert app.state.container.options_collector.enabled is False
        with app.state.container.db.session() as ses:
            assert ses.query(OrderRow).count() == 0

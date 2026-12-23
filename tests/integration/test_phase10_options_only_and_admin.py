"""Phase 10 tests: options-only enforcement, exact option identity, exits, admin P&L & no-TradingView proof."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common import timeutil
from packages.common.errors import ValidationFailure
from packages.common.settings import Settings, TradingMode
from packages.schemas.enums import DataStatus, ExchangeSegment, InstrumentRoot, OptionType, OrderSide, PositionEffect
from packages.schemas.market import Contract, MarketQuote, Provenance, QuoteData
from services.execution.options_engine import (
    evaluate_option_exits,
    validate_options_only_request,
    validate_position_effect,
)


def _settings(tmp_path: Path, **overrides) -> Settings:
    defaults = dict(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'p10_test.db'}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        risk_capital_inr=100000.0,
        risk_max_risk_per_trade_inr=5000.0,
        risk_max_daily_loss_inr=10000.0,
        risk_max_open_positions=5,
        risk_max_lots_per_order=5,
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _fake_opt_contract() -> Contract:
    return Contract(
        security_id="588684",
        underlying_symbol="CRUDEOIL",
        trading_symbol="CRUDEOIL15JAN277700CE",
        canonical_symbol="CRUDEOIL@2027-01-15:7700CE",
        display_name="CRUDEOIL 2027-01-15 7700 CE",
        exchange_segment=ExchangeSegment.MCX_COMM,
        instrument_type="OPTFUT",
        option_type=OptionType.CE,
        strike_inr=7700.0,
        expiry_date=date(2027, 1, 15),
        expiry_month="2027-01",
        contract_size_barrels=100,
        tick_size_paise=10,
        tick_size_inr=0.1,
        provenance=Provenance.live(provider="test"),
    )


def _fake_opt_quote(ltp: float = 392.0, *, status: DataStatus = DataStatus.LIVE) -> MarketQuote:
    now = timeutil.now_utc()
    return MarketQuote(
        symbol="CRUDEOIL15JAN277700CE",
        contract=_fake_opt_contract(),
        data=QuoteData(ltp=ltp, bid=ltp - 0.5, ask=ltp + 0.5, volume=1000, open_interest=50000),
        exchange_timestamp=now,
        timestamp_ist=timeutil.to_ist(now),
        received_at=now,
        data_status=status,
        provenance=Provenance.live(provider="test"),
        provider="angelone",
    )


def test_options_only_guard_blocks_futures_and_missing_fields():
    with pytest.raises(ValidationFailure, match="OPTIONS_ONLY_POLICY"):
        validate_options_only_request(option_type=None, strike_inr=None, asset_class="future")
    with pytest.raises(ValidationFailure, match="OPTIONS_ONLY_POLICY"):
        validate_options_only_request(option_type="FUT", strike_inr=7700.0, asset_class="option")
    with pytest.raises(ValidationFailure, match="OPTIONS_ONLY_POLICY"):
        validate_options_only_request(option_type="CE", strike_inr=0.0, asset_class="option")
    opt_t, strike = validate_options_only_request(option_type="ce", strike_inr=7700.0, asset_class="option")
    assert opt_t == OptionType.CE
    assert strike == 7700.0


def test_position_effect_blocks_naked_short_and_over_close():
    with pytest.raises(ValidationFailure, match="NAKED_SHORT_BLOCKED"):
        validate_position_effect(side=OrderSide.SELL, position_effect=PositionEffect.OPEN_SHORT, lots=1)
    with pytest.raises(ValidationFailure, match="REDUCE_ONLY_BLOCKED"):
        validate_position_effect(side=OrderSide.SELL, position_effect=PositionEffect.CLOSE_LONG, lots=2, open_long_lots=1)
    eff = validate_position_effect(side=OrderSide.SELL, position_effect=PositionEffect.CLOSE_LONG, lots=1, open_long_lots=1)
    assert eff == PositionEffect.CLOSE_LONG


def test_futures_order_rejected_server_side_with_zero_side_effects(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    r = client.post(
        "/api/execution/paper-order",
        json={"instrument": "CRUDEOIL", "asset_class": "future", "side": "BUY", "lots": 1},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "OPTIONS_ONLY_VALIDATION"
    orders = client.get("/api/orders").json()
    assert orders["total"] == 0


def test_exact_option_security_id_flows_to_order_and_admin_detail(tmp_path, monkeypatch):
    app = create_app(_settings(tmp_path))
    c = _fake_opt_contract()

    async def _fake_opt_contracts(root, *, expiry=None, option_type=None):
        return [c]

    async def _fake_opt_expiries(root=None):
        return [date(2027, 1, 15)]

    async def _fake_quote(sym, *, rest=True):
        return _fake_opt_quote(392.0, status=DataStatus.LIVE)

    monkeypatch.setattr(app.state.container.market_port, "options_contracts", _fake_opt_contracts)
    monkeypatch.setattr(app.state.container.market_port, "options_expiries", _fake_opt_expiries)
    monkeypatch.setattr(app.state.container.market_port, "quote", _fake_quote)

    client = TestClient(app)
    r = client.post(
        "/api/execution/paper-order",
        json={
            "instrument": "CRUDEOIL",
            "asset_class": "option",
            "option_type": "CE",
            "strike_inr": 7700,
            "expiry": "2027-01-15",
            "side": "BUY",
            "position_effect": "OPEN_LONG",
            "lots": 1,
            "order_type": "LIMIT",
            "limit_price": 392.0,
        },
    )
    assert r.status_code == 200, r.text
    ord_data = r.json()
    assert ord_data["security_id"] == "588684"
    assert ord_data["trading_symbol"] == "CRUDEOIL15JAN277700CE"
    assert ord_data["option_type"] == "CE"
    assert ord_data["strike_inr"] == 7700.0
    assert ord_data["position_effect"] == "OPEN_LONG"
    assert ord_data["units_per_lot"] == 100

    # Verify persisted admin orders & detail
    lst = client.get("/api/orders?search=588684").json()
    assert lst["total"] == 1
    det = client.get(f"/api/orders/{ord_data['client_order_id']}").json()
    assert det["order"]["security_id"] == "588684"
    assert det["order"]["option_type"] == "CE"

    # Verify naked short is blocked
    rs = client.post(
        "/api/execution/paper-order",
        json={
            "instrument": "CRUDEOIL",
            "asset_class": "option",
            "option_type": "CE",
            "strike_inr": 7700,
            "expiry": "2027-01-15",
            "side": "SELL",
            "position_effect": "OPEN_SHORT",
            "lots": 1,
        },
    )
    assert rs.status_code == 422
    assert rs.json()["detail"]["code"] == "POSITION_EFFECT_BLOCKED"


def test_exit_evaluator_respects_live_only_and_triggers_stop_target_kill():
    pos = [
        {
            "position_id": "pos_1",
            "security_id": "588684",
            "canonical_symbol": "CRUDEOIL@2027-01-15:7700CE",
            "trading_symbol": "CRUDEOIL15JAN277700CE",
            "option_type": "CE",
            "strike_inr": 7700.0,
            "side": "BUY",
            "lots": 1,
            "stop_price": 300.0,
            "target_price": 500.0,
        }
    ]
    # STALE quote must never fabricate an exit
    stale_sigs = evaluate_option_exits(pos, {"CRUDEOIL15JAN277700CE": _fake_opt_quote(250.0, status=DataStatus.STALE)})
    assert stale_sigs == []
    # LIVE stop hit
    stop_sigs = evaluate_option_exits(pos, {"CRUDEOIL15JAN277700CE": _fake_opt_quote(290.0, status=DataStatus.LIVE)})
    assert len(stop_sigs) == 1 and stop_sigs[0].trigger == "STOP" and stop_sigs[0].position_effect == PositionEffect.CLOSE_LONG
    # LIVE target hit
    tgt_sigs = evaluate_option_exits(pos, {"CRUDEOIL15JAN277700CE": _fake_opt_quote(520.0, status=DataStatus.LIVE)})
    assert len(tgt_sigs) == 1 and tgt_sigs[0].trigger == "TARGET"
    # Kill switch
    ks_sigs = evaluate_option_exits(pos, {"CRUDEOIL15JAN277700CE": _fake_opt_quote(390.0, status=DataStatus.LIVE)}, kill_switch_active=True)
    assert len(ks_sigs) == 1 and ks_sigs[0].trigger == "KILL_SWITCH"


def test_admin_portfolio_wallet_calendar_automation_endpoints(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    pf = client.get("/api/portfolio/summary")
    assert pf.status_code == 200
    assert pf.json()["origin"] == "PAPER"
    wl = client.get("/api/wallet")
    assert wl.status_code == 200
    assert wl.json()["paper_wallet"]["is_live"] is False
    assert wl.json()["live_broker_funds"]["status"] == "UNAVAILABLE"
    cal = client.get("/api/calendar/trades")
    assert cal.status_code == 200
    assert cal.json()["timezone"] == "Asia/Kolkata"
    au = client.get("/api/automation/status")
    assert au.status_code == 200
    assert au.json()["options_only_enforced"] is True
    assert au.json()["live_execution_enabled"] is False
    assert au.json()["paper_auto_execute_enabled"] is False
    assert "DISABLED" in au.json()["status_banner"]


def test_no_tradingview_embed_or_data_feed_in_dashboard():
    src_dir = Path("apps/dashboard/src")
    for p in src_dir.rglob("*"):
        if p.is_file() and p.suffix in (".ts", ".tsx", ".js", ".jsx", ".css", ".html"):
            txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "tradingview.com" not in txt, f"Found tradingview.com reference in {p}"
            assert "tv.js" not in txt, f"Found tv.js reference in {p}"


def test_position_persistence_duplicate_guard_and_stop_loss_close(tmp_path):
    import asyncio
    from sqlalchemy import select
    from packages.db.models import FillRow, PositionRow
    from packages.schemas.enums import OrderType
    from packages.schemas.execution import OrderRequest
    from services.execution.options_engine import evaluate_option_exits
    from services.notifications.whatsapp import format_exit_notification

    app = create_app(_settings(tmp_path))
    c = app.state.container
    req = OrderRequest(
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2027-01-15:7800CE",
        security_id="588682",
        expiry="2027-01-15",
        asset_class="option",
        option_type="CE",
        strike_inr=7800.0,
        trading_symbol="CRUDEOIL15JAN277800CE",
        position_effect=PositionEffect.OPEN_LONG,
        units_per_lot=100,
        total_units=100,
        tick_size_inr=0.1,
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        lots=1,
        limit_price=313.5,
        reference_price=313.5,
        stop_price=235.13,
        target_price=470.25,
    )
    open_rec = asyncio.run(c.paper_broker.place_order(req, market_bid=313.0, market_ask=313.5, contract_multiplier=100, tick_size_inr=0.1))
    assert open_rec.stop_price == 235.13
    assert open_rec.target_price == 470.25

    res_open = c.repo.save_order_execution(open_rec, stop_price=235.13, target_price=470.25)
    assert res_open and res_open["action"] == "OPENED"
    assert c.repo.has_open_option_position("CRUDEOIL", "CE") is True
    assert c.repo.has_open_option_position("CRUDEOIL", "PE") is False

    # Simulate price dropping to 211.0 (below SL 235.13) -> auto STOP close
    with c.db.session() as s:
        p = s.execute(select(PositionRow).where(PositionRow.position_id == res_open["position_id"])).scalar_one()
        pos_dict = {
            "position_id": p.position_id,
            "security_id": p.security_id,
            "canonical_symbol": p.canonical_symbol,
            "trading_symbol": p.trading_symbol,
            "option_type": p.option_type,
            "strike_inr": p.strike_inr,
            "side": p.side,
            "lots": p.lots,
            "stop_price": p.stop_price,
            "target_price": p.target_price,
        }
    sigs = evaluate_option_exits([pos_dict], {"CRUDEOIL15JAN277800CE": _fake_opt_quote(211.0, status=DataStatus.LIVE)})
    assert len(sigs) == 1 and sigs[0].trigger == "STOP" and sigs[0].position_effect == PositionEffect.CLOSE_LONG

    close_req = OrderRequest(
        instrument="CRUDEOIL",
        canonical_symbol=sigs[0].canonical_symbol,
        security_id=sigs[0].security_id,
        expiry="2027-01-15",
        asset_class="option",
        option_type="CE",
        strike_inr=7800.0,
        trading_symbol=sigs[0].trading_symbol,
        position_effect=PositionEffect.CLOSE_LONG,
        units_per_lot=100,
        total_units=100,
        tick_size_inr=0.1,
        side=OrderSide.SELL,
        order_type=OrderType.MARKET,
        lots=1,
        limit_price=211.0,
        reference_price=211.0,
        exit_trigger="STOP",
    )
    close_rec = asyncio.run(c.paper_broker.place_order(close_req, market_bid=210.5, market_ask=211.5, contract_multiplier=100, tick_size_inr=0.1))
    outcome = c.repo.save_order_execution(close_rec, close_position_id=res_open["position_id"], exit_reason="STOP")
    assert outcome and outcome["action"] == "CLOSED"
    assert outcome["gross_pnl_inr"] < 0
    assert c.repo.has_open_option_position("CRUDEOIL", "CE") is False

    with c.db.session() as s:
        assert s.query(FillRow).count() == 2
        closed_p = s.execute(select(PositionRow).where(PositionRow.position_id == res_open["position_id"])).scalar_one()
        assert closed_p.status == "CLOSED"
        assert closed_p.exit_reason == "STOP"

    msg = format_exit_notification(
        close_rec.model_dump(mode="json"),
        entry_price=outcome["entry_price"],
        exit_price=outcome["exit_price"],
        gross_pnl_inr=outcome["gross_pnl_inr"],
        total_fees_inr=outcome["total_fees_inr"],
        net_pnl_inr=outcome["net_pnl_inr"],
        exit_reason="STOP",
    )
    assert "AUTO EXIT — STOP" in msg and "CLOSE_LONG" in msg

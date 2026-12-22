"""Tests for StillWorks WhatsApp (Baileys bridge) notifications, commands, and branded EOD PDF."""

from __future__ import annotations

import base64
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.models import OrderRow, PositionRow
from services.notifications.pdf_report import generate_eod_pdf_bytes
from services.notifications.whatsapp import (
    format_market_event,
    format_order_notification,
    handle_group_command,
)


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'wa_test.db'}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        whatsapp_notifications_enabled=False,
    )


def test_branded_eod_pdf_generation_with_sample_trades(tmp_path: Path):
    orders = [
        {
            "client_order_id": "ord_sample_1",
            "trading_symbol": "CRUDEOIL15JAN277700CE",
            "security_id": "588684",
            "option_type": "CE",
            "side": "BUY",
            "position_effect": "OPEN_LONG",
            "lots": 1,
            "filled_lots": 1,
            "average_fill_price": 392.0,
            "fees_inr": 65.50,
            "status": "FILLED",
            "origin": "PAPER",
            "created_at_ist": "2026-12-22T14:15:00+05:30",
        }
    ]
    positions = [
        {
            "position_id": "pos_1",
            "status": "CLOSED",
            "realized_pnl_inr": 2500.0,
        }
    ]
    ms = [
        {
            "symbol": "CRUDEOIL",
            "canonical_symbol": "CRUDEOIL@2027-01-19",
            "open": 7650,
            "high": 7900,
            "low": 7620,
            "close": 7853,
            "volume": 30410,
            "open_interest": 12000,
        }
    ]
    pdf = generate_eod_pdf_bytes(
        report_date_ist=date(2026, 12, 22),
        orders=orders,
        positions=positions,
        market_summary=ms,
    )
    assert pdf.startswith(b"%PDF-")
    assert len(pdf) > 5000


def test_message_formatters_include_emojis_and_details():
    msg = format_order_notification(
        {
            "client_order_id": "ord_123",
            "instrument": "CRUDEOIL",
            "trading_symbol": "CRUDEOIL15JAN277700CE",
            "security_id": "588684",
            "expiry": "2027-01-15",
            "option_type": "CE",
            "strike_inr": 7700,
            "side": "BUY",
            "position_effect": "OPEN_LONG",
            "lots": 1,
            "units_per_lot": 100,
            "average_fill_price": 392.0,
            "stop_price": 294.0,
            "target_price": 588.0,
            "fees_inr": 65.5,
            "status": "FILLED",
            "origin": "PAPER",
        },
        is_auto=True,
    )
    assert "AUTO PAPER ORDER" in msg
    assert "CRUDEOIL15JAN277700CE" in msg
    assert "588684" in msg
    assert "CALL (CE)" in msg
    assert "OPEN_LONG" in msg

    mkt = format_market_event(
        "OPEN",
        [{"symbol": "CRUDEOIL", "canonical_symbol": "CRUDEOIL@2027-01-19", "ltp": 7850, "open": 7840, "high": 7860, "low": 7830}],
    )
    assert "MCX MARKET STARTED" in mkt
    assert "7,850.00" in mkt


def test_whatsapp_group_commands_and_pdf_preview_endpoint(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    db = app.state.container.db
    with db.session() as s:
        s.add(
            OrderRow(
                client_order_id="ord_wa_1",
                instrument="CRUDEOIL",
                canonical_symbol="CRUDEOIL@2027-01-15:7700CE",
                trading_symbol="CRUDEOIL15JAN277700CE",
                security_id="588684",
                expiry="2027-01-15",
                asset_class="option",
                option_type="CE",
                strike_inr=7700.0,
                position_effect="OPEN_LONG",
                units_per_lot=100,
                side="BUY",
                order_type="LIMIT",
                lots=1,
                filled_lots=1,
                limit_price=392.0,
                average_fill_price=392.0,
                fees_inr=65.5,
                status="FILLED",
                origin="PAPER",
                created_at=datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc),
            )
        )
        s.add(
            PositionRow(
                position_id="pos_wa_1",
                instrument="CRUDEOIL",
                canonical_symbol="CRUDEOIL@2027-01-15:7700CE",
                trading_symbol="CRUDEOIL15JAN277700CE",
                security_id="588684",
                expiry="2027-01-15",
                side="BUY",
                lots=1,
                entry_average_price=392.0,
                status="OPEN",
            )
        )

    assert "!last" in handle_group_command("!help", db=db, settings=app.state.container.settings)["reply_text"]
    last_rep = handle_group_command("!last", db=db, settings=app.state.container.settings)
    assert "CRUDEOIL15JAN277700CE" in last_rep["reply_text"]
    pnl_rep = handle_group_command("!pnl 2026-12-22", db=db, settings=app.state.container.settings)
    assert "Total Orders: *1*" in pnl_rep["reply_text"]
    pos_rep = handle_group_command("!positions", db=db, settings=app.state.container.settings)
    assert "Open Positions (1)" in pos_rep["reply_text"]
    st_rep = handle_group_command("!status", db=db, settings=app.state.container.settings)
    assert "DISABLED" in st_rep["reply_text"]

    rep_pdf = handle_group_command("!report 2026-12-22", db=db, settings=app.state.container.settings)
    assert rep_pdf["pdf_filename"] == "StillWorks_EOD_Report_2026-12-22.pdf"
    assert base64.b64decode(rep_pdf["pdf_base64"]).startswith(b"%PDF-")

    client = TestClient(app)
    r_prev = client.get("/api/whatsapp/report-preview?report_date=2026-12-22")
    assert r_prev.status_code == 200
    assert r_prev.headers["content-type"] == "application/pdf"
    assert r_prev.content.startswith(b"%PDF-")

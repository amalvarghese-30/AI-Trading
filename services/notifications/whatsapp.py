"""WhatsApp notification client, rich emoji message formatters, and group command handler."""

from __future__ import annotations

import base64
from datetime import date, datetime
from typing import Any

import httpx
from sqlalchemy import desc, select

from packages.common import timeutil
from packages.common.logging import get_logger
from packages.common.settings import Settings
from packages.db.base import Database
from packages.db.models import MarketCandle, OrderRow, PositionRow
from services.notifications.pdf_report import generate_eod_pdf_bytes

log = get_logger("stillworks.whatsapp")


def _fmt_price(val: float | int | None) -> str:
    if val is None:
        return "--"
    return f"₹{float(val):,.2f}"


def format_order_notification(order: dict[str, Any], *, is_auto: bool = False) -> str:
    side = str(order.get("side") or "BUY").upper()
    opt_type = str(order.get("option_type") or "").upper()
    opt_emoji = "📈" if opt_type == "CE" else ("📉" if opt_type == "PE" else "📄")
    side_emoji = "🟢" if side == "BUY" else "🔴"
    mode_tag = "🤖 AUTO PAPER ORDER" if is_auto else "🧾 MANUAL PAPER ORDER"
    status = str(order.get("status") or "UNKNOWN").upper()
    status_emoji = "✅" if status == "FILLED" else ("⚠️" if status in ("PARTIALLY_FILLED", "PENDING_APPROVAL") else "❌")
    sym = order.get("trading_symbol") or order.get("canonical_symbol") or order.get("instrument") or "--"
    eff = order.get("position_effect") or "--"
    type_lbl = f"{'CALL (CE)' if opt_type == 'CE' else ('PUT (PE)' if opt_type == 'PE' else 'LEGACY')}"
    px = order.get("average_fill_price") if order.get("average_fill_price") is not None else order.get("limit_price")
    ts_ist = timeutil.to_ist(timeutil.now_utc()).strftime("%d-%b-%Y %H:%M:%S IST")
    lots = order.get("lots") or 0
    units_per_lot = order.get("units_per_lot") or (100 if str(order.get("instrument", "")).upper() == "CRUDEOIL" else 10)
    total_units = lots * units_per_lot

    lines = [
        f"{side_emoji} *{mode_tag} — {status_emoji} {status}*",
        "━━━━━━━━━━━━━━━━━━━━",
        f"{opt_emoji} *Contract:* `{sym}`",
        f"🆔 *Security ID:* `{order.get('security_id') or '--'}`",
        f"🧭 *Action:* *{side} · {type_lbl}* ({eff})",
        f"📅 *Expiry:* {order.get('expiry') or '--'}",
    ]
    if order.get("strike_inr") is not None:
        lines.append(f"🎯 *Strike:* ₹{float(order['strike_inr']):,.0f}")
    lines.extend(
        [
            f"📦 *Quantity:* {lots} lot(s) ({total_units} BBL)",
            f"💰 *Fill / Limit Price:* {_fmt_price(px)}",
        ]
    )
    if order.get("stop_price") is not None or order.get("target_price") is not None:
        lines.append(f"🛡️ *SL / Target:* {_fmt_price(order.get('stop_price'))} / {_fmt_price(order.get('target_price'))}")
    lines.extend(
        [
            f"💸 *Est. Fees:* {_fmt_price(order.get('fees_inr') or 0.0)}",
            f"🔖 *Order ID:* `{order.get('client_order_id') or '--'}`",
        ]
    )
    if order.get("risk_decision_id"):
        lines.append(f"⚖️ *Risk ID:* `{order['risk_decision_id']}`")
    if order.get("reject_reason"):
        lines.append(f"🚫 *Reason:* {order['reject_reason']}")
    lines.extend(
        [
            f"🏷️ *Origin:* {order.get('origin') or 'PAPER'} · Paper Auto: ON · Real Money: OFF",
            f"🕒 *Time:* {ts_ist}",
            "━━━━━━━━━━━━━━━━━━━━",
            "💡 Reply `!last` · `!pnl` · `!report` · `!help`",
        ]
    )
    return "\n".join(lines)


def format_exit_notification(
    order: dict[str, Any],
    *,
    entry_price: float,
    exit_price: float,
    gross_pnl_inr: float,
    total_fees_inr: float,
    net_pnl_inr: float,
    exit_reason: str,
) -> str:
    opt_type = str(order.get("option_type") or "").upper()
    type_lbl = "CALL (CE)" if opt_type == "CE" else ("PUT (PE)" if opt_type == "PE" else "OPTION")
    sym = order.get("trading_symbol") or order.get("canonical_symbol") or "--"
    pnl_emoji = "🟢" if net_pnl_inr > 0 else ("🔴" if net_pnl_inr < 0 else "⚪")
    trig_emoji = "🎯" if exit_reason == "TARGET" else ("🛑" if exit_reason in ("STOP", "KILL_SWITCH") else "⏱️")
    ts_ist = timeutil.to_ist(timeutil.now_utc()).strftime("%d-%b-%Y %H:%M:%S IST")
    return "\n".join(
        [
            f"{trig_emoji} *AUTO EXIT — {exit_reason} ({order.get('status', 'FILLED')})*",
            "━━━━━━━━━━━━━━━━━━━━",
            f"📄 *Contract:* `{sym}`",
            f"🆔 *Security ID:* `{order.get('security_id') or '--'}`",
            f"🧭 *Action:* *SELL · {type_lbl}* (CLOSE_LONG)",
            f"📦 *Closed Qty:* {order.get('lots', 0)} lot(s)",
            f"💵 *Entry → Exit:* {_fmt_price(entry_price)} → {_fmt_price(exit_price)}",
            f"{pnl_emoji} *Gross P&L:* {_fmt_price(gross_pnl_inr)}",
            f"💸 *Total Fees:* {_fmt_price(total_fees_inr)}",
            f"🏁 *Net P&L:* *{_fmt_price(net_pnl_inr)}*",
            f"🔖 *Order ID:* `{order.get('client_order_id') or '--'}`",
            f"🏷️ *Mode:* PAPER · Paper Auto-Execute: ON · Real Money: OFF",
            f"🕒 *Time:* {ts_ist}",
        ]
    )


def format_market_event(event: str, quotes: list[dict[str, Any]], *, ist_now: datetime | None = None) -> str:
    now_ist = ist_now or timeutil.to_ist(timeutil.now_utc())
    is_open = event.upper() == "OPEN"
    header = "🔔 *MCX MARKET STARTED (09:00 IST)*" if is_open else "🔕 *MCX MARKET CLOSED (23:55 IST)*"
    sub = "Starting values from Angel One Gateway:" if is_open else "Closing values from Angel One Gateway:"
    lines = [header, sub, "━━━━━━━━━━━━━━━━━━━━"]
    if not quotes:
        lines.append("⚠️ No live quotes available yet.")
    for q in quotes:
        sym = q.get("symbol") or "--"
        canon = q.get("canonical_symbol") or "--"
        ltp = q.get("ltp") if q.get("ltp") is not None else q.get("close")
        emoji = "🛢️" if sym == "CRUDEOIL" else "⚡"
        lines.append(f"{emoji} *{sym}* (`{canon}`)")
        lines.append(
            f"   • {'Start/LTP' if is_open else 'Close/LTP'}: *{_fmt_price(ltp)}* | Prev Close: {_fmt_price(q.get('previous_close'))}"
        )
        lines.append(f"   • Day O/H/L: {q.get('open', '--')} / {q.get('high', '--')} / {q.get('low', '--')}")
        if q.get("volume") is not None or q.get("open_interest") is not None:
            lines.append(f"   • Vol: {q.get('volume', '--')} | OI: {q.get('open_interest', '--')}")
    lines.extend(
        [
            "━━━━━━━━━━━━━━━━━━━━",
            f"🕒 {now_ist.strftime('%d-%b-%Y %H:%M IST')}",
            "🏷️ Mode: PAPER · Paper Auto-Execute: ON · Options-Only · Real Money: OFF",
        ]
    )
    return "\n".join(lines)


def load_day_records(db: Database, target_date_ist: date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load orders and positions for a given IST calendar date."""
    with db.session() as s:
        ord_rows = s.execute(select(OrderRow).order_by(desc(OrderRow.created_at)).limit(500)).scalars().all()
        pos_rows = s.execute(select(PositionRow).order_by(desc(PositionRow.opened_at)).limit(500)).scalars().all()

    orders: list[dict[str, Any]] = []
    for r in ord_rows:
        if not r.created_at:
            continue
        ist_dt = timeutil.to_ist(r.created_at)
        if ist_dt.date() != target_date_ist:
            continue
        orders.append(
            {
                "client_order_id": r.client_order_id,
                "instrument": r.instrument,
                "canonical_symbol": r.canonical_symbol,
                "trading_symbol": r.trading_symbol,
                "security_id": r.security_id,
                "expiry": r.expiry,
                "option_type": r.option_type,
                "strike_inr": r.strike_inr,
                "side": r.side,
                "position_effect": r.position_effect,
                "lots": r.lots,
                "units_per_lot": r.units_per_lot,
                "filled_lots": r.filled_lots,
                "limit_price": r.limit_price,
                "average_fill_price": r.average_fill_price,
                "fees_inr": float(r.fees_inr or 0.0),
                "status": r.status,
                "origin": r.origin or "PAPER",
                "risk_decision_id": r.risk_decision_id,
                "reject_reason": r.reject_reason,
                "created_at_ist": ist_dt.isoformat(),
            }
        )

    positions: list[dict[str, Any]] = []
    for p in pos_rows:
        dt_ref = p.closed_at or p.opened_at
        if dt_ref and timeutil.to_ist(dt_ref).date() != target_date_ist:
            continue
        positions.append(
            {
                "position_id": p.position_id,
                "instrument": p.instrument,
                "canonical_symbol": p.canonical_symbol,
                "trading_symbol": p.trading_symbol,
                "security_id": p.security_id,
                "side": p.side,
                "lots": p.lots,
                "entry_average_price": p.entry_average_price,
                "exit_average_price": p.exit_average_price,
                "realized_pnl_inr": float(p.realized_pnl_inr or 0.0),
                "fees_inr": float(p.fees_inr or 0.0),
                "status": p.status,
            }
        )
    return orders, positions


def build_market_summary_from_db(db: Database, target_date_ist: date) -> list[dict[str, Any]]:
    """Summarize OHLCV for CRUDEOIL and CRUDEOILM on target IST date using stored candles."""
    out: list[dict[str, Any]] = []
    with db.session() as s:
        for sym in ("CRUDEOIL", "CRUDEOILM"):
            rows = (
                s.execute(
                    select(MarketCandle)
                    .where(MarketCandle.symbol == sym, MarketCandle.timeframe == "15m")
                    .order_by(desc(MarketCandle.open_time))
                    .limit(120)
                )
                .scalars()
                .all()
            )
            day_rows = [r for r in rows if r.open_time and timeutil.to_ist(r.open_time).date() == target_date_ist]
            if not day_rows:
                day_rows = rows[:1]
            if not day_rows:
                continue
            day_rows.sort(key=lambda r: r.open_time)
            out.append(
                {
                    "symbol": sym,
                    "canonical_symbol": day_rows[-1].canonical_symbol or sym,
                    "open": round(float(day_rows[0].open), 2),
                    "high": round(max(float(r.high) for r in day_rows), 2),
                    "low": round(min(float(r.low) for r in day_rows), 2),
                    "close": round(float(day_rows[-1].close), 2),
                    "volume": int(sum(float(r.volume or 0.0) for r in day_rows)),
                    "open_interest": day_rows[-1].open_interest,
                }
            )
    return out


class WhatsAppNotifier:
    """Async client for the isolated Baileys WhatsApp microservice."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_url = settings.whatsapp_service_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        tok = self._settings.whatsapp_internal_token.get_secret_value() if self._settings.whatsapp_internal_token else ""
        return {"x-wa-token": tok} if tok else {}

    async def status(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(f"{self._base_url}/status", headers=self._headers())
                r.raise_for_status()
                return r.json()
        except Exception as exc:
            return {"ok": False, "status": "UNREACHABLE", "connected": False, "last_error": f"{type(exc).__name__}: {exc}"}

    async def connect(self, *, reset_auth: bool = False) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(f"{self._base_url}/connect", json={"reset_auth": reset_auth}, headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def logout(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(f"{self._base_url}/logout", headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def groups(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(f"{self._base_url}/groups", headers=self._headers())
            return r.json()

    async def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"{self._base_url}/config", json=payload, headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def send_text(self, text: str, *, to: str | None = None) -> dict[str, Any]:
        try:
            body: dict[str, Any] = {"text": text}
            if to:
                body["to"] = to
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.post(f"{self._base_url}/send-text", json=body, headers=self._headers())
                return r.json()
        except Exception as exc:
            log.debug("WhatsApp send_text skipped: %s", exc)
            return {"ok": False, "error": str(exc)}

    async def send_pdf(self, pdf_bytes: bytes, filename: str, caption: str, *, to: str | None = None) -> dict[str, Any]:
        try:
            body: dict[str, Any] = {
                "document_base64": base64.b64encode(pdf_bytes).decode("ascii"),
                "filename": filename,
                "mimetype": "application/pdf",
                "caption": caption,
            }
            if to:
                body["to"] = to
            async with httpx.AsyncClient(timeout=30.0) as client:
                r = await client.post(f"{self._base_url}/send-document", json=body, headers=self._headers())
                return r.json()
        except Exception as exc:
            log.debug("WhatsApp send_pdf skipped: %s", exc)
            return {"ok": False, "error": str(exc)}

    async def notify_order(self, order: dict[str, Any], *, is_auto: bool = False) -> None:
        st = await self.status()
        if not st.get("connected") or not (st.get("config") or {}).get("notify_orders", True):
            return
        if not (st.get("config") or {}).get("target_group_jid"):
            return
        await self.send_text(format_order_notification(order, is_auto=is_auto))

    async def send_eod_report(self, db: Database, target_date_ist: date, *, market_summary: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        orders, positions = load_day_records(db, target_date_ist)
        ms = market_summary if market_summary is not None else build_market_summary_from_db(db, target_date_ist)
        pdf_bytes = generate_eod_pdf_bytes(
            report_date_ist=target_date_ist,
            orders=orders,
            positions=positions,
            market_summary=ms,
            trading_mode=self._settings.trading_mode.value,
            live_trading_enabled=self._settings.live_trading_enabled,
        )
        total_fees = sum(float(o.get("fees_inr") or 0.0) for o in orders)
        realized = sum(float(p.get("realized_pnl_inr") or 0.0) for p in positions if str(p.get("status", "")).upper() == "CLOSED")
        caption = (
            f"📊 *StillWorks Daily EOD Report — {target_date_ist.isoformat()}*\n"
            f"🧾 Orders: {len(orders)} | 💰 Realized: ₹{realized:,.2f} | 💸 Fees: ₹{total_fees:,.2f}\n"
            f"🏷️ Mode: {self._settings.trading_mode.value} · Paper Auto-Execute: {'ON' if self._settings.paper_auto_execute else 'OFF'} · Real Money: OFF"
        )
        fname = f"StillWorks_EOD_Report_{target_date_ist.isoformat()}.pdf"
        res = await self.send_pdf(pdf_bytes, fname, caption)
        return {**res, "filename": fname, "orders_count": len(orders), "pdf_bytes_len": len(pdf_bytes)}


def handle_group_command(
    text: str,
    *,
    db: Database,
    settings: Settings,
    latest_quotes: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Handle incoming WhatsApp group commands cleanly and deterministically."""
    parts = text.strip().split()
    cmd = parts[0].lower() if parts else ""
    arg = parts[1].strip() if len(parts) > 1 else ""
    today_ist = timeutil.to_ist(timeutil.now_utc()).date()

    if cmd in ("!help", "!commands", "!menu"):
        return {
            "reply_text": (
                "🤖 *StillWorks AI Trading Bot — Commands*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "• `!last` — Last placed order/trade details\n"
                "• `!pnl` — Today's P&L, orders & fee summary\n"
                "• `!positions` — Currently open positions\n"
                "• `!price` — Latest CRUDEOIL & CRUDEOILM quotes\n"
                "• `!status` — Bot, trading mode & safety status\n"
                "• `!report [YYYY-MM-DD]` — Daily branded PDF report\n"
                "• `!help` — Show this command menu"
            )
        }

    if cmd in ("!last", "!lasttrade"):
        with db.session() as s:
            r = s.execute(select(OrderRow).order_by(desc(OrderRow.created_at)).limit(1)).scalar_one_or_none()
        if not r:
            return {"reply_text": "ℹ️ No orders recorded yet."}
        ist_str = timeutil.to_ist(r.created_at).strftime("%d-%b-%Y %H:%M IST") if r.created_at else "--"
        d = {
            "client_order_id": r.client_order_id,
            "instrument": r.instrument,
            "canonical_symbol": r.canonical_symbol,
            "trading_symbol": r.trading_symbol,
            "security_id": r.security_id,
            "expiry": r.expiry,
            "option_type": r.option_type,
            "strike_inr": r.strike_inr,
            "side": r.side,
            "position_effect": r.position_effect,
            "lots": r.lots,
            "units_per_lot": r.units_per_lot,
            "limit_price": r.limit_price,
            "average_fill_price": r.average_fill_price,
            "stop_price": r.stop_price,
            "target_price": r.target_price,
            "fees_inr": float(r.fees_inr or 0.0),
            "status": r.status,
            "origin": r.origin,
            "risk_decision_id": r.risk_decision_id,
            "reject_reason": r.reject_reason,
        }
        return {"reply_text": format_order_notification(d, is_auto=False) + f"\n📌 *Recorded:* {ist_str}"}

    if cmd in ("!pnl", "!today"):
        target = today_ist
        if arg:
            try:
                target = date.fromisoformat(arg[:10])
            except ValueError:
                return {"reply_text": "⚠️ Invalid date format. Use `!pnl YYYY-MM-DD`."}
        orders, positions = load_day_records(db, target)
        filled = sum(1 for o in orders if o["status"] == "FILLED")
        fees = sum(o["fees_inr"] for o in orders)
        realized = sum(p["realized_pnl_inr"] for p in positions if p["status"] == "CLOSED")
        net = realized - fees
        emoji = "📈" if net > 0 else ("📉" if net < 0 else "➖")
        return {
            "reply_text": (
                f"{emoji} *StillWorks Daily P&L — {target.isoformat()} (IST)*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"• Total Orders: *{len(orders)}* (Filled: *{filled}*)\n"
                f"• Realized P&L: *{_fmt_price(realized)}*\n"
                f"• Fees: *{_fmt_price(fees)}*\n"
                f"• Net P&L: *{_fmt_price(net)}*\n"
                f"• Mode: {settings.trading_mode.value} · Paper Auto-Execute: {'ON' if settings.paper_auto_execute else 'OFF'} · Real Money: OFF\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"📄 Send `!report {target.isoformat()}` for the full PDF."
            )
        }

    if cmd in ("!positions", "!open"):
        with db.session() as s:
            rows = s.execute(select(PositionRow).where(PositionRow.status == "OPEN").limit(20)).scalars().all()
        if not rows:
            return {"reply_text": "📭 No open positions right now."}
        lines = [f"📂 *Open Positions ({len(rows)})*", "━━━━━━━━━━━━━━━━━━━━"]
        for p in rows:
            lines.append(f"• *{p.side}* `{p.trading_symbol or p.canonical_symbol}` × {p.lots} lot(s) @ {_fmt_price(p.entry_average_price)}")
        return {"reply_text": "\n".join(lines)}

    if cmd in ("!price", "!quote"):
        if not latest_quotes:
            ms = build_market_summary_from_db(db, today_ist)
            return {"reply_text": format_market_event("CLOSE", ms)}
        return {"reply_text": format_market_event("OPEN", list(latest_quotes.values()))}

    if cmd == "!status":
        return {
            "reply_text": (
                "🩺 *StillWorks System Status*\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"• Trading Mode: *{settings.trading_mode.value}*\n"
                f"• Live Trading: *{'ENABLED' if settings.live_trading_enabled else 'DISABLED'}*\n"
                f"• Paper Auto-Execute: *{'ON' if settings.paper_auto_execute else 'OFF'}*\n"
                f"• Autonomous Research: *{'ON' if settings.autonomous_research_enabled else 'OFF'}*\n"
                f"• Options-Only: *ENFORCED (CE/PE)*\n"
                f"• Kill Switch: *{'ACTIVE 🛑' if settings.kill_switch_enabled else 'OFF ✅'}*\n"
                f"• Time (IST): {timeutil.to_ist(timeutil.now_utc()).strftime('%d-%b-%Y %H:%M IST')}"
            )
        }

    if cmd in ("!report", "!pdf", "!eod"):
        target = today_ist
        if arg:
            try:
                target = date.fromisoformat(arg[:10])
            except ValueError:
                return {"reply_text": "⚠️ Invalid date format. Use `!report YYYY-MM-DD`."}
        orders, positions = load_day_records(db, target)
        ms = build_market_summary_from_db(db, target)
        pdf_bytes = generate_eod_pdf_bytes(
            report_date_ist=target,
            orders=orders,
            positions=positions,
            market_summary=ms,
            trading_mode=settings.trading_mode.value,
            live_trading_enabled=settings.live_trading_enabled,
        )
        return {
            "reply_text": f"📊 Generating branded StillWorks PDF report for *{target.isoformat()}* ({len(orders)} orders)...",
            "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
            "pdf_filename": f"StillWorks_EOD_Report_{target.isoformat()}.pdf",
            "pdf_caption": f"📊 StillWorks Daily EOD Trading Report — {target.isoformat()} (IST)",
        }

    return {"reply_text": f"❓ Unknown command `{cmd}`. Send `!help` to see all commands."}

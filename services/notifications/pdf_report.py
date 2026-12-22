"""Branded StillWorks AI Trading Daily EOD PDF Report Generator."""

from __future__ import annotations

import io
from datetime import date, datetime
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from packages.common import timeutil

BRAND_NAVY = colors.HexColor("#0F172A")
BRAND_BLUE = colors.HexColor("#2563EB")
BRAND_SLATE = colors.HexColor("#475569")
BRAND_LIGHT = colors.HexColor("#F1F5F9")
BRAND_BORDER = colors.HexColor("#CBD5E1")
BRAND_GREEN = colors.HexColor("#059669")
BRAND_RED = colors.HexColor("#DC2626")
BRAND_AMBER = colors.HexColor("#D97706")

_LOGO_PATH = Path(__file__).resolve().parents[2] / "packages" / "assets" / "stillworks_logo.png"


def _fmt_inr(val: float | int | None) -> str:
    if val is None:
        return "--"
    sign = "-" if float(val) < 0 else ""
    return f"{sign}INR {abs(float(val)):,.2f}"


def generate_eod_pdf_bytes(
    *,
    report_date_ist: date,
    orders: list[dict[str, Any]],
    positions: list[dict[str, Any]] | None = None,
    market_summary: list[dict[str, Any]] | None = None,
    trading_mode: str = "PAPER",
    live_trading_enabled: bool = False,
    generated_at: datetime | None = None,
    logo_path: Path | None = None,
) -> bytes:
    """Build a landscape A4 branded StillWorks Daily EOD Trading Report PDF."""
    buf = io.BytesIO()
    gen_ist = timeutil.to_ist(generated_at or timeutil.now_utc())
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title=f"StillWorks EOD Trading Report - {report_date_ist.isoformat()}",
        author="StillWorks AI Trading Intelligence",
    )

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("SWTitle", parent=styles["Title"], fontSize=16, leading=20, textColor=colors.white, alignment=0)
    s_sub = ParagraphStyle("SWSub", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#CBD5E1"))
    s_h2 = ParagraphStyle("SWH2", parent=styles["Heading2"], fontSize=10.5, leading=13, textColor=BRAND_NAVY, spaceBefore=8, spaceAfter=4)
    s_kpi_lbl = ParagraphStyle("SWKpiLbl", parent=styles["Normal"], fontSize=7, leading=9, textColor=BRAND_SLATE)
    s_kpi_val = ParagraphStyle("SWKpiVal", parent=styles["Normal"], fontSize=11, leading=13, textColor=BRAND_NAVY, fontName="Helvetica-Bold")
    s_note = ParagraphStyle("SWNote", parent=styles["Normal"], fontSize=7.2, leading=9.5, textColor=BRAND_SLATE)

    elements: list[Any] = []

    # --- Branded header banner ---
    lp = logo_path or _LOGO_PATH
    logo_cell: Any = Paragraph("<b>STILLWORKS</b>", s_title)
    if lp.exists():
        try:
            img = Image(str(lp))
            aspect = img.imageWidth / max(img.imageHeight, 1)
            img.drawHeight = 11 * mm
            img.drawWidth = min(52 * mm, 11 * mm * aspect)
            logo_cell = img
        except Exception:
            pass

    header_tbl = Table(
        [
            [
                logo_cell,
                Paragraph(
                    f"<b>Daily EOD Trading &amp; P&amp;L Report</b><br/>"
                    f"<font size='8' color='#CBD5E1'>Date (IST): {report_date_ist.isoformat()}  |  "
                    f"Mode: {trading_mode}  |  Live Execution: {'ENABLED' if live_trading_enabled else 'DISABLED'}  |  "
                    f"Generated: {gen_ist.strftime('%Y-%m-%d %H:%M IST')}</font>",
                    s_title,
                ),
            ]
        ],
        colWidths=[58 * mm, 215 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LINEBELOW", (0, 0), (-1, -1), 2.5, BRAND_BLUE),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 5 * mm))

    # --- Compute daily KPIs ---
    total_orders = len(orders)
    filled_orders = sum(1 for o in orders if str(o.get("status", "")).upper() == "FILLED")
    rejected_orders = sum(1 for o in orders if str(o.get("status", "")).upper() in ("REJECTED", "CANCELLED", "FAILED"))
    total_fees = sum(float(o.get("fees_inr") or 0.0) for o in orders)
    pos_list = positions or []
    closed_pos = [p for p in pos_list if str(p.get("status", "")).upper() == "CLOSED"]
    realized_pnl = sum(float(p.get("realized_pnl_inr") or 0.0) for p in closed_pos)
    net_pnl = realized_pnl - total_fees
    wins = sum(1 for p in closed_pos if float(p.get("realized_pnl_inr") or 0.0) > 0)
    losses = sum(1 for p in closed_pos if float(p.get("realized_pnl_inr") or 0.0) < 0)
    win_rate = f"{(wins / len(closed_pos) * 100):.1f}%" if closed_pos else "N/A"
    buy_orders = sum(1 for o in orders if str(o.get("side", "")).upper() == "BUY")
    sell_orders = sum(1 for o in orders if str(o.get("side", "")).upper() == "SELL")

    pnl_color = BRAND_GREEN if net_pnl > 0 else (BRAND_RED if net_pnl < 0 else BRAND_NAVY)
    s_pnl_val = ParagraphStyle("SWPnlVal", parent=s_kpi_val, textColor=pnl_color)

    kpi_rows = [
        [
            Paragraph("NET P&amp;L (AFTER FEES)", s_kpi_lbl),
            Paragraph("REALIZED P&amp;L", s_kpi_lbl),
            Paragraph("TOTAL FEES", s_kpi_lbl),
            Paragraph("TOTAL / FILLED ORDERS", s_kpi_lbl),
            Paragraph("BUY / SELL", s_kpi_lbl),
            Paragraph("WIN / LOSS (RATE)", s_kpi_lbl),
        ],
        [
            Paragraph(_fmt_inr(net_pnl), s_pnl_val),
            Paragraph(_fmt_inr(realized_pnl), s_kpi_val),
            Paragraph(_fmt_inr(total_fees), s_kpi_val),
            Paragraph(f"{total_orders} / {filled_orders} ({rejected_orders} rej)", s_kpi_val),
            Paragraph(f"{buy_orders} / {sell_orders}", s_kpi_val),
            Paragraph(f"{wins} / {losses} ({win_rate})", s_kpi_val),
        ],
    ]
    kpi_tbl = Table(kpi_rows, colWidths=[50 * mm, 45 * mm, 42 * mm, 48 * mm, 38 * mm, 50 * mm])
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, BRAND_BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, BRAND_BORDER),
                ("TOPPADDING", (0, 0), (-1, 0), 5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 2),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(kpi_tbl)

    # --- Market session summary ---
    if market_summary:
        elements.append(Paragraph("MCX Market Session Summary", s_h2))
        ms_data = [["Instrument", "Contract", "Open", "Day High", "Day Low", "Close / LTP", "Volume", "OI"]]
        for m in market_summary:
            ms_data.append(
                [
                    str(m.get("symbol") or "--"),
                    str(m.get("canonical_symbol") or "--"),
                    str(m.get("open") if m.get("open") is not None else "--"),
                    str(m.get("high") if m.get("high") is not None else "--"),
                    str(m.get("low") if m.get("low") is not None else "--"),
                    str(m.get("close") if m.get("close") is not None else "--"),
                    str(m.get("volume") if m.get("volume") is not None else "--"),
                    str(m.get("open_interest") if m.get("open_interest") is not None else "--"),
                ]
            )
        ms_tbl = Table(ms_data, colWidths=[30 * mm, 55 * mm, 28 * mm, 28 * mm, 28 * mm, 32 * mm, 36 * mm, 36 * mm])
        ms_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BRAND_BLUE),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                    ("GRID", (0, 0), (-1, -1), 0.4, BRAND_BORDER),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BRAND_LIGHT]),
                    ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(ms_tbl)

    # --- Orders & trades table ---
    elements.append(Paragraph(f"Orders &amp; Trade Execution Ledger ({total_orders} records)", s_h2))
    ord_data = [["Time (IST)", "Order ID", "Contract / Symbol", "Sec ID", "Side · Type", "Effect", "Lots", "Fill/Price", "Fees (INR)", "Status", "Origin"]]
    if not orders:
        ord_data.append(["--", "No orders recorded on this date", "", "", "", "", "", "", "", "", ""])
    else:
        for o in orders[:120]:
            ts_str = str(o.get("created_at_ist") or "--")
            if len(ts_str) >= 19:
                ts_str = ts_str[11:19]
            opt_t = o.get("option_type")
            type_lbl = "CE" if opt_t == "CE" else ("PE" if opt_t == "PE" else "LEG")
            px = o.get("average_fill_price") if o.get("average_fill_price") is not None else o.get("limit_price")
            ord_data.append(
                [
                    ts_str,
                    str(o.get("client_order_id") or "--")[:16],
                    str(o.get("trading_symbol") or o.get("canonical_symbol") or "--")[:26],
                    str(o.get("security_id") or "--"),
                    f"{o.get('side') or '--'} · {type_lbl}",
                    str(o.get("position_effect") or "--")[:10],
                    f"{o.get('filled_lots', 0)}/{o.get('lots', 0)}",
                    f"{float(px):.2f}" if px is not None else "--",
                    f"{float(o.get('fees_inr') or 0.0):.2f}",
                    str(o.get("status") or "--"),
                    str(o.get("origin") or "PAPER"),
                ]
            )

    ord_tbl = Table(
        ord_data,
        colWidths=[18 * mm, 29 * mm, 46 * mm, 17 * mm, 21 * mm, 21 * mm, 13 * mm, 20 * mm, 19 * mm, 21 * mm, 16 * mm],
        repeatRows=1,
    )
    ord_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 6.8),
                ("GRID", (0, 0), (-1, -1), 0.35, BRAND_BORDER),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BRAND_LIGHT]),
                ("ALIGN", (6, 0), (8, -1), "RIGHT"),
                ("ALIGN", (9, 0), (10, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(ord_tbl)
    if len(orders) > 120:
        elements.append(Paragraph(f"Showing first 120 of {len(orders)} orders. Full ledger is available at https://ai-trading.stillworks.in.", s_note))

    elements.append(Spacer(1, 5 * mm))
    elements.append(
        Paragraph(
            "<b>Disclaimer:</b> Generated by StillWorks AI Trading Intelligence (MCX Crude Oil Quantitative Research &amp; Paper-Trading Platform). "
            "PAPER mode simulation results are for research and operational verification only — not investment advice or live broker statements. "
            "LIVE_TRADING_ENABLED remains strictly disabled unless explicitly authorized. Data source: StillWorks MCX Gateway (Angel One SmartAPI).",
            s_note,
        )
    )

    doc.build(elements)
    return buf.getvalue()

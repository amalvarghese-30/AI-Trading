"""Phase 10 options-only contract resolution, position-effect guards, and exit evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from packages.common import timeutil
from packages.common.errors import ValidationFailure
from packages.schemas.enums import DataStatus, OptionType, OrderSide, PositionEffect
from packages.schemas.market import Contract, MarketQuote


@dataclass(frozen=True)
class OptionExitSignal:
    position_id: str
    security_id: str
    canonical_symbol: str
    trading_symbol: str | None
    option_type: str | None
    strike_inr: float | None
    side_to_close: OrderSide
    position_effect: PositionEffect
    lots_to_close: int
    trigger: str
    observed_price: float
    market_data_timestamp: str
    reason: str


def validate_options_only_request(
    *,
    option_type: str | None,
    strike_inr: float | None,
    asset_class: str | None = None,
) -> tuple[OptionType, float]:
    """Fail-closed server-side guard: only CE/PE option orders are permitted."""
    if asset_class and asset_class.lower() in ("future", "fut", "futcom"):
        raise ValidationFailure(
            "OPTIONS_ONLY_POLICY: Futures orders are disabled in Phase 10; select an active CE or PE option contract."
        )
    if not option_type or str(option_type).upper() not in ("CE", "PE"):
        raise ValidationFailure(
            "OPTIONS_ONLY_POLICY: option_type must be CE or PE; futures orders are disabled."
        )
    if strike_inr is None or float(strike_inr) <= 0:
        raise ValidationFailure("OPTIONS_ONLY_POLICY: A positive strike_inr is required for option orders.")
    return OptionType(str(option_type).upper()), float(strike_inr)


def validate_position_effect(
    *,
    side: OrderSide,
    position_effect: PositionEffect | None,
    lots: int,
    open_long_lots: int = 0,
    open_short_lots: int = 0,
    defined_risk_approved: bool = False,
) -> PositionEffect:
    """Enforce reduce-only closes and block naked short opens."""
    if position_effect is None:
        eff = PositionEffect.OPEN_LONG if side == OrderSide.BUY else (
            PositionEffect.CLOSE_LONG if open_long_lots >= lots else PositionEffect.OPEN_SHORT
        )
    else:
        eff = position_effect

    if eff == PositionEffect.OPEN_LONG and side != OrderSide.BUY:
        raise ValidationFailure("OPEN_LONG requires order side BUY.")
    if eff == PositionEffect.CLOSE_LONG:
        if side != OrderSide.SELL:
            raise ValidationFailure("CLOSE_LONG requires order side SELL.")
        if lots > open_long_lots:
            raise ValidationFailure(
                f"REDUCE_ONLY_BLOCKED: Cannot CLOSE_LONG {lots} lots; only {open_long_lots} long lots open."
            )
    if eff == PositionEffect.CLOSE_SHORT:
        if side != OrderSide.BUY:
            raise ValidationFailure("CLOSE_SHORT requires order side BUY.")
        if lots > open_short_lots:
            raise ValidationFailure(
                f"REDUCE_ONLY_BLOCKED: Cannot CLOSE_SHORT {lots} lots; only {open_short_lots} short lots open."
            )
    if eff == PositionEffect.OPEN_SHORT:
        if side != OrderSide.SELL:
            raise ValidationFailure("OPEN_SHORT requires order side SELL.")
        if not defined_risk_approved:
            raise ValidationFailure(
                "NAKED_SHORT_BLOCKED: Selling to open (OPEN_SHORT) requires verified defined-risk spread and margin approval."
            )
    return eff


async def resolve_exact_option_contract(
    market_port: Any,
    *,
    root: str,
    option_type: OptionType | str,
    strike_inr: float,
    expiry: date | str | None = None,
    security_id: str | None = None,
    today_ist: date | None = None,
) -> Contract:
    """Resolve the exact active MCX option contract from the gateway catalogue.

    Never falls back to an underlying futures contract securityId.
    """
    opt_type = OptionType(str(option_type).upper())
    root_u = root.upper()
    exp_str = expiry.isoformat() if isinstance(expiry, date) else (str(expiry)[:10] if expiry else None)
    if not exp_str:
        expiries = await market_port.options_expiries(root_u)
        today = today_ist or timeutil.to_ist(timeutil.now_utc()).date()
        active_exps = sorted(e for e in expiries if e >= today)
        if not active_exps:
            raise ValidationFailure(f"NO_ACTIVE_OPTION_EXPIRY: No active option expiries available for {root_u}.")
        exp_str = active_exps[0].isoformat()

    exp_date = date.fromisoformat(exp_str)
    today = today_ist or timeutil.to_ist(timeutil.now_utc()).date()
    if exp_date < today:
        raise ValidationFailure(f"OPTION_EXPIRED: Option expiry {exp_str} is in the past.")

    contracts: list[Contract] = await market_port.options_contracts(root_u, expiry=exp_str, option_type=opt_type)
    matches = [
        c
        for c in contracts
        if c.option_type is not None
        and c.option_type.value == opt_type.value
        and c.strike_inr is not None
        and abs(float(c.strike_inr) - float(strike_inr)) < 1e-6
        and c.expiry_date == exp_date
    ]
    if security_id:
        matches = [c for c in matches if str(c.security_id) == str(security_id)]

    if not matches:
        raise ValidationFailure(
            f"OPTION_CONTRACT_NOT_FOUND: No active {root_u} {exp_str} {int(strike_inr)} {opt_type.value} contract found in MCX catalogue."
        )
    if len(matches) > 1:
        ids = [m.security_id for m in matches]
        raise ValidationFailure(
            f"OPTION_CONTRACT_AMBIGUOUS: Multiple contracts matched {root_u} {exp_str} {int(strike_inr)} {opt_type.value}: {ids}."
        )
    c = matches[0]
    if not c.security_id or not c.trading_symbol:
        raise ValidationFailure("OPTION_METADATA_INCOMPLETE: Missing option security_id or trading_symbol.")
    return c


def evaluate_option_exits(
    open_positions: list[dict[str, Any]],
    quotes_by_symbol: dict[str, MarketQuote],
    *,
    kill_switch_active: bool = False,
    now_utc: datetime | None = None,
) -> list[OptionExitSignal]:
    """Deterministic exit evaluator for open option positions.

    Never fabricates an exit price when a quote is missing or non-LIVE.
    """
    now = now_utc or timeutil.now_utc()
    signals: list[OptionExitSignal] = []
    for pos in open_positions:
        sym = pos.get("trading_symbol") or pos.get("canonical_symbol") or ""
        q = quotes_by_symbol.get(sym) or quotes_by_symbol.get(pos.get("canonical_symbol") or "")
        if q is None or q.data_status != DataStatus.LIVE or q.data.ltp is None or q.data.ltp <= 0:
            continue
        side_str = str(pos.get("side") or "BUY").upper()
        is_long = side_str == "BUY"
        px = float(q.data.bid if (is_long and q.data.bid) else (q.data.ask if (not is_long and q.data.ask) else q.data.ltp))
        lots = int(pos.get("lots") or 0)
        if lots <= 0:
            continue
        stop_px = pos.get("stop_price")
        target_px = pos.get("target_price")
        trigger: str | None = None
        reason = ""
        if kill_switch_active:
            trigger = "KILL_SWITCH"
            reason = "Global kill switch active"
        elif is_long:
            if stop_px is not None and px <= float(stop_px):
                trigger = "STOP"
                reason = f"Long option mark {px} <= stop {stop_px}"
            elif target_px is not None and px >= float(target_px):
                trigger = "TARGET"
                reason = f"Long option mark {px} >= target {target_px}"
        else:
            if stop_px is not None and px >= float(stop_px):
                trigger = "STOP"
                reason = f"Short option mark {px} >= stop {stop_px}"
            elif target_px is not None and px <= float(target_px):
                trigger = "TARGET"
                reason = f"Short option mark {px} <= target {target_px}"

        if trigger:
            signals.append(
                OptionExitSignal(
                    position_id=str(pos["position_id"]),
                    security_id=str(pos["security_id"]),
                    canonical_symbol=str(pos["canonical_symbol"]),
                    trading_symbol=pos.get("trading_symbol"),
                    option_type=pos.get("option_type"),
                    strike_inr=pos.get("strike_inr"),
                    side_to_close=OrderSide.SELL if is_long else OrderSide.BUY,
                    position_effect=PositionEffect.CLOSE_LONG if is_long else PositionEffect.CLOSE_SHORT,
                    lots_to_close=lots,
                    trigger=trigger,
                    observed_price=round(px, 2),
                    market_data_timestamp=(q.exchange_timestamp or now).isoformat(),
                    reason=reason,
                )
            )
    return signals

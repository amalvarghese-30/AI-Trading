"""Leakage-safe event-driven backtester for MCX Crude Oil futures.

Enforces:
* Closed bars only.
* Next-bar execution (signal generated at bar t executes at bar t+1 open).
* Contract multiplier, tick rounding, spread, slippage, and configured fees.
* Explicit warning when ``costs.configured`` is False.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable

from packages.common import timeutil
from packages.schemas.enums import Direction
from packages.schemas.market import Candle
from packages.schemas.research import (
    BacktestConfig,
    BacktestResult,
    CostModel,
    EquityPoint,
    MetricValue,
    MetricsBundle,
    TradeRecord,
)


def default_mcx_cost_model() -> CostModel:
    """Versioned MCX Crude Oil commodity transaction cost schedule."""

    return CostModel(
        configured=True,
        cost_schedule_version="mcx-crude-2026-v1",
        brokerage_per_order_inr=20.0,
        brokerage_bps=0.0,
        exchange_bps=0.26,
        gst_bps=0.06,
        stt_bps=0.50,
        stamp_duty_bps=0.10,
        sebi_turnover_bps=0.10,
        spread_ticks=1.0,
        slippage_ticks=1.0,
        latency_ms=250,
        partial_fill_enabled=True,
        notes=["MCX Crude Oil cost schedule (mcx-crude-2026-v1): ₹20/order brokerage + 0.26bps MCX exchange + 0.50bps CTT (sell 1bps) + 0.10bps stamp + 0.10bps SEBI + 18% GST + 1t spread + 1t slippage"],
    )


def estimate_round_trip_cost_per_lot_inr(
    costs: CostModel,
    ref_price: float,
    contract_multiplier: float,
    tick_size_inr: float = 1.0,
) -> float:
    """Shared deterministic round-trip fee + slippage estimate per lot (INR)."""

    if not costs.configured:
        return 0.0
    turnover = 2.0 * ref_price * contract_multiplier
    bps = sum(
        v or 0.0
        for v in (
            costs.brokerage_bps,
            costs.exchange_bps,
            costs.gst_bps,
            costs.stt_bps,
            costs.stamp_duty_bps,
            costs.sebi_turnover_bps,
        )
    )
    fixed = (costs.brokerage_per_order_inr or 0.0) * 2.0
    fees = fixed + turnover * (bps / 10_000.0)
    slippage_and_spread = (costs.slippage_ticks + costs.spread_ticks) * tick_size_inr * contract_multiplier
    return round(fees + slippage_and_spread, 2)


def _round_tick(price: float, tick_size: float) -> float:
    return round(price / tick_size) * tick_size


def run_backtest(
    candles: list[Candle],
    config: BacktestConfig,
    signal_fn: Callable[[list[Candle]], Direction],
    *,
    contract_multiplier: float = 100.0,
    tick_size_inr: float = 1.0,
    lots_per_trade: int = 1,
    warmup_bars: int = 20,
    stop_loss_points: float | None = None,
    target_points: float | None = None,
) -> BacktestResult:
    """Execute a chronological, leakage-safe backtest."""

    if not config.execute_next_bar:
        raise ValueError("execute_next_bar must be True to prevent look-ahead bias")

    valid_closed = [c for c in candles if c.closed and c.open > 0 and c.high >= c.low and c.close > 0]
    closed = sorted(valid_closed, key=lambda c: c.time_ms)
    warnings: list[str] = []
    if not config.costs.configured:
        warnings.append("Cost model is unconfigured; brokerage/exchange/tax fees are omitted and net PnL is unavailable.")

    diag: dict[str, object] = {
        "total_bars": len(candles),
        "valid_bars": len(closed),
        "signals_generated": 0,
        "signals_passing_filters": 0,
        "eligible_trades": 0,
        "simulated_entries": 0,
        "completed_trades": 0,
        "rejected_trades": 0,
        "rejection_reasons": [],
    }
    if len(closed) < warmup_bars + 2:
        diag["rejection_reasons"].append(f"insufficient_bars:{len(closed)}_lt_{warmup_bars + 2}")

    initial_cash = config.initial_capital_inr or 500_000.0
    equity = initial_cash
    peak_equity = equity
    equity_curve: list[EquityPoint] = []
    trades: list[TradeRecord] = []

    position_side: str | None = None
    entry_price: float = 0.0
    entry_time = None
    pending_signal: Direction | None = None

    slippage_inr = config.costs.slippage_ticks * tick_size_inr
    half_spread_inr = 0.5 * config.costs.spread_ticks * tick_size_inr

    def _close_trade(exit_px_raw: float, exit_ts, reason: str) -> None:
        nonlocal equity, position_side
        exit_fill = _round_tick(
            exit_px_raw - (slippage_inr + half_spread_inr) if position_side == "BUY" else exit_px_raw + (slippage_inr + half_spread_inr),
            tick_size_inr,
        )
        mult = contract_multiplier * lots_per_trade
        gross = (exit_fill - entry_price) * mult if position_side == "BUY" else (entry_price - exit_fill) * mult
        fee = _compute_fee(config, entry_price, exit_fill, mult)
        net = (gross - fee) if config.costs.configured else None
        if net is not None:
            equity += net
        else:
            equity += gross
        hold_min = (exit_ts - entry_time).total_seconds() / 60.0 if entry_time else 0.0
        trades.append(
            TradeRecord(
                instrument=config.instrument,
                side=position_side or "BUY",
                lots=lots_per_trade,
                entry_time=entry_time,
                entry_price=entry_price,
                exit_time=exit_ts,
                exit_price=exit_fill,
                exit_reason=reason,
                gross_pnl_inr=round(gross, 2),
                costs_inr=round(fee, 2) if config.costs.configured else None,
                net_pnl_inr=round(net, 2) if net is not None else None,
                holding_minutes=round(hold_min, 2),
                strategy_id=config.strategy_id,
                slippage_ticks=config.costs.slippage_ticks,
                simulated_data=True,
            )
        )
        diag["completed_trades"] = int(diag["completed_trades"]) + 1
        position_side = None

    for i, bar in enumerate(closed):
        # 1. Execute any pending signal from bar i-1 at bar i open
        if pending_signal is not None and pending_signal in (Direction.BULLISH, Direction.BEARISH):
            diag["eligible_trades"] = int(diag["eligible_trades"]) + 1
            desired_side = "BUY" if pending_signal == Direction.BULLISH else "SELL"
            if position_side is not None and position_side != desired_side:
                _close_trade(bar.open, bar.timestamp, "signal_flip")

            if position_side is None:
                entry_price = _round_tick(
                    bar.open + (slippage_inr + half_spread_inr) if desired_side == "BUY" else bar.open - (slippage_inr + half_spread_inr),
                    tick_size_inr,
                )
                entry_time = bar.timestamp
                position_side = desired_side
                diag["simulated_entries"] = int(diag["simulated_entries"]) + 1

        # 1b. Conservative intra-bar stop/target collision check (stop evaluated first if both hit in same OHLC bar)
        if position_side is not None and (stop_loss_points is not None or target_points is not None):
            stop_px = (entry_price - stop_loss_points) if (position_side == "BUY" and stop_loss_points is not None) else ((entry_price + stop_loss_points) if stop_loss_points is not None else None)
            tgt_px = (entry_price + target_points) if (position_side == "BUY" and target_points is not None) else ((entry_price - target_points) if target_points is not None else None)
            stop_hit = stop_px is not None and ((bar.low <= stop_px) if position_side == "BUY" else (bar.high >= stop_px))
            tgt_hit = tgt_px is not None and ((bar.high >= tgt_px) if position_side == "BUY" else (bar.low <= tgt_px))
            if stop_hit and tgt_hit:
                _close_trade(stop_px, bar.timestamp, "stop_loss_conservative")
            elif stop_hit:
                _close_trade(stop_px, bar.timestamp, "stop_loss")
            elif tgt_hit:
                _close_trade(tgt_px, bar.timestamp, "target_hit")

        peak_equity = max(peak_equity, equity)
        equity_curve.append(EquityPoint(at=bar.timestamp, equity_inr=round(equity, 2), drawdown_inr=round(peak_equity - equity, 2)))

        # 2. Generate signal using ONLY closed bars up to index i (inclusive)
        if i + 1 >= warmup_bars:
            sig = signal_fn(closed[: i + 1])
            diag["signals_generated"] = int(diag["signals_generated"]) + 1
            if sig in (Direction.BULLISH, Direction.BEARISH):
                diag["signals_passing_filters"] = int(diag["signals_passing_filters"]) + 1
                pending_signal = sig
            else:
                pending_signal = None
        else:
            pending_signal = None

    # Close open position at final bar close
    if position_side is not None and closed:
        _close_trade(closed[-1].close, closed[-1].timestamp, "end_of_sample")

    if not trades and not diag["rejection_reasons"]:
        diag["rejection_reasons"].append("no_directional_signals_generated")

    wins = [t for t in trades if ((t.net_pnl_inr if config.costs.configured else t.gross_pnl_inr) or 0.0) > 0]
    net_total = sum(t.net_pnl_inr or 0.0 for t in trades) if config.costs.configured else None
    max_dd = max((p.drawdown_inr or 0.0 for p in equity_curve), default=0.0)
    win_rate = (len(wins) / len(trades)) if trades else None
    p_start = closed[0].timestamp if closed else None
    p_end = closed[-1].timestamp if closed else None

    metrics = MetricsBundle(
        trade_count=len(trades),
        cost_model_configured=config.costs.configured,
        data_source_label=config.data_source_label,
        is_simulation=True,
        unavailable_metrics=[] if config.costs.configured else ["net_pnl_inr"],
        metrics=[
            MetricValue(
                name="net_pnl_inr",
                value=round(net_total, 2) if net_total is not None else None,
                unit="INR",
                sample_size=len(trades),
                period_start=p_start,
                period_end=p_end,
                costs_included=config.costs.configured,
                data_quality_status="SIMULATED" if config.costs.configured else "UNAVAILABLE",
                notes=[] if config.costs.configured else ["Cost model unconfigured; net PnL unavailable."],
            ),
            MetricValue(
                name="win_rate",
                value=round(win_rate, 4) if win_rate is not None else None,
                unit="ratio",
                sample_size=len(trades),
                period_start=p_start,
                period_end=p_end,
                costs_included=config.costs.configured,
                data_quality_status="SIMULATED",
            ),
            MetricValue(
                name="max_drawdown_inr",
                value=round(max_dd, 2),
                unit="INR",
                sample_size=len(equity_curve),
                period_start=p_start,
                period_end=p_end,
                costs_included=config.costs.configured,
                data_quality_status="SIMULATED",
            ),
        ],
    )

    data_hash = hashlib.sha256(
        json.dumps([c.time_ms for c in closed]).encode("utf-8")
    ).hexdigest()[:16]

    return BacktestResult(
        config=config,
        status="COMPLETED",
        finished_at=timeutil.now_utc(),
        data_hash=data_hash,
        trades=trades,
        equity_curve=equity_curve,
        metrics=metrics,
        warnings=warnings,
        diagnostics=diag,
        leakage_checks_passed=True,
    )


def _compute_fee(config: BacktestConfig, entry_p: float, exit_p: float, mult: float) -> float:
    if not config.costs.configured:
        return 0.0
    turnover = (entry_p + exit_p) * mult
    bps = sum(
        v or 0.0
        for v in (
            config.costs.brokerage_bps,
            config.costs.exchange_bps,
            config.costs.gst_bps,
            config.costs.stt_bps,
            config.costs.stamp_duty_bps,
            config.costs.sebi_turnover_bps,
        )
    )
    fixed = (config.costs.brokerage_per_order_inr or 0.0) * 2.0
    return fixed + turnover * (bps / 10_000.0)

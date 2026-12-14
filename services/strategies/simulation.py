"""Time Machine & Monte Carlo / Bootstrap scenario simulator.

Outputs are explicitly labelled as conditional scenarios, never calibrated
future probabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from packages.schemas.market import Candle


@dataclass(frozen=True)
class SimulationSummary:
    method: str
    seed: int
    scenarios: int
    horizon_bars: int
    target_first_rate: float
    stop_first_rate: float
    neither_rate: float
    expected_return_pct: float
    max_drawdown_pct: float
    expected_shortfall_95_pct: float
    spread_slippage_ticks: float
    label: str = "CONDITIONAL_SCENARIO_NOT_FORECAST"
    notes: list[str] = field(default_factory=list)


def run_bootstrap_time_machine(
    candles: list[Candle],
    *,
    entry_price: float,
    target_price: float,
    stop_price: float,
    side: str = "BUY",
    scenarios: int = 1000,
    horizon_bars: int = 16,
    spread_slippage_ticks: float = 2.0,
    tick_size_inr: float = 1.0,
    seed: int = 42,
) -> SimulationSummary:
    """Block-bootstrap historical log returns to stress-test entry/stop/target."""

    closed = [c for c in candles if c.closed]
    if len(closed) < 10:
        raise ValueError("Need at least 10 closed candles for bootstrap simulation")

    closes = np.array([c.close for c in closed], dtype=float)
    rets = np.diff(np.log(closes))
    rng = np.random.default_rng(seed)

    is_long = side.upper() == "BUY"
    cost_inr = spread_slippage_ticks * tick_size_inr
    effective_entry = entry_price + (cost_inr if is_long else -cost_inr)

    target_first = 0
    stop_first = 0
    neither = 0
    final_returns = []
    drawdowns = []

    for _ in range(scenarios):
        sampled = rng.choice(rets, size=horizon_bars, replace=True)
        path = effective_entry * np.exp(np.cumsum(sampled))
        peak = effective_entry
        max_dd = 0.0
        outcome = "NEITHER"
        exit_p = float(path[-1])

        for p in path:
            if is_long:
                peak = max(peak, float(p))
                dd = (peak - float(p)) / peak
                max_dd = max(max_dd, dd)
                if p <= stop_price:
                    outcome = "STOP"
                    exit_p = stop_price
                    break
                if p >= target_price:
                    outcome = "TARGET"
                    exit_p = target_price
                    break
            else:
                peak = min(peak, float(p))
                dd = (float(p) - peak) / peak if peak > 0 else 0.0
                max_dd = max(max_dd, dd)
                if p >= stop_price:
                    outcome = "STOP"
                    exit_p = stop_price
                    break
                if p <= target_price:
                    outcome = "TARGET"
                    exit_p = target_price
                    break

        if outcome == "TARGET":
            target_first += 1
        elif outcome == "STOP":
            stop_first += 1
        else:
            neither += 1

        ret_pct = ((exit_p - effective_entry) / effective_entry * 100.0) if is_long else ((effective_entry - exit_p) / effective_entry * 100.0)
        final_returns.append(ret_pct)
        drawdowns.append(max_dd * 100.0)

    ret_arr = np.array(final_returns, dtype=float)
    q05 = float(np.percentile(ret_arr, 5))
    tail = ret_arr[ret_arr <= q05]
    es95 = float(np.mean(tail)) if len(tail) > 0 else q05

    return SimulationSummary(
        method="iid_log_return_bootstrap",
        seed=seed,
        scenarios=scenarios,
        horizon_bars=horizon_bars,
        target_first_rate=round(target_first / scenarios, 4),
        stop_first_rate=round(stop_first / scenarios, 4),
        neither_rate=round(neither / scenarios, 4),
        expected_return_pct=round(float(np.mean(ret_arr)), 4),
        max_drawdown_pct=round(float(np.max(drawdowns)), 4),
        expected_shortfall_95_pct=round(es95, 4),
        spread_slippage_ticks=spread_slippage_ticks,
        notes=["Conditional scenario simulation only; not a calibrated future probability."],
    )

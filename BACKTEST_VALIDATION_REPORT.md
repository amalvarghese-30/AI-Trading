# Backtest & Time Machine Validation Report

## 1. Event-Driven Backtester (`services/research/backtester.py`)
- **Execution Model**: `execute_next_bar=True` enforced (bar `t` signal executes at bar `t+1` open +/- half spread & slippage).
- **Intra-Bar Stop/Target Collision**: Conservative rule implemented (`stop_loss_conservative`): if both `stop_loss_points` and `target_points` fall inside `[bar.low, bar.high]`, stop loss is evaluated first.
- **Diagnostic Funnel**: Every run emits `diagnostics`:
  `total_bars -> valid_bars -> signals_generated -> signals_passing_filters -> eligible_trades -> simulated_entries -> completed_trades -> rejected_trades` + `rejection_reasons`.
- **MCX Commodity Cost Schedule (`mcx-crude-2026-v1`)**:
  - `brokerage_per_order_inr`: ₹20.00
  - `exchange_bps`: 2.6 bps
  - `gst_bps`: 0.47 bps (18% on brokerage/exchange)
  - `sebi_turnover_bps`: 0.1 bps
  - `spread_ticks`: 1.0 | `slippage_ticks`: 1.0
  - When `costs.configured=False`, `net_pnl_inr` is `None` and listed in `unavailable_metrics=["net_pnl_inr"]`.

## 2. Time Machine (`services/strategies/simulation.py`)
- **Methodology**: Block bootstrap over historical 15m return blocks (`seed=7`, `horizon_bars=16`, `paths=200`, `slippage_ticks=1.0`, `spread_ticks=1.0`).
- **Disclosure**: Explicitly tagged `is_simulation=True` and paired with `time_machine_assumptions` noting that bootstrap paths are not a guarantee of future profit.

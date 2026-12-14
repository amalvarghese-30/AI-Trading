# Backtest Statistical Audit (`CRUDEOIL` 15m, `momentum_1bar`, `mcx-crude-2026-v1`)

## 1. Why 194 Eligible Opportunities Became 96 Completed Trades
- `run_backtest()` (`services/research/backtester.py`) enforces **single-position non-overlapping execution**: consecutive same-direction bars hold the open trade; only signal flips close & reverse (`95` flips + `1` `end_of_sample` close = `96` trades, `0` overlapping trades).

## 2. Chronological Train / Validation / Untouched Test Split (200 Bars)
- **Train (`bars 0..100`, 100 bars)**: `52` trades | Net PnL = `-₹47,583.79` | Win Rate = `25.00%` | Max DD = `₹51,425.54` | Profit Factor = `0.328`
- **Validation (`bars 100..150`, 50 bars)**: `15` trades | Net PnL = `+₹33,506.21` | Win Rate = `33.33%` | Max DD = `₹7,775.53` | Profit Factor = `3.405`
- **Untouched Test (`bars 150..end`, 49 bars)**: `26` trades | Net PnL = `-₹13,641.36` | Win Rate = `42.31%` | Max DD = `₹16,268.74` | Profit Factor = `0.612`

## 3. Statistical Conclusion
- **No profitability claim can be made.** Across `200` 15m bars (~5 trading days), `momentum_1bar` is net negative on both Train and Untouched Test, and Profit Factor swings wildly (`0.328 -> 3.405 -> 0.612`). Strategy parameters were **not** tuned on the test period.

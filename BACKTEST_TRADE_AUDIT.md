# Backtest Trade Audit Report

## 1. Why 194 Eligible Opportunities Produced 96 Completed Trades
- `services/research/backtester.py` (`run_backtest`) enforces **single-position non-overlapping execution**:
  - Total bars: `200`, valid closed bars: `199`, warmup: `5` -> `195` signals generated, `194` next-bar eligible opportunities.
  - When a bar emits the **same** direction as the currently open position (`position_side == desired_side`), the backtester holds the existing position rather than pyramiding an overlapping trade.
  - Only **signal flips** (`BUY -> SELL` or `SELL -> BUY`) close the existing position and open the opposite side: `95` signal flips + `1` `end_of_sample` close = **`96` completed trades** (`0` rejected).

## 2. Sample Trade-by-Trade Records (Observed on Live 15m `CRUDEOIL`, `mcx-crude-2026-v1`)
1. `T1`: `BUY 7646.0 -> 7644.0` (`signal_flip`) | `gross = -₹200.00` | `cost = ₹524.69` | `net = -₹724.69`
2. `T2`: `SELL 7644.0 -> 7650.0` (`signal_flip`) | `gross = -₹600.00` | `cost = ₹524.82` | `net = -₹1,124.82`
3. `T3`: `BUY 7650.0 -> 7634.0` (`signal_flip`) | `gross = -₹1,600.00` | `cost = ₹524.50` | `net = -₹2,124.50`
4. `T4`: `SELL 7634.0 -> 7610.0` (`signal_flip`) | `gross = +₹2,400.00` | `cost = ₹523.23` | `net = +₹1,876.77`
5. `T5`: `BUY 7610.0 -> 7588.0` (`signal_flip`) | `gross = -₹2,200.00` | `cost = ₹521.78` | `net = -₹2,721.78`

*(Note: After reconciling `exchange_bps` from `2.6` to `0.26` bps in `mcx-crude-2026-v1`, round-trip fees per lot at ~₹7,165 drop from ~₹494 to ~₹186 + slippage/spread.)*

## 3. Verification
- Next-bar open fills (`execute_next_bar=True`), contract multiplier (`100` BBL), tick rounding (`₹1.0`), and conservative intra-bar stop-first collision (`stop_loss_conservative`) are verified.

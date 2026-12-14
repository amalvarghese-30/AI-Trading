# Cost Engine Independent Audit

## 1. Unified Cost Schedule (`mcx-crude-2026-v1`)
All three paths (`Backtester`, `RiskEngine`, `PaperBroker`) now use `default_mcx_cost_model()` and `estimate_round_trip_cost_per_lot_inr()` in `services/research/backtester.py`:
- Brokerage: `₹20.00`/order (`₹40.00` round-trip)
- MCX Exchange: `0.26` bps (`₹260` per ₹1 Cr turnover)
- CTT: `0.50` bps round-trip (`0.01%` on sell leg)
- Stamp Duty: `0.10` bps round-trip (`0.002%` on buy leg)
- SEBI Turnover Fee: `0.10` bps
- GST: `0.06` bps (`18%` on brokerage + exchange + SEBI)
- Spread + Slippage: `1.0` tick spread + `1.0` tick slippage

## 2. Why Sample Backtest Trades Showed ~₹525 vs ~₹385 Estimate
1. **Schedule Fix (`2.6` vs `0.26` bps)**: Prior to reconciliation, `default_mcx_cost_model()` had `exchange_bps=2.6` (10× too high), which at `₹7,646` × `100` BBL produced `₹524.69` in statutory/brokerage fees alone (`T1`).
2. **Reference-Price Estimate vs Trade-Specific Charges**:
   - `estimate_round_trip_cost_per_lot_inr(cm, 7100.0, 100.0, 1.0)` evaluates at the current quote (`₹7,100`), returning **`₹385.46`** (`₹185.46` fees + `₹200.00` spread/slippage).
   - Trade-specific charges in `_compute_fee()` scale linearly with actual `(entry_price + exit_price) * multiplier` (e.g. a trade at `₹7,646` has higher notional turnover than `₹7,100`), and `BacktestResult.trades[].costs_inr` stores fees separately from price slippage baked into `entry_price` / `exit_price`.

## 3. Verification (`CRUDEOIL` 100 BBL & `CRUDEOILM` 10 BBL)
- Verified mathematically in `test_21_lineage_cost_equivalence_and_db_restart_persistence`: `round(_compute_fee(...) + (slippage_ticks + spread_ticks) * tick_size * mult, 2) == estimate_round_trip_cost_per_lot_inr(...)` for both `100.0` and `10.0` multipliers.

# Cost Reconciliation Report

## 1. Discrepancy Found in Second Audit
1. **Before Reconciliation**:
   - `services/research/backtester.py` (`default_mcx_cost_model`) had `exchange_bps=2.6` (`₹372.58` round-trip at `₹7,165` × `100` BBL — 10× higher than MCX's actual `0.26` bps = ₹260/Crore) + `₹40` brokerage + `₹67.35` GST + `₹14.33` SEBI = **`₹494.26` fees** (`₹794.26` with spread+slippage).
   - `apps/api/state.py` & `apps/api/main.py` hardcoded **`₹95.00`** in `estimated_round_trip_cost_per_lot_inr`.
   - `services/execution/paper_broker.py` returned **`₹0.00`** when `settings.fees_configured=False`.

## 2. Unified Cost Model (`mcx-crude-2026-v1`)
All three components (`Backtester`, `RiskEngine`, and `PaperBroker`) now use `default_mcx_cost_model()` and `estimate_round_trip_cost_per_lot_inr()` in `services/research/backtester.py`:
- **Brokerage**: `₹20.00` per order (`₹40.00` round-trip)
- **MCX Exchange Transaction Charge**: `0.26` bps (`₹260` per ₹1 Cr turnover)
- **CTT (Non-Agri Commodity Futures)**: `0.50` bps round-trip (`0.01%` on sell leg)
- **Stamp Duty**: `0.10` bps round-trip (`0.002%` on buy leg)
- **SEBI Turnover Fee**: `0.10` bps
- **GST**: `0.06` bps (`18%` on brokerage + exchange + SEBI)
- **Spread & Slippage**: `1.0` tick spread (`₹100`) + `1.0` tick slippage (`₹100`–`₹200`)
- **Result at ₹7,100–₹7,165 (`CRUDEOIL`, 100 BBL)**: `~₹186` statutory/brokerage fees + `₹200` spread/slippage = **`~₹385/lot`**, so `RiskEngine` sizes 1 lot with a `6`-pt stop (`₹600 + ₹385 = ₹985 <= ₹1,000` daily risk cap).

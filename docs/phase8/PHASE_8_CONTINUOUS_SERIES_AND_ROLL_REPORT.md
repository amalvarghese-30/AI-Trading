# PHASE 8 CONTINUOUS SERIES AND ROLL REPORT

**Policy Version:** `cal-roll-3d-v1` (`services/market_data/contract_calendar.py::build_continuous_series`)

## 1. Roll Policy Rules
- **Trigger:** Deterministic calendar rule (`3` exchange days before contract expiry in `Asia/Kolkata`).
- **OI Prohibition:** Futures OI is `null` in all `3,625` `CRUDEOIL 15m` bars; OI-based rolls and options-OI substitution are strictly prohibited.
- **Series Types:** Supports `UNADJUSTED_SPLICE` and `BACK_ADJUSTED` derived series while keeping raw `market_candles` rows immutable.

## 2. Production & Test Status
- **Production (`CRUDEOIL 15m`):** `SINGLE_EXPIRY_ONLY` (1 active contract; no synthetic rolls generated).
- **Local Test (`test_gate1_and_gate2_multi_expiry_and_calendar_roll`):** `PASSED` — verified `DERIVED_MULTI_EXPIRY` calendar-roll event detection and `BACK_ADJUSTED` factor calculation on overlapping test contracts.

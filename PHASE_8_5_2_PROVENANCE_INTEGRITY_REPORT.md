# PHASE 8.5.2 PROVENANCE INTEGRITY REPORT

## Root Cause
Phase 8.5.1 checked `provider in {"fixture", "test_fixture", "synthetic", "mock"}` or `data_mode.lower() == "fixture"`, and its tests used those simplified values. In production code, `FixtureAdapter` emits `DataMode.RECORDED_FIXTURE` + `provider="mcx-fixture"`, and `SyntheticMarketDataAdapter` emits `DataMode.SYNTHETIC_DEMO` + `provider="mcx-synthetic-demo"`. Consequently, built-in fixture/synthetic rows were previously misclassified as real market data.

## Canonical Provenance Classification (`services/market_data/contract_calendar.py::_classify_candle_provenance`)
- **Authentic (`AUTHENTIC`):** `data_mode` parses to `DataMode.LIVE_UPSTREAM` or `DataMode.LOCAL_CAPTURE` (`AUTHENTIC_DATA_MODES`), **and** `provider` is not in `NON_AUTHENTIC_PROVIDERS`.
- **Non-Authentic (never qualify for `READY_FOR_RESEARCH_VALIDATION` or `auth_canonicals`):**
  - `RECORDED_FIXTURE`: `DataMode.RECORDED_FIXTURE`, shorthand `"fixture"`, or `provider` in `NON_AUTHENTIC_PROVIDERS`.
  - `SYNTHETIC_DEMO`: `DataMode.SYNTHETIC_DEMO`.
  - `IMPORTED`: `DataMode.IMPORTED`.
  - `UNKNOWN`: missing/unrecognised `data_mode` or contradictory provenance (e.g. `LIVE_UPSTREAM` paired with `mcx-fixture` or `mcx-synthetic-demo`).

## Gap & Diagnostics Semantics
- `authentic_intraday_gap_bars`: gaps across `AUTHENTIC_DATA_MODES` streams (`LIVE_UPSTREAM`, `LOCAL_CAPTURE`).
- `live_intraday_gap_bars`: gaps strictly in `LIVE_UPSTREAM` streams.
- `out_of_order_timestamps`: `None` (`ordering_status: "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"`).

# PHASE 8.5.3 AUTHENTIC GAP DIAGNOSTICS REPORT

## Root Cause
Phase 8.5.2 excluded contradictory and non-authentic rows from `authentic_bars`, `authentic_sessions_ist`, `auth_canonicals`, and `READY_FOR_RESEARCH_VALIDATION`, but still shared `prev_ts_by_stream[(security_id, data_mode)]` between combined and authentic gap calculations. As a result, a contradictory row such as `(data_mode="LIVE_UPSTREAM", provider="mcx-fixture")` placed between two authentic `LIVE_UPSTREAM` bars advanced `prev_ts_by_stream` and suppressed `authentic_intraday_gap_bars` and `live_intraday_gap_bars`.

## Explicit Gap Diagnostics Semantics (`services/market_data/contract_calendar.py`)
- `intraday_gap_bars`: Combined stored-row intraday gaps per `(security_id, data_mode)` using `prev_ts_by_stream`.
- `authentic_intraday_gap_bars`: Intraday gaps between **consecutive `AUTHENTIC` rows only** (`LIVE_UPSTREAM`, `LOCAL_CAPTURE` without contradictory provider) using `prev_auth_ts_by_stream`.
- `live_intraday_gap_bars`: Intraday gaps between **consecutive `AUTHENTIC` `LIVE_UPSTREAM` rows only** (`LOCAL_CAPTURE` contributes to `authentic_intraday_gap_bars`, not `live_intraday_gap_bars`).
- `out_of_order_timestamps`: Remains `None` with `ordering_status = "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"`.
- Uniqueness key `uq_candle(security_id, timeframe, open_time, data_mode)` and `duplicate_candles` / `cross_mode_timestamp_overlaps` remain unchanged.

## Distinction of Evidence
- **Code correctness:** Authentic provenance and authentic-only gap calculations verified by 8/8 new Phase 8.5.3 tests and 34/34 combined Phase 8.5–8.5.3 tests.
- **Data availability:** `BLOCKED_BY_DATA_AVAILABILITY` (historical `2026-12-15T19:17:30Z` read-only inventory: `1` distinct `security_id` per series, `0` `contracts` rows).
- **Shadow evidence:** `COLLECTING` (`1 / 60` IST sessions, `0 / 100` reconciled outcomes).
- **Strategy evidence:** `NO_DEMONSTRATED_EDGE`.

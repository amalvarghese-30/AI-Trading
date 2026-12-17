# PHASE 8.5.3 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `1f844bc3574887da71b721041bc53066b4c7f464`  
**Schema Changes:** None (`5d9e2c4a1f03` remains single head).

## Defect Corrected
In `services/market_data/contract_calendar.py::evaluate_multi_expiry_readiness()`, `prev_ts_by_stream[(security_id, data_mode)]` was updated for every row regardless of provenance, allowing contradictory/non-authentic rows (e.g. `data_mode=LIVE_UPSTREAM`, `provider=mcx-fixture`) to advance the shared timestamp state and hide missing-bar gaps in `authentic_intraday_gap_bars` and `live_intraday_gap_bars`.

## Changes
1. `services/market_data/contract_calendar.py`
   - Added `_missing_intraday_bars()` helper and separate `prev_auth_ts_by_stream` state updated **only** when `prov_class == "AUTHENTIC"`.
   - Preserved `prev_ts_by_stream` for combined stored-row `intraday_gap_bars` while isolating `authentic_intraday_gap_bars` (`AUTHENTIC_DATA_MODES`) and `live_intraday_gap_bars` (`AUTHENTIC` + `LIVE_UPSTREAM` only).
   - Updated `evaluate_multi_expiry_readiness()` docstring to make all three gap metrics unambiguous.
2. `tests/integration/test_phase8_5_3_authentic_gap_isolation.py` (new)
   - Added 8 regression tests covering all 10 scenarios: contradictory `LIVE_UPSTREAM`/`mcx-fixture`, `RECORDED_FIXTURE`, `SYNTHETIC_DEMO`, `IMPORTED`, unknown modes, `LOCAL_CAPTURE` vs `LIVE_UPSTREAM`, contiguous authentic streams with interleaved non-authentic rows, combined vs authentic diagnostics, unchanged readiness/per-contract counts, and API compatibility with zero `OrderRow`s.
3. Reports:
   - Added `PHASE_8_5_3_CHANGELOG.md`, `PHASE_8_5_3_AUTHENTIC_GAP_DIAGNOSTICS_REPORT.md`, `PHASE_8_5_3_TEST_REPORT.md`.
   - Updated `PHASE_8_5_MULTI_EXPIRY_READINESS_REPORT.md` and `PHASE_8_5_RELEASE_GATE_REPORT.md`.

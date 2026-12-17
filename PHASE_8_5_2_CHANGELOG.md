# PHASE 8.5.2 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `df5ff2bf2d698e903e4056155d4530dd96201391`  
**Schema Changes:** None (`5d9e2c4a1f03` remains single head).

## Root Cause Corrected
Phase 8.5.1 identified fixture rows using `provider in {"fixture", "test_fixture", "synthetic", "mock"}` or `data_mode.lower() == "fixture"`, whereas the repository's built-in adapters emit:
- `FixtureAdapter`: `DataMode.RECORDED_FIXTURE` (`"RECORDED_FIXTURE"`), `provider="mcx-fixture"`
- `SyntheticMarketDataAdapter`: `DataMode.SYNTHETIC_DEMO` (`"SYNTHETIC_DEMO"`), `provider="mcx-synthetic-demo"`

## Changes
1. `services/market_data/contract_calendar.py`
   - Added `_classify_candle_provenance()` using canonical `packages.schemas.enums.DataMode` and `AUTHENTIC_DATA_MODES` (`LIVE_UPSTREAM`, `LOCAL_CAPTURE`) plus `NON_AUTHENTIC_PROVIDERS` consistency guard (`mcx-fixture`, `mcx-synthetic-demo`, and shorthand aliases).
   - Updated `evaluate_multi_expiry_readiness()` inventory to separately report `authentic_bars`, `non_authentic_bars`, `real_bars` (= `authentic_bars`), `recorded_fixture_bars`, `synthetic_demo_bars`, `imported_bars`, `unknown_provenance_bars`, `fixture_bars` (= `recorded_fixture_bars + synthetic_demo_bars`), `authentic_intraday_gap_bars`, and `live_intraday_gap_bars`.
   - Updated per-contract metrics with `authentic_bar_count`, `authentic_sessions_ist`, `imported_bar_count`, `unknown_provenance_bar_count`, `has_authentic_data`, and accurate `is_fixture_only`.
   - Restricted `auth_canonicals` conflict detection and `READY_FOR_RESEARCH_VALIDATION` qualification strictly to `AUTHENTIC_DATA_MODES` + `ContractRow`.
2. `tests/integration/test_phase8_5_2_provenance_integrity.py` (new) & `tests/integration/test_phase8_5_market_data_readiness.py` / `tests/integration/test_phase8_5_1_retry_and_diagnostics.py`
   - Added 10 comprehensive provenance regression tests covering `FixtureAdapter`, `SyntheticMarketDataAdapter`, shorthand aliases, mixed authentic+fixture, `LIVE_UPSTREAM`/`LOCAL_CAPTURE`, `IMPORTED`, unknown/missing modes, contradictory provenance, conflict isolation, gap metrics, duplicates/overlaps, ordering status, and API compatibility.
   - Updated prior Phase 8.5/8.5.1 test helpers from lowercase `"live"` to canonical `"LIVE_UPSTREAM"` where authentic upstream fixtures were intended.
3. Reports:
   - Added `PHASE_8_5_2_CHANGELOG.md`, `PHASE_8_5_2_PROVENANCE_INTEGRITY_REPORT.md`, `PHASE_8_5_2_TEST_REPORT.md`.
   - Updated `PHASE_8_5_MULTI_EXPIRY_READINESS_REPORT.md`, `PHASE_8_5_MARKET_DATA_AVAILABILITY_REPORT.md`, `PHASE_8_5_RELEASE_GATE_REPORT.md`.

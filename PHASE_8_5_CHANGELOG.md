# PHASE 8.5 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `5c9020fa8c0baea55651b320e57be5f20356f534`  
**Schema Changes:** None (`5d9e2c4a1f03` remains head).

## Changes
1. `services/market_data/contract_calendar.py`
   - Added `evaluate_multi_expiry_readiness(db, instrument, timeframe)` implementing the deterministic read-only multi-expiry readiness state machine (`BLOCKED_BY_DATA_AVAILABILITY`, `CONTRACT_METADATA_INCOMPLETE`, `INSUFFICIENT_MULTI_EXPIRY_HISTORY`, `CONTRACT_IDENTITY_CONFLICT`, `READY_FOR_RESEARCH_VALIDATION`), fixture-only exclusion, duplicate/gap/out-of-order diagnostics, and per-contract breakdown.
2. `apps/api/main.py`
   - Added `GET /api/research/datasets/{instrument}/{timeframe}/multi-expiry-readiness` (authenticated read-only endpoint).
3. `tests/integration/test_phase8_5_market_data_readiness.py` (new)
   - Added 6 tests covering single-contract block, fixture-only exclusion, missing contract metadata, canonical symbol conflict, insufficient history vs ready states, gap/placeholder counting, and safety invariants.
4. Reports:
   - Updated `PHASE_8_4_1_CI_EVIDENCE.md` with exact `5c9020f` run IDs (`49623419236`, `49623432456`).
   - Added `PHASE_8_5_CHANGELOG.md`, `PHASE_8_5_MARKET_DATA_AVAILABILITY_REPORT.md`, `PHASE_8_5_MULTI_EXPIRY_READINESS_REPORT.md`, `PHASE_8_5_SHADOW_EVIDENCE_STATUS_REPORT.md`, `PHASE_8_5_PROSPECTIVE_CAPTURE_DESIGN.md`, `PHASE_8_5_TEST_REPORT.md`, `PHASE_8_5_RELEASE_GATE_REPORT.md`.

## Unchanged Safety & Production State
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `SHADOW_OBSERVER_ENABLED=false`, `TICK_RECORDER_ENABLED=false`, `OPTIONS_COLLECTOR_ENABLED=false`.
- No orders created; no production deployment, migration, or collector activation performed.

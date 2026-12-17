# PHASE 8.2 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Base Phase 8.1 Commit:** `e084139`  
**Scope:** Prospective data integrity, latest-closed-candle retrieval, contract-pure feature/reconciliation isolation, and deterministic observer interval scheduling.

## Changed Files

1. `packages/schemas/market.py`
   - Added optional `security_id: str | None = None` and `canonical_symbol: str | None = None` fields to `Candle`.
2. `services/market_data/backfill.py`
   - Extracted `_rows_to_candles()` to populate `security_id` and `canonical_symbol` on `Candle` objects.
   - Kept `HistoricalBackfillService.load_candles()` ascending historical semantics intact while adding optional `security_id` / `canonical_symbol` filters.
   - Added `HistoricalBackfillService.load_latest_candles()` querying `closed=True`, ordering `open_time.desc()`, applying `limit` in SQL, and reversing rows to return chronological ascending order.
3. `services/research/phase7_validation.py`
   - Updated `reconcile_shadow_outcomes()` to filter future closed candles strictly by `c.security_id == row.security_id` (and root instrument prefix when `canonical_symbol` is present) whenever `row.security_id` is set.
4. `services/research/phase8_prospective.py`
   - Updated `_resolve_verified_security_id()` to return `(security_id, canonical_symbol)` and fail closed with `CONTRACT_AMBIGUOUS` when multiple contracts exist and `security_id` is omitted (removed `sorted(known_ids)[0]` fallback).
   - Updated `ProspectiveShadowObserver` with:
     - `load_latest_candles()` + contract purity verification.
     - Explicit `clock` injection and `threading.Lock(blocking=False)` concurrency guard.
     - Interval gating (`60..3600` seconds) measured from `last_attempt_at`.
     - Explicit statuses: `SKIPPED_INTERVAL`, `SKIPPED_SESSION_CLOSED`, `SKIPPED_CONCURRENT`, `CONTRACT_AMBIGUOUS`, `CONTRACT_CONTAMINATION`, `INSUFFICIENT_CANDLES`, `ERROR`, `STOPPED`.
     - Extended `status()` with `last_attempt_at`, `next_eligible_at`, `last_outcome`, `last_skip_reason`, `selected_security_id`, `selected_canonical_symbol`.
5. `apps/api/main.py`
   - Updated `/api/research/regimes/current` and `/api/research/shadow/record` to use `load_latest_candles()` and explicit contract resolution (`422` on invalid/ambiguous `security_id`).
6. `apps/dashboard/src/App.tsx`
   - Added compact inline observer schedule & selected contract summary in the System Operations header.
7. `tests/integration/test_phase8_2_integrity_and_scheduling.py` & `tests/integration/test_phase8_prospective_and_multiexpiry.py`
   - Added 18 Phase 8.2 regression tests and updated `_seed_contract` to include contract identity on `Candle` objects.

## Unchanged Safety Invariants
- `TRADING_MODE=PAPER`
- `LIVE_TRADING_ENABLED=false`
- `PAPER_AUTO_EXECUTE=false`
- `shadow_observer_enabled=false` (disabled by default)
- `RiskPolicy.is_fully_configured()` fail-closed behavior preserved
- Phase 8 readiness thresholds preserved (`min_sessions=60`, `min_non_overlapping_outcomes=100`)
- No live/paper order execution from `ProspectiveShadowObserver`
- `main` untouched; draft PR #1 unmerged; no production deployment or migration applied.

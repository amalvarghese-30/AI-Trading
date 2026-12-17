# PHASE 8.2 CONTRACT ISOLATION REPORT

## Contract Selection Policy (`services/research/phase8_prospective.py`)
- `_resolve_verified_security_id(db, instrument, timeframe, supplied_security_id)` validates/resolves against stored `MarketCandle` and `ContractRow` metadata for `(instrument, timeframe)` and returns `(security_id, canonical_symbol)`.
- Rejects placeholder or unknown IDs (`""`, `"unknown"`, `"none"`, `"null"`, `"placeholder"`) and any ID not matching the requested instrument/timeframe (`ValueError`, mapped to HTTP `422` in `POST /api/research/shadow/record`).
- When `security_id` is omitted:
  - Resolves deterministically only when a single verified contract exists.
  - Fails closed with `CONTRACT_AMBIGUOUS` when multiple contracts exist (the `sorted(known_ids)[0]` fallback was removed).
- `ProspectiveShadowObserver.observe_once()` passes the resolved `security_id` to `load_latest_candles()`, verifies every returned `Candle.security_id == sec_id` (`CONTRACT_CONTAMINATION` guard), passes `security_id` explicitly to `record_idempotent_shadow_decision()`, and exposes `selected_security_id` / `selected_canonical_symbol` in `status()`.

## Contract-Aware Outcome Reconciliation (`services/research/phase7_validation.py`)
- `reconcile_shadow_outcomes()` filters future closed candles strictly by `c.timestamp > row.feature_cutoff_at` AND `c.security_id == row.security_id` (plus root prefix match on `canonical_symbol` when present) whenever `row.security_id` is set.
- Decisions without enough same-contract future candles remain `OPEN`, even if another expiry has later candles.

## Multi-Expiry Test Evidence (`tests/integration/test_phase8_2_integrity_and_scheduling.py`)
- `test_observer_selects_and_records_exact_verified_contract` — verified
- `test_observer_never_mixes_candles_across_expiries` — verified
- `test_ambiguous_contract_resolution_fails_closed` — verified
- `test_shadow_reconciliation_filters_future_candles_by_security_id` — verified
- `test_shadow_reconciliation_does_not_borrow_future_bars_from_another_expiry` — verified
- `test_shadow_reconciliation_leaves_insufficient_contract_history_open` — verified
- `test_shadow_record_api_rejects_unverified_contract_id` — verified

## Production Data Limitation Note
All multi-expiry contract isolation tests above use synthetic SQLite fixtures. They verify code-path correctness and isolation; they do **not** imply that production currently holds historical expired-contract series beyond the single active security ID (`576264`) previously documented in Phase 7/8.

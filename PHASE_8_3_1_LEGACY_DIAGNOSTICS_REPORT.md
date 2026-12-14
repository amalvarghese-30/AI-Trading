# PHASE 8.3.1 LEGACY DIAGNOSTICS REPORT

## Replaced Lexical Check
The Phase 8.3 `_is_valid_contract_id()` string-only check in `services/research/phase7_validation.py` was replaced with batch database-backed verification via `load_authoritative_contract_index()` and `verify_supplied_contract_identity()`.

## Diagnostic Classifications (`legacy_diagnostics` & `reconcile_shadow_outcomes`)
- `open_with_verified_contract`: Count of `OPEN` rows whose `security_id` passes authoritative database verification (`VERIFIED`).
- `open_missing_contract_id`: Count of `OPEN` rows with `NULL`, empty, whitespace, or placeholder `security_id` (`MISSING_CONTRACT_ID`).
- `open_unverified_contract_id`: Count of `OPEN` rows with a non-empty `security_id` that fails authoritative verification (`UNVERIFIED_CONTRACT_ID` or `CANONICAL_CONFLICT`).
- Per-run reconciliation counters: `reconciled_count`, `skipped_missing_contract_id`, `skipped_unverified_contract_id`, `insufficient_same_contract_history`, and bounded `diagnostics` (`[:50]`).

## Dashboard & API Compatibility
- `GET /api/research/shadow/status` preserves `count`, `decisions`, `legacy_diagnostics.open_with_verified_contract`, and `legacy_diagnostics.open_missing_contract_id`, and adds `legacy_diagnostics.open_unverified_contract_id`.
- `apps/dashboard/src/App.tsx` renders all three diagnostic counts with safe `?? 0` fallbacks.
- **Production state:** Not deployed.

# PHASE 8.3.1 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `02ba79c8089fec10431a9d2d0803619515567e96`  
**Scope:** Authoritative database-backed contract identity verification across shadow decision creation, legacy diagnostics, and outcome reconciliation.

## Changed Files
1. `services/research/contract_identity.py` (new)
   - Extracted single source of truth for contract identity verification: `load_authoritative_contract_index()`, `verify_supplied_contract_identity()`, `resolve_verified_security_id()`, `is_placeholder_security_id()`, and `ContractVerificationResult`.
   - Enforces canonical consistency between `MarketCandle` and `ContractRow` (`CANONICAL_CONFLICT` fails closed).
2. `services/research/phase8_prospective.py`
   - Re-exports `resolve_verified_security_id` (and `_resolve_verified_security_id` alias) from `services/research/contract_identity.py`.
3. `services/research/phase7_validation.py`
   - Replaced lexical `_is_valid_contract_id()` with batch database-backed verification via `load_authoritative_contract_index()` + `verify_supplied_contract_identity()`.
   - Updated `record_shadow_decision()` to require a non-empty verified `security_id` before persisting (never persists forged or missing IDs).
   - Updated `reconcile_shadow_outcomes()` to verify each `OPEN` row against persisted metadata before matching candles, skip unverified/conflicting rows (`skipped_unverified_contract_id`, `UNVERIFIED_CONTRACT_ID` / `CANONICAL_CONFLICT`), and report `open_unverified_contract_id`.
   - Updated `get_shadow_summary()` (`GET /api/research/shadow/status`) `legacy_diagnostics` to report `open_with_verified_contract`, `open_missing_contract_id`, and `open_unverified_contract_id`.
4. `apps/dashboard/src/App.tsx`
   - Updated the `SHADOW LEDGER` card to display `Verified Open`, `Missing ID`, and `Unverified ID` from `legacy_diagnostics`.
5. `tests/integration/test_phase8_3_1_contract_identity_verification.py` (new) & `tests/integration/test_phase8_3_legacy_shadow_reconciliation.py`
   - Added Tests A–M verifying authoritative contract verification, forged ID rejection, canonical conflict fail-closed behavior, legacy isolation, idempotency, API diagnostics, and execution isolation.

## Unchanged Safety Invariants
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `shadow_observer_enabled=false`.
- No Alembic schema migrations added or applied.
- No production deployment, no `main` / `phase-7/regime-intelligence-validation` changes, Draft PR #1 unmerged.

# PHASE 8.3.1 CONTRACT IDENTITY VERIFICATION REPORT

## Single Source of Truth (`services/research/contract_identity.py`)
All contract verification decisions across `GET /api/research/regimes/current`, `POST /api/research/shadow/record`, `ProspectiveShadowObserver.observe_once()`, `record_shadow_decision()`, `reconcile_shadow_outcomes()`, and `get_shadow_summary()` now delegate to `services/research/contract_identity.py`.

## Verification Semantics
1. **Verified contract ID (`VERIFIED`):** Non-empty `security_id` exists in persisted `MarketCandle` (for the requested instrument/timeframe, `closed=True`) or `ContractRow` (for the requested root instrument), with zero canonical symbol conflicts.
2. **Missing contract ID (`MISSING_CONTRACT_ID`):** `NULL`, empty, whitespace, or placeholder (`unknown`, `none`, `null`, `placeholder`).
3. **Unverified contract ID (`UNVERIFIED_CONTRACT_ID`):** Non-empty `security_id` not present in authoritative persisted metadata for that instrument/timeframe (e.g. `FAKE123`), even if matching in-memory `Candle` objects are passed to reconciliation.
4. **Canonical identity conflict (`CANONICAL_CONFLICT`):** Persisted `MarketCandle` and `ContractRow` metadata disagree on `canonical_symbol` for the same `security_id`. Fails closed and prevents persistence/reconciliation.
5. **Ambiguous omission (`CONTRACT_AMBIGUOUS`):** `security_id` omitted in an API/observer read/record call when multiple verified contracts exist.
6. **Legacy row kept open:** Any `OPEN` row with `MISSING_CONTRACT_ID`, `UNVERIFIED_CONTRACT_ID`, `CANONICAL_CONFLICT`, or `INSUFFICIENT_SAME_CONTRACT_HISTORY` remains `OPEN` with all outcome/PnL fields untouched.

## Evidence Distinction
- **Feature branch code & local synthetic SQLite tests:** 13/13 new Phase 8.3.1 tests and 87/87 total backend tests passed locally.
- **GitHub Actions CI:** Verified on exact pushed commit SHA (`push` and `pull_request` workflows).
- **Production state:** **Not deployed**; no production migration or data repair performed. Synthetic fixtures do not prove real-world expired-contract history.

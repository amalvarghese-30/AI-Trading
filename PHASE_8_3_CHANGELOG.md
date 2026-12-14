# PHASE 8.3 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `a281a6bfe1aa938050475299cd0aa33293640369`  
**Scope:** Contract-pure `GET /api/research/regimes/current` and fail-closed legacy shadow outcome reconciliation.

## Changed Files
1. `services/research/phase8_prospective.py`
   - Exported `resolve_verified_security_id()` as the shared fail-closed contract resolution helper (keeping `_resolve_verified_security_id` alias for backward compatibility).
2. `apps/api/main.py`
   - Updated `GET /api/research/regimes/current` to accept optional `security_id: str | None = None`, resolve/validate contract identity via `resolve_verified_security_id()`, filter `load_latest_candles()` by `security_id` and `canonical_symbol`, reject missing/mixed contract windows (`CONTRACT_CONTAMINATION` -> HTTP `422`), reject empty candle sets (`NO_CONTRACT_CANDLES` -> HTTP `422`), and return `instrument`, `timeframe`, `security_id`, `canonical_symbol`, `feature_cutoff_at`, and `candles_analysed`.
3. `services/research/phase7_validation.py`
   - Updated `reconcile_shadow_outcomes()` to validate `horizon_bars >= 1`, skip any `OPEN` row with NULL/empty/whitespace/placeholder `security_id` (`MISSING_CONTRACT_ID`), filter future closed candles strictly by `c.security_id == row.security_id` (and instrument root canonical prefix), and return `reconciled_count`, `skipped_missing_contract_id`, `insufficient_same_contract_history`, `open_with_verified_contract`, `open_missing_contract_id`, and `diagnostics`.
   - Updated `get_shadow_summary()` (`GET /api/research/shadow/status`) to include `security_id` per decision and `legacy_diagnostics` (`open_with_verified_contract`, `open_missing_contract_id`).
   - Added optional `security_id: str | None = None` parameter to `record_shadow_decision()`.
4. `apps/dashboard/src/App.tsx`
   - Updated the `CAUSAL REGIME` card to display `canonical_symbol` / `security_id`, `candles_analysed`, and fail-closed errors (`CONTRACT_AMBIGUOUS`, etc.) without breaking Lab refresh.
   - Updated the `SHADOW LEDGER` card to display `Missing ID (Open)` from `legacy_diagnostics`.
5. `tests/integration/test_phase7_regime_and_validation.py`, `tests/integration/test_phase8_3_regime_contract_integrity.py`, `tests/integration/test_phase8_3_legacy_shadow_reconciliation.py`
   - Updated `test_gate6_shadow_ledger_and_gate7_api` to pass verified `security_id="576264"`.
   - Added 12 dedicated Phase 8.3 regression tests covering all Workstream A and Workstream B requirements.

## Unchanged Safety Invariants
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `shadow_observer_enabled=false`.
- No live/paper orders invoked by regime, reconciliation, or observer code.
- `main` and `phase-7/regime-intelligence-validation` untouched; Draft PR #1 unmerged; no production deployment or migration applied.

# PHASE 8.3 LEGACY SHADOW RECONCILIATION REPORT

## Problem Fixed
`reconcile_shadow_outcomes()` in `services/research/phase7_validation.py` previously contained an `else` fallback that reconciled `ShadowDecisionRow` records with `security_id IS NULL` against any future closed candles regardless of expiry.

## Implemented Fail-Closed Behavior
- **Horizon validation:** `horizon_bars <= 0` raises `ValueError`.
- **Missing/placeholder IDs:** Any `OPEN` row where `security_id` is `NULL`, empty, whitespace, or in `{"unknown", "none", "null", "placeholder"}` is skipped (`skipped_missing_contract_id`), left `OPEN` with `outcome_at`, `exit_price`, `hypothetical_gross_pnl_inr`, and `hypothetical_net_pnl_inr` untouched, and recorded under `reason="MISSING_CONTRACT_ID"`.
- **Contract-pure matching:** Verified rows match only closed candles where `c.timestamp > row.feature_cutoff_at`, `c.security_id == row.security_id`, and `canonical_symbol` (when present) matches the instrument root.
- **Insufficient history:** If fewer than `horizon_bars` matching same-contract candles exist, the row stays `OPEN` (`insufficient_same_contract_history`), never borrowing bars from another expiry.

## Diagnostics Semantics
- **Per-run metrics** (returned by `reconcile_shadow_outcomes()`):
  - `reconciled_count`
  - `skipped_missing_contract_id`
  - `insufficient_same_contract_history`
  - `diagnostics` (list of `{decision_id, reason}`)
- **Database population metrics** (returned by both `reconcile_shadow_outcomes()` and `GET /api/research/shadow/status -> legacy_diagnostics`):
  - `open_with_verified_contract`
  - `open_missing_contract_id`

## Legacy Recovery Policy
Existing null-ID rows are **not** automatically backfilled or mutated. Recovery is permitted only via a separately reviewed manual audit when independent immutable source provenance unambiguously proves the exact contract.

## Verification Distinction
- **Local synthetic SQLite tests (`test_phase8_3_legacy_shadow_reconciliation.py`):** 4/4 passed.
- **Production state:** Not deployed or migrated in Phase 8.3.

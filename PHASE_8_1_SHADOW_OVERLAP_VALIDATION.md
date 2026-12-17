# PHASE 8.1 SHADOW OVERLAP & CONTRACT VALIDATION

## Problem Addressed
Previously, `record_idempotent_shadow_decision()` derived `overlap_group_id` from the individual decision's hash. Consequently, consecutive 15-minute bar decisions with a 4-bar (`outcome_horizon_bars=4`) evaluation window received distinct `overlap_group_id` values and could be over-counted as independent observations. Additionally, `security_id` was not validated against stored contract/candle metadata.

## Implemented Design (`services/research/phase8_prospective.py`)

### 1. Horizon-Bucket Overlap Grouping
`record_idempotent_shadow_decision()` computes a deterministic `default_overlap_group` hash over:
- `instrument`
- `security_id`
- `strategy_id`
- `timeframe`
- `policy_version`
- `bucket = int(feature_cutoff_at.timestamp() // (max(1, horizon_bars) * tf_sec))`

### 2. Deterministic Non-Overlapping Selection
`shadow_readiness_summary()` groups reconciled decisions (`status == "RECONCILED"`) by `(instrument, security_id, timeframe)`, sorts each stream chronologically by `feature_cutoff_at`, and applies greedy non-overlapping interval selection:
- A reconciled decision is counted toward `non_overlapping_outcomes` only if `feature_cutoff_at >= next_free_at`.
- When selected, `next_free_at` advances to `outcome_at` (or `feature_cutoff_at + horizon_bars * tf_sec` if `outcome_at` is unset).
- Every raw decision and every `ABSTAINED` (`NO_TRADE`) decision remains persisted and reported (`raw_decisions`, `abstained_or_no_trade`, `no_trade_rate`).
- Both `distinct_sessions_ist` (all observation sessions) and `sessions_with_reconciled_outcomes` are reported.
- Readiness thresholds remain `min_sessions=60` and `min_non_overlapping_outcomes=100`.

### 3. Contract Identity Validation
`_resolve_verified_security_id()` verifies that `security_id` exists in `MarketCandleRow` or `ContractRow` for the given instrument (or resolves it deterministically from the latest stored candle/contract when omitted). Missing or unverified `security_id` raises `ValueError`, which `POST /api/research/shadow/record` maps to HTTP `422`.

## Verification
Verified in `tests/integration/test_phase8_prospective_and_multiexpiry.py::test_phase8_1_shadow_overlap_and_contract_validation`:
- Unverified `security_id="999999"` raises `ValueError`.
- 4 consecutive 15m decisions with `horizon_bars=4` on `576264` reconcile to 4 `reconciled_outcomes` but count as **1** `non_overlapping_outcomes`.
- A 5th decision at `t0 + 60m` increments `non_overlapping_outcomes` to **2**.
- An `ABSTAINED` decision increments `raw_decisions` and `abstained_or_no_trade` without inflating `non_overlapping_outcomes`.
- A reconciled decision on a second contract (`576999`) is grouped independently, bringing `non_overlapping_outcomes` to **3**.

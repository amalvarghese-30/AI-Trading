# PHASE 8.3 OPERATOR RUNBOOK

*Research/paper-only diagnostic guide. Do not invent contract IDs or force reconciliation.*

## Error Codes & Safe Actions

1. **`CONTRACT_AMBIGUOUS` (HTTP `422` on `/api/research/regimes/current` or `/api/research/shadow/record`, or observer status)**
   - **Meaning:** More than one verified contract exists for the requested `(instrument, timeframe)`, and `security_id` was omitted.
   - **Safe action:** Pass `?security_id=<verified_id>` explicitly (e.g. `576264`) from `GET /api/research/datasets/coverage` or `GET /api/research/contracts`. Never guess or pick an arbitrary ID.

2. **`CONTRACT_CONTAMINATION` (HTTP `422` or observer status)**
   - **Meaning:** The loaded candle window contained a candle missing `security_id` or belonging to a different `security_id`.
   - **Safe action:** Abort regime/shadow evaluation for that window and inspect `market_candles` rows for `(symbol, timeframe, security_id)` to verify ingestion provenance.

3. **`MISSING_CONTRACT_ID` (reconciliation diagnostic & `open_missing_contract_id`)**
   - **Meaning:** An `OPEN` `shadow_decisions` row has a `NULL`, empty, or placeholder `security_id` (e.g. legacy Phase 7 row).
   - **Safe action:** Leave the row `OPEN` and unreconciled. **Do not** force reconciliation or fabricate a `security_id`. Only perform manual recovery if independent immutable source provenance unambiguously proves the contract.

4. **`INSUFFICIENT_SAME_CONTRACT_HISTORY` (reconciliation diagnostic)**
   - **Meaning:** Fewer than `horizon_bars` closed future candles exist for that decision's exact `security_id` after `feature_cutoff_at`.
   - **Safe action:** Wait for genuine future closed candles on that same contract; **do not** borrow candles from another expiry.

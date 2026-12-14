# PHASE 8.2 RUNBOOK (OBSERVER OPERATIONS & ROLLBACK)

*Note: All operations below are for research/paper-only environments once Phase 8 is approved and deployed. No production deployment or activation is performed in Phase 8.2.*

## 1. Inspect Observer & System Status
- **Observer Status:** `GET /api/research/shadow/observer/status` (authenticated)
- **System Operations:** `GET /api/system/operations` (includes `shadow_observer` object alongside `worker`, `tick_recorder`, and `options_collector`)
- Key fields to check:
  - `enabled`: `false` by default; resets to `false` on process restart unless explicitly enabled in config.
  - `interval_seconds`: configured interval (`60..3600`, default `900`).
  - `last_attempt_at`, `last_observed_at`, `next_eligible_at`: scheduling timestamps (UTC ISO-8601).
  - `selected_security_id`, `selected_canonical_symbol`: active contract observed.
  - `last_outcome`, `last_skip_reason`, `last_error`: e.g. `OPEN`, `ABSTAINED`, `SKIPPED_INTERVAL`, `SKIPPED_SESSION_CLOSED`, `CONTRACT_AMBIGUOUS`.

## 2. Owner Start / Stop Controls
- **Start:** `POST /api/research/shadow/observer/start` (Owner role required)
- **Stop:** `POST /api/research/shadow/observer/stop` (Owner role required)

## 3. Verifying Interval & Contract Isolation
1. Confirm `interval_seconds` matches policy (e.g. `900`s) and `next_eligible_at` advances by `interval_seconds` after each attempt.
2. Confirm `selected_security_id` and `selected_canonical_symbol` match the intended active contract.
3. If multiple contracts exist without disambiguation, `last_outcome` will report `CONTRACT_AMBIGUOUS` rather than silently mixing series.

## 4. Safe Feature-Branch Rollback
If reverting Phase 8.2 on `phase-8/prospective-multiexpiry-validation`:
```bash
git checkout phase-8/prospective-multiexpiry-validation
git revert <phase_8_2_commit_sha>
```
No production database or `main` branch changes are involved.

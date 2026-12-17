# PHASE 8.5 SHADOW EVIDENCE STATUS REPORT

## Production Shadow Ledger (Read-Only, `2026-12-15T19:17:30Z`)
- Production DB remains at Phase 7 schema (`4c8f1b3d9e02`).
- `shadow_decisions` total rows: **`1`** (`ABSTAINED`, `0` `OPEN`, `0` `RECONCILED`, `0` non-overlapping reconciled outcomes).
- Distinct IST observation sessions: **`1`** (Phase 7 pilot).
- **Status:** **`COLLECTING`** (Deficit: `59` IST sessions and `100` non-overlapping reconciled outcomes remaining to reach the `60` sessions / `100` outcomes gate).

## Qualification Thresholds (Unchanged)
- `min_sessions`: `60` distinct Asia/Kolkata observation sessions.
- `min_non_overlapping_outcomes`: `100` non-overlapping reconciled outcomes.
- Abstentions (`NO_TRADE`) are preserved separately and never counted as PnL outcomes.
- `SHADOW_OBSERVER_ENABLED=false` by default; not activated in Phase 8.5.

## Future Owner-Operated Prospective Pilot Checklist (Not Activated)
1. Approve & merge PR #1 after release-readiness sign-off.
2. Back up production PostgreSQL and run `alembic upgrade 5d9e2c4a1f03`.
3. Keep `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`.
4. Populate `contracts` metadata for active/upcoming expiries before starting `ProspectiveShadowObserver`.
5. Explicitly enable `POST /api/research/shadow/observer/start` (Owner role) and monitor `/api/research/shadow/readiness` and `/api/research/shadow/status -> legacy_diagnostics`.

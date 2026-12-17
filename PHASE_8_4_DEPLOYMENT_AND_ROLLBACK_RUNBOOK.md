# PHASE 8.4 DEPLOYMENT AND ROLLBACK RUNBOOK

> **REHEARSAL ONLY — NOT EXECUTED.**  
> No production deployment, migration, service restart, or collector activation is authorized or performed by Phase 8.4.

## 1. Preconditions & Owner Approvals
- Explicit owner sign-off to merge Draft PR #1 (`phase-8/prospective-multiexpiry-validation -> phase-7/regime-intelligence-validation` or target release branch).
- Green `backend-tests` and `frontend-build` CI runs on the exact release commit SHA.
- Verified PostgreSQL 16 `pg_dump` / `pg_restore` rehearsal in staging/disposable container (currently `NOT_VERIFIED` locally).
- Confirm safety flags remain: `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `SHADOW_OBSERVER_ENABLED=false`.

## 2. Backup Before Migration (Required)
```bash
# On target host before any migration:
docker exec stillworks-trading-postgres-1 pg_dump -U stillworks -Fc stillworks_trading > /tmp/stillworks_pre_phase8_$(date +%Y%m%d_%H%M%S).dump
# Verify dump is non-empty and restorable to a temporary disposable DB before proceeding.
```

## 3. Migration & Rollout Sequence (Not Executed)
1. Ensure `DATABASE_URL` is exported (since `infra/migrations/env.py` reads `get_settings().database_url`).
2. Run `alembic upgrade 5d9e2c4a1f03` (upgrades `4c8f1b3d9e02 -> 5d9e2c4a1f03`).
3. Rebuild and roll `api`, `worker`, and `dashboard` within project scope (`docker compose -p stillworks-trading up -d --build api worker dashboard`).
4. Verify:
   - `GET /api/health` returns `trading_mode: PAPER`, `live_trading_enabled: false`.
   - `GET /api/research/shadow/observer/status` returns `enabled: false`.
   - `GET /api/research/shadow/status` returns `legacy_diagnostics` (`open_with_verified_contract`, `open_missing_contract_id`, `open_unverified_contract_id`).
   - Zero unintended rows in `orders` (`OrderRow`).

## 4. Rollback Decision Tree
- **Code rollback (application bug, no schema issue):** Re-deploy previous image/commit (`eced158`). Safe because `5d9e2c4a1f03` only adds nullable columns and a new table.
- **Schema rollback (`alembic downgrade 4c8f1b3d9e02`):** **DESTRUCTIVE** to `hypothesis_registry` and `decision_key`/`security_id`/`overlap_group_id` values written in Phase 8. **Do not** use as a substitute for backup restore if Phase 8 data must be preserved.
- **Database restore (migration failure or data corruption):** Stop `api` and `worker`, restore the verified pre-upgrade `pg_dump` (`pg_restore --clean --if-exists -d stillworks_trading ...`), and roll back application code to `eced158`.

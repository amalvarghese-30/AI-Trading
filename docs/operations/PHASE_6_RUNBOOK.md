# PHASE 6 OPERATIONS RUNBOOK

## 1. Worker Operations (`stillworks-trading-worker-1`)
- **Start worker:** `cd /opt/stillworks-ai-trading && docker compose -p stillworks-trading start worker`
- **Stop only worker (graceful SIGTERM):** `cd /opt/stillworks-ai-trading && docker compose -p stillworks-trading stop worker`
- **Inspect worker logs:** `docker logs --tail 50 stillworks-trading-worker-1`
- **Inspect worker & queue via API:** `GET /api/research/worker/status` and `GET /api/system/operations`
- **Cancel a running/queued job:** `POST /api/research/jobs/{job_id}/cancel`

## 2. Prospective Collectors (Disabled by Default)
- **Options Snapshot Collector:** `POST /api/options/collector/start` / `POST /api/options/collector/stop` (`GET /api/options/collector/status`). Prospective only; protected by DB `uq_opt_col_bucket` uniqueness constraint.
- **Tick Recorder:** `POST /api/recorder/start` / `POST /api/recorder/stop` (`GET /api/recorder/status`). Capped at `512 MB` total disk, `64 MB` per file rotation, and `2048 MB` OS free-disk reserve.

## 3. PostgreSQL Backup & Rollback
- **Pre-Phase 6 Verified Backup:** `/tmp/stillworks_pre_phase6_20261214.sql` (`996K`).
- **Take fresh backup:** `docker exec stillworks-trading-postgres-1 pg_dump -U stillworks stillworks_trading > /tmp/stillworks_backup_$(date +%Y%m%d_%H%M%S).sql`
- **Alembic migration rollback (non-destructive tables):** `docker exec stillworks-trading-api-1 alembic downgrade 2a1c4f9d8b10` (never drop historical market data tables).
- **Important VPS Rule:** Never run `docker compose down` across unrelated projects or prune global Docker volumes/images. Always scope to `-p stillworks-trading`.

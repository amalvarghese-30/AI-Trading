# Phase 9 — Deployment and Rollback Runbook

## 1. Pre-Deployment Backup (Executed)
- **Dump Path on `my-vps`:** `/opt/stillworks-ai-trading/var/backups/stillworks_pre_phase9.dump` (`531 KB`, PostgreSQL 16.16 custom format, 319 TOC entries, verified via `pg_restore --list`).
- **Alembic Upgrade Applied:** `4c8f1b3d9e02 -> 5d9e2c4a1f03` (`Phase 8 hypothesis registry and idempotent shadow decision columns`).

## 2. Deployment Commands (`stillworks-trading` Compose Project)
```bash
cd /opt/stillworks-ai-trading
docker compose -p stillworks-trading build api worker dashboard
docker compose -p stillworks-trading run --rm --no-deps api alembic upgrade head
docker compose -p stillworks-trading up -d --no-deps api worker dashboard
docker compose -p stillworks-trading restart dashboard
```

## 3. Tested Rollback Procedure
If Phase 9 operational deployment must be reverted:
1. Stop `api` and `worker`: `docker compose -p stillworks-trading stop api worker`
2. Downgrade or restore PostgreSQL from verified backup:
   - Schema downgrade: `docker compose -p stillworks-trading run --rm --no-deps api alembic downgrade 4c8f1b3d9e02`
   - Or full restore: `docker exec -i stillworks-trading-postgres-1 pg_restore -U stillworks -d stillworks_trading --clean --if-exists < /opt/stillworks-ai-trading/var/backups/stillworks_pre_phase9.dump`
3. Restore previous Phase 7 code archive and `.env` flags (`SHADOW_OBSERVER_ENABLED=false`, `TICK_RECORDER_ENABLED=false`, `OPTIONS_COLLECTOR_ENABLED=false`), then `docker compose -p stillworks-trading up -d --no-deps api worker dashboard`.

## 4. Preservation of Co-Hosted Services
Verified via `docker ps`: `voiceflow-*`, `schemascout-*`, `candid-*`, `wordpress-*`, `rate-limit-checker`, `stillworks-cloudflared`, and PM2 processes remained continuously running and undisturbed.

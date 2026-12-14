# PHASE 6 PREFLIGHT REPORT

**Generated:** 2026-12-14T09:15:00Z  
**Repository:** `https://github.com/amalvarghese-30/AI-Trading` (`main`)  
**Production URL:** `https://ai-trading.stillworks.in`  

## 1. Git & Deployment Revision Reconciliation
- **Local `HEAD`:** `7209c6d` (`Phase 5: Historical data expansion, bounded collectors, and research readiness`), clean working tree.
- **Reconciliation of `6f4c035` vs `7209c6d`:** `PHASE_5_PREFLIGHT_REPORT.md` was written *before* Phase 5 changes were committed, so it recorded `6f4c035`. After Phase 5 deployment to `my-vps` (`stillworks-trading-api-1` and `stillworks-trading-dashboard-1`), all Phase 5 files were committed and pushed as `7209c6d`.
- **Gap Identified:** The running `api` container does not yet expose the Git commit SHA in `/api/health`; Phase 6 will add a safe `version` / `commit` field to `/api/health`.

## 2. Safety Flags & Mode Verification
- `TRADING_MODE`: `PAPER`
- `LIVE_TRADING_ENABLED`: `false`
- `TICK_RECORDER_ENABLED`: `false`
- `OPTIONS_COLLECTOR_ENABLED`: `false`

## 3. Database, Backup & Alembic State
- **Alembic Revision:** `2a1c4f9d8b10 (head)`
- **Redis:** `stillworks-trading-redis-1` healthy (`PONG`, `3.52 MiB`).
- **PostgreSQL (`stillworks-trading-postgres-1`):** Healthy (`28.97 MiB`), containing `1,497` `market_candles`, `51` `decision_packets`, `51` `job_runs`.
- **Backup Verified:** `/tmp/stillworks_pre_phase6_20261214.sql` (`996K`). Restored cleanly to temporary database `stillworks_restore_test` (`SELECT count(*) FROM market_candles` -> `1497`), then dropped.
- **Critical Preflight Finding (Split DB):** `/opt/stillworks-ai-trading/.env` currently sets `DATABASE_URL=sqlite+pysqlite:///var/stillworks.db`, so `stillworks-trading-api-1` stored Phase 5's `7,526` candles in `/app/var/stillworks.db` (`2.3M` + `4.1M` WAL) inside the container rather than in `stillworks-trading-postgres-1`. Before enabling a separate `worker` container in Phase 6, `api` and `worker` must share PostgreSQL (`postgres:5432/stillworks_trading`).

## 4. Worker Investigation
- `stillworks-trading-worker-1` status: `Exited (0) 3 hours ago`.
- Container logs (`2026-12-14T06:19:37Z`–`06:20:42Z`) show it polled news (`added=42`), hit `RateLimited` while calling `run_research_cycle` every `15s`, and stopped cleanly on `SIGTERM`.

## 5. VPS Resources & Co-Hosted Workloads
- **Host:** `99G` disk (`79G` used, `16G` free, `84%`), `7,946 MiB` RAM (`2,448 MiB` available, `0` swap), load average `0.08, 0.24, 0.40`.
- **StillWorks Containers:** `api` (`0.17%` CPU, `89.73 MiB`), `dashboard` (`0.00%`, `3.31 MiB`), `postgres` (`0.00%`, `28.97 MiB`), `redis` (`0.44%`, `3.52 MiB`), `cloudflared` (`0.34%`, `31.4 MiB`).
- **Co-Hosted Workloads (Healthy & Untouched):** `schemascout-backend-1`, `schemascout-frontend-1`, `voiceflow-api`, `voiceflow-worker`, `voiceflow-scheduler`, `voiceflow-frontend`, `voiceflow-redis`, `voiceflow-mongodb`, `rate-limit-checker`, `candid-frontend`, `candid-backend`, `candid-worker`, `wordpress-html-sitemap-demo-wordpress-1`, `wordpress-html-sitemap-demo-db-1`.
- **Baseline Public API Latency:** `/api/health` (`200`, `973.3ms`), `/api/history/coverage` (`200`, `322.8ms`), `/api/research/daily-report` (`200`, `323.1ms`).

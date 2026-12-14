# PHASE 8 RESOURCE AND DEPLOYMENT REPORT

- **Deployment Status:** **NOT DEPLOYED TO PRODUCTION** (per Section 18.2: requires explicit owner approval before applying migration `5d9e2c4a1f03` or rebuilding production images).
- **Production Baseline Remains:** `eced158` (`api` & `worker`), Alembic `4c8f1b3d9e02`, pre-Phase 8 backup `/tmp/stillworks_pre_phase8_20261214.sql` (`2.5M`).
- **VPS Headroom Observed at Gate 0:** `15G` free disk (`85%`), `2,264 MiB` available RAM, all co-hosted containers (`schemascout-*`, `voiceflow-*`, `candid-*`, `wordpress-*`, `rate-limit-checker`) healthy and untouched.
- **Approved Production Deploy & Rollback Commands (when owner approves):**
  - Deploy: `cd /opt/stillworks-ai-trading && docker compose -p stillworks-trading up -d --build api worker dashboard && docker exec stillworks-trading-api-1 alembic upgrade head && docker compose -p stillworks-trading restart dashboard`
  - Rollback: `docker exec stillworks-trading-api-1 alembic downgrade 4c8f1b3d9e02` and `docker compose -p stillworks-trading stop worker` (if needed).

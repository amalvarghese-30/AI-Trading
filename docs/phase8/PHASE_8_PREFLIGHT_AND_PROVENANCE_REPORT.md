# PHASE 8 PREFLIGHT AND PROVENANCE REPORT

**Generated:** 2026-12-14T10:31:13Z  
**Status:** **PASS**  
**Source Branch:** `phase-7/regime-intelligence-validation` (`7f35c58`; deployed app `eced158`; `main` untouched at `b55a395`)  
**Target Phase 8 Branch:** `phase-8/prospective-multiexpiry-validation`

## 1. API & Worker Build Parity (Observed Production Facts)
- `GET /api/health`: `commit = eced158`, `trading_mode = PAPER`, `live_trading_enabled = false`, `market_data_mode = live`
- `GET /api/system/operations`: `commit = eced158`, `db_dialect = postgresql`
- `worker-2cebab2d5214-1`: `version = eced158`, `status = ONLINE`, `heartbeat_age_seconds = 1.5`, `max_concurrency = 1`
- **Version Skew:** None (`API == Worker == eced158`)

## 2. Database & Backup Evidence
- **Authoritative DB:** `stillworks_trading` (`postgresql+psycopg`, `postgres:5432`, schema `public`)
- **Alembic Revision (API & Worker):** `4c8f1b3d9e02 (head)`
- **Pre-Phase 8 Backup:** `/tmp/stillworks_pre_phase8_20261214.sql` (`2.5M`)
- **Legacy SQLite (`/opt/stillworks-ai-trading/var/stillworks.db`):** Retained untouched; `0` unique candles/news/jobs.

## 3. VPS & Co-Hosted Container Baseline (Observed Production Facts)
- **Host:** `up 57 days, 13:31`, load `0.13, 0.21, 0.31`, RAM `2,264 MiB` available (`0` swap), Disk `15G` free (`85%` used), Inodes `25%` used (`4,918,356` free).
- **StillWorks Containers:** `api` (`0.16%` CPU, `102.3 MiB`), `worker` (`0.00%` CPU, `123.2 MiB / 896 MiB`), `dashboard` (`0.00%`, `3.26 MiB`), `postgres` (`0.00%`, `56.93 MiB`), `redis` (`0.46%`, `3.30 MiB`).
- **Co-Hosted Projects:** `schemascout-*`, `voiceflow-*`, `candid-*`, `wordpress-*`, `rate-limit-checker` all running and healthy.

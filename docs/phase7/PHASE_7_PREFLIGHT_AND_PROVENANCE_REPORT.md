# PHASE 7 PREFLIGHT AND PROVENANCE REPORT

**Generated:** 2026-12-14T10:01:13Z  
**Repository:** `https://github.com/amalvarghese-30/AI-Trading`  
**Default Branch:** `main` (`b55a395`; `d24bca0` and `7209c6d` present in history)  
**Production URL:** `https://ai-trading.stillworks.in`  

## 1. Production Build Identity & Provenance (Observed Production Facts)
- **API `/api/health`:** `{"status": "ok", "service": "stillworks-api", "version": "0.1.0", "commit": "b55a395", "trading_mode": "PAPER", "live_trading_enabled": false, "market_data_mode": "live"}`
- **API `/api/system/operations`:** `"commit": "b55a395"`, `"db_dialect": "postgresql"`
- **Worker Heartbeat (`worker-b6606cea993b-1`):** `"version": "b55a395"`, `"status": "ONLINE"`, `"max_concurrency": 1`, `"heartbeat_age_seconds": 4.7`
- **Version Skew:** None (`API == Worker == b55a395`).

## 2. Safety Flags & Collector States (Observed Production Facts)
- `TRADING_MODE`: `PAPER`
- `LIVE_TRADING_ENABLED`: `False`
- `PAPER_AUTO_EXECUTE`: `False`
- `TICK_RECORDER_ENABLED`: `False`
- `OPTIONS_COLLECTOR_ENABLED`: `False` (`2` pilot snapshots stored in PostgreSQL)
- `NEWS_EVENTS`: `147` persisted events in PostgreSQL (`2026-12-14T09:40:52Z` → `2026-12-14T09:56:06Z`)

## 3. VPS Baseline & Co-Hosted Workloads (Observed Production Facts)
- **Host Load / Uptime:** `up 57 days, 13:01`, load average `0.09, 0.24, 0.36`
- **Disk & Inodes:** `/` `99G` total, `80G` used, `16G` free (`84%`); Inodes `25%` used (`4,924,374` free)
- **RAM:** `7,946 MiB` total, `2,301 MiB` available (`0` swap)
- **StillWorks Containers:** `stillworks-trading-api-1` (`0.15%` CPU, `94.48 MiB`), `stillworks-trading-worker-1` (`0.50%` CPU, `95.09 MiB / 896 MiB`), `stillworks-trading-dashboard-1` (`0.00%`, `4.51 MiB`), `stillworks-trading-postgres-1` (`0.14%`, `56.38 MiB`), `stillworks-trading-redis-1` (`0.45%`, `3.55 MiB`), `stillworks-cloudflared` (`0.30%`, `32.31 MiB`).
- **Co-Hosted Containers (All Healthy & Untouched):** `schemascout-backend-1`, `schemascout-frontend-1`, `voiceflow-api`, `voiceflow-worker`, `voiceflow-scheduler`, `voiceflow-frontend`, `voiceflow-redis`, `voiceflow-mongodb`, `rate-limit-checker`, `candid-frontend`, `candid-backend`, `candid-worker`, `wordpress-html-sitemap-demo-wordpress-1`, `wordpress-html-sitemap-demo-db-1`.

## 4. Gate 0 Outcome
**PASS — Safe to proceed to Gate 1 on branch `phase-7/regime-intelligence-validation`.**

# Phase 5 Preflight Report

- **Timestamp**: `2026-12-14T14:11+05:30`
- **Git Commit / Branch**: `6f4c035` on `main` (clean working tree)
- **Alembic Head**: `2a1c4f9d8b10 (head)` (verified on `stillworks-trading-postgres-1`)
- **PostgreSQL Backup**: `/tmp/stillworks_pre_phase5.sql` (`892K`, non-empty `pg_dump`)
- **VPS Resources (`my-vps`)**:
  - CPU: `2` vCPUs
  - RAM: `7.8 GiB` total, `5.4 GiB` used, `2.3 GiB` available (`stillworks-trading-api-1`: `159.5 MiB`, `postgres`: `37.87 MiB`, `redis`: `3.52 MiB`, `dashboard`: `4.56 MiB`)
  - Disk: `99G` total, `79G` used, `16G` available (`84%` used)
- **Production Modes (secrets redacted)**:
  - `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`
  - `MARKET_DATA_MODE=live`, `MCX_API_BASE_URL=https://mcx.stillworks.in`
  - `LLM_ENABLED=true`, `LLM_PROVIDER=deepseek`, `LLM_MODEL=deepseek-chat`
  - `TICK_RECORDER_ENABLED=false` (default)
- **Baseline Coverage (from Phase 4)**: `499` `15m`, `499` `1h`, `499` `1d` candles (`CRUDEOIL`).
- **Root Cause Identified for 500-Bar Cap**: `McxClient.history_candles()` sent `start`/`end` query parameters, whereas `mcx.stillworks.in` (`tickwire-project/src/routes/history.js`) reads `from`/`to` and `useCache`.

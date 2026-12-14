# PHASE 8.4 RUNTIME PREFLIGHT REPORT

## Service & Infrastructure Inventory (`docker-compose.yml` & Read-Only VPS Check)
Read-only inspection of `my-vps` confirmed the following Phase 7 stack is running and untouched:
- `stillworks-trading-api-1`: FastAPI (`http://127.0.0.1:8000/api/health` -> `status: ok`, `commit: eced158`, `trading_mode: PAPER`, `live_trading_enabled: false`, `market_data_mode: live`)
- `stillworks-trading-worker-1`: `python -m apps.worker.main` (`max_concurrency=1`, `OMP/OPENBLAS/MKL/NUMEXPR_NUM_THREADS=1`, Docker limits `cpus: 0.75`, `mem_limit: 896m`)
- `stillworks-trading-postgres-1`: `postgres:16-alpine` (healthy, Alembic `4c8f1b3d9e02`)
- `stillworks-trading-redis-1`: `redis:7-alpine`
- `stillworks-trading-dashboard-1`: Nginx serving built Vite/React bundle

## Safety & Configuration Checklist (No Secrets Printed)
| Variable | Expected / Default Value | Verified Safe |
|---|---|---|
| `TRADING_MODE` | `PAPER` | Yes |
| `LIVE_TRADING_ENABLED` | `false` | Yes |
| `PAPER_AUTO_EXECUTE` | `false` | Yes |
| `SHADOW_OBSERVER_ENABLED` | `false` | Yes (default off) |
| `TICK_RECORDER_ENABLED` | `false` | Yes |
| `OPTIONS_COLLECTOR_ENABLED` | `false` | Yes |
| `DATABASE_URL` | PostgreSQL 16 DSN (`stillworks_trading`) | Configured on VPS (value redacted) |
| `MCX_INTERNAL_API_KEY`, `LLM_API_KEY`, `OWNER_PASSWORD` | Configured on VPS | Present (values redacted) |

## Verification Gaps
- Local PostgreSQL 16 & Redis 7 container runtime was not started locally (Docker Linux engine unavailable on Windows host).

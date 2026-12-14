# PHASE 6 RESOURCE BUDGET REPORT

## 1. Before vs After VPS Resource Measurements (`my-vps`)
| Metric | Stage 0 Preflight (Before) | Phase 6 Under Active Worker Load (After) |
|--------|----------------------------|------------------------------------------|
| `stillworks-trading-api-1` CPU / RAM | `0.17%` / `89.73 MiB` | `0.16%` / `95.27 MiB` |
| `stillworks-trading-worker-1` CPU / RAM | `Exited (0)` | `75.51%` / `97.03 MiB` (capped at `0.75 CPU`, `896 MiB`) |
| `stillworks-trading-postgres-1` CPU / RAM | `0.00%` / `28.97 MiB` | `0.00%` / `56.05 MiB` |
| `stillworks-trading-redis-1` CPU / RAM | `0.44%` / `3.52 MiB` | `0.52%` / `3.55 MiB` |
| `stillworks-trading-dashboard-1` CPU / RAM | `0.00%` / `3.31 MiB` | `0.00%` / `4.80 MiB` |
| Host Available RAM | `2,448 MiB` | `2,288 MiB` |
| Root Disk Free | `16G` (`84%` used) | `16G` (`84%` used, `15,764.6 MiB` free) |

## 2. Public API Latency Under Heavy Worker Load
While `stillworks-trading-worker-1` was executing `strategy_compare` across `3,625` bars at `75.51%` CPU:
- `GET /api/health`: `200 OK` in `329.8ms` (vs `973.3ms` baseline)
- `GET /api/history/coverage`: `200 OK` in `329.8ms` (vs `322.8ms` baseline)
- `GET /api/system/operations`: `200 OK` in `342.2ms`
- `POST /api/research/jobs` (`202 Accepted`): `307.3ms`–`333.4ms` (vs `504 Gateway time-out` in Phase 5)

## 3. Co-Hosted Workloads
All unrelated containers (`schemascout-*`, `voiceflow-*`, `candid-*`, `wordpress-*`, `rate-limit-checker`) remained running and healthy throughout deployment and worker execution.

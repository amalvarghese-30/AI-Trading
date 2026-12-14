# VPS RESOURCE BUDGET REPORT — PHASE 5

**Host:** `my-vps` (`/opt/stillworks-ai-trading`, `docker compose -p stillworks-trading`)  
**Measured:** 2026-12-14 (post-Phase 5 deployment & live backfill)

## 1. System Capacity
- **CPU:** 2 vCPUs
- **RAM:** `7,946 MiB` total (`5,485 MiB` used, `2,461 MiB` available, `0 MiB` swap)
- **Disk (`/`):** `99G` total, `79G` used, `16G` available (`84%` used)

## 2. StillWorks Container Footprint
| Container | CPU % | Memory Usage / Limit |
|-----------|-------|----------------------|
| `stillworks-trading-api-1` | `99.84%` (during strategy compare) | `102.7 MiB / 7.761 GiB` |
| `stillworks-trading-postgres-1` | `3.61%` | `28.06 MiB / 7.761 GiB` |
| `stillworks-trading-redis-1` | `0.52%` | `3.523 MiB / 7.761 GiB` |
| `stillworks-trading-dashboard-1` | `0.00%` | `3.309 MiB / 7.761 GiB` |
| `stillworks-cloudflared` | `0.32%` | `31.41 MiB / 7.761 GiB` |

## 3. Co-Hosted Workloads & Safety Controls
- Unrelated projects (`schemascout-*`, `voiceflow-*`, `candid-*`, `wordpress-*`, `rate-limit-checker`) remain untouched and running.
- `stillworks-trading-worker-1` remains intentionally stopped.
- `tick_recorder_disk_reserve_mb = 2048` protects `2 GiB` of the `16 GiB` free disk for OS and PostgreSQL growth; `tick_recorder_max_disk_mb = 512` caps tick storage.
- **Note:** Strategy comparison across `3,625` 15m bars exceeded Cloudflare's 100s proxy timeout (`504 Gateway time-out` over `https://ai-trading.stillworks.in`), indicating heavy research sweeps should be run asynchronously or kept to focused windows.

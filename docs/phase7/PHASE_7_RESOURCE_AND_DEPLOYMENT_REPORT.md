# PHASE 7 RESOURCE AND DEPLOYMENT REPORT

## 1. Deployment Identity
- **Branch:** `phase-7/regime-intelligence-validation` (`eced158` deployed to `my-vps`)
- **API & Worker Build SHA:** `eced158` (verified via `/api/health`, `/api/system/operations`, and `worker_heartbeats`)
- **Alembic Revision:** `4c8f1b3d9e02` (`3b7e9a2c4f01 -> 4c8f1b3d9e02`)
- **Pre-Phase 7 Backup:** `/tmp/stillworks_pre_phase7_20261214.sql` (`2.5M`)

## 2. Before vs After VPS Resource Measurements
| Resource | Gate 0 Preflight (Before) | Post-Phase 7 Jobs (After) |
|---|---|---|
| `stillworks-trading-api-1` | `0.15%` CPU / `94.48 MiB` | `0.17%` CPU / `102.3 MiB` |
| `stillworks-trading-worker-1` | `0.50%` CPU / `95.09 MiB` | `0.00%`–`1.53%` CPU / `122.3 MiB / 896 MiB` |
| `stillworks-trading-postgres-1` | `0.14%` CPU / `56.38 MiB` | `0.00%`–`0.69%` CPU / `56.87 MiB` |
| Host Available RAM | `2,301 MiB` | `2,260 MiB` (`0` swap) |
| Root Disk Free | `16G` (`84%` used) | `15G` (`85%` used) |

## 3. Co-Hosted Containers
All unrelated containers (`schemascout-*`, `voiceflow-*`, `candid-*`, `wordpress-*`, `rate-limit-checker`) remained running and healthy.

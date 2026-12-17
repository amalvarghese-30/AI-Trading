# Phase 9 — System Inventory

- **Repository:** `amalvarghese-30/AI-Trading`
- **Branch:** `phase-9/live-autonomous-operations`
- **Production Host:** `my-vps` (`/opt/stillworks-ai-trading`, Docker Compose project `stillworks-trading`)
- **Public Dashboard:** `https://ai-trading.stillworks.in`
- **Market Data Gateway:** `https://mcx.stillworks.in` (`wss://mcx.stillworks.in/ws/v1/market`)

## 1. Containers & Topology (`stillworks-trading`)
| Service | Container | Port / Binding | Role |
|---|---|---|---|
| API | `stillworks-trading-api-1` | `127.0.0.1:8020->8000/tcp` | FastAPI HTTP, auth, research & control-plane API |
| Worker | `stillworks-trading-worker-1` | Internal | Single-concurrency research jobs + autonomous operations supervisor |
| Dashboard | `stillworks-trading-dashboard-1` | `127.0.0.1:3020->80/tcp` | React/Vite/TS UI + nginx reverse proxy to `api:8000` |
| PostgreSQL 16 | `stillworks-trading-postgres-1` | `127.0.0.1:5433->5432/tcp` | Primary persistent database (76 tables, Alembic `5d9e2c4a1f03`) |
| Redis 7 | `stillworks-trading-redis-1` | `127.0.0.1:6380->6379/tcp` | Cache / runtime coordination |
| Cloudflare Tunnel | `stillworks-cloudflared` | Host/shared | Ingress for `ai-trading.stillworks.in` (preserved untouched) |

## 2. Co-Hosted Unrelated Services (Preserved Untouched)
- `voiceflow-api`, `voiceflow-worker`, `voiceflow-scheduler`, `voiceflow-frontend`, `voiceflow-redis`, `voiceflow-mongodb`
- `schemascout-backend-1`, `schemascout-frontend-1`
- `candid-backend`, `candid-worker`, `candid-frontend`
- `wordpress-html-sitemap-demo-wordpress-1`, `wordpress-html-sitemap-demo-db-1`
- `rate-limit-checker`, PM2 processes, `unfold.service`

## 3. Host Capacity Snapshot (`my-vps`)
- **Memory:** `7.8 GiB` total (`5.6 GiB` used, `2.2 GiB` available, `0 B` swap)
- **Disk (`/`):** `99 GiB` total (`80 GiB` used, `15 GiB` available, `85%` used — `WARNING` alert threshold active)
- **Container Resource Usage (Observed):**
  - `stillworks-trading-api-1`: `0.21% CPU`, `90.41 MiB`
  - `stillworks-trading-worker-1`: `2.00% CPU`, `88.4 MiB / 896 MiB` limit
  - `stillworks-trading-dashboard-1`: `0.00% CPU`, `3.20 MiB`
  - `stillworks-trading-postgres-1`: `0.41% CPU`, `50.62 MiB`
  - `stillworks-trading-redis-1`: `0.93% CPU`, `3.78 MiB`

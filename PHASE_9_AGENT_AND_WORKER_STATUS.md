# Phase 9 — Agent and Worker Status

## 1. Operational Control Plane (`services/operations/supervisor.py`)
All 14 operational services are registered in `OperationalSupervisor` and exposed via `/api/system/operations`, `/api/system/services`, and `POST /api/system/services/{service_id}/{action}` (OWNER RBAC).

| Service ID | Category | Production Status | Notes |
|---|---|---|---|
| `api_service` | `core` | `RUNNING` | FastAPI HTTP + RBAC + control plane |
| `research_worker` | `worker` | `RUNNING` | Single-concurrency durable job queue (`worker_heartbeats`) |
| `market_feed_rest` | `feed` | `RUNNING` | MCX REST health & quotes (`session_phase=CLOSED` outside 09:00–23:55 IST) |
| `market_feed_ws` | `feed` | `RUNNING` | `McxWebSocketClient` live stream + reconnect supervisor |
| `contract_calendar_sync` | `feed` | `RUNNING` | Synced 2 active contracts + 20 expiry rows to PostgreSQL |
| `historical_backfill` | `collector` | `RUNNING` | Incremental `15m`/`1h`/`1d` backfill for `CRUDEOIL` & `CRUDEOILM` |
| `tick_recorder` | `collector` | `RUNNING` | Bounded local JSONL capture (`max_disk_mb=512`, `disk_reserve_mb=2048`) |
| `options_collector` | `collector` | `RUNNING` | Session-gated options chain snapshots (`CRUDEOIL`, `CRUDEOILM`) |
| `news_intelligence` | `news` | `RUNNING` | 9 healthy public sources; persists `NewsDocumentRow`, `NewsEventRow`, `SourceHealthRow` |
| `autonomous_research` | `agent` | `RUNNING` | 20 quant agents + ML + Black-76 + DeepSeek (non-executing) |
| `eod_synthesis` | `agent` | `RUNNING` | Scheduled daily `EOD_SYNTHESIS` report (`DailyReportRow`) |
| `shadow_observer` | `research` | `RUNNING` | Observe-only prospective shadow observer (`SHADOW_ONLY`) |
| `shadow_reconciler` | `research` | `RUNNING` | Exact-contract closed-candle outcome reconciler |
| `monitoring_alerts` | `monitoring` | `RUNNING` | Disk, worker heartbeat, source health & failure alerts |

## 2. Research Agents & Models
- **20 Deterministic Quant Agents:** Active in `autonomous_research` cycle (`decision_packets` increased `70 -> 78` during post-deploy verification).
- **ML Directional Baseline:** Active for research scoring; status remains `NO_DEMONSTRATED_EDGE` (not promoted).
- **Black-76 Options Pricing:** Active on `CRUDEOIL` & `CRUDEOILM` chains.
- **Simulation / Bootstrap Time Machine:** Active via durable worker queue.

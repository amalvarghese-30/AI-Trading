# PHASE 5 IMPLEMENTATION CHANGELOG

## 1. Code Changes
| File | Change Summary |
|------|----------------|
| `packages/integrations/mcx/client.py` | Fixed `history_candles()` to send `from`, `to`, and `useCache=false` matching `mcx.stillworks.in` (`tickwire-project/src/routes/history.js`), resolving the 500-bar cap. |
| `packages/common/settings.py` | Added `tick_recorder_max_disk_mb`, `tick_recorder_max_file_mb`, `tick_recorder_disk_reserve_mb`, `tick_recorder_queue_size`, `options_collector_enabled`, `options_collector_interval_seconds`. |
| `services/market_data/backfill.py` | Added `cancel_job()`, strict OHLC/volume/future-timestamp validation, 3-empty-window retention boundary detection (`PARTIAL` vs `COMPLETED`), `calendar_span_days`, and `readiness_tier`. |
| `services/market_data/tick_recorder.py` | Added disk quota & OS free-disk reserve auto-pause (`_paused_reason`), file size rotation (`mcx_ticks_YYYY-MM-DD_{seq}.jsonl`), `dropped_count`, and `available_disk_mb`. |
| `services/research/lab.py` | Added `OptionsSnapshotCollector` (session-aware, duplicate-guarded) and `build_daily_data_quality_report()`. |
| `apps/api/state.py` | Attached `options_collector` to `AppContainer`. |
| `apps/api/main.py` | Added Phase 5 endpoints (`/api/history/providers/capabilities`, `/api/history/jobs/{job_id}/cancel`, `/api/options/collector/*`, `/api/news/sources/health`, `/api/research/readiness`, `/api/research/daily-report`) and wired `options_collector.collect_once()` into `_auto_loop`. |
| `apps/dashboard/src/App.tsx` | Enhanced Research Lab UI with `readiness_tier`, `Asia/Kolkata` date range display, `TickRecorder` & `OptionsCollector` Start/Stop controls, disk quota/reserve telemetry, and `Daily Data-Quality Report`. |
| `tests/integration/test_phase5_data_expansion.py` | Added 5 Phase 5 integration & unit tests. |

## 2. Classification of Deliverables
- **Production tested:** `McxClient` multi-window pagination (`3,625` 15m `CRUDEOIL`, `2,408` 15m `CRUDEOILM`, `1,235` 1h, `258` 1d bars), `/api/history/coverage`, `/api/history/providers/capabilities`, `/api/recorder/status`, `/api/options/collector/status`, `/api/news/sources/health`, `/api/research/readiness`, `/api/research/daily-report`, `/api/ml/evaluate` (`15m` & `1h`).
- **Locally tested:** `pytest` (29/29 passed), `tsc -b && vite build` (`0` errors).
- **Partially verified:** `POST /api/strategies/compare` across `3,625` 15m bars timed out at Cloudflare's 100s proxy limit (`504 Gateway time-out`).
- **Blocked by provider:** Historical tick archive (`historical_trades_supported: false`) and historical options chain backfill (`options_historical_backfill_supported: false`).

# PHASE 6 DATA COLLECTION REPORT

## 1. Collector State Summary (Live Production `https://ai-trading.stillworks.in`)
| Collector | Configured Default | Currently Enabled | Operational / Persisted | Evidence |
|-----------|--------------------|-------------------|-------------------------|----------|
| **Options Snapshot Collector** | `False` | `False` | **`operational: true` (`2` snapshots stored)** | Pilot run persisted `50` live `CRUDEOIL` option legs (`osnap_01M9SYG6BXA0XPWMMXSR5GGXDG`, `2026-12-14T09:35:19Z`), `uq_opt_col_bucket` DB dedup verified. |
| **Tick Recorder** | `False` | `False` | Ready (disabled by default) | `max_disk_mb: 512`, `max_file_mb: 64`, `disk_reserve_mb: 2048`, `available_disk_mb: 15592.2`, `dropped_count: 0`. |
| **News Intelligence Archive** | `True` | `True` | **Operational (`98` persisted events in PG)** | `GET /api/news/sources/health` reports `persisted_event_count: 98` independently of `in_memory_loaded_count: 0` right after API restart. |

## 2. News Source Health Observed
- `src_eia`, `src_eia_press`, `src_oilprice`, `src_opec`, `src_mcx`, `src_open_meteo`, `src_gdacs`: polling cleanly (`NEWS_ADDED: 51` per poll).
- `src_rigzone`: XML parse error (`no element found: line 1, column 0`).
- `src_cnbc_energy`, `src_fxstreet`: upstream `403 Forbidden` from RSS endpoints.
- `src_gdelt`: disabled (`enabled: false`).

## 3. Provider Limitations Preserved
- Historical options chains are unavailable from `mcx.stillworks.in`; collection is strictly prospective.
- Historical tick archive is unavailable from `mcx.stillworks.in`; `TickRecorder` captures forward WebSocket events only when explicitly started by the owner.

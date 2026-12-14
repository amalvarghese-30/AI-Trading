# OPTIONS SNAPSHOT COLLECTION REPORT — PHASE 5

**Component:** `OptionsSnapshotCollector` (`services/research/lab.py`) + `OptionsChainSnapshotRow`  
**Endpoints:** `GET /api/options/collector/status`, `POST /api/options/collector/start`, `POST /api/options/collector/stop`

## 1. Upstream Capability Reality
- `GET /api/history/providers/capabilities` confirms `options_historical_backfill_supported: false`.
- Historical options chains cannot be backfilled retroactively from `mcx.stillworks.in`; therefore, all options chain research data must be collected prospectively.

## 2. Collector Design
- **Session-Aware:** Skips collection outside MCX trading hours (Mon–Fri 09:00–23:55 IST) unless `force=True`.
- **Duplicate Guard:** Tracks minute-level bucket keys (`{root}:{YYYY-MM-DDTHH:MM}`) to prevent duplicate snapshots within the same window.
- **Interval:** `options_collector_interval_seconds = 300` (5 minutes), disabled by default (`options_collector_enabled = False`).
- **Auto-Loop Integration:** Wired into `_auto_loop` in `apps/api/main.py` when `container.options_collector.enabled` is `True`.

## 3. Production & Test Verification
- Production `GET /api/options/collector/status`: `{"enabled":false,"interval_seconds":300,"captured_count":0,"last_captured_at":null,"last_error":null}`.
- `tests/integration/test_phase5_data_expansion.py::test_options_snapshot_collector_duplicate_guard_and_daily_report` passed, verifying snapshot persistence, IV skew calculation, and duplicate-skipping.

# DATA QUALITY DAILY REPORT — PHASE 5

**Generated At:** `2026-12-14T09:02:20.250836+00:00` (`GET /api/research/daily-report`)  
**Quality Grade:** `VERIFIED`  
**Warnings:** `[]` (none)

## 1. Snapshot Summary
- **Candle Coverage:**
  - `CRUDEOIL 15m`: `3,625` valid closed bars (`90.0` days, `WALK_FORWARD_RESEARCH`, `target_2000_met: true`)
  - `CRUDEOILM 15m`: `2,408` valid closed bars (`60.0` days, `WALK_FORWARD_RESEARCH`, `target_2000_met: true`)
  - `CRUDEOIL 1h`: `1,235` valid closed bars (`119.2` days, `INITIAL_EXPLORATION`)
  - `CRUDEOIL 1d`: `258` valid closed bars (`361.0` days, `DATA_ACCUMULATING`)
- **Tick Recorder:** `enabled=false`, `dropped_count=0`, `available_disk_mb=15938.3`, `disk_reserve_mb=2048`.
- **Options Collector:** `enabled=false`, `captured_count=0`, `total_snapshots_stored=0`, `last_error=null`.
- **Data Validation:** Each multi-window backfill rejected `1` invalid/unclosed candle (`invalid_records=1`), preventing corrupt OHLC or unclosed bars from entering the research store.

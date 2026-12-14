# TICK RECORDER OPERATIONS REPORT — PHASE 5

**Component:** `services/market_data/tick_recorder.py`  
**Default Mode:** `TICK_RECORDER_ENABLED=false` (explicit owner start/stop via UI or `/api/recorder/start`, `/api/recorder/stop`)

## 1. Safety & Resource Bounds
| Setting | Configured Default | Purpose |
|---------|--------------------|---------|
| `tick_recorder_enabled` | `False` | Disabled by default to protect VPS disk until explicitly enabled |
| `tick_recorder_max_disk_mb` | `512` | Hard cap on captured JSONL disk usage |
| `tick_recorder_max_file_mb` | `64` | Per-file rotation threshold (`mcx_ticks_YYYY-MM-DD_{seq}.jsonl`) |
| `tick_recorder_disk_reserve_mb` | `2048` | Minimum OS + PostgreSQL free disk reserve before auto-pause |
| `tick_recorder_queue_size` | `1000` | Bounded queue setting |

## 2. Production Status (`/api/recorder/status`)
- `enabled`: `false`
- `paused_reason`: `null`
- `recorded_count`: `0`
- `dropped_count`: `0`
- `files_count`: `0`
- `disk_bytes`: `0`
- `available_disk_mb`: `15938.7` MB

## 3. Automated Verification (`test_tick_recorder_disk_quota_and_rotation`)
- Verified that exceeding `tick_recorder_max_disk_mb` or breaching `tick_recorder_disk_reserve_mb` sets `paused_reason = "disk_quota_or_reserve_reached"`, disables recording (`enabled = False`), increments `dropped_count`, and preserves existing files.
- Verified atomic JSONL append with `DataMode.LOCAL_CAPTURE` provenance and explicit coverage-gap disclosure.

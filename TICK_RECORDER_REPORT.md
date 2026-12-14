# Live Tick Recorder Report

- **Implementation**: `services/market_data/tick_recorder.py` (`TickRecorder`), controlled via `TICK_RECORDER_ENABLED` (default `false` in production) and runtime API (`GET /api/recorder/status`, `POST /api/recorder/start`, `POST /api/recorder/stop`).
- **Format & Provenance**: Appends JSONL records to `mcx_ticks_YYYY-MM-DD.jsonl` tagged `data_mode="LOCAL_CAPTURE"` with explicit coverage-gap disclosure (`"Locally captured WebSocket stream; may contain coverage gaps."`).
- **Monitoring**: Tracks `enabled`, `recorded_count`, `last_tick_at`, `disconnect_count`, `files_count`, `disk_bytes`.
- **Futures OI Note**: Upstream MCX futures ticks/candles may omit `open_interest`; `TickRecorder` never fabricates futures OI.

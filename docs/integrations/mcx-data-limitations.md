# MCX Data Limitations & Guardrails

1. **Freshness (`dataStatus`)**: Only `LIVE` qualifies for real-time trading signals. `STALE` (exceeds `MCX_STALE_THRESHOLD_MS`, default 15,000 ms, or session closed), `DELAYED`, `UNAVAILABLE`, and `SIMULATED` must block order proposals.
2. **No Historical Tick-by-Tick Archive**: `GET /api/v1/history/trades/:symbol` returns `501 Not Implemented`. Locally captured WebSocket ticks (`TICK_RECORDER_ENABLED=true`) are labelled `LOCAL_CAPTURE` with explicit coverage-gap disclosures.
3. **5-Level Depth Cap**: MCX_COMM order book depth is capped at 5 levels.
4. **Provider Capability Variance**: Upstream supports both `angelone` and `dhanhq` with differing candle interval support (`3m`, `10m`, `30m`, `1d` vs `25m`). The `ProviderCapabilityRegistry` queries `/provider` and `/history/available/:symbol` at startup and fails closed on conflicts.
5. **Licensing**: Raw MCX quotes are strictly for personal quantitative research and personal algorithmic execution. Public redistribution is prohibited.
6. **Trading Hours**: MCX Crude Oil trades Monday–Friday 09:00–23:30 IST (US DST) or 09:00–23:55 IST (US Standard Time).

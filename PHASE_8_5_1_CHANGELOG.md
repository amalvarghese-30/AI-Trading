# PHASE 8.5.1 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Starting Commit:** `532d01ee534ec3328d87a62f1a61cdd4b2f973a2`  
**Schema Changes:** None (`5d9e2c4a1f03` remains single head).

## Changes
1. `packages/integrations/mcx/client.py`
   - Fixed both `full_jitter_delay()` call sites (`httpx.HTTPError` and `status_code >= 500`) from `base_seconds=` to `base_delay=`.
   - Moved `httpx.HTTPError` retry backoff `asyncio.sleep(...)` **outside** `async with self._semaphore:`.
   - Clarified docstrings on `contracts()`, `contracts_active()`, and `contracts_expiries()` to match actual HTTP endpoints (`/api/v1/contracts/active`, `/api/v1/contracts/expiries`).
2. `packages/integrations/mcx/ws_client.py`
   - Fixed `full_jitter_delay()` call site from `base_seconds=` to `base_delay=`.
3. `services/market_data/contract_calendar.py`
   - Updated `evaluate_multi_expiry_readiness()`:
     - Validates `min_bars_per_contract >= 1` and `min_sessions_per_contract >= 1`.
     - Separates `real_bar_count` / `real_sessions_ist` from `fixture_bar_count` / total `sessions_ist` per contract so fixture bars can never satisfy real-contract qualification thresholds.
     - Isolates authoritative `canonical_symbol` conflict checks to non-fixture `MarketCandle` rows + `ContractRow` metadata.
     - Computes `duplicate_candles` and `intraday_gap_bars` / `live_intraday_gap_bars` strictly per `(security_id, data_mode)` stream and reports `cross_mode_timestamp_overlaps` separately.
     - Reports `out_of_order_timestamps: None` and `ordering_status: "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"` because `MarketCandle` has no source ingestion sequence and the query sorts by `open_time ASC`.
4. `tests/integration/test_phase8_5_1_retry_and_diagnostics.py` (new)
   - Added 10 deterministic tests covering REST/WS `full_jitter_delay` retries, semaphore release during sleep, fixture exclusion, threshold validation, conflict isolation, and per-stream gap/duplicate/ordering diagnostics.
5. Reports:
   - Added `PHASE_8_5_1_CHANGELOG.md`, `PHASE_8_5_1_TEST_REPORT.md`, `PHASE_8_5_1_PROVIDER_RETRY_REPORT.md`, `PHASE_8_5_1_MULTI_EXPIRY_DIAGNOSTICS_REPORT.md`.
   - Updated `PHASE_8_5_MARKET_DATA_AVAILABILITY_REPORT.md` and `PHASE_8_5_RELEASE_GATE_REPORT.md`.

## Safety & Production Statement
`TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, `SHADOW_OBSERVER_ENABLED=false`, `TICK_RECORDER_ENABLED=false`, `OPTIONS_COLLECTOR_ENABLED=false`. No production mutation, deployment, migration, live probe, or orders occurred.

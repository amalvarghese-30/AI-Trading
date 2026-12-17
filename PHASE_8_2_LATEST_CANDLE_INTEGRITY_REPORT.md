# PHASE 8.2 LATEST CANDLE INTEGRITY REPORT

## Root Cause (Old Behavior)
`HistoricalBackfillService.load_candles()` ordered rows by `MarketCandle.open_time.asc()` and applied `.limit(limit)`. When more than 120 closed candles existed in storage, `ProspectiveShadowObserver.observe_once()` (calling `load_candles(..., limit=120)`) received the **oldest** 120 candles and evaluated `candles[-1]`, causing stale historical bars to be used as the latest bar.

## Implemented Fix (`services/market_data/backfill.py`)
- Added `HistoricalBackfillService.load_latest_candles(instrument, timeframe, limit=120, security_id=None, canonical_symbol=None)`:
  1. Filters `MarketCandle.closed.is_(True)` (and optional `security_id` / `canonical_symbol`).
  2. Orders by `MarketCandle.open_time.desc()` in SQL and applies `.limit(limit)`.
  3. Reverses the returned rows (`list(reversed(rows))`) so downstream indicators and regime classifiers receive ascending chronological `Candle` objects with UTC-normalized timestamps and preserved `security_id` / `canonical_symbol`.
- Kept `load_candles()` ascending behavior unchanged for existing Phase 4–8 historical callers.
- Updated `ProspectiveShadowObserver.observe_once()`, `GET /api/research/regimes/current`, and `POST /api/research/shadow/record` to use `load_latest_candles()`.

## Automated Test Evidence (`tests/integration/test_phase8_2_integrity_and_scheduling.py`)
- `test_load_latest_candles_returns_latest_closed_window_in_chronological_order`: Seeded 240 closed candles (`0..239`). Verified `load_latest_candles(..., limit=120)` returned indices `120..239` in strictly ascending order, while `load_candles(..., limit=120)` still returned indices `0..119`.
- `test_latest_candle_query_excludes_unclosed_bar`: Seeded 210 bars with bar `209` `closed=False`. Verified `load_latest_candles(..., limit=120)` ended at bar `208` and all returned bars had `closed=True`.
- `test_observer_uses_newest_closed_candle_when_history_exceeds_limit`: Seeded 241 bars (bar `240` unclosed). Verified `observe_once()` recorded `feature_cutoff_at` equal to bar `239` and deduplicated a second call on the same bar.

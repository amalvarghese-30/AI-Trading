# PHASE 8.5.1 MULTI-EXPIRY DIAGNOSTICS REPORT

## Readiness Threshold Isolation (`services/market_data/contract_calendar.py::evaluate_multi_expiry_readiness`)
- Validates `min_bars_per_contract >= 1` and `min_sessions_per_contract >= 1` (`ValueError` otherwise).
- Tracks `real_bar_count` / `real_sessions_ist` separately from `fixture_bar_count` / total `sessions_ist`.
- `READY_FOR_RESEARCH_VALIDATION` requires >= 2 contracts whose **non-fixture** bars alone satisfy both `min_bars_per_contract` and `min_sessions_per_contract` with persisted `ContractRow` metadata.
- Canonical identity conflicts are evaluated across authoritative non-fixture `MarketCandle` rows + `ContractRow` metadata only, so fixture rows cannot poison real-contract identity.

## Stream-Pure Gap, Duplicate & Ordering Semantics
- **Duplicates (`duplicate_candles`):** Counted per `(security_id, data_mode)` stream (matching `uq_candle(security_id, timeframe, open_time, data_mode)`). Equal timestamps in distinct `data_mode` streams are reported separately in `cross_mode_timestamp_overlaps`.
- **Intraday Gaps (`intraday_gap_bars`, `live_intraday_gap_bars`):** Computed per `(security_id, data_mode)` stream so fixture bars cannot close gaps in the `live` stream.
- **Ingestion Ordering (`out_of_order_timestamps`, `ordering_status`):** Because `MarketCandle` has no source ingestion sequence and the query orders by `open_time ASC`, `out_of_order_timestamps` is reported as `None` with `ordering_status = "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"` rather than claiming `0`.

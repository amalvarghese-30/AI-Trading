# Historical Data Quality Report

- **Candle Validation (`services/market_data/backfill.py`)**: Rejects unclosed bars (`closed=False`) and invalid OHLC (`open <= 0`, `close <= 0`, `low <= 0`, `high < low`), incrementing `invalid_records`.
- **Deduplication**: Deterministic `uq_candle` (`security_id, timeframe, open_time, data_mode`) + batch `SELECT` pre-check prevents duplicate inserts (`test_backfill_idempotent_invalid_filter_and_coverage`: `duplicates_detected > 0`, `records_inserted == 0` on repeat).
- **Gap Detection**: Intraday gaps `> 1.5 * timeframe` and `< 10h` are counted in `missing_intervals` without fabricating synthetic bars.

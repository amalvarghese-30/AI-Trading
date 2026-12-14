# Data Quality Report

1. **Market Data Provenance (`mcx.stillworks.in`)**:
   - Futures quotes and 15m candles for `CRUDEOIL` and `CRUDEOILM` are marked `LIVE` during MCX hours (Mon-Fri 09:00-23:55 IST) and `STALE` when market is closed.
   - **Observed Upstream Gap**: Angel One SmartAPI REST candles/quotes return `open_interest: null` on futures. Mitigation: `apps/api/state.py` tracks live options total OI (`total_call_oi + total_put_oi`) delta as an explicit OI fallback for `ag_09`.
   - **Options Chain Fix**: `McxClient.options_chain()` now correctly extracts `chain[].CE` / `chain[].PE`, `underlying.ltp`, and `underlying.dataStatus` (`LIVE`).

2. **Time-Series Integrity**:
   - Feature engineering (`services/feature_engine/indicators.py`) operates strictly on `closed=True` bars sorted chronologically by `time_ms`.
   - Backtester (`services/research/backtester.py`) enforces `execute_next_bar=True` (bar `t` signal executes at bar `t+1` open) and validates `open > 0`, `high >= low`, `close > 0`.

3. **News & Simulation Labeling**:
   - Backtests and Time Machine bootstrap runs explicitly set `is_simulation=True` and `data_quality_status="SIMULATED"`.
   - Unrelated news items (e.g. GDACS wildfire alerts) are tagged `commodities=[]` and excluded from `relevant_only=True` trading context.

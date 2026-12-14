# Backtesting & Research Methodology

## Anti-Leakage & Execution Realism
- **Closed Bars Only**: Signals evaluated at bar `t` execute no earlier than the open/mid of bar `t+1` (next-bar execution). Forming bars (`closed=false`) are excluded.
- **Cost Model**: Every simulated fill deducts configurable spread, slippage (in ticks), brokerage, and exchange/statutory charges. If fees are unconfigured (`fees_configured=false`), results are explicitly flagged as gross/unconfigured-fees.
- **Contract Multipliers & Tick Rounding**: All P&L uses verified `contract_size_barrels` (`100` for `CRUDEOIL`, `10` for `CRUDEOILM`) and rounds limit/stop prices to `tick_size_inr` (`1.0`).
- **Walk-Forward & Purged Validation**: Chronological splits with embargo windows; no random k-fold shuffling on time series.
- **Reproducibility**: Every run records random seed, data hash, strategy version, and cost assumptions. A backtest is never proof of future profitability.

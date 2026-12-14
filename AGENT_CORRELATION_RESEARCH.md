# Agent Correlation Research

- **Implementation**: `services/research/lab.py:run_agent_attribution()` computes pairwise Pearson correlations across all active agents over the historical dataset.
- **Observed Cluster (`CRUDEOIL` 15m)**: `trend_follower`, `rsi_momentum`, `ema_macd_trend`, and `vwap_session` form a correlated trend/momentum cluster (`r = 0.50` to `0.77`), while `mean_reversion` is negatively correlated (`r = -0.38` to `-0.66`).
- **News Agents**: `ag_16` (general), `ag_17` (geopolitical/supply), and `ag_18` (OPEC/inventory/refinery) are now category-scoped so they do not triple-count one headline set.

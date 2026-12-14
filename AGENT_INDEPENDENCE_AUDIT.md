# Agent Independence Audit

## 1. Findings
- **20 Python classes != 20 independent signals**:
  1. **Trend/Momentum Cluster (`r = 0.50` to `0.77`)**: `trend_follower` (`ag_01`), `rsi_momentum` (`ag_06`), `ema_macd_trend` (`ag_07`), and `vwap_session` (`ag_08`) are highly correlated because all four react to recent price slope relative to moving averages/VWAP.
  2. **News Agents (`ag_16`, `ag_17`, `ag_18`)**: Previously triple-counted `news_sentiment_score`. Now `ag_17` is scoped to geopolitical/supply categories (`geo_sentiment_score`) and `ag_18` to OPEC/inventory/refinery categories (`oil_fund_sentiment_score`).
  3. **Constant/Context Agents**: `ml_volatility` (`ag_13`), `macro_fx` (`ag_19`), and `risk_off_veto` (`ag_20`) act as regime/context/veto monitors (`NEUTRAL` or `NO_TRADE` veto) rather than directional alpha generators.
- **Weights Policy**: Existing weights (`DEFAULT_AGENT_WEIGHTS`, with `trend_follower=0.6`, `ema_macd_trend=0.6`) are preserved until a multi-month historical dataset enables out-of-sample incremental attribution.

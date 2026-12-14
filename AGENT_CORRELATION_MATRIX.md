# Agent Correlation Matrix (160 Rolling 15m `CRUDEOIL` Bars)

Measured empirically across bars `40..199` of live `CRUDEOIL` 15m candles (`services/trader_agents/consensus.py`, `services/feature_engine/indicators.py`).
Active directional agents (`std > 0`): `trend_follower`, `mean_reversion`, `breakout`, `candle_pattern`, `volatility_expansion`, `rsi_momentum`, `ema_macd_trend`, `vwap_session`.

| Pair (`|r| >= 0.35`) | Pearson `r` | Relationship |
|---|---:|---|
| `trend_follower` vs `rsi_momentum` | `+0.773` | Strong positive overlap (both track short-term upward drift) |
| `trend_follower` vs `vwap_session` | `+0.653` | Strong positive overlap (price above EMA20 & VWAP) |
| `mean_reversion` vs `rsi_momentum` | `-0.660` | Structural inverse (overbought RSI vs mean-reversion fade) |
| `trend_follower` vs `ema_macd_trend` | `+0.593` | Moving-average trend overlap (`EMA9/20` vs `MACD`) |
| `rsi_momentum` vs `vwap_session` | `+0.592` | Momentum + session VWAP co-movement |
| `rsi_momentum` vs `ema_macd_trend` | `+0.503` | Momentum + MACD histogram overlap |
| `trend_follower` vs `mean_reversion` | `-0.491` | Trend vs counter-trend inverse |
| `mean_reversion` vs `breakout` | `-0.397` | Fade vs expansion inverse |
| `breakout` vs `rsi_momentum` | `+0.395` | Moderate momentum/breakout overlap |
| `mean_reversion` vs `ema_macd_trend` | `-0.384` | Counter-trend vs MACD inverse |
| `breakout` vs `vwap_session` | `+0.379` | Moderate breakout/VWAP overlap |
| `ema_macd_trend` vs `vwap_session` | `+0.365` | Moderate trend/VWAP overlap |

# 20-Agent Performance & Independence Audit Report

## 1. Live Snapshot (`2026-12-14`, `CRUDEOIL@2026-12-18`)
- `ag_01` (`trend_follower`, w=0.6): `NEUTRAL` (`0.0`) — EMAs flat/converging (`ema_9`, `ema_20`, `ema_slope_20`).
- `ag_02` (`mean_reversion`, w=1.0): `NEUTRAL` (`0.0`) — Within normal mean-reversion band (`price_vs_ema20_atr`, `rsi_14`).
- `ag_03` (`breakout`, w=1.1): `NEUTRAL` (`0.0`) — No volume-backed breakout (`ret_5`, `volume_zscore_20`).
- `ag_04` (`candle_pattern`, w=0.8): `NEUTRAL` (`0.0`) — No decisive candle pattern (`ret_1`, `range_pct`).
- `ag_05` (`volatility_expansion`, w=0.9): `NEUTRAL` (`0.0`) — Volatility normal (`vol_ratio_5_20`, `ret_1`).
- `ag_06` (`rsi_momentum`, w=0.9): `NEUTRAL` (`0.0`) — `RSI(14)=44.4` neutral.
- `ag_07` (`ema_macd_trend`, w=0.6): `BEARISH` (`-0.5`) — MACD histogram negative.
- `ag_08` (`vwap_session`, w=1.0): `BEARISH` (`-0.5`) — Price holding below session VWAP.
- `ag_09` (`open_interest`, w=1.1): `NEUTRAL` (`0.0`) — `OI -0.06%` (active via live options OI fallback; `0` abstentions).
- `ag_10` (`order_book_flow`, w=1.0): `NEUTRAL` (`+0.107`) — Balanced 5-level order book.
- `ag_11` (`options_black76`, w=1.0): `BEARISH` (`-0.45`) — `Option PCR=0.66` call-heavy resistance.
- `ag_12` (`ml_direction`, w=0.7): `NEUTRAL` (`0.0`) — `Logistic ML prob_up=0.48` neutral.
- `ag_13` (`ml_volatility`, w=0.5): `NEUTRAL` (`0.0`) — Normal vol regime (`RV20=0.31`).
- `ag_14` (`historical_analogue`, w=0.9): `BEARISH` (`-0.4`) — Historical analogues avg `-0.23%`.
- `ag_15` (`monte_carlo_scenario`, w=0.8): `BEARISH` (`-0.28`) — Time Machine stop-first `64%` vs target `36%`.
- `ag_16` (`news_catalyst`, w=1.0): Scored all relevant events (`news_sentiment_score`).
- `ag_17` (`geopolitical_supply`, w=1.0): Now scoped strictly to `geo_sentiment_score` (`conflict`, `shipping_chokepoint`, `sanctions`, `supply_disruption`, `weather`).
- `ag_18` (`oil_fundamentals`, w=1.0): Now scoped strictly to `oil_fund_sentiment_score` (`opec_policy`, `inventory`, `refinery`, `regulatory`).
- `ag_19` (`macro_fx`, w=0.8): `NEUTRAL` (`0.05`) — Monitoring 10 macro/energy events.
- `ag_20` (`risk_off_veto`, w=1.0): `NEUTRAL` (`0.0`) — Risk-off checks clear.

## 2. Double-Counting Findings & Remediations
- **Finding 1 (News Triple-Counting)**: Previously `ag_16`, `ag_17`, and `ag_18` all called `_eval_news_catalyst` on the same `news_sentiment_score`, tripling one news signal (`+2.4` weight). **Remediated** in `apps/api/state.py` & `services/trader_agents/personas.py` by scoping `ag_17` to `geo_sentiment_score` and `ag_18` to `oil_fund_sentiment_score`.
- **Finding 2 (Trend Correlation)**: `ag_01` (`trend_follower`) and `ag_07` (`ema_macd_trend`) both measure moving-average trend and are down-weighted (`0.6` each) in `services/trader_agents/consensus.py`.
- **Consensus Formula**: `consensus_score = SUM(weight * strength) / SUM(active_weights)` across all 20 agents (including neutrals in denominator), with `min_threshold = 0.05`. Thresholds were not lowered artificially to force `BUY`/`SELL`.

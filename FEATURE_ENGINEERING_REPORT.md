# Feature Engineering Report

- **Module**: `services/feature_engine/indicators.py` (`compute_features`, `feature_version="fe-v1"`).
- **Groups**: Price/momentum (`ret_1`, `ret_5`, `ema_9`, `ema_20`, `ema_slope_20`, `rsi_14`, `macd_hist`), Volatility (`atr_14`, `realized_vol_20`, `vol_ratio_5_20`, `range_pct`), Microstructure (`depth_imbalance`, `spread_ticks`, `volume_zscore_20`), Options (`options_pcr`, `oi_pct_change_5` fallback), News (`news_sentiment_score`, `geo_sentiment_score`, `oil_fund_sentiment_score`), Deterministic Regime (`trending_up`, `trending_down`, `ranging`, `volatile`).
- **Missing Value Policy**: Missing features stay `None` (never fabricated as `0.0`).

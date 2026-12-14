# ML Research Roadmap

## 1. Current State
- Both `15m` (`acc=51.72%`, `roc_auc=0.4649`, `brier=0.2682`) and `1h` (`acc=50.00%`, `roc_auc=0.4444`, `brier=0.2634`) `logreg-wf-v1` models are marked **`NO_DEMONSTRATED_EDGE`**.
- Only `58` out-of-sample samples per timeframe are currently evaluated from a single `200`-bar API window.

## 2. Reproducible Dataset-Building Pipeline
1. **Backfill & Capture**: Paginate `McxClient.history_candles()` over multiple date windows (`start`, `end`) across `15m`, `1h`, and `1d` bars into `market_candles` (Postgres), plus live `TickRecorder` snapshots.
2. **Minimum Sample Target**: Accumulate `>= 2,000` closed `15m` bars (~6+ months) before comparing challenger models.
3. **Chronological Walk-Forward Evaluation**:
   - Expanding/rolling window with embargo (`embargo_bars >= 1`).
   - Evaluate `LogisticDirectionModel` against **LightGBM** and **CatBoost** challengers strictly on **cost-adjusted net PnL** (`mcx-crude-2026-v1`), **Brier score**, **ROC-AUC**, and **Sharpe/drawdown** — never promoting on raw directional accuracy alone.

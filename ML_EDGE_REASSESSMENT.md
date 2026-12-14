# ML Edge Reassessment Report

## 1. Multi-Timeframe Walk-Forward Evaluation (`CRUDEOIL`, `logreg-wf-v1`)
Strict expanding-window chronological walk-forward (`min_train=15`, `step=3`, `58` OOS samples each):
- **15m Timeframe**:
  - Accuracy: `51.72%` (Majority baseline: `50.0%`, Random: `50.0%`)
  - Balanced Accuracy: `51.72%` | Precision: `51.61%` | Recall: `55.17%` | F1: `53.33%`
  - **ROC-AUC**: `0.4649` (below random `0.50`)
  - **Brier Score**: `0.2682` (worse than `0.2500` baseline) | Log Loss: `0.7322`
- **1h Timeframe**:
  - Accuracy: `50.00%` (Majority baseline: `53.45%`, `base_rate=46.55%`)
  - Balanced Accuracy: `48.45%` | Precision: `43.75%` | Recall: `25.93%` | F1: `32.56%`
  - **ROC-AUC**: `0.4444` (below random `0.50`)
  - **Brier Score**: `0.2634` (worse than `0.2488` baseline) | Log Loss: `0.7225`

## 2. Audit Finding & Gate Fix
- Previously, `15m` triggered `EDGE_DEMONSTRATED` solely because `51.72% > 50% + 1%` via an `OR` condition despite `ROC-AUC = 0.4649` and `Brier = 0.2682`.
- **Fixed** in `services/strategies/ml_baseline.py`: `has_edge` now requires `(acc > maj_acc + 0.02) and (brier < baseline_brier - 0.005) and ((roc_auc or 0.0) > 0.52)`.
- Both `15m` and `1h` models are now strictly marked **`NO_DEMONSTRATED_EDGE`**.

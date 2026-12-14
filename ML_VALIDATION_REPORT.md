# ML Validation Report

- **Model**: `LogisticDirectionModel` (`logreg-wf-v1`, L2-regularized gradient-descent logistic classifier in `services/strategies/ml_baseline.py`).
- **Validation Method**: Expanding-window chronological walk-forward (`evaluate_walk_forward(X, y, min_train=15, step=3)`). No random shuffling; features at bar `t` use only closed bars `<= t` and predict `close[t+1] > close[t]`.
- **Live Observed OOS Metrics (`CRUDEOIL` 15m, `2026-12-14`)**:
  - OOS Samples: `58`
  - Walk-forward Accuracy: `46.55%`
  - Majority-Class Baseline Accuracy: `53.45%` (`base_rate = 46.55%` up)
  - Brier Score: `0.2695`
  - Status: **`NO_DEMONSTRATED_EDGE`**
- **Interpretation & Policy**:
  - The model does **not** beat the majority-class / random baseline on 15m MCX Crude Oil bars.
  - It is weighted conservatively (`0.7`) in the 20-agent ensemble and explicitly flagged `NO_DEMONSTRATED_EDGE` on the Quant Lab UI (`App.tsx`) so uncalibrated or weak ML signals are never overstated.

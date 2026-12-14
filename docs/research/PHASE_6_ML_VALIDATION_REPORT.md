# PHASE 6 ML VALIDATION REPORT

**Model:** `logreg-wf-v1` (`services/strategies/ml_baseline.py`)  
**Status:** **`NO_DEMONSTRATED_EDGE`** (preserved)

## 1. Methodological Improvements in Phase 6
- **Out-of-Sample Training-Prevalence Brier Baseline:** `baseline_brier_score` is now computed strictly from each expanding fold's training-set positive-class prevalence (`np.mean(y[:idx])`), eliminating test-set prevalence leakage.
- **95% Wilson Score Confidence Interval:** Added `accuracy_ci_95` to `evaluate_walk_forward()`.

## 2. Live Production Walk-Forward Results (`CRUDEOIL 15m`, `3,625` bars, `1,200` OOS samples)
Executed asynchronously via `POST /api/research/jobs` (`rjob_01M9SY86B6GK2BDVNK7QP0APR1`, `SUCCEEDED` in `20,218ms`):
- `samples`: `1,200`
- `accuracy`: `0.5275` (`95% CI: [0.4992, 0.5556]`)
- `baseline_accuracy` (majority class): `0.5108`
- `balanced_accuracy`: `0.523`
- `precision`: `0.5284`, `recall`: `0.3169`, `f1`: `0.3962`
- `roc_auc`: `0.5239`
- `brier_score`: `0.2503` vs `baseline_brier_score`: `0.2503`
- `log_loss`: `0.6942`
- `model_status`: **`NO_DEMONSTRATED_EDGE`**

Because the 95% confidence interval (`[0.4992, 0.5556]`) spans `0.50` and Brier score (`0.2503`) equals the training-prevalence baseline (`0.2503`), `logreg-wf-v1` remains `NO_DEMONSTRATED_EDGE`.

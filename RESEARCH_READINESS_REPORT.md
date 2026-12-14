# RESEARCH READINESS REPORT — PHASE 5

## 1. Readiness Tiers (`GET /api/research/readiness`)
- `CRUDEOIL 15m`: **3,625 bars / 90.0 calendar days** → `WALK_FORWARD_RESEARCH` (`target_2000_met: true`)
- `CRUDEOILM 15m`: **2,408 bars / 60.0 calendar days** → `WALK_FORWARD_RESEARCH` (`target_2000_met: true`)
- `CRUDEOIL 1h`: **1,235 bars / 119.2 calendar days** → `INITIAL_EXPLORATION`
- `CRUDEOIL 1d`: **258 bars / 361.0 calendar days** → `DATA_ACCUMULATING`

## 2. Expanded Walk-Forward ML Evaluation (`POST /api/ml/evaluate`)
### `CRUDEOIL 15m` (`3,625` total bars, `1,200` OOS samples — up from `158` in Phase 4)
- `model_version`: `logreg-wf-v1`
- `accuracy`: `0.505` (`50.50%`) vs `baseline_accuracy`: `0.52` (`52.00%`)
- `balanced_accuracy`: `0.4953`
- `roc_auc`: `0.5009`
- `brier_score`: `0.2513` vs `baseline_brier_score`: `0.2496`
- `log_loss`: `0.696`
- `confusion_matrix`: `{"tp": 146, "fp": 164, "tn": 460, "fn": 430}`
- `model_status`: **`NO_DEMONSTRATED_EDGE`**

### `CRUDEOIL 1h` (`1,235` total bars, `403` OOS samples)
- `model_version`: `logreg-wf-v1`
- `accuracy`: `0.5211` (`52.11%`) vs `baseline_accuracy`: `0.5434` (`54.34%`)
- `balanced_accuracy`: `0.4916`
- `roc_auc`: `0.5592`
- `brier_score`: `0.2457` vs `baseline_brier_score`: `0.2481`
- `log_loss`: `0.6842`
- `confusion_matrix`: `{"tp": 182, "fp": 156, "tn": 28, "fn": 37}`
- `model_status`: **`NO_DEMONSTRATED_EDGE`**

## 3. Scientific Conclusion
Expanding out-of-sample evaluation from `158` to `1,200` 15m observations confirmed that the baseline logistic regression model (`logreg-wf-v1`) does **not** outperform the majority-class baseline (`50.5%` vs `52.0%`, `ROC-AUC 0.5009`). Retaining `NO_DEMONSTRATED_EDGE` is strictly justified.

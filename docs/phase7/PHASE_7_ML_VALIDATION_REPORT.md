# PHASE 7 ML VALIDATION REPORT

**Job:** `ml_dependence_evaluation` (`SUCCEEDED` in `43,422ms` on `CRUDEOIL 15m`, `3,625` bars)  
**Model Status:** **`NO_DEMONSTRATED_EDGE`** (`promotion_decision: RESEARCH_ONLY_NO_PROMOTION`)

## 1. Baseline (`logreg-wf-v1`, `1,200` OOS Samples)
- **Accuracy:** `0.5275` vs **Majority-Class Baseline:** `0.5108`
- **95% Wilson CI:** `[0.4992, 0.5556]`
- **95% Moving-Block Bootstrap CI (`block_size = 12`):** `[0.5017, 0.5575]`
- **Block-Bootstrap p-value vs Baseline:** `0.095` (not statistically significant at $\alpha = 0.05$)
- **ROC-AUC:** `0.5239`
- **Brier Score:** `0.2503` vs **Training-Prevalence Baseline Brier:** `0.2503`
- **Log Loss:** `0.6942`

## 2. Challenger (`logreg-l2-5.0-challenger`)
Evaluated on identical expanding chronological folds with per-regime breakdown; remains `NO_DEMONSTRATED_EDGE` and `RESEARCH_ONLY_NO_PROMOTION`.

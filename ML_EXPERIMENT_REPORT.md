# ML Experiment Report (`logreg-wf-v1`)

Measured live via `POST /api/ml/evaluate` on the `499`-bar `CRUDEOIL` `15m` historical dataset (`158` expanding-window OOS samples):
- **Model Status**: **`NO_DEMONSTRATED_EDGE`**
- **Accuracy**: `54.43%`
- **ROC-AUC**: `0.4925` (below `0.50` random)
- **Brier Score**: `0.2537` (worse than `0.25` uniform baseline)
- **Conclusion**: Even with `499` bars (`158` OOS samples), `LogisticDirectionModel` fails the ROC-AUC (`> 0.52`) and Brier improvement gates and remains `NO_DEMONSTRATED_EDGE`. LightGBM/CatBoost challenger comparisons remain gated until `>= 2,000` `15m` bars are collected.

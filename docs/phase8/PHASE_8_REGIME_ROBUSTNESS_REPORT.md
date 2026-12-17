# PHASE 8 REGIME ROBUSTNESS REPORT

- **Method:** `causal-regime-v1` (strictly trailing features, 3-bar hysteresis, `UNKNOWN_OR_INSUFFICIENT_DATA` below 30 bars).
- **Robustness Metrics (`run_regime_robustness_study`, job type `regime_robustness_evaluation`):** Computes `flicker_rate`, `unknown_coverage_pct`, and chronological split-half regime distribution drift.
- **Local Verification:** `test_gate4_5_7_hypotheses_holm_and_ml_sensitivity` (`PASSED`).
- **Status:** `EXPLORATORY_ONLY` (single-expiry dataset).

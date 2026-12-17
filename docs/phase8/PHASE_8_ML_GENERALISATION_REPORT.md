# PHASE 8 ML GENERALISATION REPORT

- **Model Status:** **`NO_DEMONSTRATED_EDGE`** (`RESEARCH_ONLY_NO_PROMOTION`)
- **Block-Size Sensitivity (`run_ml_generalisation_study`, job type `ml_generalisation_evaluation`):** Evaluates moving-block bootstrap 95% CIs across block lengths `6`, `12`, and `24` (`500` replications locally, deterministic `seed=42`) alongside training-prevalence Brier baseline.
- **Governance:** No automatic champion promotion. OI-dependent features remain excluded/null-preserved because futures OI is `null` in all `3,625` `CRUDEOIL 15m` bars.
- **Local Verification:** `test_gate4_5_7_hypotheses_holm_and_ml_sensitivity` (`PASSED`).

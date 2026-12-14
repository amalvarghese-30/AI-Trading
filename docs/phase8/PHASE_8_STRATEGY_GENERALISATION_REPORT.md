# PHASE 8 STRATEGY GENERALISATION REPORT

- **Hypothesis Registry (`hypothesis_registry`):** Pre-registers `family`, `strategy_id`, `primary_metric`, `cost_schedule_version`, and `config_hash` before evaluation (`POST /api/research/hypotheses`).
- **Multiple-Testing Control:** Implemented `holm_bonferroni_adjust()` in `services/research/phase8_prospective.py`.
- **Generalisation Status:** `UNSEEN_EXPIRY_VALIDATION_PENDING` / `BLOCKED_BY_DATA_AVAILABILITY` because only 1 active expiry exists in production (`CRUDEOIL@2026-12-18:576264`).
- **Local Verification:** `test_gate4_5_7_hypotheses_holm_and_ml_sensitivity` (`PASSED`).

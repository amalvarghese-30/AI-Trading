# PHASE 8 RUNBOOK

- **Branch:** `phase-8/prospective-multiexpiry-validation` (draft PR to `phase-7/regime-intelligence-validation`; `main` untouched).
- **New Endpoints:**
  - `GET /api/research/contracts`
  - `GET /api/research/datasets/coverage`
  - `POST /api/research/hypotheses`, `GET /api/research/hypotheses`
  - `GET /api/research/shadow/readiness`
- **New Async Job Types (`POST /api/research/jobs`):** `continuous_series_build`, `strategy_generalisation_evaluation`, `regime_robustness_evaluation`, `ml_generalisation_evaluation`.
- **Migration:** `4c8f1b3d9e02 -> 5d9e2c4a1f03` (additive; downgrade `alembic downgrade 4c8f1b3d9e02`).

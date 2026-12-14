# PHASE 8 CHANGELOG

- `packages/db/models.py` & `infra/migrations/versions/5d9e2c4a1f03_phase8_hypotheses_and_shadow_keys.py`: Added `HypothesisRegistryRow` (`hypothesis_registry`) and idempotency/overlap columns (`decision_key`, `security_id`, `overlap_group_id`) on `shadow_decisions`.
- `services/market_data/contract_calendar.py`: Added `multi_expiry_readiness_report()` and calendar-roll `build_continuous_series()` (`cal-roll-3d-v1`).
- `services/research/phase8_prospective.py`: Added `record_idempotent_shadow_decision()`, `shadow_readiness_summary()`, `register_hypothesis()`, `list_hypotheses()`, `holm_bonferroni_adjust()`, `run_strategy_generalisation()`, `run_regime_robustness_study()`, and `run_ml_generalisation_study()`.
- `services/research/jobs.py` & `apps/api/main.py`: Added Phase 8 async job types and `/api/research/contracts`, `/api/research/datasets/coverage`, `/api/research/hypotheses`, `/api/research/shadow/readiness`.
- `apps/dashboard/src/App.tsx`: Updated Shadow Ledger card with `readiness_status`, non-overlapping outcome count, and IST session count.
- `tests/integration/test_phase8_prospective_and_multiexpiry.py`: Added 4 Phase 8 tests (`42/42` total passing).

# PHASE 7 CHANGELOG

- `services/market_data/contract_calendar.py`: Canonical contract specs (`mcx-contract-spec-v1`), `Asia/Kolkata` MCX calendar (`mcx-cal-2026-v1`), and immutable `build_dataset_manifest()`.
- `services/research/regime.py`: Strictly causal trailing-feature market-regime classifier (`causal-regime-v1`) with hysteresis and transition analytics.
- `services/research/phase7_validation.py`: Chronological 60/20/20 purged splits, cost-stress sensitivity (`1.0x`/`1.5x`/`2.0x`), agent independence & high-correlation pairs, ML challenger vs baseline with moving-block bootstrap CI, and shadow decision/outcome ledger.
- `packages/db/models.py` & `infra/migrations/versions/4c8f1b3d9e02_phase7_shadow_decisions.py`: Added `shadow_decisions` table (`4c8f1b3d9e02`).
- `services/research/jobs.py` & `apps/api/main.py`: Added 5 Phase 7 async job types and `/api/research/datasets/.../manifest`, `/api/research/regimes/current`, `/api/research/shadow/{status,record}`.
- `apps/dashboard/src/App.tsx`: Added Causal Regime, Dataset Manifest, Shadow Ledger cards, and **Queue Phase 7 Validation** button.
- `tests/integration/test_phase7_regime_and_validation.py`: Added 4 Gate 1–7 integration tests (`38/38` total passing).

# PHASE 7 RUNBOOK

## 1. Branch & Deployment Provenance
- Active Phase 7 branch: `phase-7/regime-intelligence-validation`.
- Verify API/worker SHA match: `curl -s https://ai-trading.stillworks.in/api/health` and `/api/system/operations`.

## 2. Phase 7 Research Operations
- **Dataset Manifest:** `GET /api/research/datasets/{instrument}/{timeframe}/manifest`
- **Current Causal Regime:** `GET /api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m`
- **Enqueue Async Validation:** `POST /api/research/jobs` with `job_type` in `regime_analysis`, `regime_strategy_evaluation`, `agent_independence_analysis`, `ml_dependence_evaluation`, `shadow_outcome_reconciliation`.
- **Shadow Ledger:** `GET /api/research/shadow/status`, `POST /api/research/shadow/record`.

## 3. Rollback
- Stop worker only: `cd /opt/stillworks-ai-trading && docker compose -p stillworks-trading stop worker`
- Downgrade Phase 7 migration only if needed: `docker exec stillworks-trading-api-1 alembic downgrade 3b7e9a2c4f01`
- Restore pre-Phase 7 PostgreSQL backup if required: `/tmp/stillworks_pre_phase7_20261214.sql` (`2.5M`).

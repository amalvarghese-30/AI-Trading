# Data Lineage & Snapshot Consistency Audit

## 1. Issue Identified in Third Audit
- Previously, `apps/api/state.py` generated `market_snapshot_id = new_id("msnap")` and `news_snapshot_id = new_id("nsnap")`, **but** passed `market_snapshot_id=quote.provenance.provider` (`"mcx-live"`) into `AgentRunContext` and `build_decision_packet()`, and omitted `news_snapshot_id` and `result_id` from `DecisionPacket` and `scan_meta`.

## 2. Code-Level Corrections
- `packages/schemas/decision.py`: Added `news_snapshot_id: str | None = None` to `DecisionPacket`.
- `services/orchestration/orchestrator.py`: Updated `build_decision_packet()` to accept and propagate both `market_snapshot_id` (`msnap_...`) and `news_snapshot_id` (`nsnap_...`).
- `apps/api/state.py`: Passed the generated `msnap_...` into `AgentRunContext`, `DecisionPacket`, and `RiskContext`; added `result_id = new_id("res")` to `scan_meta`; persisted `JobRun`, `DecisionPacketRow`, `LLMDecisionRow`, `RiskDecisionRow`, and `OrderRow` via `packages/db/repository.py` (`AuditRepository`).

## 3. Verification
- Regression test `test_21_lineage_cost_equivalence_and_db_restart_persistence` (`tests/integration/test_production_audit_acceptance.py`) verifies:
  - `run_id`, `market_snapshot_id` (`msnap_...`), `news_snapshot_id` (`nsnap_...`), `result_id` (`res_...`), `agent_run_ids`, `llm_request_id`, `decision_id` are unique per scan.
  - `DecisionPacket` references the exact `msnap_...` and `nsnap_...` consumed by the 20 agents.
  - Persisted state survives backend restart.

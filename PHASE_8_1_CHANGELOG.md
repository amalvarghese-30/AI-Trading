# PHASE 8.1 CHANGELOG

**Branch:** `phase-8/prospective-multiexpiry-validation`  
**Scope:** CI hermeticity, shadow outcome overlap accounting, contract identity validation, and owner-controlled prospective shadow observer.  
**Safety Invariants Preserved:** `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`. No production deployment or Phase 8 migration applied to production.

## Summary of Changes

1. **Hermetic Test Settings (`tests/integration/test_production_audit_acceptance.py`)**
   - Updated `_test_settings()` to pass `_env_file=None` and explicitly set `risk_max_risk_per_trade_inr=1000.0`, `risk_max_daily_loss_inr=1000.0`, `risk_max_open_positions=2`, and `risk_max_lots_per_order=1`.
   - Updated Scenario 17 (`test_16_17_18_19_20_sizing_llm_timeout_kill_switch_and_traceability`) to pass `llm_provider="deepseek"` explicitly when constructing `_test_settings(llm_enabled=True, ...)` so tests no longer depend on `.env`.
   - Preserved `RiskPolicy.is_fully_configured()` fail-closed behavior in production.

2. **Shadow Outcome Overlap Accounting & Contract Validation (`services/research/phase8_prospective.py`)**
   - Added `_resolve_verified_security_id()` to validate `security_id` against stored `MarketCandleRow` or `ContractRow` metadata before recording shadow decisions (`require_verified_contract=True` by default).
   - Updated `record_idempotent_shadow_decision()` to derive `overlap_group_id` from `(instrument, security_id, strategy_id, timeframe, policy_version, horizon_bucket)` rather than the single-decision hash.
   - Updated `shadow_readiness_summary()` to apply deterministic greedy non-overlapping selection per `(instrument, security_id, timeframe)` respecting `outcome_horizon_bars` and `outcome_at`, while preserving all raw and `ABSTAINED` decisions and reporting both `distinct_sessions_ist` and `sessions_with_reconciled_outcomes`.
   - Retained `min_sessions=60` and `min_non_overlapping_outcomes=100` readiness thresholds.

3. **Prospective Shadow Observer (`packages/common/settings.py`, `services/research/phase8_prospective.py`, `apps/api/state.py`, `apps/api/main.py`)**
   - Added `shadow_observer_enabled: bool = False` (disabled by default) and `shadow_observer_interval_seconds: int = 900` (bounds `60..3600`).
   - Added `ProspectiveShadowObserver` (`start()`, `stop()`, `status()`, `observe_once()`) using deterministic regime + EMA/slope rules and `record_idempotent_shadow_decision()`, never invoking `PaperBroker` or live broker adapters.
   - Wired `shadow_observer` into `AppContainer`, `_auto_loop()`, `GET /api/system/operations`, `POST /api/research/shadow/record` (`422` on unverified `security_id`), and owner-gated endpoints `GET /api/research/shadow/observer/status`, `POST /api/research/shadow/observer/start`, and `POST /api/research/shadow/observer/stop`.

4. **Tests (`tests/integration/test_phase8_prospective_and_multiexpiry.py`)**
   - Seeded contract candles in `test_gate3_idempotent_shadow_and_readiness` for contract validation.
   - Added `test_phase8_1_shadow_overlap_and_contract_validation` and `test_phase8_1_prospective_shadow_observer`.

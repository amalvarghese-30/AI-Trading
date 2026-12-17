# PHASE 8.1 CI FAILURE ANALYSIS

## Observed CI Failure
GitHub Actions reported **41 passed, 1 failed**, failing on:
`tests/integration/test_production_audit_acceptance.py::test_16_17_18_19_20_sizing_llm_timeout_kill_switch_and_traceability`

Locally, the test previously passed (`42 passed`).

## Root Cause
1. `packages/schemas/risk.py` implements fail-closed validation in `RiskPolicy.is_fully_configured()`, requiring `capital_inr`, `max_risk_per_trade_inr`, `max_daily_loss_inr`, `max_lots_per_order`, and `max_open_positions` to be explicitly configured (no silent defaults).
2. `tests/integration/test_production_audit_acceptance.py::_test_settings()` constructed `Settings(...)` without `_env_file=None` and without setting `risk_max_risk_per_trade_inr`, `risk_max_daily_loss_inr`, `risk_max_open_positions`, or `risk_max_lots_per_order`.
3. On local developer machines where `.env` was present, Pydantic Settings loaded those four risk fields (and `llm_provider`) from `.env`, allowing `RiskPolicy.is_fully_configured()` to return `True`.
4. In GitHub Actions, `.env` is absent, so those fields remained `None`, causing `RiskEngine.evaluate()` to fail closed with `BLOCK` instead of `PASS`.

## Remediation
- Updated `_test_settings()` in `tests/integration/test_production_audit_acceptance.py` to set `_env_file=None` (hermetic against any local `.env`) and explicitly provide test-only risk limits:
  - `risk_max_risk_per_trade_inr=1000.0`
  - `risk_max_daily_loss_inr=1000.0`
  - `risk_max_open_positions=2`
  - `risk_max_lots_per_order=1`
- Updated the Scenario 17 `ResearchOrchestrator(_test_settings(llm_enabled=True, ...))` call in the same test to pass `llm_provider="deepseek"` explicitly, since `_env_file=None` also surfaced the implicit `.env` dependency for `LLM_PROVIDER`.
- Production `RiskPolicy.is_fully_configured()` and production risk settings were left untouched.

## Verification
Re-running `.\.venv\Scripts\pytest.exe -v` with `_env_file=None` active passed all tests in `tests/integration/test_production_audit_acceptance.py` (7/7) and the full suite (44/44).

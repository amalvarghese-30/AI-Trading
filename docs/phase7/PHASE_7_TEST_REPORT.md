# PHASE 7 TEST REPORT

## 1. Automated Python Test Suite (`.\.venv\Scripts\pytest.exe -v`)
- **Result:** **38 passed, 0 failed** in `9.45s`
- **New Phase 7 Tests (`tests/integration/test_phase7_regime_and_validation.py`):**
  1. `test_gate1_contract_calendar_and_manifest` — `PASSED`
  2. `test_gate2_causal_regime_has_zero_future_leakage` — `PASSED`
  3. `test_gate3_4_5_validation_attribution_and_ml` — `PASSED`
  4. `test_gate6_shadow_ledger_and_gate7_api` — `PASSED`

## 2. Frontend Build (`cd apps/dashboard; npm run build`)
- `tsc -b && vite build`: `PASSED` (`38 modules transformed`, `0` TypeScript errors, `dist/assets/index-BguFq9xS.js 453.85 kB`).

## 3. Live Production Smoke Tests (`https://ai-trading.stillworks.in`, `eced158`)
- `regime_analysis` (`rjob_01M9T0PC82HFFBDPA0NE7S8TRN`): `SUCCEEDED` (`9,262ms`)
- `regime_strategy_evaluation` (`rjob_01M9T0PRT390VKYRNK8KJD5QW4`): `SUCCEEDED` (`114,335ms`)
- `agent_independence_analysis` (`rjob_01M9T0TBPBDF76YY3KE138QXXT`): `SUCCEEDED` (`2,742ms`)
- `ml_dependence_evaluation` (`rjob_01M9T0TGS1SDBFZH3Z0GPE23VW`): `SUCCEEDED` (`43,422ms`)
- `POST /api/research/shadow/record` (`shd_01M9T0PBFPC6XVGN3SHDKT2XCG`): `200 OK`

# Phase 4 Test Report

- **Automated Suite (`.\.venv\Scripts\pytest.exe -v`)**: **`24 passed, 0 failed`** (`4.37s`):
  - `tests/integration/test_phase4_historical_lab.py` (3 passed: backfill idempotency/coverage/jobs, strict chronological features/dataset versioning/20-agent attribution/strategy comparison, options snapshot/news reaction/recorder controls)
  - `tests/integration/test_production_audit_acceptance.py` (7 passed)
  - `tests/contract/test_mcx_contract.py` (2 passed)
  - `tests/replay/test_backtest_and_news.py` (2 passed)
  - `tests/security/test_security_and_api.py` (2 passed)
  - `tests/unit/test_agents_orchestrator_risk_paper.py` (4 passed)
  - `tests/unit/test_quant_and_features.py` (4 passed)
- **Live Production Verification (`https://ai-trading.stillworks.in`)**: Verified `HOME=200`, `15m`/`1h`/`1d` backfills (`499` bars each), `dataset`, `attribution` (`attr_01M9SSAAGYDWB39RKFZPFF8QYR`), `strategies/compare` (`8` strategies), `ml/evaluate` (`NO_DEMONSTRATED_EDGE`), `options/snapshot` (`osnap_01M9SSAM547Z0ZHC32HFCZA03V`).

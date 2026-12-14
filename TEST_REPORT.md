# Test & Verification Report

## 1. Automated Test Suite (`.\.venv\Scripts\pytest.exe -v`)
- **Result**: **`20 passed, 0 failed`** (`2.86s`)
- **Suites**:
  - `tests/contract/test_mcx_contract.py` (2 passed)
  - `tests/integration/test_production_audit_acceptance.py` (6 test functions covering all 20 mandatory acceptance scenarios, all passed)
  - `tests/replay/test_backtest_and_news.py` (2 passed)
  - `tests/security/test_security_and_api.py` (2 passed)
  - `tests/unit/test_agents_orchestrator_risk_paper.py` (4 passed)
  - `tests/unit/test_quant_and_features.py` (4 passed)

## 2. Live Production Verification (`https://ai-trading.stillworks.in`)
- `GET /api/market/options/CRUDEOIL`: **`200`** — `50` live CE/PE option legs, `data_status="LIVE"`, `underlying_ltp=7164.0`.
- `POST /api/research/run?symbol=CRUDEOIL`: **`200`** — `scan.run_id="run_01M9SQH7D5TPTCQATCCJZ7S58S"`, `decision="NO_TRADE"`, `risk_status="NOT_EVALUATED"`, `abstained_count=0`, `consensus_score=0.032`.
- `POST /api/quant/backtest?symbol=CRUDEOIL`: **`200`** — `trade_count=96`, `cost_model_configured=True`, `diagnostics={'total_bars': 200, 'valid_bars': 199, 'signals_generated': 195, 'signals_passing_filters': 195, 'eligible_trades': 194, 'simulated_entries': 96, 'completed_trades': 96, 'rejected_trades': 0, 'rejection_reasons': []}`.
- `GET /api/results/summary`: **`200`** — `ml_calibration` active (`accuracy=0.5172`, `brier_score=0.2682`, `roc_auc=0.4649`).
- `TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false` verified unchanged.

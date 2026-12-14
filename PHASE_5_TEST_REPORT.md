# PHASE 5 TEST REPORT

**Test Runner:** `.venv\Scripts\pytest.exe -v`  
**Result:** **29 passed, 0 failed** in `5.77s`

## 1. Suite Breakdown
| Test File | Passed | Coverage |
|-----------|-------:|----------|
| `tests/contract/test_mcx_contract.py` | 2 | MCX REST/WS contract normalization |
| `tests/integration/test_phase4_historical_lab.py` | 3 | Phase 4 features, dataset versioning, attribution, strategy compare, options snapshot, news reaction |
| `tests/integration/test_phase5_data_expansion.py` | 5 | `McxClient` `from`/`to`/`useCache=false`, multi-window backfill `PARTIAL` + future-bar rejection + `cancel_job`, `TickRecorder` disk quota auto-pause & rotation, `OptionsSnapshotCollector` duplicate guard & daily report, all Phase 5 API routes |
| `tests/integration/test_production_audit_acceptance.py` | 7 | End-to-end production audit acceptance suite |
| `tests/replay/test_backtest_and_news.py` | 2 | Next-bar backtester & news deduplication |
| `tests/security/test_security_and_api.py` | 2 | Auth, SSRF, prompt-injection & live-broker isolation |
| `tests/unit/test_agents_orchestrator_risk_paper.py` | 4 | 20 agents, consensus, risk gate, paper broker |
| `tests/unit/test_quant_and_features.py` | 4 | Indicators, Black-76, ML walk-forward |

## 2. Frontend Build Verification
- `apps/dashboard`: `tsc -b && vite build` passed (`38 modules transformed`, `0` TypeScript errors, built in `3.08s` locally and rebuilt cleanly in Docker on `my-vps`).

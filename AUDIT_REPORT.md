# StillWorks AI Trading — Full Repository & Production Audit Report

## 1. Architecture & Stack
- **Frontend (`apps/dashboard`)**: React 18 + Vite + TypeScript + Tailwind CSS + `lightweight-charts`, served via Nginx (`infra/docker/nginx.conf`), 5 views (`terminal`, `options`, `agents`, `risk`, `quant`).
- **Backend (`apps/api`)**: FastAPI (`apps/api/main.py`, `apps/api/state.py`), role-based cookie/PIN auth (`owner`, `researcher`, `viewer`), Pydantic v2 strict schemas (`packages/schemas/`).
- **Database (`packages/db`)**: SQLAlchemy 2.0 + Alembic migrations (`infra/migrations/`), Postgres 16 + Redis 7 in production (`docker-compose.yml`), SQLite throwaway DB in tests.
- **Market Data (`packages/integrations/mcx/`)**: `McxClient` REST adapter to `https://mcx.stillworks.in` (Angel One SmartAPI), WebSocket client (`ws_client.py`), fixture & synthetic adapters.
- **20 Agents (`services/trader_agents/`)**: 20 deterministic Python personas (`personas.py`) + weighted `AgentRunManager` (`consensus.py`).
- **LLM Explainer/Veto (`services/orchestration/`)**: `OpenAICompatibleLLMAdapter` supporting DeepSeek (`deepseek-chat`), NVIDIA NIM, and Ollama via `ResearchOrchestrator`.
- **News Intelligence (`services/news_intelligence/`)**: SSRF-safe fetcher (`url_safety.py`), RSS/Atom poller (`sources.py`), archive & deduplication (`pipeline.py`).
- **Quant Lab & ML (`services/research/`, `services/strategies/`)**: Next-bar event backtester (`backtester.py`), block-bootstrap Time Machine (`simulation.py`), Black-76 (`black76.py`), logistic walk-forward baseline (`ml_baseline.py`).
- **Risk & Paper Execution (`services/risk_engine/`, `services/execution/`)**: 4-rule capital shield (`engine.py`), simulated `PaperBroker` + `ResultLedger` (`services/results/ledger.py`). Live broker execution (`live_trading_enabled=false`, `trading_mode=PAPER`) is disabled.

## 2. Findings Summary (Pre-Repair)
- **Broken Functionality**:
  1. `McxClient.options_chain()` parsed `raw.get("legs")` instead of upstream `raw.get("chain")` (`CE`/`PE` nested dicts), causing an empty options table (`legs=[]`, `data_status="UNAVAILABLE"`) even when live contracts existed.
  2. `run_research_cycle()` ran a dummy `BUY` risk gate even on `NO_TRADE`, producing the misleading `AI Flow complete: Decision = NO_TRADE | Risk = PASS` banner without unique `run_id` / `risk_status=NOT_EVALUATED`.
  3. `place_paper_order()` bypassed `RiskEngine.evaluate()` and did not record `RiskDecision` entries in `latest_risk_decisions`.
- **Model & Data-Flow Problems**:
  4. `ag_09` (`open_interest`) abstained because upstream MCX futures candles/quotes return `open_interest: null`.
  5. `consensus.py` divided by all 20 agents even though 6 context/veto agents always returned `NEUTRAL`, and `trend_follower` + `ema_macd_trend` double-counted moving-average trend.
  6. `ml_baseline.py` lacked out-of-sample classification metrics (`roc_auc`, `log_loss`, `confusion_matrix`, `calibration_curve`) and baseline comparison (`NO_DEMONSTRATED_EDGE`).
  7. `backtester.py` reported `net_pnl_inr` even when `costs.configured=False`, lacked a diagnostic funnel, and `/api/quant/backtest` ran without an MCX cost schedule.
  8. `NewsArchive` lacked semantic deduplication and `commodities` relevance filtering, allowing GDACS wildfire alerts to appear in trading context.
- **Security**:
  - Cookie auth, SSRF guard (`url_safety.py`), prompt-injection sanitization (`sanitize_untrusted_text`), and live-broker disablement (`live_trading_enabled=false`) are enforced.

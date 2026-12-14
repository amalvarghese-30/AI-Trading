# API Contract Report

All endpoints live under `apps/api/main.py` and use strict Pydantic v2 schemas (`packages/schemas/`).

- `GET /api/health` -> `200`: `{"status": "ok", "trading_mode": "PAPER", "live_trading_enabled": false, "market_data_mode": ...}`
- `POST /api/auth/login` -> `200`: Sets `HttpOnly` session cookie for `owner`, `researcher`, or `viewer`.
- `GET /api/market/overview?symbol=CRUDEOIL` -> `200`: Active contract metadata + live quote + `market_data_mode`.
- `GET /api/market/candles/{symbol}?timeframe=15m&limit=100` -> `200`: Closed & live OHLCV candles from `McxClient`.
- `GET /api/market/options/{root}` -> `200`: `OptionChain` with `expiry`, `atm_strike`, `pcr`, `total_call_oi`, `total_put_oi`, `underlying_ltp`, `data_status`, and populated `legs` (`CE`/`PE` strikes, LTP, Bid/Ask, IV, Delta, Gamma, Theta, Vega, OI).
- `GET /api/news/events` -> `200`: Point-in-time `NewsEvent` list with `verification_status`, `independent_source_count`, `commodities`, `evidence` URLs.
- `POST /api/news/poll` -> `200`: Polls enabled RSS/Atom feeds (`EIA`, `EIA Press`, `OilPrice`, `Rigzone`, `CNBC Energy`, `FXStreet`, `GDACS`).
- `POST /api/research/run?symbol=CRUDEOIL` -> `200`: Returns `scan` (`run_id`, `started_at`, `completed_at`, `execution_status`, `market_snapshot_id`, `news_snapshot_id`, `agent_run_ids`, `llm_request_id`, `llm_status`, `risk_evaluation_id`, `risk_status`, `decision_id`), `ensemble`, `decision`, `orchestration`, `risk` (`null` when `NO_TRADE`), `risk_status` (`NOT_EVALUATED` / `PASS` / `BLOCK`), `auto_paper_order`.
- `GET /api/agents/status` -> `200`: 20 `PersonaSpec` definitions, `latest_outputs`, `latest_ensemble` (including weighted scores, counts, and `min_threshold`).
- `GET /api/decisions/latest` -> `200`: Latest `scan`, `packet`, `decision`, `orchestration`.
- `POST /api/quant/backtest?symbol=CRUDEOIL&use_cost_model=true` -> `200`: `backtest` (with `diagnostics` funnel and `cost_schedule_version`), `candle_setups`, `simulation`, `time_machine_assumptions`.
- `GET /api/results/summary` -> `200`: `metrics`, `attribution`, `trades`, `daily_report`, `ml_calibration`.
- `GET /api/risk/status` & `POST /api/risk/kill-switch` -> `200`: Capital split (`₹50,000` active / `₹50,000` backup), `₹1,000` max daily loss, 1:3 min R:R, `decisions` ledger.
- `GET /api/execution/state` & `POST /api/execution/paper-order` -> `200` (or `422` on risk block / kill switch): Paper-only order execution linked to `risk_decision_id`.

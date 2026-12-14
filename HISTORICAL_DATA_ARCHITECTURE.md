# Historical Data Architecture (Phase 4)

- **Database**: PostgreSQL 16 (`stillworks-trading-postgres-1`) managed by SQLAlchemy 2.0 (`packages/db/models.py`) and Alembic (`2a1c4f9d8b10_phase4_historical_lab.py`).
- **Core Tables**:
  - Market Data: `market_candles` (`uq_candle` on `security_id, timeframe, open_time, data_mode`), `data_collection_jobs`, `options_chain_snapshots`, `market_ticks_captured`.
  - News Intelligence: `news_documents`, `news_events`, `news_evidence`, `news_market_reactions`.
  - Research & Agents: `dataset_versions`, `feature_snapshots`, `agent_attribution_runs`, `model_registry`, `backtest_runs`, `simulation_runs`.
  - Audit & Results: `job_runs`, `decision_packets`, `llm_decisions`, `risk_decisions`, `orders`, `fills`.
- **Services**: `HistoricalBackfillService` (`services/market_data/backfill.py`), `TickRecorder` (`services/market_data/tick_recorder.py`), `services/research/lab.py`, `AuditRepository` (`packages/db/repository.py`).

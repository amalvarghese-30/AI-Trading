# Phase 4 Implementation Changelog

- **Database & Migration**: Added `DataCollectionJobRow`, `OptionsChainSnapshotRow`, `DatasetVersionRow`, `AgentAttributionRunRow`, `NewsMarketReactionRow` in `packages/db/models.py` and Alembic revision `2a1c4f9d8b10_phase4_historical_lab.py`.
- **Backfill & Recorder**: Added `HistoricalBackfillService` (`services/market_data/backfill.py`) and enhanced `TickRecorder` (`services/market_data/tick_recorder.py`) with runtime enable/disable and disk/disconnect metrics.
- **Research Lab Services**: Added `services/research/lab.py` (versioned datasets, 20-agent attribution & LOO, strategy comparison under `mcx-crude-2026-v1`, options snapshot persistence, news event-study reactions).
- **API & UI**: Added 13 Phase 4 endpoints in `apps/api/main.py` and the **Research Lab** view (`view === "research_lab"`) in `apps/dashboard/src/App.tsx`.

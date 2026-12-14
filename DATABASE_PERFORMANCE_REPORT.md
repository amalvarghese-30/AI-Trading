# Database Performance Report

- **VPS Hardware (`my-vps`)**: 2 vCPUs, 7.8 GiB RAM (`2.3 GiB` available), 99 GiB disk (`16 GiB` available).
- **Batch Upsert (`services/market_data/backfill.py:_upsert_batch`)**: Pre-fetches existing timestamps in one `SELECT ... WHERE open_time IN (...)` query per 500-bar window and bulk-inserts new `MarketCandle` rows in a single transaction, avoiding N+1 queries.
- **Indexes**: `ix_candles_lookup` (`canonical_symbol, timeframe, open_time`), `ix_dcj_inst_tf`, `ix_opt_snap_root_time`, `ix_nmr_event_horizon`.
- **Live Migration**: `alembic upgrade head` (`1e0eef8b37e8 -> 2a1c4f9d8b10`) applied cleanly after `pg_dump` backup (`/tmp/stillworks_pre_phase4.sql`, `215K`).

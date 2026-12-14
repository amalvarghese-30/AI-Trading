# Point-in-Time Validation Report

1. **Features (`services/feature_engine/indicators.py`)**: Verified in `test_chronological_features_dataset_attribution_and_strategy_compare`: mutating bar `60` (`close=9999.0`) produces identical `compute_features(bars[:50])` values at bar `49`.
2. **News (`services/news_intelligence/pipeline.py`)**: `retrieve_point_in_time(as_of=T)` strictly enforces `ingested_at <= T` and `first_report_at <= T`.
3. **Backtesting (`services/research/backtester.py`)**: `execute_next_bar=True` ensures bar `t` signals execute at bar `t+1` open.
4. **Lineage**: `market_snapshot_id` (`msnap_...`) and `news_snapshot_id` (`nsnap_...`) propagate from scan -> agents -> `DecisionPacket` -> `AuditRepository`.

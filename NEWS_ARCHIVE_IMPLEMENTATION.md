# News Archive Implementation

- **Pipeline**: `services/news_intelligence/sources.py`, `pipeline.py`, `url_safety.py`.
- **Sources**: `eia_petroleum`, `eia_press`, `oilprice_main`, `rigzone_latest`, `cnbc_energy`, `fxstreet_macro`, `gdacs_alerts` (capped at 5/poll).
- **Deduplication & Relevance**: Exact URL canonicalization + SHA-256 content hash + Jaccard semantic headline grouping (`>= 0.55`) + `is_crude_relevant()` commodity tagging.
- **Market Reactions**: `compute_news_market_reaction()` (`services/research/lab.py`) measures `15m`, `1h`, and `4h` post-event returns, MFE, and MAE into `news_market_reactions` without look-ahead.

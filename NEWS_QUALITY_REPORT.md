# News Intelligence Quality Report

- **Configured Sources (`services/news_intelligence/sources.py`)**:
  - `src_eia` (`https://www.eia.gov/rss/todayinenergy.xml`, `OFFICIAL_PRIMARY`)
  - `src_eia_press` (`https://www.eia.gov/rss/press_rss.xml`, `OFFICIAL_PRIMARY`)
  - `src_oilprice` (`https://oilprice.com/rss/main`, `ESTABLISHED_PUBLISHER`)
  - `src_rigzone` (`https://www.rigzone.com/news/rss/rigzone_latest.aspx`, `ESTABLISHED_PUBLISHER`)
  - `src_cnbc_energy` (`https://www.cnbc.com/id/19836768/device/rss/rss.html`, `ESTABLISHED_PUBLISHER`)
  - `src_fxstreet` (`https://www.fxstreet.com/rss/news`, `ESTABLISHED_PUBLISHER`)
  - `src_gdacs` (`https://www.gdacs.org/xml/rss.xml`, `OFFICIAL_PRIMARY`, capped at 5 items/poll)
- **Security & Sanitization**: SSRF guard (`url_safety.py`, no redirects) + prompt-injection stripping (`sanitize_untrusted_text`).
- **Deduplication & Relevance (`services/news_intelligence/pipeline.py`)**:
  - Exact URL canonicalization (`canonicalize_url`) + SHA-256 content hash (`compute_article_hash`).
  - Semantic headline deduplication (Jaccard >= 0.55) groups corroborating articles into one canonical `NewsEvent`, promoting multi-source `ESTABLISHED_PUBLISHER` stories to `CORROBORATED`.
  - `is_crude_relevant()` tags `commodities=["CRUDEOIL"]` only on energy/macro/shipping articles; unrelated alerts (e.g. Australia forest fires) stay in archive with `commodities=[]` and are excluded from `relevant_only=True` trading context.

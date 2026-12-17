# Phase 9 — News Source Registry

All sources are public, lawful, SSRF-checked (`services/news_intelligence/url_safety.py`), and persisted with canonical URLs (`news_documents`), deduplicated events (`news_events`), and per-source health (`source_health`).

| Slug | Name | Method | Default | Production Status | Docs (24h) |
|---|---|---|---|---|---|
| `eia_petroleum` | U.S. EIA Today in Energy | `rss` | Enabled | `HEALTHY` | 18 |
| `eia_press` | U.S. EIA Press Releases | `rss` | Enabled | `HEALTHY` | 14 |
| `oilprice_main` | OilPrice.com Crude & Energy | `rss` | Enabled | `HEALTHY` | 15 |
| `fed_press` | U.S. Federal Reserve Press Releases | `rss` | Enabled | `HEALTHY` | 20 |
| `rbi_press` | Reserve Bank of India Press Releases | `rss` | Enabled | `HEALTHY` | 10 |
| `et_commodities` | Economic Times India Commodities | `rss` | Enabled | `HEALTHY` | 25 |
| `mcx_circulars` | MCX India Circulars & Notices | `html` | Enabled | `HEALTHY` | 21 |
| `open_meteo` | Open-Meteo Marine & Weather (Persian Gulf) | `json_api` | Enabled | `HEALTHY` | 1 |
| `gdacs_alerts` | GDACS Global Disaster Alerts | `rss` | Enabled | `HEALTHY` | 5 |
| `rigzone_latest` | Rigzone Oil & Gas News | `rss` | Opt-in (`False`) | `DISABLED` | 0 (HTTP 202 empty anti-bot) |
| `cnbc_energy` | CNBC Energy & Commodities | `rss` | Opt-in (`False`) | `DISABLED` | 0 (HTTP 403 anti-bot) |
| `fxstreet_macro` | FXStreet Macro & Central Banks | `rss` | Opt-in (`False`) | `DISABLED` | 0 (HTTP 403 anti-bot) |
| `opec_press` | OPEC Press Releases | `rss_or_html` | Opt-in (`False`) | `DISABLED` | 0 (HTTP 403 anti-bot) |
| `gdelt_events` | GDELT Project Discovery | `json_api` | Opt-in (`False`) | `DISABLED` | 0 (HTTP 429 rate-limited) |

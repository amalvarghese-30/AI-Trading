# NEWS EVENT ARCHIVE HEALTH REPORT — PHASE 5

**Endpoint:** `GET /api/news/sources/health` (`200 OK`)

## 1. Registered Sources (11 Total: 10 Enabled, 1 Disabled)
| Source ID | Name | Grade | Method | Enabled |
|-----------|------|-------|--------|---------|
| `src_eia` | U.S. Energy Information Administration (EIA) | `official_primary` | `rss` | `true` |
| `src_eia_press` | U.S. EIA Press Releases | `official_primary` | `rss` | `true` |
| `src_oilprice` | OilPrice.com Crude & Energy News | `established_publisher` | `rss` | `true` |
| `src_rigzone` | Rigzone Oil & Gas Industry News | `established_publisher` | `rss` | `true` |
| `src_cnbc_energy` | CNBC Energy & Commodities | `established_publisher` | `rss` | `true` |
| `src_fxstreet` | FXStreet Macro, USD & Central Banks | `established_publisher` | `rss` | `true` |
| `src_opec` | OPEC Press Releases | `official_primary` | `rss_or_html` | `true` |
| `src_mcx` | MCX India Circulars & Notices | `official_primary` | `html` | `true` |
| `src_open_meteo` | Open-Meteo Marine & Weather | `official_primary` | `json_api` | `true` |
| `src_gdacs` | GDACS Global Disaster Alerts | `official_primary` | `rss` | `true` |
| `src_gdelt` | GDELT Project Discovery | `secondary_report` | `json_api` | `false` |

## 2. Point-in-Time & Archive Integrity
- Post-restart `news_events_archived` in `/api/research/daily-report` was `0` in-memory until the first poll cycle runs (`news_collection_enabled` / `poll_news`).
- `compute_news_market_reaction` enforces point-in-time ordering (`c.timestamp >= ev_time`) with zero look-ahead across `15m`, `1h`, and `4h` horizons.
- SSRF guard, prompt-injection sanitisation, and canonical event deduplication remain active.

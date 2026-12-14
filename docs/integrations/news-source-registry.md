# News Source Registry

All news/event sources are disabled or explicitly configured via `NEWS_SOURCE_*` and subject to SSRF validation (`services/news_intelligence/url_safety.py`).

| Source Slug | Provider | Tier / Grade | Default Enabled | License / Attribution Notes |
|---|---|---|---|---|
| `eia_petroleum` | U.S. Energy Information Administration | Official Primary | `true` | Public domain U.S. government data; attribute EIA |
| `opec_press` | OPEC Press Releases / MOMR | Official Primary | `true` | Public press releases; attribute OPEC |
| `mcx_circulars` | MCX India Notices | Official Primary | `true` | Exchange notices; attribute MCX |
| `open_meteo` | Open-Meteo Marine/Weather | Official/Open | `true` | CC BY 4.0 / open API; non-commercial/research check |
| `gdacs_alerts` | Global Disaster Alert & Coord System | Official Primary | `true` | UN/EC public disaster alerts |
| `gdelt_events` | GDELT Project | Discovery Layer | `false` (opt-in) | Public event index; requires primary-source corroboration |
| `rss_public_energy` | Configured public energy RSS feeds | Secondary | `false` (opt-in) | Respect robots/terms; no paywall bypass |

**Corroboration Rule**: Syndicated copies of the same wire story do not count as independent corroboration. Social sources are unverified tips only.

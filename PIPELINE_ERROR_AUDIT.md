# Pipeline Error & Silent Exception Audit

## 1. Silent Exception Search (`except Exception: pass`)
Searched `apps/`, `services/`, `packages/` and replaced all silent exception handlers:
- `apps/api/state.py` (`options_chain`, `ml_baseline`, `monte_carlo`, `historical_analogue`): replaced 4 `except Exception: pass` blocks with structured `stage_statuses` (`PENDING`, `RUNNING`, `SUCCESS`, `PARTIAL`, `FAILED`, `UNAVAILABLE`) and `logging.warning(...)`.
- `apps/api/state.py` (`oi_pct_change_5`): removed fabricated `0.0` fallback on the first tick when no prior OI snapshot exists (`None` -> `NEUTRAL` `"No clear OI buildup"` / awaiting second bar).
- `apps/api/main.py` (`_auto_loop`, `place_paper_order`): replaced 2 `except Exception: pass` blocks with `logging.warning(...)`.
- `services/news_intelligence/sources.py` (`poll_official_feeds`): replaced `except Exception: continue` with `logging.warning(...)`.

## 2. Dashboard Visibility
- `apps/dashboard/src/App.tsx` now renders `decision.scan.stage_statuses` badges under the **Live AI & Risk Trade Flow** header, highlighting any `FAILED` stage and error reason in red.

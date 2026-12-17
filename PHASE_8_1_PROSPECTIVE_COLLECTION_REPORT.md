# PHASE 8.1 PROSPECTIVE COLLECTION REPORT

## Overview
Phase 8.1 adds an owner-controlled scheduled `ProspectiveShadowObserver` (`services/research/phase8_prospective.py`) so prospective shadow decisions can be collected on closed bars without manual API calls, while remaining **disabled by default** and strictly isolated from order execution.

## Configuration & Controls
- **Settings (`packages/common/settings.py`):**
  - `shadow_observer_enabled: bool = False` (default disabled)
  - `shadow_observer_interval_seconds: int = 900` (range `60..3600`)
- **API Endpoints (`apps/api/main.py`):**
  - `GET /api/research/shadow/observer/status` (authenticated)
  - `POST /api/research/shadow/observer/start` (Owner role required)
  - `POST /api/research/shadow/observer/stop` (Owner role required)
  - `GET /api/system/operations` includes `"shadow_observer"` status payload.
- **Background Loop (`apps/api/main.py::_auto_loop`):**
  - Checks `container.shadow_observer.enabled` each cycle when `app_env != "test"`.
  - Runs independently of `paper_auto_execute` (so prospective observation does not require enabling paper order execution).

## Decision & Isolation Guarantees
- `ProspectiveShadowObserver.observe_once()` checks MCX session hours via `is_mcx_session_timestamp()` (unless `force=True` in tests), loads closed candles via `HistoricalBackfillService.load_candles()`, classifies market regime via `analyze_regimes()`, computes trailing features via `compute_features()`, and records `BUY`, `SELL`, or `NO_TRADE` (`ABSTAINED`) via `record_idempotent_shadow_decision()`.
- Stores `feature_cutoff_at`, `security_id`, `strategy_id`, `policy_version`, `regime`, and `risk_verdict="SHADOW_ONLY"`.
- Repeated execution on the same closed candle deduplicates via `decision_key`.
- **Never** invokes `PaperBroker` or any live broker adapter.

## Verification
Verified in `tests/integration/test_phase8_prospective_and_multiexpiry.py::test_phase8_1_prospective_shadow_observer`:
- Observer starts disabled (`enabled is False`) in both `/api/research/shadow/observer/status` and `/api/system/operations`.
- `start` / `stop` endpoints toggle state cleanly.
- `observe_once("CRUDEOIL", force=True)` records a decision with verified `security_id="576264"`, deduplicates on a second call (`deduplicated is True`), and leaves `OrderRow` count at `0`.

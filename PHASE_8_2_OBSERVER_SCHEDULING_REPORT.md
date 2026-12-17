# PHASE 8.2 OBSERVER SCHEDULING REPORT

## Scheduling Semantics (`services/research/phase8_prospective.py`)
- **Bounds:** `interval_seconds` is validated within `60..3600` seconds (default `900`).
- **Measurement Basis:** Interval is measured from `last_attempt_at` (set when an eligible attempt enters execution inside the lock). Measuring from `last_attempt_at` prevents tight 60-second retry loops on transient errors, closed market sessions, or insufficient-candle conditions.
- **First Run After Owner Start:** When `last_attempt_at` is `None` (initial startup), the first eligible call after `start()` runs immediately.
- **Interval Gate:** Calls before `(now - last_attempt_at) >= interval_seconds` return `{"status": "SKIPPED_INTERVAL", "next_eligible_at": ...}` without querying candles.
- **Concurrency Policy:** `observe_once()` acquires `threading.Lock.acquire(blocking=False)` and returns `{"status": "SKIPPED_CONCURRENT"}` if another observation is already active.
- **Stop & Restart Behavior:** `stop()` immediately sets `enabled=False` and `last_outcome="STOPPED"`. On process restart, `shadow_observer_enabled` defaults to `False` unless explicitly enabled in configuration; runtime Owner `start()` does not persist across restarts.
- **Error Handling:** Unexpected exceptions are sanitized (`TypeName: message[:200]`), logged, stored in `last_error`, and return `{"status": "ERROR", "reason": ...}` while keeping `last_attempt_at` set so the next retry waits `interval_seconds`.

## Exposed Status Fields (`/api/research/shadow/observer/status` & `/api/system/operations`)
```json
{
  "enabled": false,
  "interval_seconds": 900,
  "observed_count": 0,
  "abstained_count": 0,
  "last_attempt_at": null,
  "last_observed_at": null,
  "next_eligible_at": null,
  "last_outcome": null,
  "last_skip_reason": null,
  "last_error": null,
  "selected_security_id": null,
  "selected_canonical_symbol": null
}
```
No credentials, tokens, or stack traces are exposed.

## Automated Scheduling Test Evidence
- `test_shadow_observer_respects_configured_interval` (passed)
- `test_shadow_observer_interval_retry_policy_is_deterministic` (passed)
- `test_shadow_observer_stop_prevents_future_observations` (passed)
- `test_shadow_observer_restart_defaults_to_disabled` (passed)
- `test_shadow_observer_concurrent_invocation_is_safe` (passed)

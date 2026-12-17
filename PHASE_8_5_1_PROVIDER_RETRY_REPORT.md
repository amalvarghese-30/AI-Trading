# PHASE 8.5.1 PROVIDER RETRY REPORT

## Defect Found & Fixed
`packages/integrations/mcx/resilience.py::full_jitter_delay(attempt, *, base_delay, cap_seconds=30.0, rng=None)` expects `base_delay=`. Three call sites passed `base_seconds=`:
1. `packages/integrations/mcx/client.py` (`httpx.HTTPError` retry path)
2. `packages/integrations/mcx/client.py` (`resp.status_code >= 500` retry path)
3. `packages/integrations/mcx/ws_client.py` (`run_forever()` reconnect/backoff path)

Additionally, in `packages/integrations/mcx/client.py`, the `httpx.HTTPError` retry `asyncio.sleep(...)` previously ran inside `async with self._semaphore:`.

## Fix & Mocked Regression Evidence (`test_phase8_5_1_retry_and_diagnostics.py`)
- Standardized all 3 call sites on `base_delay=` while preserving deterministic `rng` injection and rate-limiter acquisition per attempt.
- Moved `httpx.HTTPError` backoff sleep outside `async with self._semaphore:`.
- Verified via network-free mocked tests:
  - `test_full_jitter_delay_deterministic_with_injected_rng` (passed)
  - `test_mcx_rest_timeout_retries_without_type_error_and_sleeps_outside_semaphore` (passed; asserts `sem_locked_during_sleep == [False]`)
  - `test_mcx_rest_5xx_retries_and_succeeds` (passed)
  - `test_mcx_rest_exhausts_retries_raises_upstream_unavailable_not_type_error` (passed)
  - `test_mcx_ws_reconnect_calls_full_jitter_delay_without_type_error` (passed)
- No live production probe was executed in Phase 8.5.1.

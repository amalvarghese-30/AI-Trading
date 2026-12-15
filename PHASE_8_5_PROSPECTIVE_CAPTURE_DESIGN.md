# PHASE 8.5 PROSPECTIVE CAPTURE DESIGN

*Design specification only — no collector or scheduler is activated in Phase 8.5.*

1. **Authoritative Contract Discovery:** Resolve active/upcoming MCX `CRUDEOIL` and `CRUDEOILM` contracts via `McxClient.contracts()` / `ContractResolver` and persist `ContractRow` (`security_id`, `canonical_symbol`, `expiry_date`) before storing candles.
2. **Contract Identity Validation:** Validate every incoming bar against `resolve_verified_security_id()`; reject missing/placeholder/conflicting IDs (`CONTRACT_IDENTITY_CONFLICT`).
3. **Timestamps & Completeness:** Normalize all timestamps to UTC (`timezone.utc`), persist closed bars only (`closed=True`) for feature/shadow evaluation, and deduplicate via `uq_candle(security_id, timeframe, open_time, data_mode)`.
4. **Resilience & Rate Limits:** Respect Angel One SmartAPI `3 req/s` / `180 req/min` limits with exponential backoff + jitter (note: fix existing `full_jitter_delay` `base_seconds` kwarg mismatch in `McxClient._request` before enabling automated capture), circuit breaker on repeated 429/timeouts, and explicit `ERROR` / `SKIPPED_INTERVAL` telemetry.
5. **Roll Provenance:** Use deterministic `cal-roll-3d-v1` calendar roll only; never infer OI-based rolls while futures OI is `null`.
6. **Retention & Isolation:** Keep `provider` and `data_mode` (`live` vs `fixture`) explicit; enforce disk reserve (`2,048 MB` floor) and rotation limits (`512 MB` max); keep pause/resume owner-controlled via explicit start/stop flags (`false` by default).

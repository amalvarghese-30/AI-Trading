# Phase 9 — Operational Acceptance Report

## 1. Branch, Commit, PR, and Deployment Identification
- **Working Branch:** `phase-9/live-autonomous-operations`
- **Code Commit Deployed on `my-vps`:** `598452e` (`https://ai-trading.stillworks.in/api/health` -> `"commit": "598452e"`, `"trading_mode": "PAPER"`, `"live_trading_enabled": false`)
- **Reports Commit Verified in CI:** `d546269a958e359dcb52375f83b0664150cd9a34`
- **Draft PR #2:** `https://github.com/amalvarghese-30/AI-Trading/pull/2` (`state=open`, `draft=True`, `base=phase-8/prospective-multiexpiry-validation`, `head=phase-9/live-autonomous-operations`)
- **Draft PR #1 (Phase 8):** Left untouched (`open`, `draft=True`, `base=phase-7/regime-intelligence-validation`)

## 2. Live Service & Feed Verification (`my-vps`)
- All 14 services in `OPERATIONS_SNAPSHOT` (`api_service`, `research_worker`, `market_feed_rest`, `market_feed_ws`, `contract_calendar_sync`, `historical_backfill`, `tick_recorder`, `options_collector`, `news_intelligence`, `autonomous_research`, `eod_synthesis`, `shadow_observer`, `shadow_reconciler`, `monitoring_alerts`) verified `RUNNING` with `last_error=null` and `consecutive_failures=0`.
- **Database Row Arrival Verified:**
  - `market_candles`: `9,065 -> 9,574` (`+509`)
  - `contracts`: `0 -> 2`
  - `contract_expiries`: `0 -> 20`
  - `news_documents`: `0 -> 129`
  - `news_events`: `283 -> 527`
  - `source_health`: `0 -> 14` (`9 HEALTHY`, `5 DISABLED`)
  - `decision_packets`: `70 -> 78` (`+8`)
  - `orders`: `4` (`0` new orders created)

## 3. Resource Usage & Co-Hosted Preservation
- `stillworks-trading-api-1`: `0.21% CPU`, `90.41 MiB`
- `stillworks-trading-worker-1`: `2.00% CPU`, `88.4 MiB / 896 MiB`
- `stillworks-trading-postgres-1`: `0.41% CPU`, `50.62 MiB`
- `stillworks-trading-redis-1`: `0.93% CPU`, `3.78 MiB`
- `stillworks-trading-dashboard-1`: `0.00% CPU`, `3.20 MiB`
- Unrelated VPS containers (`voiceflow-*`, `schemascout-*`, `candid-*`, `wordpress-*`, `rate-limit-checker`, `stillworks-cloudflared`) and PM2 processes remained continuously running and undisturbed.

## 4. Remaining Release-Gate Blockers (Honest Status)
- `BLOCKED_BY_DATA_AVAILABILITY`: Active-contract history only; expired-contract history is `UNAVAILABLE_BY_PROVIDER`.
- `BLOCKED_BY_SHADOW_EVIDENCE`: Prospective shadow observer & reconciler are now active (`SHADOW_OBSERVER_ENABLED=true`), and MCX opens Mon–Fri `09:00–23:55 IST` to accumulate the required `60` IST sessions and `100` non-overlapping outcomes.
- **ML Edge Status:** `NO_DEMONSTRATED_EDGE` retained.
- **Live Trading:** `LIVE_TRADING_ENABLED=false`, `PAPER_AUTO_EXECUTE=false`, zero broker orders placed.

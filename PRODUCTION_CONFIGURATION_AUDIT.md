# Production Configuration Audit (`my-vps`)

Verified directly against `/opt/stillworks-ai-trading/.env` (secrets redacted):
- `MARKET_DATA_MODE=live` (live `mcx.stillworks.in` data active, not fixture/synthetic)
- `MCX_API_BASE_URL=https://mcx.stillworks.in`
- `MCX_INTERNAL_API_KEY`: set (non-empty)
- `MCX_STALE_THRESHOLD_MS=15000`
- `LLM_ENABLED=true`
- `LLM_PROVIDER=deepseek`
- `LLM_MODEL=deepseek-chat`
- `DATABASE_URL`: PostgreSQL 16 (`stillworks-trading-postgres-1`, healthy)
- `TRADING_MODE=PAPER`
- `LIVE_TRADING_ENABLED=false`
- `PAPER_AUTO_EXECUTE=true`
- `RISK_CAPITAL_INR=100000`
- `TICK_RECORDER_ENABLED`: default (`false` unless enabled in `.env`)

## LLM Failure Guarantee
- Verified in `services/orchestration/orchestrator.py` and `test_16_17_18_19_20_sizing_llm_timeout_kill_switch_and_traceability`: on `LLMUnavailable` / timeout / malformed JSON, `llm_status="FAILED"`, `decision=NO_TRADE`, and no stale recommendation is ever reused.

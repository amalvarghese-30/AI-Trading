# Threat Model

## Trust Boundaries
1. **External Market Data (`mcx.stillworks.in`)**: Untrusted network boundary; authenticated via `x-api-key` kept strictly server-side.
2. **External News / RSS / Web Feeds**: Untrusted content & URLs. Mitigated via `ensure_safe_url()` (blocks loopback, link-local/cloud metadata, private IPs, userinfo, non-HTTPS, redirects) and prompt-injection sanitization before any LLM sees text.
3. **LLM Providers**: Untrusted output. Mitigated via strict Pydantic/JSON Schema validation, evidence ID verification, and deterministic `NO_TRADE` fallback. LLMs have zero broker/order tools.
4. **Dashboard / API**: Protected by session/RBAC (`Owner`, `Researcher`, `Viewer`), rate limiting, CORS allowlist, and secret redaction in logs (`packages/common/redact.py`).
5. **Broker Execution Boundary**: Hard-disabled (`LIVE_TRADING_ENABLED=false`, `TRADING_MODE=PAPER`). Live execution requires explicit owner config + exact-ticket parameter hash approval.

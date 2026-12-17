# Phase 9 — Security and Execution Boundary

## 1. Hard Execution Invariants (Verified in Config, Tests, and Production)
| Invariant | Local Tests | Production (`my-vps`) |
|---|---|---|
| `TRADING_MODE` | `PAPER` | `PAPER` |
| `LIVE_TRADING_ENABLED` | `false` | `false` |
| `PAPER_AUTO_EXECUTE` | `false` | `false` |
| Broker Live Order Routes | None | None |
| Autonomous Order Placement | Disabled | `0` new orders (`orders=4` unchanged historical test rows) |

## 2. Control Plane & News Security
- **RBAC:** `POST /api/system/services/{service_id}/{action}` requires `Role.OWNER` (`Role.VIEWER` receives `403 Forbidden`).
- **SSRF Protection:** All news feeds pass `ensure_safe_url()` with `follow_redirects=False` and private/loopback IP blocking.
- **Prompt-Injection Sanitization:** Untrusted headlines/summaries pass `sanitize_untrusted_text()`.
- **Secrets Hygiene:** No `.env` values, API keys, or tokens committed to Git or logged in structured JSON logs.

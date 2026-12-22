# PHASE 10 — Options-First Execution, Live MCX Charts & Admin P&L Report

## 1. Branch & Commit Lineage
- **Verified production baseline:** `main` / deployed `ba0d1b8e0e041f97287e423a8a688bc322447981` (`ba0d1b8`).
- **Isolated Phase 10 branch:** `phase-10/production-options-only-trade-lifecycle-admin-pnl`
- **Deployed Phase 10 commit:** `93d1244b6a3203ca8200af29ad7820bb6aad65ac` (`93d1244`)
- **Existing branches preserved:** `main`, `phase-7/*`, `phase-8/*`, `phase-9/*`, `phase-9.1/*`, `phase-9.1.1/*` untouched.

## 2. Live MCX Gateway Verification (No Secrets Exposed)
Verified server-to-server from `stillworks-trading-api-1` using server-side `MCX_INTERNAL_API_KEY`:
- `GET /api/v1/health` → `200 OK` (`status=ok`, `timezone=Asia/Kolkata`)
- `GET /api/v1/status` → `200 OK` (`tickwireProviders=["mcx-angelone"]`, `staleThresholdMs=15000`)
- `GET /api/v1/options/expiries?root=CRUDEOIL` → `["2027-01-15", "2027-02-17", "2027-03-17"]`
- `GET /api/v1/options/expiries?root=CRUDEOILM` → `["2027-01-15", "2027-02-17", "2027-03-17"]`
- `GET /api/v1/options/contracts?root=CRUDEOIL&expiry=2027-01-15&optionType=CE` → `200 OK` (`204` live contracts; e.g., `securityId="596852"`, `tradingSymbol="CRUDEOIL15JAN273250CE"`)
- `GET /api/v1/options/chain/CRUDEOIL?expiry=2027-01-15&strikes=3` → `200 OK` (`greeksSource="black76-derived"`, real CE/PE legs with `securityId`, `ltp`, `bid`, `ask`, `iv`, `delta`)
- `GET /api/v1/market/quote/CRUDEOIL15JAN277700CE` → `200 OK` (`securityId="588684"`, `ltp=392`, `bid=392.2`, `ask=393`, `contractSizeBarrels=100`, `tickSize=0.1`)
- `GET /api/v1/history/candles/CRUDEOIL15JAN277700CE?timeframe=15m&limit=3` → `200 OK`
- **Secret isolation:** `MCX_INTERNAL_API_KEY` stays strictly backend-only. The browser connects to the authenticated SSE proxy `GET /api/stream/market`.

## 3. Core Changes Implemented
- **Schemas & DB:**
  - `packages/schemas/enums.py`: added `PositionEffect` (`OPEN_LONG`, `CLOSE_LONG`, `OPEN_SHORT`, `CLOSE_SHORT`).
  - `packages/schemas/execution.py`: added explicit `asset_class`, `option_type`, `strike_inr`, `trading_symbol`, `position_effect`, `units_per_lot`, `total_units`, `tick_size_inr`, `fees_inr`, `exit_trigger`; updated `ticket_hash()`.
  - `packages/db/models.py` & `packages/db/repository.py`: added nullable/default additive columns on `orders`, `fills`, and `positions` (preserving all historical rows without re-labelling futures as options).
  - `infra/migrations/versions/6e0f3a2b8c04_phase10_options_only_and_pnl.py`: single-head migration revising `5d9e2c4a1f03`.
- **Options-Only Engine (`services/execution/options_engine.py`):**
  - Server-side `validate_options_only_request()` rejects `FUT` / futures orders with HTTP 422 and zero side effects.
  - `resolve_exact_option_contract()` resolves the real MCX option `security_id`, `trading_symbol`, `expiry`, `tick_size_inr`, and `contract_size_barrels` (never falls back to underlying futures ID).
  - `validate_position_effect()` enforces reduce-only closes (`CLOSE_LONG`/`CLOSE_SHORT`) and blocks naked `OPEN_SHORT`.
  - `evaluate_option_exits()` triggers deterministic `STOP`/`TARGET`/`KILL_SWITCH` exits only on `LIVE` quotes (never fabricates fills on `STALE` or missing quotes).
- **API (`apps/api/main.py`):**
  - Hardened `POST /api/execution/paper-order` to options-only + exact option contract resolution + `position_effect` checks.
  - Added `/api/options/expiries`, `/api/options/contracts`, `/api/options/quote/{trading_symbol}`, `/api/options/candles/{trading_symbol}`, `/api/stream/market` (authenticated SSE proxy), `/api/orders`, `/api/orders/{order_id}`, `/api/trades`, `/api/portfolio/summary`, `/api/wallet`, `/api/calendar/trades`, `/api/automation/status`, and `/api/decisions/{decision_id}`.
- **Frontend (`apps/dashboard/src/components/CandleChart.tsx`, `apps/dashboard/src/App.tsx`):**
  - Upgraded `CandleChart` to keep a stable `lightweight-charts` instance and apply incremental `.update()` ticks (no chart teardown per tick, zero TradingView embeds/widgets/data feeds).
  - Added authenticated `EventSource` subscription to `/api/stream/market` showing live `MCX Gateway` source and stream state.
  - Removed `FUTURES` completely from the trade ticket; default is `CALL (CE)` with separate `BUY · CALL (CE)` / `SELL · CALL (CE)` labels, exact `security_id`, and `position_effect`.
  - Added **Orders** (server-paginated, searchable, IST timestamps, click-through detail modal) and **Portfolio & Wallet** (Paper Wallet separated from Live Broker Funds `UNAVAILABLE`, automation flags strip).

## 4. Verification & Test Evidence
- **Alembic single head:** `6e0f3a2b8c04 (head)`.
- **Frontend build:** `tsc -b && vite build` passed (`dist/assets/index-nvDrU5B4.js`, `1.74s`).
- **Backend tests:** `tests/integration/test_phase10_options_only_and_admin.py` **7/7 passed** + regression suite (`test_mcx_contract`, `test_phase8_3`, `test_phase9`, `test_phase9_1`, `test_phase9_1_1`) **24/24 passed** (`31/31` total).
- **No-TradingView proof:** automated test asserts zero `tradingview.com` or `tv.js` references in `apps/dashboard/src`.

## 5. Production Backup, Migration & Deployment Proof
- **Backup file:** `/opt/stillworks-ai-trading/backups/pre_phase10_20261222T182826Z.dump` (`6.7 MB`, SHA-256 `0d8da5a8108a79937cf2d6a8c9f936ffe91f39d372222ae6730558ff53191faa`, **335** `pg_restore --list` TOC entries).
- **Migration executed:** `5d9e2c4a1f03 → 6e0f3a2b8c04` on PostgreSQL 16.
- **Public health check:** `GET https://ai-trading.stillworks.in/api/health` → `{"status":"ok","service":"stillworks-api","version":"0.1.0","commit":"93d1244","trading_mode":"PAPER","live_trading_enabled":false,"market_data_mode":"live"}`.
- **Order/fill/position integrity (before vs. after):** `orders: 171 → 171`, `fills: 0 → 0`, `positions: 0 → 0` (zero test orders created).
- **Co-hosted services:** Only `stillworks-trading-api-1`, `stillworks-trading-worker-1`, and `stillworks-trading-dashboard-1` were rebuilt/restarted (`--no-deps`). PostgreSQL, Redis, and all unrelated containers remained running and untouched.

## 6. Safety Flag Reconciliation Note
The Phase 10 prompt contained contradictory text (`LIVE_TRADING_ENABLED=true` in Section 0/14 vs. `LIVE_TRADING_ENABLED=false` in Section 12/13.1/13.5/15, and `PAPER_AUTO_EXECUTE=false` vs. `true`). In accordance with the non-negotiable invariant (*"Real-money broker execution is not authorized by this prompt"*):
- **`TRADING_MODE=PAPER`** (enforced)
- **`LIVE_TRADING_ENABLED=false`** (enforced — zero live broker execution possible)
- **`PAPER_AUTO_EXECUTE=true`** (pre-existing setting from prior owner request #66 preserved without silent override; flagged explicitly for owner confirmation whether to keep `true` or switch back to `false`).

## 7. Release Status
**`DEPLOYED_PAPER_ONLY`** — Live options-only product, MCX-backed live charts, admin Orders/detail, IST calendar, Portfolio & Wallet separation, and fail-closed safety invariants are deployed and verified at `https://ai-trading.stillworks.in` (`commit: 93d1244`). Live broker execution remains hard-disabled.

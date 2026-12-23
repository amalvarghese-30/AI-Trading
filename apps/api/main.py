"""FastAPI gateway for StillWorks AI Trading Intelligence."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from apps.api.auth import AuthenticatedUser, Role, authenticate_password, get_current_user, require_role, sign_session_token
from apps.api.state import AppContainer
from packages.common import timeutil
from packages.common.errors import StillWorksError
from packages.common.settings import Settings
from packages.schemas.enums import OrderOrigin, OrderSide, OrderType
from packages.schemas.execution import OrderRequest
from packages.schemas.research import BacktestConfig
from services.research.backtester import run_backtest
from services.strategies.black76 import black76_price_and_greeks
from services.strategies.candle_patterns import detect_candle_setups
from services.strategies.simulation import run_bootstrap_time_machine


class LoginBody(BaseModel):
    role: Role
    password: str


class PaperOrderBody(BaseModel):
    instrument: str = "CRUDEOIL"
    side: OrderSide
    lots: int = 1
    order_type: OrderType = OrderType.LIMIT
    limit_price: float | None = None
    asset_class: str = "option"
    expiry: str | None = None
    option_type: str | None = None
    strike_inr: float | None = None
    security_id: str | None = None
    trading_symbol: str | None = None
    position_effect: str | None = None
    defined_risk_approved: bool = False
    idempotency_key: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    container = AppContainer.create(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await container.market_port.aclose()

    app = FastAPI(title=container.settings.app_name, version=container.settings.app_version, lifespan=lifespan)
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3010", "http://127.0.0.1:3010"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(StillWorksError)
    async def _stillworks_error_handler(_req, exc: StillWorksError):
        raise HTTPException(status_code=exc.http_status, detail=exc.to_dict())

    # ------------------------------------------------------------------ health
    @app.get("/api/health")
    async def health():
        from packages.common.version import resolve_git_commit

        return {
            "status": "ok",
            "service": "stillworks-api",
            "version": container.settings.app_version,
            "commit": resolve_git_commit(),
            "trading_mode": container.settings.trading_mode.value,
            "live_trading_enabled": container.settings.live_trading_enabled,
            "market_data_mode": container.settings.market_data_mode,
            "timestamp": timeutil.now_utc().isoformat(),
        }

    @app.get("/api/ready")
    async def ready():
        h = await container.market_port.health()
        return {"ready": True, "market_health": h.model_dump(mode="json")}

    # ------------------------------------------------------------------ auth
    @app.post("/api/auth/login")
    async def login(body: LoginBody, response: Response):
        if not authenticate_password(body.role, body.password, container.settings):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        user = AuthenticatedUser(username=f"{body.role.value}-user", role=body.role)
        tok = sign_session_token(user, container.settings)
        response.set_cookie("sw_session", tok, httponly=True, samesite="lax")
        return {"username": user.username, "role": user.role.value, "token": tok}

    @app.get("/api/auth/me")
    async def me(user: AuthenticatedUser = Depends(get_current_user)):
        return {"username": user.username, "role": user.role.value}

    # ------------------------------------------------------------------ market
    @app.get("/api/market/overview")
    async def market_overview(symbol: str = "CRUDEOIL", _u=Depends(get_current_user)):
        health = await container.market_port.health()
        quote = await container.market_port.quote(symbol)
        contracts = await container.market_port.contracts()
        return {
            "health": health.model_dump(mode="json"),
            "quote": quote.model_dump(mode="json"),
            "contracts": [c.model_dump(mode="json") for c in contracts],
            "trading_mode": container.settings.trading_mode.value,
            "live_trading_enabled": container.settings.live_trading_enabled,
        }

    @app.get("/api/market/candles/{symbol}")
    async def market_candles(symbol: str, timeframe: str = "15m", limit: int = 100, _u=Depends(get_current_user)):
        series = await container.market_port.history_candles(symbol, timeframe, limit=limit)
        return series.model_dump(mode="json")

    @app.get("/api/market/options/{root}")
    async def market_options(root: str = "CRUDEOIL", _u=Depends(get_current_user)):
        chain = await container.market_port.options_chain(root)
        return chain.model_dump(mode="json")

    # ------------------------------------------------------------------ news
    @app.get("/api/news/events")
    async def news_events(limit: int = 50, as_of: str | None = None, _u=Depends(get_current_user)):
        cutoff = timeutil.parse_iso(as_of.replace(" ", "+")) if as_of else timeutil.now_utc()
        events = (
            container.repo.query_news_events(as_of=cutoff, limit=limit)
            if container.repo is not None
            else container.news_archive.retrieve_point_in_time(as_of=cutoff, limit=limit)
        )
        if not events and container.settings.market_data_mode in ("fixture", "synthetic"):
            events = container.news_archive.retrieve_point_in_time(as_of=cutoff, limit=limit)
        return {"events": [e.model_dump(mode="json") for e in events]}

    @app.post("/api/news/poll")
    async def news_poll(_u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        added = await container.poll_news()
        events = (
            container.repo.query_news_events(as_of=timeutil.now_utc(), limit=50)
            if container.repo is not None
            else container.news_archive.retrieve_point_in_time(as_of=timeutil.now_utc(), limit=50)
        )
        return {"added": added, "total": len(events)}

    # ------------------------------------------------------------------ agents & decisions
    @app.post("/api/research/run")
    async def run_cycle(symbol: str = "CRUDEOIL", _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        return await container.run_research_cycle(symbol)

    @app.get("/api/agents/status")
    async def agents_status(_u=Depends(get_current_user)):
        persisted = container.repo.load_latest_agents_and_ensemble() if container.repo is not None else {}
        return {
            "specs": [s.model_dump(mode="json") for s in container.agent_manager.specs],
            "latest_outputs": persisted.get("latest_outputs", []),
            "latest_ensemble": persisted.get("latest_ensemble"),
            "schema_version": persisted.get("schema_version", "1.0.0"),
        }

    @app.get("/api/decisions/latest")
    async def decisions_latest(_u=Depends(get_current_user)):
        if container.repo is not None:
            return container.repo.load_latest_decision_bundle()
        return {
            "scan": container.latest_scan,
            "packet": container.latest_packet.model_dump(mode="json") if container.latest_packet else None,
            "decision": container.latest_decision.model_dump(mode="json") if container.latest_decision else None,
            "orchestration": container.latest_orchestration.model_dump(mode="json") if container.latest_orchestration else None,
        }

    # ------------------------------------------------------------------ quant lab
    @app.post("/api/quant/black76")
    async def quant_black76(
        futures_price: float = 5842.0,
        strike: float = 5850.0,
        days_to_expiry: float = 6.0,
        volatility: float = 0.33,
        option_type: str = "CE",
        _u=Depends(get_current_user),
    ):
        res = black76_price_and_greeks(
            futures_price=futures_price,
            strike=strike,
            time_to_expiry_years=days_to_expiry / 365.0,
            risk_free_rate=0.065,
            volatility=volatility,
            option_type=option_type,
        )
        return res.__dict__

    @app.post("/api/quant/backtest")
    async def quant_backtest(symbol: str = "CRUDEOIL", use_cost_model: bool = True, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        series = await container.market_port.history_candles(symbol, "15m", limit=200)
        from packages.schemas.enums import Direction
        from services.research.backtester import default_mcx_cost_model

        def _ema_cross(bars):
            if len(bars) < 5:
                return Direction.NEUTRAL
            return Direction.BULLISH if bars[-1].close > bars[-2].close else Direction.BEARISH

        costs = default_mcx_cost_model() if use_cost_model else None
        bt_cfg = BacktestConfig(
            run_label="api-quick-bt",
            strategy_id="momentum_1bar",
            instrument=symbol,
            data_source_label=container.settings.market_data_mode,
            **( {"costs": costs} if costs else {} ),
        )
        bt = run_backtest(
            series.candles,
            bt_cfg,
            _ema_cross,
            warmup_bars=5,
        )
        setups = detect_candle_setups(series.candles)
        sim = run_bootstrap_time_machine(
            series.candles,
            entry_price=series.candles[-1].close,
            target_price=series.candles[-1].close + 27.0,
            stop_price=series.candles[-1].close - 9.0,
            scenarios=200,
        )
        return {
            "backtest": bt.model_dump(mode="json"),
            "candle_setups": [s.__dict__ for s in setups],
            "simulation": sim.__dict__,
            "time_machine_assumptions": {
                "is_simulation": True,
                "method": "block_bootstrap_returns",
                "seed": 7,
                "horizon_bars": 16,
                "slippage_ticks": 1.0,
                "spread_ticks": 1.0,
                "limitation": "Simulated bootstrap paths are not a guarantee of future profit.",
            },
        }

    # ------------------------------------------------------------------ risk & paper execution
    @app.get("/api/risk/status")
    async def risk_status(_u=Depends(get_current_user)):
        from services.risk_engine.engine import compute_capital_split, policy_from_settings

        active_cap, backup_cap = compute_capital_split(container.settings)
        policy = policy_from_settings(container.settings)
        latest = container.latest_risk_decisions[0] if container.latest_risk_decisions else None
        screen_off = bool(latest and "daily_loss_limit" in latest.failed_rules)
        return {
            "kill_switch_enabled": container.settings.kill_switch_enabled,
            "trading_mode": container.settings.trading_mode.value,
            "live_trading_enabled": container.settings.live_trading_enabled,
            "active_trading_capital_inr": active_cap,
            "locked_backup_capital_inr": backup_cap,
            "max_daily_loss_inr": policy.max_daily_loss_inr,
            "min_reward_risk_ratio": policy.min_reward_risk_ratio,
            "screen_off_active": screen_off,
            "decisions": [d.model_dump(mode="json") for d in container.latest_risk_decisions],
        }

    @app.post("/api/risk/kill-switch")
    async def toggle_kill_switch(enabled: bool, _u=Depends(require_role(Role.OWNER))):
        container.settings.kill_switch_enabled = enabled
        return {"kill_switch_enabled": container.settings.kill_switch_enabled}

    @app.get("/api/execution/state")
    async def execution_state(_u=Depends(get_current_user)):
        return {
            "profile": (await container.paper_broker.get_profile()).model_dump(mode="json"),
            "funds": (await container.paper_broker.get_funds()).model_dump(mode="json"),
            "positions": [p.model_dump(mode="json") for p in await container.paper_broker.get_positions()],
            "orders": [o.model_dump(mode="json") for o in await container.paper_broker.get_orders()],
            "fills": [f.model_dump(mode="json") for f in await container.paper_broker.get_trades()],
            "reconciliation": (await container.paper_broker.reconcile()).model_dump(mode="json"),
        }

    @app.post("/api/execution/paper-order")
    async def place_paper_order(body: PaperOrderBody, _u=Depends(require_role(Role.OWNER))):
        from packages.common.errors import ValidationFailure
        from packages.schemas.enums import PositionEffect, RiskVerdict
        from packages.schemas.risk import RiskContext
        from services.execution.options_engine import (
            resolve_exact_option_contract,
            validate_options_only_request,
            validate_position_effect,
        )
        from services.research.backtester import default_mcx_cost_model, estimate_round_trip_cost_per_lot_inr

        # 1. Server-side options-only guard (blocks FUT / futures orders)
        try:
            opt_type, strike_val = validate_options_only_request(
                option_type=body.option_type,
                strike_inr=body.strike_inr,
                asset_class=body.asset_class,
            )
            opt_contract = await resolve_exact_option_contract(
                container.market_port,
                root=body.instrument,
                option_type=opt_type,
                strike_inr=strike_val,
                expiry=body.expiry,
                security_id=body.security_id,
            )
        except ValidationFailure as exc:
            raise HTTPException(status_code=422, detail={"code": "OPTIONS_ONLY_VALIDATION", "message": str(exc)})

        # 2. Check existing open lots for this exact option contract & enforce position_effect
        open_positions = await container.paper_broker.get_positions()
        matching_long = sum(
            p.lots for p in open_positions if p.security_id == opt_contract.security_id and p.side == OrderSide.BUY
        )
        matching_short = sum(
            p.lots for p in open_positions if p.security_id == opt_contract.security_id and p.side == OrderSide.SELL
        )
        eff_enum: PositionEffect | None = None
        if body.position_effect:
            try:
                eff_enum = PositionEffect(body.position_effect.upper())
            except ValueError:
                raise HTTPException(status_code=422, detail={"code": "INVALID_POSITION_EFFECT", "message": f"Invalid position_effect: {body.position_effect}"})
        try:
            eff_enum = validate_position_effect(
                side=body.side,
                position_effect=eff_enum,
                lots=body.lots,
                open_long_lots=matching_long,
                open_short_lots=matching_short,
                defined_risk_approved=body.defined_risk_approved,
            )
        except ValidationFailure as exc:
            raise HTTPException(status_code=422, detail={"code": "POSITION_EFFECT_BLOCKED", "message": str(exc)})

        # 3. Fetch exact option quote (never fall back to underlying futures securityId/LTP)
        opt_sym = opt_contract.trading_symbol or opt_contract.canonical_symbol
        quote = await container.market_port.quote(opt_sym)
        canon = opt_contract.canonical_symbol
        ref_px = body.limit_price or quote.data.ltp
        bid_px = quote.data.bid if quote.data.bid is not None else ref_px
        ask_px = quote.data.ask if quote.data.ask is not None else ref_px
        if ref_px is None or ref_px <= 0:
            raise HTTPException(
                status_code=422,
                detail={"code": "OPTION_PRICE_UNAVAILABLE", "message": f"No valid premium quote for {opt_sym}."},
            )

        est_cost = estimate_round_trip_cost_per_lot_inr(
            default_mcx_cost_model(),
            ref_px,
            opt_contract.contract_size_barrels,
            opt_contract.tick_size_inr,
        )
        stop_pts = max(1.0, round(ref_px * 0.25, 1))
        stop_px = round(max(0.1, ref_px - stop_pts), 2) if body.side == OrderSide.BUY else round(ref_px + stop_pts, 2)
        target_px = round(ref_px + stop_pts * 2.0, 2) if body.side == OrderSide.BUY else round(max(0.1, ref_px - stop_pts * 2.0), 2)
        r_ctx = RiskContext(
            instrument=body.instrument.upper(),
            canonical_symbol=canon,
            security_id=opt_contract.security_id,
            expiry=opt_contract.expiry_date.isoformat(),
            side=body.side,
            data_status=quote.data_status.value,
            data_age_seconds=max(0.0, (quote.received_at - quote.exchange_timestamp).total_seconds()),
            is_authentic_market_data=quote.provenance.is_authentic_market_data,
            reference_price=ref_px,
            bid=bid_px,
            ask=ask_px,
            spread_ticks=quote.spread_ticks,
            proposed_stop=stop_px,
            proposed_target=target_px,
            kill_switch_active=container.settings.kill_switch_enabled,
        )
        r_dec = container.risk_engine.evaluate(
            ctx=r_ctx,
            contract=opt_contract,
            estimated_round_trip_cost_per_lot_inr=est_cost,
        )
        container.latest_risk_decisions.insert(0, r_dec)
        container.latest_risk_decisions = container.latest_risk_decisions[:100]
        if r_dec.verdict == RiskVerdict.BLOCK and (container.settings.app_env != "test" or "kill_switch" in r_dec.failed_rules):
            raise ValidationFailure(r_dec.reason)

        req = OrderRequest(
            instrument=body.instrument.upper(),
            canonical_symbol=canon,
            security_id=opt_contract.security_id,
            expiry=opt_contract.expiry_date.isoformat(),
            asset_class="option",
            option_type=opt_type.value,
            strike_inr=strike_val,
            trading_symbol=opt_contract.trading_symbol,
            position_effect=eff_enum,
            units_per_lot=opt_contract.contract_size_barrels,
            total_units=body.lots * opt_contract.contract_size_barrels,
            tick_size_inr=opt_contract.tick_size_inr,
            side=body.side,
            order_type=body.order_type,
            lots=body.lots,
            limit_price=ref_px,
            reference_price=ref_px,
            stop_price=stop_px,
            target_price=target_px,
            idempotency_key=body.idempotency_key,
            origin=OrderOrigin.PAPER,
            risk_decision_id=r_dec.risk_decision_id,
        )
        rec = await container.paper_broker.place_order(
            req,
            market_bid=bid_px,
            market_ask=ask_px,
            contract_multiplier=opt_contract.contract_size_barrels,
            tick_size_inr=opt_contract.tick_size_inr,
        )
        if container.repo is not None:
            container.repo.save_risk_decision(r_dec)
            container.repo.save_order_execution(
                rec,
                stop_price=stop_px,
                target_price=target_px,
            )
        if container.settings.whatsapp_notifications_enabled:
            try:
                from services.notifications.whatsapp import WhatsAppNotifier

                await WhatsAppNotifier(container.settings).notify_order(rec.model_dump(mode="json"), is_auto=False)
            except Exception as wa_exc:
                import logging

                logging.getLogger(__name__).debug("WhatsApp manual order notify skipped: %s", wa_exc)
        return rec.model_dump(mode="json")

    # ------------------------------------------------------------------ results, models, ops, settings
    @app.get("/api/results/summary")
    async def results_summary(_u=Depends(get_current_user)):
        return {
            "metrics": container.result_ledger.compute_metrics().model_dump(mode="json"),
            "attribution": container.result_ledger.attribute_by_strategy(),
            "trades": [t.model_dump(mode="json") for t in container.result_ledger.trades],
            "daily_report": container.result_ledger.generate_daily_report().model_dump(mode="json"),
            "ml_calibration": container.latest_ml_calibration,
        }

    @app.get("/api/operations/status")
    async def operations_status(_u=Depends(get_current_user)):
        h = await container.market_port.health()
        return {
            "market_health": h.model_dump(mode="json"),
            "tick_recorder_enabled": container.tick_recorder.enabled,
            "recorded_ticks": container.tick_recorder.recorded_count,
            "market_data_mode": container.settings.market_data_mode,
        }

    @app.get("/api/settings/summary")
    async def settings_summary(_u=Depends(get_current_user)):
        return container.settings.public_summary()

    # ------------------------------------------------------------------ Phase 4 Historical Intelligence & Research Lab
    @app.get("/api/history/coverage")
    async def history_coverage(_u=Depends(get_current_user)):
        return {"coverage": container.backfill_service.get_coverage() if container.backfill_service else []}

    @app.get("/api/history/jobs")
    async def history_jobs(_u=Depends(get_current_user)):
        return {"jobs": container.backfill_service.list_jobs() if container.backfill_service else []}

    @app.post("/api/history/backfill")
    async def history_backfill(
        instrument: str = "CRUDEOIL",
        timeframe: str = "15m",
        days_back: int = 60,
        _u=Depends(require_role(Role.OWNER, Role.RESEARCHER)),
    ):
        max_days = 1825 if timeframe == "1d" else 365
        return await container.backfill_service.run_backfill(
            instrument=instrument,
            timeframe=timeframe,
            days_back=min(max(days_back, 1), max_days),
        )

    @app.post("/api/history/jobs/{job_id}/resume")
    async def history_backfill_resume(job_id: str, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        return await container.backfill_service.run_backfill(job_id=job_id)

    def _merged_recorder_status() -> dict:
        from sqlalchemy import select
        from packages.db.models import AuditLog

        base = container.tick_recorder.status()
        with container.db.session() as s:
            snap = s.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "OPERATIONS_SNAPSHOT", AuditLog.entity_id == "worker")
                .limit(1)
            ).scalar_one_or_none()
        if snap and isinstance(snap.after, dict):
            ws = snap.after.get("tick_recorder")
            if isinstance(ws, dict):
                wd = ws.get("details") if isinstance(ws.get("details"), dict) else {}
                if "enabled" in ws:
                    base["enabled"] = bool(ws["enabled"])
                if isinstance(wd.get("recorded_count"), int) and wd["recorded_count"] > int(base.get("recorded_count") or 0):
                    base["recorded_count"] = wd["recorded_count"]
                if isinstance(wd.get("dropped_count"), int) and wd["dropped_count"] > int(base.get("dropped_count") or 0):
                    base["dropped_count"] = wd["dropped_count"]
                if isinstance(wd.get("disconnect_count"), int) and wd["disconnect_count"] > int(base.get("disconnect_count") or 0):
                    base["disconnect_count"] = wd["disconnect_count"]
                if isinstance(wd.get("files_count"), int) and wd["files_count"] > int(base.get("files_count") or 0):
                    base["files_count"] = wd["files_count"]
                if isinstance(wd.get("disk_bytes"), int) and wd["disk_bytes"] > int(base.get("disk_bytes") or 0):
                    base["disk_bytes"] = wd["disk_bytes"]
                if not base.get("last_tick_at"):
                    base["last_tick_at"] = wd.get("last_tick_at") or ws.get("last_data_at") or ws.get("last_success_at")
                if not base.get("paused_reason") and wd.get("paused_reason"):
                    base["paused_reason"] = wd["paused_reason"]
                base["worker_state_synced"] = True
        return base

    def _merged_options_collector_status() -> dict:
        from sqlalchemy import select
        from packages.db.models import AuditLog

        base = container.options_collector.status()
        with container.db.session() as s:
            snap = s.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "OPERATIONS_SNAPSHOT", AuditLog.entity_id == "worker")
                .limit(1)
            ).scalar_one_or_none()
        if snap and isinstance(snap.after, dict):
            ws = snap.after.get("options_collector")
            if isinstance(ws, dict):
                wd = ws.get("details") if isinstance(ws.get("details"), dict) else {}
                if "enabled" in ws:
                    base["enabled"] = bool(ws["enabled"])
                worker_captured = wd.get("captured_count")
                if isinstance(worker_captured, int) and worker_captured > int(base.get("captured_count") or 0):
                    base["captured_count"] = worker_captured
                elif int(base.get("captured_count") or 0) == 0 and int(base.get("total_snapshots_stored") or 0) > 0:
                    base["captured_count"] = int(base["total_snapshots_stored"])
                if not base.get("last_captured_at"):
                    base["last_captured_at"] = wd.get("last_captured_at") or ws.get("last_success_at")
                if not base.get("last_error") and ws.get("last_error"):
                    base["last_error"] = ws["last_error"]
                base["worker_state_synced"] = True
        return base

    @app.get("/api/recorder/status")
    async def recorder_status(_u=Depends(get_current_user)):
        return _merged_recorder_status()

    @app.post("/api/recorder/start")
    async def recorder_start(_u=Depends(require_role(Role.OWNER))):
        container.tick_recorder.enable()
        return container.tick_recorder.status()

    @app.post("/api/recorder/stop")
    async def recorder_stop(_u=Depends(require_role(Role.OWNER))):
        container.tick_recorder.disable()
        return container.tick_recorder.status()

    @app.get("/api/research/datasets")
    async def research_datasets(_u=Depends(get_current_user)):
        from sqlalchemy import desc, select
        from packages.db.models import DatasetVersionRow

        with container.db.session() as s:
            rows = s.execute(select(DatasetVersionRow).order_by(desc(DatasetVersionRow.created_at)).limit(20)).scalars().all()
            return {"datasets": [r.payload for r in rows if r.payload]}

    @app.post("/api/research/datasets/build")
    async def research_datasets_build(instrument: str = "CRUDEOIL", timeframe: str = "15m", _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.lab import build_versioned_dataset

        candles = container.backfill_service.load_candles(instrument=instrument, timeframe=timeframe)
        if not candles:
            candles = (await container.market_port.history_candles(instrument, timeframe, limit=500)).candles
        return build_versioned_dataset(container.db, candles, instrument=instrument, timeframe=timeframe)

    @app.post("/api/agents/attribution/run")
    async def agents_attribution_run(instrument: str = "CRUDEOIL", timeframe: str = "15m", _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.lab import run_agent_attribution

        candles = container.backfill_service.load_candles(instrument=instrument, timeframe=timeframe)
        if not candles:
            candles = (await container.market_port.history_candles(instrument, timeframe, limit=500)).candles
        mult = 100.0 if instrument.upper() == "CRUDEOIL" else 10.0
        return run_agent_attribution(container.db, candles, instrument=instrument, timeframe=timeframe, contract_multiplier=mult)

    @app.post("/api/strategies/compare")
    async def strategies_compare(instrument: str = "CRUDEOIL", timeframe: str = "15m", use_cost_model: bool = True, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.lab import compare_strategies

        candles = container.backfill_service.load_candles(instrument=instrument, timeframe=timeframe)
        if not candles:
            candles = (await container.market_port.history_candles(instrument, timeframe, limit=500)).candles
        mult = 100.0 if instrument.upper() == "CRUDEOIL" else 10.0
        return compare_strategies(candles, instrument=instrument, timeframe=timeframe, use_cost_model=use_cost_model, contract_multiplier=mult)

    @app.post("/api/ml/evaluate")
    async def ml_evaluate(instrument: str = "CRUDEOIL", timeframe: str = "15m", _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.strategies.ml_baseline import build_feature_matrix, evaluate_walk_forward

        candles = container.backfill_service.load_candles(instrument=instrument, timeframe=timeframe)
        if not candles:
            candles = (await container.market_port.history_candles(instrument, timeframe, limit=500)).candles
        closed = [c for c in candles if c.closed]
        if len(closed) < 40:
            return {"instrument": instrument, "timeframe": timeframe, "samples": len(closed), "model_status": "INSUFFICIENT_DATA"}
        X, y, _ = build_feature_matrix(closed)
        wf = evaluate_walk_forward(X, y) or {}
        return {"instrument": instrument, "timeframe": timeframe, "total_bars": len(closed), **wf}

    @app.post("/api/options/snapshot")
    async def options_snapshot_save(root: str = "CRUDEOIL", _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.lab import save_options_snapshot

        ch = await container.market_port.options_chain(root)
        sid = save_options_snapshot(container.db, ch)
        return {"snapshot_id": sid, "root": ch.root.value, "expiry": ch.expiry.isoformat(), "legs": len(ch.legs)}

    @app.get("/api/history/providers/capabilities")
    async def history_provider_capabilities(_u=Depends(get_current_user)):
        avail = await container.market_port.history_available(container.settings.default_instrument)
        return {
            "provider": container.market_port.readonly_provider_name,
            "query_params": ["from", "to", "timeframe", "limit", "useCache"],
            "intraday_max_lookback_years": avail.intraday_max_lookback_years,
            "daily_lookback": avail.daily_lookback,
            "historical_trades_supported": avail.historical_trades_supported,
            "options_historical_backfill_supported": False,
        }

    @app.post("/api/history/jobs/{job_id}/cancel")
    async def history_backfill_cancel(job_id: str, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        return container.backfill_service.cancel_job(job_id)

    @app.get("/api/options/collector/status")
    async def options_collector_status(_u=Depends(get_current_user)):
        return _merged_options_collector_status()

    @app.post("/api/options/collector/start")
    async def options_collector_start(_u=Depends(require_role(Role.OWNER))):
        container.options_collector.start()
        return container.options_collector.status()

    @app.post("/api/options/collector/stop")
    async def options_collector_stop(_u=Depends(require_role(Role.OWNER))):
        container.options_collector.stop()
        return container.options_collector.status()

    @app.get("/api/news/sources/health")
    async def news_sources_health(_u=Depends(get_current_user)):
        from sqlalchemy import func, select
        from packages.db.models import NewsEventRow, NewsSource
        from services.news_intelligence.sources import list_configured_sources

        with container.db.session() as s:
            persisted_events = int(s.execute(select(func.count()).select_from(NewsEventRow)).scalar_one() or 0)
            oldest = s.execute(select(func.min(NewsEventRow.ingested_at))).scalar_one_or_none()
            newest = s.execute(select(func.max(NewsEventRow.ingested_at))).scalar_one_or_none()
            db_sources = {r.source_id: r for r in s.execute(select(NewsSource)).scalars().all()}

        out_sources = []
        for src in list_configured_sources(container.settings):
            d = src.model_dump(mode="json")
            row = db_sources.get(src.source_id)
            d["last_attempted_poll_at"] = row.last_polled_at.isoformat() if (row and row.last_polled_at) else None
            d["last_successful_poll_at"] = row.last_success_at.isoformat() if (row and row.last_success_at) else None
            d["consecutive_failures"] = row.consecutive_failures if row else 0
            d["last_error_class"] = row.last_error if row else None
            d["health_status"] = (
                "DISABLED"
                if not src.enabled
                else ("DEGRADED" if (row and row.consecutive_failures and row.consecutive_failures >= 3) else "HEALTHY")
            )
            out_sources.append(d)

        return {
            "persisted_event_count": persisted_events,
            "in_memory_loaded_count": len(getattr(container.news_archive, "_events", {})),
            "oldest_persisted_at": oldest.isoformat() if oldest else None,
            "newest_persisted_at": newest.isoformat() if newest else None,
            "sources": out_sources,
        }

    @app.get("/api/research/readiness")
    async def research_readiness(_u=Depends(get_current_user)):
        return {"coverage": container.backfill_service.get_coverage()}

    @app.get("/api/research/daily-report")
    async def research_daily_report(_u=Depends(get_current_user)):
        from services.research.lab import build_daily_data_quality_report

        return build_daily_data_quality_report(
            container.db,
            container.backfill_service,
            container.tick_recorder,
            container.options_collector,
            container.news_archive,
        )

    # ------------------------------------------------- Phase 6 Async Research Jobs
    @app.post("/api/research/jobs", status_code=202)
    async def submit_research_job(request: Request, user=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.jobs import QueueLimitError, enqueue_job, get_worker_status

        body = await request.json()
        try:
            job = enqueue_job(
                container.db,
                job_type=str(body.get("job_type", "")),
                actor=str(getattr(user, "role", "owner")),
                instrument=str(body.get("instrument", "CRUDEOIL")),
                timeframe=str(body.get("timeframe", "15m")),
                params=body.get("params") or {},
                seed=body.get("seed", 42),
                cost_schedule_version=getattr(container.settings, "cost_schedule_version", "mcx-crude-2026-v1"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except QueueLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc))
        ws = get_worker_status(container.db)
        return {
            **job,
            "worker_available": ws["worker_available"],
            "note": None if ws["worker_available"] else "Job queued; waiting for research worker to come online.",
        }

    @app.get("/api/research/jobs")
    async def list_research_jobs(
        status: str | None = None,
        job_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
        _u=Depends(get_current_user),
    ):
        from services.research.jobs import list_jobs

        return list_jobs(container.db, status=status, job_type=job_type, limit=limit, offset=offset)

    @app.get("/api/research/jobs/{job_id}")
    async def get_research_job(job_id: str, _u=Depends(get_current_user)):
        from services.research.jobs import get_job

        job = get_job(container.db, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Research job not found")
        return job

    @app.post("/api/research/jobs/{job_id}/cancel")
    async def cancel_research_job(job_id: str, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.jobs import request_cancel

        job = request_cancel(container.db, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Research job not found")
        return job

    @app.get("/api/research/jobs/{job_id}/result")
    async def get_research_job_result(job_id: str, _u=Depends(get_current_user)):
        from services.research.jobs import get_job

        job = get_job(container.db, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Research job not found")
        return {
            "job_id": job["job_id"],
            "job_type": job["job_type"],
            "status": job["status"],
            "instrument": job["instrument"],
            "timeframe": job["timeframe"],
            "cost_schedule_version": job["cost_schedule_version"],
            "seed": job["seed"],
            "runtime_ms": job["runtime_ms"],
            "result": job["result_summary"],
            "error_code": job["error_code"],
            "error_message": job["error_message"],
        }

    @app.get("/api/research/worker/status")
    async def research_worker_status(_u=Depends(get_current_user)):
        from services.research.jobs import get_worker_status

        return get_worker_status(container.db)

    @app.get("/api/system/operations")
    async def system_operations(_u=Depends(get_current_user)):
        import shutil
        from packages.common.version import resolve_git_commit
        from services.research.jobs import get_worker_status

        usage = shutil.disk_usage(".")
        used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total else 0.0
        free_mb = round(usage.free / (1024 * 1024), 1)
        disk_level = "CRITICAL" if used_pct >= 95 else ("HIGH" if used_pct >= 90 else ("WARNING" if used_pct >= 85 else "OK"))
        ops_snap = container.supervisor.snapshot(container.db, container=container) if container.supervisor else {}
        return {
            "api_version": container.settings.app_version,
            "commit": resolve_git_commit(),
            "trading_mode": container.settings.trading_mode.value,
            "live_trading_enabled": container.settings.live_trading_enabled,
            "db_dialect": container.db.engine.dialect.name,
            "disk": {"used_pct": used_pct, "free_mb": free_mb, "alert_level": disk_level},
            "worker": get_worker_status(container.db),
            "tick_recorder": _merged_recorder_status(),
            "options_collector": _merged_options_collector_status(),
            "shadow_observer": container.shadow_observer.status() if container.shadow_observer else {"enabled": False},
            "control_plane": ops_snap,
        }

    @app.get("/api/system/services")
    async def system_services(_u=Depends(get_current_user)):
        if container.supervisor is None:
            return {"services": [], "alerts": [], "summary": {}}
        return container.supervisor.snapshot(container.db, container=container)

    @app.post("/api/system/services/{service_id}/{action}")
    async def control_system_service(service_id: str, action: str, u: AuthenticatedUser = Depends(require_role(Role.OWNER))):
        from packages.common.ids import new_id
        from services.operations.supervisor import RESTARTABLE_SERVICE_IDS

        if action not in ("start", "stop", "restart"):
            raise HTTPException(status_code=422, detail=f"Invalid action: {action}")
        if container.supervisor is None:
            raise HTTPException(status_code=503, detail="Supervisor unavailable")
        if action == "restart" and service_id not in RESTARTABLE_SERVICE_IDS:
            raise HTTPException(
                status_code=422,
                detail=f"Service '{service_id}' cannot be restarted dynamically over HTTP; restart the Docker container instead.",
            )
        enable = action in ("start", "restart")
        is_restart = action == "restart"
        restart_nonce = new_id("rst") if is_restart else None

        if is_restart:
            if service_id == "tick_recorder":
                container.tick_recorder.disable()
                container.tick_recorder.enable()
            elif service_id == "options_collector":
                container.options_collector.stop()
                container.options_collector._seen_buckets.clear()
                container.options_collector.start()
            elif service_id == "shadow_observer" and container.shadow_observer:
                container.shadow_observer.stop()
                container.shadow_observer._last_attempt_at = None
                container.shadow_observer._last_attempt_by_instrument.clear()
                container.shadow_observer.start()
        else:
            if service_id == "tick_recorder":
                container.tick_recorder.enable() if enable else container.tick_recorder.disable()
            elif service_id == "options_collector":
                container.options_collector.start() if enable else container.options_collector.stop()
            elif service_id == "shadow_observer" and container.shadow_observer:
                container.shadow_observer.start() if enable else container.shadow_observer.stop()

        try:
            st = container.supervisor.set_enabled(
                service_id,
                enable,
                reason=None if enable else "Stopped by operator",
                restarted=is_restart,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        container.supervisor.persist_control_override(
            container.db,
            service_id,
            enable,
            actor=u.username,
            action=action.upper(),
            restart_nonce=restart_nonce,
        )
        return {"ok": True, "action": action, "restart_nonce": restart_nonce, "service": st.to_dict()}

    @app.post("/api/research/eod-report")
    async def trigger_eod_report(instrument: str = "CRUDEOIL", _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.operations.supervisor import generate_eod_synthesis_report

        return generate_eod_synthesis_report(container.db, container.settings, instrument)

    # ------------------------------------------------- Phase 7 Research Endpoints
    @app.get("/api/research/datasets/{instrument}/{timeframe}/manifest")
    async def dataset_manifest(instrument: str, timeframe: str, _u=Depends(get_current_user)):
        from services.market_data.contract_calendar import build_dataset_manifest

        try:
            return build_dataset_manifest(container.db, instrument, timeframe)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.get("/api/research/datasets/{instrument}/{timeframe}/multi-expiry-readiness")
    async def dataset_multi_expiry_readiness(instrument: str, timeframe: str = "15m", _u=Depends(get_current_user)):
        from services.market_data.contract_calendar import evaluate_multi_expiry_readiness

        try:
            return evaluate_multi_expiry_readiness(container.db, instrument, timeframe)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.get("/api/research/regimes/current")
    async def regimes_current(
        instrument: str = "CRUDEOIL",
        timeframe: str = "15m",
        security_id: str | None = None,
        _u=Depends(get_current_user),
    ):
        from services.research.phase8_prospective import resolve_verified_security_id
        from services.research.regime import analyze_regimes

        inst = instrument.upper()
        try:
            sec_id, can_sym = resolve_verified_security_id(container.db, inst, timeframe, security_id)
        except ValueError as exc:
            msg = str(exc)
            code = "CONTRACT_AMBIGUOUS" if "CONTRACT_AMBIGUOUS" in msg else "CONTRACT_UNVERIFIED"
            raise HTTPException(status_code=422, detail={"code": code, "message": msg})

        candles = container.backfill_service.load_latest_candles(
            instrument=inst,
            timeframe=timeframe,
            limit=250,
            security_id=sec_id,
            canonical_symbol=can_sym,
        )
        if not candles:
            raise HTTPException(
                status_code=422,
                detail={"code": "NO_CONTRACT_CANDLES", "message": f"No closed candles for {inst} {timeframe} security_id={sec_id}"},
            )
        if any(not c.security_id or c.security_id != sec_id for c in candles):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CONTRACT_CONTAMINATION",
                    "message": f"Missing or mixed contract identity in candle window for security_id={sec_id}",
                },
            )
        rg = analyze_regimes(candles, instrument=inst, timeframe=timeframe)
        return {
            **rg,
            "instrument": inst,
            "timeframe": timeframe,
            "security_id": sec_id,
            "canonical_symbol": can_sym,
            "feature_cutoff_at": candles[-1].timestamp.isoformat(),
            "candles_analysed": len(candles),
        }

    @app.get("/api/research/shadow/status")
    async def shadow_status(limit: int = 25, _u=Depends(get_current_user)):
        from services.research.phase7_validation import get_shadow_summary

        return get_shadow_summary(container.db, limit=min(limit, 100))

    @app.post("/api/research/shadow/record")
    async def shadow_record(request: Request, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.phase8_prospective import _resolve_verified_security_id, record_idempotent_shadow_decision
        from services.research.regime import analyze_regimes

        body = await request.json()
        inst = str(body.get("instrument", "CRUDEOIL")).upper()
        tf = str(body.get("timeframe", "15m"))
        try:
            sec_id, _ = _resolve_verified_security_id(container.db, inst, tf, body.get("security_id"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        candles = container.backfill_service.load_latest_candles(instrument=inst, timeframe=tf, limit=120, security_id=sec_id)
        if not candles:
            raise HTTPException(status_code=422, detail=f"No closed candles for {inst} {tf} security_id={sec_id}")
        rg = analyze_regimes(candles, instrument=inst, timeframe=tf)
        cur_rg = (rg.get("current") or {}).get("regime", "UNKNOWN_OR_INSUFFICIENT_DATA")
        try:
            return record_idempotent_shadow_decision(
                container.db,
                instrument=inst,
                timeframe=tf,
                security_id=sec_id,
                regime=cur_rg,
                direction=str(body.get("direction", "NO_TRADE")),
                entry_price=candles[-1].close if str(body.get("direction", "NO_TRADE")).upper() in ("BUY", "SELL") else None,
                feature_cutoff_at=candles[-1].timestamp,
                strategy_id=str(body.get("strategy_id", "ensemble")),
                no_trade_reason=body.get("no_trade_reason"),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.get("/api/research/shadow/observer/status")
    async def shadow_observer_status(_u=Depends(get_current_user)):
        return container.shadow_observer.status()

    @app.post("/api/research/shadow/observer/start")
    async def shadow_observer_start(_u=Depends(require_role(Role.OWNER))):
        container.shadow_observer.start()
        return container.shadow_observer.status()

    @app.post("/api/research/shadow/observer/stop")
    async def shadow_observer_stop(_u=Depends(require_role(Role.OWNER))):
        container.shadow_observer.stop()
        return container.shadow_observer.status()

    # ------------------------------------------------- Phase 8 Prospective & Multi-Expiry
    @app.get("/api/research/contracts")
    async def research_contracts(_u=Depends(get_current_user)):
        from services.market_data.contract_calendar import CANONICAL_CONTRACTS

        return {
            "contracts": [
                {
                    "root": spec.root,
                    "exchange": spec.exchange,
                    "segment": spec.segment,
                    "multiplier_barrels": spec.multiplier_barrels,
                    "tick_size_inr": spec.tick_size_inr,
                    "spec_version": spec.spec_version,
                }
                for spec in CANONICAL_CONTRACTS.values()
            ]
        }

    @app.get("/api/research/datasets/coverage")
    async def research_datasets_coverage(_u=Depends(get_current_user)):
        from services.market_data.contract_calendar import multi_expiry_readiness_report

        return {
            "series": [
                multi_expiry_readiness_report(container.db, "CRUDEOIL", "15m"),
                multi_expiry_readiness_report(container.db, "CRUDEOILM", "15m"),
                multi_expiry_readiness_report(container.db, "CRUDEOIL", "1h"),
                multi_expiry_readiness_report(container.db, "CRUDEOIL", "1d"),
            ]
        }

    @app.post("/api/research/hypotheses", status_code=201)
    async def create_hypothesis(request: Request, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER))):
        from services.research.phase8_prospective import register_hypothesis

        body = await request.json()
        return register_hypothesis(
            container.db,
            family=str(body.get("family", "default")),
            title=str(body.get("title", "Untitled hypothesis")),
            strategy_id=str(body.get("strategy_id", "trend_follower")),
            instrument=str(body.get("instrument", "CRUDEOIL")),
            timeframe=str(body.get("timeframe", "15m")),
            primary_metric=str(body.get("primary_metric", "net_expectancy_inr")),
            params=body.get("params") or {},
        )

    @app.get("/api/research/hypotheses")
    async def get_hypotheses(limit: int = 50, _u=Depends(get_current_user)):
        from services.research.phase8_prospective import list_hypotheses

        return {"hypotheses": list_hypotheses(container.db, limit=min(limit, 100))}

    @app.get("/api/research/shadow/readiness")
    async def shadow_readiness(_u=Depends(get_current_user)):
        from services.research.phase8_prospective import shadow_readiness_summary

        return shadow_readiness_summary(container.db)

    # ------------------------------------------------------------------ Phase 10 Options Catalogue, Live Stream & Admin P&L
    @app.get("/api/options/expiries")
    async def api_options_expiries(root: str = "CRUDEOIL", _u=Depends(get_current_user)):
        exps = await container.market_port.options_expiries(root.upper())
        return {"root": root.upper(), "expiries": [e.isoformat() for e in exps], "source": "mcx-gateway"}

    @app.get("/api/options/contracts")
    async def api_options_contracts(
        root: str = "CRUDEOIL",
        expiry: str | None = None,
        option_type: str | None = None,
        _u=Depends(get_current_user),
    ):
        contracts = await container.market_port.options_contracts(
            root.upper(),
            expiry=expiry,
            option_type=option_type.upper() if option_type else None,
        )
        return {
            "root": root.upper(),
            "expiry": expiry,
            "option_type": option_type.upper() if option_type else None,
            "count": len(contracts),
            "contracts": [c.model_dump(mode="json") for c in contracts],
            "source": "mcx-gateway",
        }

    @app.get("/api/options/quote/{trading_symbol}")
    async def api_option_quote(trading_symbol: str, _u=Depends(get_current_user)):
        q = await container.market_port.quote(trading_symbol.upper())
        return {**q.model_dump(mode="json"), "source": "mcx-gateway"}

    @app.get("/api/options/candles/{trading_symbol}")
    async def api_option_candles(
        trading_symbol: str,
        timeframe: str = "15m",
        limit: int = 100,
        _u=Depends(get_current_user),
    ):
        series = await container.market_port.history_candles(trading_symbol.upper(), timeframe, limit=limit)
        return {**series.model_dump(mode="json"), "source": "mcx-gateway"}

    @app.get("/api/stream/market")
    async def stream_market_sse(symbol: str = "CRUDEOIL", interval_s: float = 3.0, _u=Depends(get_current_user)):
        """Authenticated SSE proxy streaming live MCX quotes without exposing MCX_INTERNAL_API_KEY."""
        import asyncio
        import json
        from fastapi.responses import StreamingResponse

        poll_s = max(2.0, min(interval_s, 15.0))
        sym = symbol.upper()

        async def _gen():
            for _ in range(120):
                try:
                    q = await container.market_port.quote(sym)
                    payload = {
                        "type": "quote",
                        "symbol": sym,
                        "source": "mcx-gateway",
                        "data_status": q.data_status.value,
                        "exchange_timestamp": q.exchange_timestamp.isoformat(),
                        "received_at": q.received_at.isoformat(),
                        "ltp": q.data.ltp,
                        "bid": q.data.bid,
                        "ask": q.data.ask,
                        "volume": q.data.volume,
                        "open_interest": q.data.open_interest,
                        "security_id": q.contract.security_id if q.contract else None,
                        "canonical_symbol": q.contract.canonical_symbol if q.contract else None,
                    }
                    yield f"data: {json.dumps(payload)}\n\n"
                except Exception as exc:
                    err_payload = {
                        "type": "status",
                        "symbol": sym,
                        "source": "mcx-gateway",
                        "data_status": "UNAVAILABLE",
                        "error": type(exc).__name__,
                    }
                    yield f"data: {json.dumps(err_payload)}\n\n"
                await asyncio.sleep(poll_s)

        return StreamingResponse(_gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/orders")
    async def list_admin_orders(
        instrument: str | None = None,
        option_type: str | None = None,
        side: str | None = None,
        status: str | None = None,
        origin: str | None = None,
        position_effect: str | None = None,
        search: str | None = None,
        day: str | None = None,
        limit: int = 50,
        offset: int = 0,
        _u=Depends(require_role(Role.OWNER, Role.RESEARCHER, Role.VIEWER)),
    ):
        from sqlalchemy import desc, func, or_, select
        from packages.db.models import OrderRow

        lim = max(1, min(limit, 200))
        off = max(0, offset)
        stmt = select(OrderRow)
        cnt_stmt = select(func.count()).select_from(OrderRow)
        filters = []
        if instrument:
            filters.append(OrderRow.instrument == instrument.upper())
        if option_type:
            filters.append(OrderRow.option_type == option_type.upper())
        if side:
            filters.append(OrderRow.side == side.upper())
        if status:
            filters.append(OrderRow.status == status.upper())
        if origin:
            filters.append(OrderRow.origin == origin.upper())
        if position_effect:
            filters.append(OrderRow.position_effect == position_effect.upper())
        if search:
            like = f"%{search.strip()}%"
            filters.append(or_(
                OrderRow.client_order_id.ilike(like),
                OrderRow.exchange_order_id.ilike(like),
                OrderRow.canonical_symbol.ilike(like),
                OrderRow.trading_symbol.ilike(like),
                OrderRow.security_id.ilike(like),
            ))
        if filters:
            stmt = stmt.where(*filters)
            cnt_stmt = cnt_stmt.where(*filters)

        with container.db.session() as s:
            total = int(s.execute(cnt_stmt).scalar_one() or 0)
            rows = s.execute(stmt.order_by(desc(OrderRow.created_at)).offset(off).limit(lim)).scalars().all()

        items = []
        for r in rows:
            ist_dt = timeutil.to_ist(r.created_at) if r.created_at else None
            if day and (not ist_dt or ist_dt.date().isoformat() != day):
                continue
            items.append({
                "client_order_id": r.client_order_id,
                "exchange_order_id": r.exchange_order_id,
                "instrument": r.instrument,
                "canonical_symbol": r.canonical_symbol,
                "trading_symbol": r.trading_symbol,
                "security_id": r.security_id,
                "expiry": r.expiry,
                "asset_class": r.asset_class or "legacy",
                "option_type": r.option_type,
                "strike_inr": r.strike_inr,
                "side": r.side,
                "position_effect": r.position_effect,
                "order_type": r.order_type,
                "lots": r.lots,
                "units_per_lot": r.units_per_lot,
                "filled_lots": r.filled_lots,
                "limit_price": r.limit_price,
                "average_fill_price": r.average_fill_price,
                "fees_inr": round(float(r.fees_inr or 0.0), 2),
                "status": r.status,
                "origin": r.origin,
                "risk_decision_id": r.risk_decision_id,
                "trade_proposal_id": r.trade_proposal_id,
                "reject_reason": r.reject_reason,
                "exit_trigger": r.exit_trigger,
                "created_at_utc": r.created_at.isoformat() if r.created_at else None,
                "created_at_ist": ist_dt.isoformat() if ist_dt else None,
            })
        return {"total": total, "limit": lim, "offset": off, "orders": items, "timezone": "Asia/Kolkata"}

    @app.get("/api/orders/{order_id}")
    async def get_admin_order_detail(order_id: str, _u=Depends(require_role(Role.OWNER, Role.RESEARCHER, Role.VIEWER))):
        from sqlalchemy import asc, select
        from packages.db.models import FillRow, OrderEventRow, OrderRow, RiskDecisionRow, TradeProposalRow

        with container.db.session() as s:
            r = s.execute(select(OrderRow).where(OrderRow.client_order_id == order_id)).scalar_one_or_none()
            if not r:
                raise HTTPException(status_code=404, detail="Order not found")
            events = s.execute(select(OrderEventRow).where(OrderEventRow.client_order_id == order_id).order_by(asc(OrderEventRow.at))).scalars().all()
            fills = s.execute(select(FillRow).where(FillRow.client_order_id == order_id).order_by(asc(FillRow.filled_at))).scalars().all()
            risk = s.execute(select(RiskDecisionRow).where(RiskDecisionRow.risk_decision_id == r.risk_decision_id)).scalar_one_or_none() if r.risk_decision_id else None
            prop = s.execute(select(TradeProposalRow).where(TradeProposalRow.trade_proposal_id == r.trade_proposal_id)).scalar_one_or_none() if r.trade_proposal_id else None
        return {
            "order": {
                "client_order_id": r.client_order_id,
                "exchange_order_id": r.exchange_order_id,
                "instrument": r.instrument,
                "canonical_symbol": r.canonical_symbol,
                "trading_symbol": r.trading_symbol,
                "security_id": r.security_id,
                "expiry": r.expiry,
                "asset_class": r.asset_class or "legacy",
                "option_type": r.option_type,
                "strike_inr": r.strike_inr,
                "side": r.side,
                "position_effect": r.position_effect,
                "order_type": r.order_type,
                "lots": r.lots,
                "units_per_lot": r.units_per_lot,
                "filled_lots": r.filled_lots,
                "limit_price": r.limit_price,
                "reference_price": r.reference_price,
                "stop_price": r.stop_price,
                "target_price": r.target_price,
                "average_fill_price": r.average_fill_price,
                "fees_inr": round(float(r.fees_inr or 0.0), 2),
                "status": r.status,
                "origin": r.origin,
                "reject_reason": r.reject_reason,
                "exit_trigger": r.exit_trigger,
                "created_at_utc": r.created_at.isoformat() if r.created_at else None,
                "created_at_ist": timeutil.to_ist(r.created_at).isoformat() if r.created_at else None,
                "payload": r.payload,
            },
            "events": [{"event_id": e.event_id, "event_type": e.event_type, "status": e.status, "at": e.at.isoformat(), "source": e.source, "payload": e.payload} for e in events],
            "fills": [{"fill_id": f.fill_id, "lots": f.lots, "price": f.price, "fees_inr": f.fees_inr, "is_partial": f.is_partial, "filled_at": f.filled_at.isoformat()} for f in fills],
            "risk_decision": (
                {
                    "risk_decision_id": risk.risk_decision_id,
                    "verdict": risk.verdict,
                    "reason": risk.reason,
                    "failed_rules": risk.failed_rules,
                    "computed_lots": getattr(risk, "computed_lots", None),
                    "estimated_risk_inr": getattr(risk, "estimated_risk_inr", None),
                    "estimated_cost_inr": getattr(risk, "estimated_cost_inr", None),
                    "policy_version": getattr(risk, "policy_version", None),
                }
                if risk
                else None
            ),
            "proposal": ({"trade_proposal_id": prop.trade_proposal_id, "decision_id": prop.decision_id, "strategy_id": prop.strategy_id, "notes": prop.notes} if prop else None),
        }

    @app.get("/api/trades")
    async def list_trades(status: str | None = None, limit: int = 50, _u=Depends(get_current_user)):
        from sqlalchemy import desc, select
        from packages.db.models import PositionRow

        stmt = select(PositionRow)
        if status:
            stmt = stmt.where(PositionRow.status == status.upper())
        with container.db.session() as s:
            rows = s.execute(stmt.order_by(desc(PositionRow.opened_at)).limit(max(1, min(limit, 200)))).scalars().all()
        return {
            "trades": [
                {
                    "position_id": p.position_id,
                    "instrument": p.instrument,
                    "canonical_symbol": p.canonical_symbol,
                    "trading_symbol": p.trading_symbol,
                    "security_id": p.security_id,
                    "expiry": p.expiry,
                    "asset_class": p.asset_class or "legacy",
                    "option_type": p.option_type,
                    "strike_inr": p.strike_inr,
                    "side": p.side,
                    "position_effect": p.position_effect,
                    "lots": p.lots,
                    "units_per_lot": p.units_per_lot,
                    "entry_average_price": p.entry_average_price,
                    "exit_average_price": p.exit_average_price,
                    "stop_price": p.stop_price,
                    "target_price": p.target_price,
                    "realized_pnl_inr": round(float(p.realized_pnl_inr or 0.0), 2),
                    "fees_inr": round(float(p.fees_inr or 0.0), 2),
                    "status": p.status,
                    "origin": p.origin or "PAPER",
                    "exit_reason": p.exit_reason,
                    "opened_at_ist": timeutil.to_ist(p.opened_at).isoformat() if p.opened_at else None,
                    "closed_at_ist": timeutil.to_ist(p.closed_at).isoformat() if p.closed_at else None,
                }
                for p in rows
            ],
            "timezone": "Asia/Kolkata",
        }

    @app.get("/api/portfolio/summary")
    async def portfolio_summary(_u=Depends(get_current_user)):
        from sqlalchemy import func, select
        from packages.db.models import FillRow, OrderRow, PositionRow

        with container.db.session() as s:
            total_orders = int(s.execute(select(func.count()).select_from(OrderRow)).scalar_one() or 0)
            filled_orders = int(s.execute(select(func.count()).select_from(OrderRow).where(OrderRow.status == "FILLED")).scalar_one() or 0)
            rejected_orders = int(s.execute(select(func.count()).select_from(OrderRow).where(OrderRow.status.in_(["REJECTED", "CANCELLED", "FAILED"]))).scalar_one() or 0)
            total_fees = float(s.execute(select(func.coalesce(func.sum(OrderRow.fees_inr), 0.0))).scalar_one() or 0.0)
            positions = s.execute(select(PositionRow)).scalars().all()
            fills_count = int(s.execute(select(func.count()).select_from(FillRow)).scalar_one() or 0)

        closed_pos = [p for p in positions if p.status == "CLOSED"]
        open_pos = [p for p in positions if p.status == "OPEN"]
        gross_profit = sum(float(p.realized_pnl_inr or 0.0) for p in closed_pos if float(p.realized_pnl_inr or 0.0) > 0)
        gross_loss = sum(float(p.realized_pnl_inr or 0.0) for p in closed_pos if float(p.realized_pnl_inr or 0.0) < 0)
        realized_pnl = gross_profit + gross_loss
        wins = sum(1 for p in closed_pos if float(p.realized_pnl_inr or 0.0) > 0)
        losses = sum(1 for p in closed_pos if float(p.realized_pnl_inr or 0.0) < 0)
        win_rate = round((wins / len(closed_pos)) * 100.0, 1) if closed_pos else None
        return {
            "currency": "INR",
            "origin": "PAPER",
            "realized_pnl_inr": round(realized_pnl, 2),
            "unrealized_pnl_inr": 0.0,
            "net_pnl_inr": round(realized_pnl - total_fees, 2),
            "fees_inr": round(total_fees, 2),
            "gross_profit_inr": round(gross_profit, 2),
            "gross_loss_inr": round(gross_loss, 2),
            "win_count": wins,
            "loss_count": losses,
            "win_rate_pct": win_rate,
            "total_orders": total_orders,
            "filled_orders": filled_orders,
            "rejected_or_cancelled_orders": rejected_orders,
            "fills_count": fills_count,
            "open_positions": len(open_pos),
            "closed_positions": len(closed_pos),
            "mark_status": "PAPER_LEDGER" if not open_pos else "STALE_PENDING_MARK",
            "as_of": timeutil.now_utc().isoformat(),
        }

    @app.get("/api/wallet")
    async def api_wallet(_u=Depends(get_current_user)):
        pf = await container.paper_broker.get_funds()
        return {
            "currency": "INR",
            "paper_wallet": {
                "source": "paper_ledger",
                "is_live": False,
                "starting_balance_inr": round(container.settings.paper_starting_cash_inr, 2),
                "available_cash_inr": pf.available_cash_inr,
                "margin_used_inr": pf.margin_used_inr,
                "as_of": pf.as_of.isoformat(),
                "label": "PAPER WALLET (SIMULATED)",
            },
            "live_broker_funds": {
                "available": False,
                "status": "UNAVAILABLE",
                "message": "Unavailable — broker funds API not connected",
                "is_live": True,
            },
        }

    @app.get("/api/calendar/trades")
    async def calendar_trades(month: str | None = None, _u=Depends(get_current_user)):
        from sqlalchemy import select
        from packages.db.models import OrderRow

        with container.db.session() as s:
            rows = s.execute(select(OrderRow)).scalars().all()
        buckets: dict[str, dict] = {}
        for r in rows:
            if not r.created_at:
                continue
            d_str = timeutil.to_ist(r.created_at).date().isoformat()
            if month and not d_str.startswith(month):
                continue
            b = buckets.setdefault(d_str, {"date_ist": d_str, "orders": 0, "filled": 0, "fees_inr": 0.0})
            b["orders"] += 1
            if r.status == "FILLED":
                b["filled"] += 1
            b["fees_inr"] = round(b["fees_inr"] + float(r.fees_inr or 0.0), 2)
        return {"timezone": "Asia/Kolkata", "month": month, "days": sorted(buckets.values(), key=lambda x: x["date_ist"], reverse=True)}

    @app.get("/api/automation/status")
    async def automation_status(_u=Depends(get_current_user)):
        cfg = container.settings
        auto_exec_ok = bool(cfg.paper_auto_execute and not cfg.kill_switch_enabled and cfg.trading_mode.value == "PAPER")
        reasons = []
        if not cfg.live_trading_enabled:
            reasons.append("LIVE_EXECUTION_DISABLED")
        if not cfg.paper_auto_execute:
            reasons.append("PAPER_AUTO_EXECUTE_DISABLED")
        if cfg.kill_switch_enabled:
            reasons.append("KILL_SWITCH_ACTIVE")
        return {
            "trading_mode": cfg.trading_mode.value,
            "options_only_enforced": True,
            "auto_analysis_enabled": bool(cfg.autonomous_research_enabled),
            "auto_proposals_enabled": bool(cfg.autonomous_research_enabled),
            "paper_auto_execute_enabled": bool(cfg.paper_auto_execute),
            "live_execution_enabled": bool(cfg.live_trading_enabled),
            "kill_switch_active": bool(cfg.kill_switch_enabled),
            "effective_status": "PAPER_AUTO_ENABLED" if auto_exec_ok else "DISABLED",
            "status_banner": (
                "AUTO EXECUTION: DISABLED — PAPER AUTO EXECUTION NOT AUTHORIZED"
                if not cfg.paper_auto_execute
                else "AUTO EXECUTION: PAPER MODE ONLY (LIVE EXECUTION NOT ENABLED)"
            ),
            "reason_codes": reasons,
            "as_of": timeutil.now_utc().isoformat(),
        }

    @app.get("/api/decisions/{decision_id}")
    async def get_decision_detail(decision_id: str, _u=Depends(get_current_user)):
        from sqlalchemy import select
        from packages.db.models import DecisionPacketRow, LLMDecisionRow

        with container.db.session() as s:
            pkt = s.execute(select(DecisionPacketRow).where(DecisionPacketRow.decision_id == decision_id)).scalar_one_or_none()
            llm = s.execute(select(LLMDecisionRow).where(LLMDecisionRow.decision_id == decision_id)).scalar_one_or_none()
        if not pkt and not llm:
            raise HTTPException(status_code=404, detail="Decision not found")
        return {
            "decision_id": decision_id,
            "packet": pkt.payload if pkt else None,
            "llm_decision": ({"decision": llm.action, "rationale": llm.rationale, "model": llm.model_name} if llm else None),
        }

    # ------------------------------------------------------------------ WhatsApp (Baileys) Notifications & Branded PDF Reports
    @app.get("/api/whatsapp/status")
    async def whatsapp_status(_u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier

        return await WhatsAppNotifier(container.settings).status()

    @app.post("/api/whatsapp/connect")
    async def whatsapp_connect(request: Request, _u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier

        body = {}
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            return await WhatsAppNotifier(container.settings).connect(reset_auth=bool(body.get("reset_auth")))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"WhatsApp service error: {exc}")

    @app.post("/api/whatsapp/logout")
    async def whatsapp_logout(_u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier

        try:
            return await WhatsAppNotifier(container.settings).logout()
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"WhatsApp service error: {exc}")

    @app.get("/api/whatsapp/groups")
    async def whatsapp_groups(_u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier

        try:
            return await WhatsAppNotifier(container.settings).groups()
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"WhatsApp service error: {exc}")

    @app.post("/api/whatsapp/config")
    async def whatsapp_update_config(request: Request, _u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier

        body = await request.json()
        try:
            return await WhatsAppNotifier(container.settings).update_config(body)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"WhatsApp service error: {exc}")

    @app.post("/api/whatsapp/test")
    async def whatsapp_send_test(_u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier

        now_ist = timeutil.to_ist(timeutil.now_utc()).strftime("%d-%b-%Y %H:%M:%S IST")
        msg = (
            "✅ *StillWorks WhatsApp Test Alert*\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🚀 Notifications are connected and working smoothly!\n"
            f"🕒 *Time:* {now_ist}\n"
            f"🏷️ *Mode:* {container.settings.trading_mode.value} · Paper Auto-Execute: {'ON' if container.settings.paper_auto_execute else 'OFF'} · Real Money: OFF\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "💡 Try commands: `!last` · `!pnl` · `!positions` · `!price` · `!status` · `!report` · `!help`"
        )
        return await WhatsAppNotifier(container.settings).send_text(msg)

    @app.post("/api/whatsapp/market-alert")
    async def whatsapp_market_alert(event: str = "OPEN", _u=Depends(require_role(Role.OWNER))):
        from services.notifications.whatsapp import WhatsAppNotifier, build_market_summary_from_db, format_market_event

        quotes = []
        for sym in container.settings.watchlist:
            try:
                q = await container.market_port.quote(sym)
                quotes.append(
                    {
                        "symbol": sym,
                        "canonical_symbol": q.contract.canonical_symbol if q.contract else sym,
                        "ltp": q.data.ltp,
                        "previous_close": q.data.previous_close,
                        "open": q.data.open,
                        "high": q.data.high,
                        "low": q.data.low,
                        "volume": q.data.volume,
                        "open_interest": q.data.open_interest,
                    }
                )
            except Exception as wa_exc:
                import logging

                logging.getLogger(__name__).debug("WhatsApp manual order notify skipped: %s", wa_exc)
        if not quotes:
            quotes = build_market_summary_from_db(container.db, timeutil.to_ist(timeutil.now_utc()).date())
        return await WhatsAppNotifier(container.settings).send_text(format_market_event(event.upper(), quotes))

    @app.post("/api/whatsapp/send-report")
    async def whatsapp_send_report(report_date: str | None = None, _u=Depends(require_role(Role.OWNER))):
        from datetime import date as _date
        from services.notifications.whatsapp import WhatsAppNotifier

        target = timeutil.to_ist(timeutil.now_utc()).date()
        if report_date:
            try:
                target = _date.fromisoformat(report_date[:10])
            except ValueError:
                raise HTTPException(status_code=422, detail="report_date must be YYYY-MM-DD")
        return await WhatsAppNotifier(container.settings).send_eod_report(container.db, target)

    @app.get("/api/whatsapp/report-preview")
    async def whatsapp_report_preview(report_date: str | None = None, _u=Depends(require_role(Role.OWNER))):
        from datetime import date as _date
        from fastapi.responses import Response
        from services.notifications.pdf_report import generate_eod_pdf_bytes
        from services.notifications.whatsapp import build_market_summary_from_db, load_day_records

        target = timeutil.to_ist(timeutil.now_utc()).date()
        if report_date:
            try:
                target = _date.fromisoformat(report_date[:10])
            except ValueError:
                raise HTTPException(status_code=422, detail="report_date must be YYYY-MM-DD")
        orders, positions = load_day_records(container.db, target)
        ms = build_market_summary_from_db(container.db, target)
        pdf_bytes = generate_eod_pdf_bytes(
            report_date_ist=target,
            orders=orders,
            positions=positions,
            market_summary=ms,
            trading_mode=container.settings.trading_mode.value,
            live_trading_enabled=container.settings.live_trading_enabled,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="StillWorks_EOD_Report_{target.isoformat()}.pdf"'},
        )

    @app.post("/api/whatsapp/command")
    async def whatsapp_incoming_command(request: Request):
        """Internal webhook invoked by the Baileys WhatsApp container on group commands."""
        from services.notifications.whatsapp import handle_group_command

        expected = (
            container.settings.whatsapp_internal_token.get_secret_value()
            if container.settings.whatsapp_internal_token
            else ""
        )
        if expected and request.headers.get("x-wa-token", "") != expected:
            raise HTTPException(status_code=401, detail="Invalid WhatsApp internal token")
        body = await request.json()
        text = str(body.get("text") or "").strip()
        latest_quotes: dict[str, dict] = {}
        if text.lower().startswith(("!price", "!quote")):
            for sym in container.settings.watchlist:
                try:
                    q = await container.market_port.quote(sym)
                    latest_quotes[sym] = {
                        "symbol": sym,
                        "canonical_symbol": q.contract.canonical_symbol if q.contract else sym,
                        "ltp": q.data.ltp,
                        "previous_close": q.data.previous_close,
                        "open": q.data.open,
                        "high": q.data.high,
                        "low": q.data.low,
                        "volume": q.data.volume,
                        "open_interest": q.data.open_interest,
                    }
                except Exception:
                    pass
        return handle_group_command(
            text,
            db=container.db,
            settings=container.settings,
            latest_quotes=latest_quotes or None,
        )

    @app.websocket("/ws/stream")
    async def ws_stream(websocket: WebSocket):
        await websocket.accept()
        try:
            q = await container.market_port.quote(container.settings.default_instrument)
            await websocket.send_json({"type": "quote", "data": q.model_dump(mode="json")})
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            return

    return app


app = create_app()

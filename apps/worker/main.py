"""Durable asynchronous research & autonomous operations worker (max_concurrency=1, PAPER mode only)."""

from __future__ import annotations

import asyncio
import os
import signal
import socket
from datetime import date

# Enforce single-threaded numerical libraries so the worker never starves the VPS
for _env_key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env_key, "1")

from apps.api.state import AppContainer
from packages.common import timeutil
from packages.common.logging import configure_logging, get_logger
from packages.common.version import resolve_git_commit
from packages.integrations.mcx.ws_client import McxWebSocketClient
from services.operations.supervisor import generate_eod_synthesis_report, sync_contracts_to_db
from services.research.jobs import (
    JobCancelledError,
    cancel_job_at_checkpoint,
    claim_next_job,
    execute_research_job,
    fail_job,
    record_worker_heartbeat,
)
from services.research.phase7_validation import reconcile_shadow_outcomes


async def run_worker(poll_seconds: float = 3.0) -> None:
    configure_logging()
    log = get_logger("stillworks.worker")
    container = AppContainer.create()
    cfg = container.settings
    sup = container.supervisor
    stop_event = asyncio.Event()
    worker_id = f"worker-{socket.gethostname()}-{os.getpid()}"
    version = resolve_git_commit()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    log.info(
        "Autonomous operations worker started: id=%s mode=%s market=%s max_concurrency=1 live_trading=%s",
        worker_id,
        cfg.trading_mode.value,
        cfg.market_data_mode,
        cfg.live_trading_enabled,
    )

    ws_client: McxWebSocketClient | None = None
    ws_task: asyncio.Task | None = None

    async def _on_ws_event(event) -> None:
        freshness = event.data_status.value if event.data_status else "UNKNOWN"
        sup.mark_attempt(
            "market_feed_ws",
            success=True,
            data_freshness=freshness,
            details={"last_symbol": event.symbol, "last_type": event.type},
        )
        if container.tick_recorder.enabled:
            await container.tick_recorder.record(event)
            sup.mark_attempt("tick_recorder", success=True, data_freshness=freshness)

    def _ensure_ws_task(enabled: bool) -> None:
        nonlocal ws_client, ws_task
        can_run = enabled and cfg.market_data_mode == "live" and cfg.has_mcx_credentials()
        if can_run and (ws_task is None or ws_task.done()):
            ws_client = McxWebSocketClient(cfg, on_event=_on_ws_event)
            ws_task = asyncio.create_task(ws_client.run_forever())
            sup.mark_attempt("market_feed_ws", success=True, details={"state": "STARTED"})
        elif not can_run and ws_task is not None and not ws_task.done():
            ws_task.cancel()
            ws_task = None
            ws_client = None

    last_completed_id: str | None = None
    last_err: str | None = None
    last_news_poll = -1e9
    last_contract_sync = -1e9
    last_backfill = -1e9
    last_options_poll = -1e9
    last_research_run = -1e9
    last_shadow_obs = -1e9
    last_shadow_rec = -1e9
    last_rest_health = -1e9
    last_snapshot_persist = -1e9
    last_eod_date: date | None = None

    while not stop_event.is_set():
        record_worker_heartbeat(
            container.db,
            worker_id,
            version,
            "IDLE",
            current_job_id=None,
            last_completed_job_id=last_completed_id,
            last_error=last_err,
        )

        # Apply any operator start/stop overrides persisted in DB
        try:
            overrides = sup.load_control_overrides(container.db)
            for sid, en in overrides.items():
                if sid == "tick_recorder":
                    container.tick_recorder.enable() if en else container.tick_recorder.disable()
                elif sid == "options_collector":
                    container.options_collector.start() if en else container.options_collector.stop()
                elif sid == "shadow_observer" and container.shadow_observer:
                    container.shadow_observer.start() if en else container.shadow_observer.stop()
                try:
                    sup.set_enabled(sid, en)
                except ValueError:
                    pass
        except Exception as exc:
            log.debug("Control override sync skipped: %s", exc)

        # Claim at most 1 heavy research job at a time
        job = claim_next_job(container.db, worker_id)
        if job is not None:
            jid = job["job_id"]
            record_worker_heartbeat(container.db, worker_id, version, "BUSY", current_job_id=jid)
            log.info("Claimed research job %s (%s %s %s)", jid, job["job_type"], job["instrument"], job["timeframe"])
            try:
                await asyncio.to_thread(execute_research_job, container.db, job, worker_id)
                last_completed_id = jid
                last_err = None
                log.info("Completed research job %s", jid)
            except JobCancelledError:
                cancel_job_at_checkpoint(container.db, jid)
                log.info("Cancelled research job %s at checkpoint", jid)
            except ValueError as exc:
                last_err = f"VALIDATION_ERROR: {exc}"
                fail_job(container.db, jid, "VALIDATION_ERROR", str(exc), retryable=False)
                log.warning("Job %s failed validation: %s", jid, exc)
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                fail_job(container.db, jid, type(exc).__name__, str(exc), retryable=True)
                log.warning("Job %s failed: %s", jid, last_err)
            continue

        now_m = loop.time()

        # 1. WebSocket stream & TickRecorder supervision
        _ensure_ws_task(sup._services["market_feed_ws"].enabled)

        # 2. MCX REST health check (every 60s)
        if sup._services["market_feed_rest"].enabled and (now_m - last_rest_health >= 60.0):
            try:
                h = await container.market_port.health()
                sup.mark_attempt(
                    "market_feed_rest",
                    success=h.upstream_reachable,
                    error=None if h.upstream_reachable else "Upstream unreachable",
                    data_freshness=h.data_status.value if h.data_status else "UNKNOWN",
                    lag_seconds=h.seconds_since_last_tick,
                    details={"session_open": h.session_open, "session_phase": h.session_phase, "ws": h.websocket_state},
                )
            except Exception as exc:
                sup.mark_attempt("market_feed_rest", success=False, error=f"{type(exc).__name__}: {exc}")
            last_rest_health = now_m

        # 3. Contract & expiry calendar sync
        if sup._services["contract_calendar_sync"].enabled and (now_m - last_contract_sync >= cfg.contract_sync_interval_seconds):
            try:
                res = await sync_contracts_to_db(container.db, container.market_port, cfg.watchlist)
                sup.mark_attempt("contract_calendar_sync", success=True, details=res)
            except Exception as exc:
                sup.mark_attempt("contract_calendar_sync", success=False, error=f"{type(exc).__name__}: {exc}")
            last_contract_sync = now_m

        # 4. Scheduled incremental candle backfill (15m, 1h, 1d)
        if sup._services["historical_backfill"].enabled and (now_m - last_backfill >= cfg.backfill_interval_seconds):
            try:
                for inst in cfg.watchlist:
                    for tf in ("15m", "1h", "1d"):
                        await container.backfill_service.run_backfill(instrument=inst, timeframe=tf, days_back=7)
                sup.mark_attempt("historical_backfill", success=True, details={"instruments": cfg.watchlist})
            except Exception as exc:
                sup.mark_attempt("historical_backfill", success=False, error=f"{type(exc).__name__}: {exc}")
            last_backfill = now_m

        # 5. Prospective options chain snapshot collection
        if sup._services["options_collector"].enabled and (now_m - last_options_poll >= cfg.options_collector_interval_seconds):
            try:
                results = {}
                for inst in cfg.watchlist:
                    results[inst] = await container.options_collector.collect_once(inst)
                sup.mark_attempt("options_collector", success=True, details={"last_results": results})
            except Exception as exc:
                sup.mark_attempt("options_collector", success=False, error=f"{type(exc).__name__}: {exc}")
            last_options_poll = now_m

        # 6. Public news & event intelligence poll
        if sup._services["news_intelligence"].enabled and (now_m - last_news_poll >= cfg.news_poll_interval_seconds):
            try:
                added = await container.poll_news()
                sup.mark_attempt("news_intelligence", success=True, details={"last_added": added})
                log.info("News poll completed: added=%d", added)
            except Exception as exc:
                sup.mark_attempt("news_intelligence", success=False, error=f"{type(exc).__name__}: {exc}")
                log.warning("News poll error: %s", type(exc).__name__)
            last_news_poll = now_m

        # 7. Autonomous non-executing research cycle (20 agents + ML + Black-76 + DeepSeek)
        if sup._services["autonomous_research"].enabled and (now_m - last_research_run >= cfg.autonomous_research_interval_seconds):
            try:
                for inst in cfg.watchlist:
                    await container.run_research_cycle(inst)
                sup.mark_attempt("autonomous_research", success=True, details={"instruments": cfg.watchlist})
            except Exception as exc:
                sup.mark_attempt("autonomous_research", success=False, error=f"{type(exc).__name__}: {exc}")
            last_research_run = now_m

        # 8. Prospective shadow observer (strictly observe-only, zero broker calls)
        if sup._services["shadow_observer"].enabled and container.shadow_observer and (now_m - last_shadow_obs >= cfg.shadow_observer_interval_seconds):
            try:
                obs = {}
                for inst in cfg.watchlist:
                    obs[inst] = await asyncio.to_thread(container.shadow_observer.observe_once, inst, "15m")
                sup.mark_attempt("shadow_observer", success=True, details={"last_results": obs})
            except Exception as exc:
                sup.mark_attempt("shadow_observer", success=False, error=f"{type(exc).__name__}: {exc}")
            last_shadow_obs = now_m

        # 9. Exact-contract closed-candle shadow outcome reconciler
        if sup._services["shadow_reconciler"].enabled and (now_m - last_shadow_rec >= cfg.shadow_reconcile_interval_seconds):
            try:
                rec = {}
                for inst in cfg.watchlist:
                    candles = container.backfill_service.load_latest_candles(instrument=inst, timeframe="15m", limit=200)
                    rec[inst] = await asyncio.to_thread(reconcile_shadow_outcomes, container.db, candles)
                sup.mark_attempt("shadow_reconciler", success=True, details={"last_reconciled": rec})
            except Exception as exc:
                sup.mark_attempt("shadow_reconciler", success=False, error=f"{type(exc).__name__}: {exc}")
            last_shadow_rec = now_m

        # 10. Scheduled EOD synthesis report (once per IST trading day after configured IST time)
        if sup._services["eod_synthesis"].enabled:
            ist_now = timeutil.to_ist(timeutil.now_utc())
            if (
                ist_now.weekday() < 5
                and last_eod_date != ist_now.date()
                and (ist_now.hour, ist_now.minute) >= (cfg.eod_synthesis_hour_ist, cfg.eod_synthesis_minute_ist)
            ):
                try:
                    rep = await asyncio.to_thread(generate_eod_synthesis_report, container.db, cfg, cfg.default_instrument)
                    last_eod_date = ist_now.date()
                    sup.mark_attempt("eod_synthesis", success=True, details={"last_report_id": rep["report_id"]})
                except Exception as exc:
                    sup.mark_attempt("eod_synthesis", success=False, error=f"{type(exc).__name__}: {exc}")

        # 11. Persist live operational snapshot for API/Dashboard visibility (every 15s)
        if now_m - last_snapshot_persist >= 15.0:
            try:
                sup.persist_worker_snapshot(container.db)
            except Exception as exc:
                log.debug("Operations snapshot persist error: %s", exc)
            last_snapshot_persist = now_m

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            continue

    if ws_task is not None and not ws_task.done():
        ws_task.cancel()
        try:
            await ws_task
        except asyncio.CancelledError:
            pass

    record_worker_heartbeat(
        container.db,
        worker_id,
        version,
        "STOPPED",
        current_job_id=None,
        last_completed_job_id=last_completed_id,
        last_error=last_err,
    )
    await container.market_port.aclose()
    log.info("Autonomous operations worker stopped cleanly")


if __name__ == "__main__":
    asyncio.run(run_worker())

"""Durable asynchronous research & autonomous operations worker (max_concurrency=1, PAPER mode only)."""

from __future__ import annotations

import asyncio
import os
import signal
import socket
import threading
from collections import deque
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


async def run_worker(
    poll_seconds: float = 3.0,
    *,
    container: AppContainer | None = None,
    stop_event: asyncio.Event | None = None,
    heartbeat_interval_s: float = 5.0,
    snapshot_interval_s: float = 15.0,
    per_call_timeout_s: float = 15.0,
    backfill_batch_budget_s: float = 45.0,
    shutdown_grace_s: float = 5.0,
) -> dict:
    configure_logging()
    log = get_logger("stillworks.worker")
    own_container = container is None
    container = container or AppContainer.create()
    cfg = container.settings
    sup = container.supervisor
    stop_event = stop_event or asyncio.Event()
    worker_id = f"worker-{socket.gethostname()}-{os.getpid()}"
    version = resolve_git_commit()

    loop = asyncio.get_running_loop()
    if own_container:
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
    seen_restart_nonces: set[str] = set()
    backfill_inflight: set[tuple[str, str]] = set()
    backfill_queue: deque[tuple[str, str]] = deque(
        (inst, tf) for inst in cfg.watchlist for tf in ("15m", "1h", "1d")
    )
    periodic_tasks: dict[str, asyncio.Task] = {}
    inflight_threads: dict[str, tuple[asyncio.Task, threading.Event]] = {}

    async def _on_ws_event(event) -> None:
        freshness = event.data_status.value if event.data_status else "UNKNOWN"
        ts_iso = event.exchange_timestamp.isoformat() if event.exchange_timestamp else None
        sup.mark_attempt(
            "market_feed_ws",
            success=True,
            data_freshness=freshness,
            last_data_at=ts_iso,
            details={"last_symbol": event.symbol, "last_type": event.type},
        )
        if container.tick_recorder.enabled:
            await container.tick_recorder.record(event)
            sup.mark_attempt("tick_recorder", success=True, data_freshness=freshness, last_data_at=ts_iso)

    async def _ensure_ws_task(enabled: bool, *, force_restart: bool = False) -> None:
        nonlocal ws_client, ws_task
        can_run = enabled and cfg.market_data_mode == "live" and cfg.has_mcx_credentials()
        if (force_restart or not can_run) and ws_task is not None:
            if ws_client is not None:
                ws_client.stop()
            ws_task.cancel()
            try:
                await asyncio.wait_for(ws_task, timeout=2.0)
            except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
                pass
            ws_task = None
            ws_client = None
        if can_run and (ws_task is None or ws_task.done()):
            ws_client = McxWebSocketClient(cfg, on_event=_on_ws_event)
            ws_task = asyncio.create_task(ws_client.run_forever())
            sup.mark_attempt("market_feed_ws", success=True, details={"state": "STARTED", "client_id": id(ws_client)})

    active_job_task: asyncio.Task | None = None
    active_job_id: str | None = None
    last_completed_id: str | None = None
    last_err: str | None = None
    last_eod_date: date | None = None
    last_wa_open_date: date | None = None
    last_wa_close_date: date | None = None
    last_wa_pdf_date: date | None = None

    async def _run_job(job: dict) -> None:
        nonlocal last_completed_id, last_err
        jid = job["job_id"]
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

    async def _run_thread_bounded(service_key: str, fn, *args, timeout_s: float) -> tuple[bool, object]:
        """Run a blocking function in a thread with cooperative cancel flag; prevent overlapping runs if still alive."""
        existing = inflight_threads.get(service_key)
        if existing is not None:
            t_task, _ = existing
            if not t_task.done():
                raise TimeoutError(f"Previous {service_key} thread still finishing")
            inflight_threads.pop(service_key, None)

        cancel_flag = threading.Event()

        def _runner():
            if cancel_flag.is_set():
                return None
            return fn(*args)

        t_task = asyncio.create_task(asyncio.to_thread(_runner))
        inflight_threads[service_key] = (t_task, cancel_flag)
        try:
            res = await asyncio.wait_for(asyncio.shield(t_task), timeout=timeout_s)
            inflight_threads.pop(service_key, None)
            return True, res
        except asyncio.TimeoutError:
            cancel_flag.set()
            raise

    # Dedicated heartbeat & operations snapshot loop independent of periodic service execution
    hb_stop = asyncio.Event()

    async def _heartbeat_loop() -> None:
        last_snap = -1e9
        while not hb_stop.is_set():
            record_worker_heartbeat(
                container.db,
                worker_id,
                version,
                "BUSY" if active_job_task is not None and not active_job_task.done() else "IDLE",
                current_job_id=active_job_id if active_job_task is not None and not active_job_task.done() else None,
                last_completed_job_id=last_completed_id,
                last_error=last_err,
            )
            now_m = loop.time()
            if now_m - last_snap >= snapshot_interval_s:
                try:
                    sup.persist_worker_snapshot(container.db)
                except Exception as exc:
                    log.debug("Operations snapshot persist error: %s", exc)
                last_snap = now_m
            try:
                await asyncio.wait_for(hb_stop.wait(), timeout=heartbeat_interval_s)
            except asyncio.TimeoutError:
                continue

    heartbeat_task = asyncio.create_task(_heartbeat_loop())

    # Coalesced due-times
    next_due: dict[str, float] = {
        "rest_health": 0.0,
        "contract_sync": 0.0,
        "backfill": 0.0,
        "options": 0.0,
        "news": 0.0,
        "research": 0.0,
        "shadow_obs": 0.0,
        "shadow_rec": 0.0,
        "option_exits": 0.0,
    }

    def _spawn_periodic(key: str, coro_fn) -> None:
        existing = periodic_tasks.get(key)
        if existing is not None and not existing.done():
            return
        periodic_tasks[key] = asyncio.create_task(coro_fn())

    async def _do_rest_health() -> None:
        try:
            h = await asyncio.wait_for(container.market_port.health(), timeout=per_call_timeout_s)
            act = "ACTIVE" if h.session_open else "WAITING_FOR_SESSION"
            sup.mark_attempt(
                "market_feed_rest",
                success=h.upstream_reachable,
                error=None if h.upstream_reachable else "Upstream unreachable",
                data_freshness=h.data_status.value if h.data_status else "UNKNOWN",
                activity_state=act,
                last_data_at=h.last_tick_at.isoformat() if h.last_tick_at else None,
                lag_seconds=h.seconds_since_last_tick,
                details={"session_open": h.session_open, "session_phase": h.session_phase, "ws": h.websocket_state},
            )
        except Exception as exc:
            sup.mark_attempt("market_feed_rest", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["rest_health"] = loop.time() + 60.0

    async def _do_contract_sync() -> None:
        try:
            res = await asyncio.wait_for(sync_contracts_to_db(container.db, container.market_port, cfg.watchlist), timeout=per_call_timeout_s * 2)
            sup.mark_attempt(
                "contract_calendar_sync",
                success=True,
                data_freshness="LIVE",
                last_data_at=timeutil.now_utc().isoformat(),
                details=res,
            )
        except Exception as exc:
            sup.mark_attempt("contract_calendar_sync", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["contract_sync"] = loop.time() + cfg.contract_sync_interval_seconds

    async def _do_backfill() -> None:
        started = loop.time()
        completed_pairs: list[str] = []
        partial = False
        try:
            for _ in range(len(backfill_queue)):
                if (loop.time() - started) >= backfill_batch_budget_s:
                    partial = True
                    break
                inst, tf = backfill_queue[0]
                backfill_queue.rotate(-1)
                pair = (inst, tf)
                if pair in backfill_inflight:
                    continue
                backfill_inflight.add(pair)
                try:
                    rem = max(0.1, backfill_batch_budget_s - (loop.time() - started))
                    await asyncio.wait_for(
                        container.backfill_service.run_backfill(instrument=inst, timeframe=tf, days_back=7),
                        timeout=min(per_call_timeout_s, rem),
                    )
                    completed_pairs.append(f"{inst}:{tf}")
                except asyncio.TimeoutError:
                    partial = True
                    break
                finally:
                    backfill_inflight.discard(pair)
            ok_bf = not partial or bool(completed_pairs)
            sup.mark_attempt(
                "historical_backfill",
                success=ok_bf,
                activity_state="PARTIAL_BUDGET" if partial else "ACTIVE",
                data_freshness="LIVE" if ok_bf else "DEGRADED",
                last_data_at=timeutil.now_utc().isoformat() if ok_bf else None,
                details={"completed": completed_pairs, "partial_budget": partial},
            )
        except Exception as exc:
            sup.mark_attempt("historical_backfill", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["backfill"] = loop.time() + (min(cfg.backfill_interval_seconds, 30) if partial else cfg.backfill_interval_seconds)

    async def _do_options() -> None:
        try:
            results = {}
            for inst in cfg.watchlist:
                results[inst] = await asyncio.wait_for(container.options_collector.collect_once(inst), timeout=per_call_timeout_s)
            all_closed = all(isinstance(v, dict) and v.get("status") == "SKIPPED_SESSION_CLOSED" for v in results.values())
            sup.mark_attempt(
                "options_collector",
                success=True,
                activity_state="WAITING_FOR_SESSION" if all_closed else "ACTIVE",
                data_freshness="SESSION_CLOSED" if all_closed else "LIVE",
                details={"last_results": results},
            )
        except Exception as exc:
            sup.mark_attempt("options_collector", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["options"] = loop.time() + cfg.options_collector_interval_seconds

    async def _do_news() -> None:
        try:
            added = await asyncio.wait_for(container.poll_news(), timeout=per_call_timeout_s * 2)
            sup.mark_attempt(
                "news_intelligence",
                success=True,
                data_freshness="LIVE",
                last_data_at=timeutil.now_utc().isoformat(),
                details={"last_added": added},
            )
            log.info("News poll completed: added=%d", added)
        except Exception as exc:
            sup.mark_attempt("news_intelligence", success=False, error=f"{type(exc).__name__}: {exc}")
            log.warning("News poll error: %s", type(exc).__name__)
        finally:
            next_due["news"] = loop.time() + cfg.news_poll_interval_seconds

    async def _do_research() -> None:
        try:
            for inst in cfg.watchlist:
                await asyncio.wait_for(container.run_research_cycle(inst), timeout=per_call_timeout_s * 3)
            sup.mark_attempt(
                "autonomous_research",
                success=True,
                data_freshness="LIVE",
                last_data_at=timeutil.now_utc().isoformat(),
                details={"instruments": cfg.watchlist},
            )
        except Exception as exc:
            sup.mark_attempt("autonomous_research", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["research"] = loop.time() + cfg.autonomous_research_interval_seconds

    async def _do_shadow_obs() -> None:
        try:
            obs = {}
            bad_statuses: list[str] = []
            for inst in cfg.watchlist:
                active_sec_id: str | None = None
                try:
                    c = await asyncio.wait_for(container.contract_resolver.resolve_active(inst), timeout=per_call_timeout_s)
                    active_sec_id = c.security_id
                except Exception:
                    active_sec_id = None
                _, res = await _run_thread_bounded(
                    f"shadow_obs:{inst}",
                    lambda _inst=inst, _sec=active_sec_id: container.shadow_observer.observe_once(
                        _inst,
                        "15m",
                        security_id=_sec,
                    ),
                    timeout_s=per_call_timeout_s,
                )
                obs[inst] = res
                if isinstance(res, dict) and res.get("status") in ("CONTRACT_AMBIGUOUS", "CONTRACT_ERROR", "CONTRACT_CONTAMINATION"):
                    bad_statuses.append(f"{inst}:{res.get('status')}")
            all_closed = all(isinstance(v, dict) and v.get("status") == "SKIPPED_SESSION_CLOSED" for v in obs.values())
            if bad_statuses:
                sup.mark_attempt(
                    "shadow_observer",
                    success=False,
                    error="; ".join(bad_statuses),
                    activity_state="CONTRACT_AMBIGUOUS",
                    data_freshness="DEGRADED",
                    details={"last_results": obs},
                )
            else:
                sup.mark_attempt(
                    "shadow_observer",
                    success=True,
                    activity_state="WAITING_FOR_SESSION" if all_closed else "ACTIVE",
                    data_freshness="SESSION_CLOSED" if all_closed else "LIVE",
                    details={"last_results": obs},
                )
        except Exception as exc:
            sup.mark_attempt("shadow_observer", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["shadow_obs"] = loop.time() + cfg.shadow_observer_interval_seconds

    async def _do_option_exits() -> None:
        """Monitor OPEN option positions every 30s and auto-close on STOP / TARGET / KILL_SWITCH."""
        try:
            from sqlalchemy import select
            from packages.db.models import PositionRow
            from packages.schemas.enums import OrderOrigin, OrderType
            from packages.schemas.execution import OrderRequest
            from services.execution.options_engine import evaluate_option_exits

            with container.db.session() as s:
                open_rows = s.execute(select(PositionRow).where(PositionRow.status == "OPEN")).scalars().all()
            if not open_rows:
                return
            pos_dicts = [
                {
                    "position_id": p.position_id,
                    "instrument": p.instrument,
                    "security_id": p.security_id,
                    "canonical_symbol": p.canonical_symbol,
                    "trading_symbol": p.trading_symbol,
                    "expiry": p.expiry,
                    "option_type": p.option_type,
                    "strike_inr": p.strike_inr,
                    "side": p.side,
                    "lots": p.lots,
                    "units_per_lot": p.units_per_lot or (100 if p.instrument.upper() == "CRUDEOIL" else 10),
                    "entry_average_price": p.entry_average_price,
                    "stop_price": p.stop_price,
                    "target_price": p.target_price,
                }
                for p in open_rows
                if p.option_type in ("CE", "PE")
            ]
            if not pos_dicts:
                return
            quotes_map = {}
            for p in pos_dicts:
                sym = p["trading_symbol"] or p["canonical_symbol"]
                if not sym or sym in quotes_map:
                    continue
                try:
                    quotes_map[sym] = await asyncio.wait_for(container.market_port.quote(sym), timeout=per_call_timeout_s)
                except Exception as exc:
                    log.debug("Exit monitor quote fetch failed for %s: %s", sym, exc)

            signals = evaluate_option_exits(
                pos_dicts,
                quotes_map,
                kill_switch_active=bool(cfg.kill_switch_enabled),
            )
            pos_by_id = {p["position_id"]: p for p in pos_dicts}
            for sig in signals:
                p = pos_by_id[sig.position_id]
                mult = int(p["units_per_lot"])
                q = quotes_map.get(sig.trading_symbol or sig.canonical_symbol)
                req = OrderRequest(
                    instrument=p["instrument"],
                    canonical_symbol=sig.canonical_symbol,
                    security_id=sig.security_id,
                    expiry=p["expiry"],
                    asset_class="option",
                    option_type=sig.option_type,
                    strike_inr=sig.strike_inr,
                    trading_symbol=sig.trading_symbol,
                    position_effect=sig.position_effect,
                    units_per_lot=mult,
                    total_units=sig.lots_to_close * mult,
                    tick_size_inr=0.1,
                    side=sig.side_to_close,
                    order_type=OrderType.MARKET,
                    lots=sig.lots_to_close,
                    limit_price=sig.observed_price,
                    reference_price=sig.observed_price,
                    exit_trigger=sig.trigger,
                    idempotency_key=f"exit-{sig.position_id}-{sig.trigger}",
                    origin=OrderOrigin.PAPER,
                )
                exit_rec = await container.paper_broker.place_order(
                    req,
                    market_bid=q.data.bid if q else sig.observed_price,
                    market_ask=q.data.ask if q else sig.observed_price,
                    contract_multiplier=mult,
                    tick_size_inr=0.1,
                )
                outcome = None
                if container.repo is not None:
                    outcome = container.repo.save_order_execution(
                        exit_rec,
                        close_position_id=sig.position_id,
                        exit_reason=sig.trigger,
                    )
                log.info("Auto-exit %s executed for %s (%s) @ %s", sig.trigger, sig.trading_symbol or sig.canonical_symbol, sig.position_id, exit_rec.average_fill_price)
                if cfg.whatsapp_notifications_enabled and outcome:
                    try:
                        from services.notifications.whatsapp import WhatsAppNotifier, format_exit_notification

                        wa = WhatsAppNotifier(cfg)
                        st = await wa.status()
                        if st.get("connected") and (st.get("config") or {}).get("notify_orders", True) and (st.get("config") or {}).get("target_group_jid"):
                            msg = format_exit_notification(
                                exit_rec.model_dump(mode="json"),
                                entry_price=outcome["entry_price"],
                                exit_price=outcome["exit_price"],
                                gross_pnl_inr=outcome["gross_pnl_inr"],
                                total_fees_inr=outcome["total_fees_inr"],
                                net_pnl_inr=outcome["net_pnl_inr"],
                                exit_reason=outcome["exit_reason"],
                            )
                            await wa.send_text(msg)
                    except Exception as wa_exc:
                        log.debug("WhatsApp auto-exit notify skipped: %s", wa_exc)
        except Exception as exc:
            log.warning("Option exit monitor error: %s", exc)
        finally:
            next_due["option_exits"] = loop.time() + 30.0

    async def _do_shadow_rec() -> None:
        try:
            rec = {}
            for inst in cfg.watchlist:
                candles = container.backfill_service.load_latest_candles(instrument=inst, timeframe="15m", limit=200)
                _, res = await _run_thread_bounded(
                    f"shadow_rec:{inst}",
                    reconcile_shadow_outcomes,
                    container.db,
                    candles,
                    timeout_s=per_call_timeout_s,
                )
                rec[inst] = res
            sup.mark_attempt(
                "shadow_reconciler",
                success=True,
                data_freshness="LIVE",
                last_data_at=timeutil.now_utc().isoformat(),
                details={"last_reconciled": rec},
            )
        except Exception as exc:
            sup.mark_attempt("shadow_reconciler", success=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            next_due["shadow_rec"] = loop.time() + cfg.shadow_reconcile_interval_seconds

    while not stop_event.is_set():
        # Reap completed heavy research job if finished
        if active_job_task is not None and active_job_task.done():
            try:
                await active_job_task
            except Exception as exc:
                log.warning("Job task exception for %s: %s", active_job_id, exc)
            active_job_task = None
            active_job_id = None

        # Claim at most 1 heavy research job at a time
        if active_job_task is None:
            job = claim_next_job(container.db, worker_id)
            if job is not None:
                active_job_id = job["job_id"]
                log.info("Claimed research job %s (%s %s %s)", active_job_id, job["job_type"], job["instrument"], job["timeframe"])
                active_job_task = asyncio.create_task(_run_job(job))

        # Apply operator start/stop/restart overrides persisted in DB (bounded query)
        ws_force_restart = False
        try:
            overrides = sup.load_control_overrides(container.db)
            for sid, ov in overrides.items():
                en = bool(ov["enabled"])
                nonce = ov.get("restart_nonce")
                is_new_restart = bool(nonce and nonce not in seen_restart_nonces)
                if is_new_restart:
                    seen_restart_nonces.add(nonce)
                    if sid == "market_feed_ws" and en:
                        ws_force_restart = True
                    elif sid == "tick_recorder":
                        container.tick_recorder.disable()
                    elif sid == "options_collector":
                        container.options_collector.stop()
                        container.options_collector._seen_buckets.clear()
                    elif sid == "shadow_observer" and container.shadow_observer:
                        container.shadow_observer.stop()
                        container.shadow_observer._last_attempt_at = None
                        container.shadow_observer._last_attempt_by_instrument.clear()
                if sid == "tick_recorder":
                    container.tick_recorder.enable() if en else container.tick_recorder.disable()
                elif sid == "options_collector":
                    container.options_collector.start() if en else container.options_collector.stop()
                elif sid == "shadow_observer" and container.shadow_observer:
                    container.shadow_observer.start() if en else container.shadow_observer.stop()
                try:
                    sup.set_enabled(sid, en, restarted=is_new_restart)
                except ValueError:
                    pass
        except Exception as exc:
            log.debug("Control override sync skipped: %s", exc)

        now_m = loop.time()

        await _ensure_ws_task(sup._services["market_feed_ws"].enabled, force_restart=ws_force_restart)

        if sup._services["market_feed_rest"].enabled and now_m >= next_due["rest_health"]:
            _spawn_periodic("rest_health", _do_rest_health)
        if sup._services["contract_calendar_sync"].enabled and now_m >= next_due["contract_sync"]:
            _spawn_periodic("contract_sync", _do_contract_sync)
        if sup._services["historical_backfill"].enabled and now_m >= next_due["backfill"]:
            _spawn_periodic("backfill", _do_backfill)
        if sup._services["options_collector"].enabled and now_m >= next_due["options"]:
            _spawn_periodic("options", _do_options)
        if sup._services["news_intelligence"].enabled and now_m >= next_due["news"]:
            _spawn_periodic("news", _do_news)
        if sup._services["autonomous_research"].enabled and now_m >= next_due["research"]:
            _spawn_periodic("research", _do_research)
        if sup._services["shadow_observer"].enabled and container.shadow_observer and now_m >= next_due["shadow_obs"]:
            _spawn_periodic("shadow_obs", _do_shadow_obs)
        if sup._services["shadow_reconciler"].enabled and now_m >= next_due["shadow_rec"]:
            _spawn_periodic("shadow_rec", _do_shadow_rec)
        if cfg.paper_auto_execute and cfg.trading_mode.value == "PAPER" and not cfg.live_trading_enabled and now_m >= next_due["option_exits"]:
            _spawn_periodic("option_exits", _do_option_exits)

        if sup._services["eod_synthesis"].enabled:
            ist_now = timeutil.to_ist(timeutil.now_utc())
            if (
                ist_now.weekday() < 5
                and last_eod_date != ist_now.date()
                and (ist_now.hour, ist_now.minute) >= (cfg.eod_synthesis_hour_ist, cfg.eod_synthesis_minute_ist)
            ):
                try:
                    _, rep = await _run_thread_bounded(
                        "eod_synthesis",
                        generate_eod_synthesis_report,
                        container.db,
                        cfg,
                        cfg.default_instrument,
                        timeout_s=per_call_timeout_s * 2,
                    )
                    if rep:
                        last_eod_date = ist_now.date()
                        sup.mark_attempt("eod_synthesis", success=True, details={"last_report_id": rep["report_id"]})
                except Exception as exc:
                    sup.mark_attempt("eod_synthesis", success=False, error=f"{type(exc).__name__}: {exc}")

        # Scheduled WhatsApp Market Open (09:00 IST), Close (23:55 IST), and Branded EOD PDF (23:56 IST)
        if cfg.whatsapp_notifications_enabled:
            ist_now = timeutil.to_ist(timeutil.now_utc())
            if ist_now.weekday() < 5:
                hm = (ist_now.hour, ist_now.minute)
                if last_wa_open_date != ist_now.date() and (9, 0) <= hm <= (9, 15):
                    try:
                        from services.notifications.whatsapp import WhatsAppNotifier, format_market_event

                        wa = WhatsAppNotifier(cfg)
                        st = await wa.status()
                        if st.get("connected") and (st.get("config") or {}).get("notify_market_open", True) and (st.get("config") or {}).get("target_group_jid"):
                            qs = []
                            for sym in cfg.watchlist:
                                try:
                                    q = await container.market_port.quote(sym)
                                    qs.append({"symbol": sym, "canonical_symbol": q.contract.canonical_symbol if q.contract else sym, "ltp": q.data.ltp, "previous_close": q.data.previous_close, "open": q.data.open, "high": q.data.high, "low": q.data.low, "volume": q.data.volume, "open_interest": q.data.open_interest})
                                except Exception:
                                    pass
                            await wa.send_text(format_market_event("OPEN", qs, ist_now=ist_now))
                            last_wa_open_date = ist_now.date()
                    except Exception as exc:
                        log.debug("WA market open alert skipped: %s", exc)

                if last_wa_close_date != ist_now.date() and (23, 55) <= hm <= (23, 59):
                    try:
                        from services.notifications.whatsapp import WhatsAppNotifier, format_market_event

                        wa = WhatsAppNotifier(cfg)
                        st = await wa.status()
                        if st.get("connected") and (st.get("config") or {}).get("notify_market_close", True) and (st.get("config") or {}).get("target_group_jid"):
                            qs = []
                            for sym in cfg.watchlist:
                                try:
                                    q = await container.market_port.quote(sym)
                                    qs.append({"symbol": sym, "canonical_symbol": q.contract.canonical_symbol if q.contract else sym, "ltp": q.data.ltp, "previous_close": q.data.previous_close, "open": q.data.open, "high": q.data.high, "low": q.data.low, "volume": q.data.volume, "open_interest": q.data.open_interest})
                                except Exception:
                                    pass
                            await wa.send_text(format_market_event("CLOSE", qs, ist_now=ist_now))
                            last_wa_close_date = ist_now.date()
                    except Exception as exc:
                        log.debug("WA market close alert skipped: %s", exc)

                if last_wa_pdf_date != ist_now.date() and hm >= (23, 56):
                    try:
                        from services.notifications.whatsapp import WhatsAppNotifier

                        wa = WhatsAppNotifier(cfg)
                        st = await wa.status()
                        if st.get("connected") and (st.get("config") or {}).get("notify_daily_pdf", True) and (st.get("config") or {}).get("target_group_jid"):
                            await wa.send_eod_report(container.db, ist_now.date())
                            last_wa_pdf_date = ist_now.date()
                    except Exception as exc:
                        log.debug("WA daily PDF alert skipped: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            continue

    # Cooperative graceful shutdown
    hb_stop.set()
    try:
        await asyncio.wait_for(heartbeat_task, timeout=2.0)
    except (asyncio.TimeoutError, Exception):
        heartbeat_task.cancel()

    await _ensure_ws_task(False)
    for t in periodic_tasks.values():
        if not t.done():
            t.cancel()
    for _, (_, cflag) in inflight_threads.items():
        cflag.set()

    pending_bg: list[asyncio.Task] = []
    if active_job_task is not None and not active_job_task.done():
        pending_bg.append(active_job_task)
    for t_task, _ in inflight_threads.values():
        if not t_task.done():
            pending_bg.append(t_task)

    clean_shutdown = True
    if pending_bg:
        done, still_running = await asyncio.wait(pending_bg, timeout=shutdown_grace_s)
        if still_running:
            clean_shutdown = False

    final_status = "STOPPED" if clean_shutdown else "STOP_PENDING"
    record_worker_heartbeat(
        container.db,
        worker_id,
        version,
        final_status,
        current_job_id=active_job_id if not clean_shutdown else None,
        last_completed_job_id=last_completed_id,
        last_error=last_err if clean_shutdown else "Background thread still running on shutdown timeout",
    )
    try:
        sup.persist_worker_snapshot(container.db)
    except Exception:
        pass
    if clean_shutdown:
        await container.market_port.aclose()
    log.info("Autonomous operations worker exit: status=%s clean=%s", final_status, clean_shutdown)
    return {"final_status": final_status, "clean_shutdown": clean_shutdown}


if __name__ == "__main__":
    asyncio.run(run_worker())

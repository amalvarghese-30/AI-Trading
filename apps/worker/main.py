"""Durable asynchronous research worker (max_concurrency=1, PAPER mode only)."""

from __future__ import annotations

import asyncio
import os
import signal
import socket

# Enforce single-threaded numerical libraries so the worker never starves the VPS
for _env_key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env_key, "1")

from apps.api.state import AppContainer
from packages.common.logging import configure_logging, get_logger
from packages.common.version import resolve_git_commit
from services.research.jobs import (
    JobCancelledError,
    cancel_job_at_checkpoint,
    claim_next_job,
    execute_research_job,
    fail_job,
    record_worker_heartbeat,
)


async def run_worker(poll_seconds: float = 3.0) -> None:
    configure_logging()
    log = get_logger("stillworks.worker")
    container = AppContainer.create()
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
        "Research worker started: id=%s mode=%s market=%s max_concurrency=1",
        worker_id,
        container.settings.trading_mode.value,
        container.settings.market_data_mode,
    )
    last_completed_id: str | None = None
    last_err: str | None = None
    last_news_poll = 0.0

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

        # Periodic news poll only if enabled and interval elapsed
        now_m = loop.time()
        if container.settings.news_collection_enabled and (now_m - last_news_poll >= container.settings.news_poll_interval_seconds):
            try:
                added = await container.poll_news()
                log.info("News poll completed: added=%d", added)
            except Exception as exc:
                log.warning("News poll error: %s", type(exc).__name__)
            last_news_poll = now_m

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            continue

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
    log.info("Research worker stopped cleanly")


if __name__ == "__main__":
    asyncio.run(run_worker())

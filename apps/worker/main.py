"""Async background worker for market polling, tick capture, and news polling."""

from __future__ import annotations

import asyncio
import signal

from apps.api.state import AppContainer
from packages.common.logging import configure_logging, get_logger


async def run_worker(poll_seconds: float = 15.0) -> None:
    configure_logging()
    log = get_logger("stillworks.worker")
    container = AppContainer.create()
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    log.info("Worker started in %s mode (market=%s)", container.settings.trading_mode.value, container.settings.market_data_mode)
    last_news_poll = 0.0
    while not stop_event.is_set():
        now_m = loop.time()
        if now_m - last_news_poll >= container.settings.news_poll_interval_seconds:
            try:
                added = await container.poll_news()
                log.info("News poll completed: added=%d", added)
            except Exception as exc:
                log.warning("News poll error: %s", type(exc).__name__)
            last_news_poll = now_m
        try:
            await container.run_research_cycle(container.settings.default_instrument)
        except Exception as exc:
            log.warning("Worker cycle error: %s", type(exc).__name__)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            continue

    await container.market_port.aclose()
    log.info("Worker stopped cleanly")


if __name__ == "__main__":
    asyncio.run(run_worker())

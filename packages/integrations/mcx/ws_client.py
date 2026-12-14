"""Async WebSocket client for ``wss://mcx.stillworks.in/ws/v1/market``.

Supports:
* exponential backoff with jitter on reconnect
* automatic resubscribe on reconnect
* sequence/gap tracking and heartbeat monitoring
* bounded queue / backpressure
* opt-in raw event callback for the tick recorder
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import websockets

from packages.common import timeutil
from packages.common.errors import UpstreamAuthRequired
from packages.common.settings import Settings
from packages.integrations.mcx.ports import ensure_status
from packages.integrations.mcx.resilience import full_jitter_delay
from packages.schemas.market import WebSocketEvent


@dataclass
class WsStats:
    state: str = "DISCONNECTED"
    reconnect_attempts: int = 0
    messages_received: int = 0
    sequence_gaps: int = 0
    dropped_backpressure: int = 0
    last_message_at: float | None = None
    last_sequence: int | None = None


class McxWebSocketClient:
    def __init__(
        self,
        settings: Settings,
        symbols: list[str] | None = None,
        *,
        on_event: Callable[[WebSocketEvent], Awaitable[None]] | None = None,
        max_queue_size: int = 512,
        heartbeat_timeout_s: float = 30.0,
    ) -> None:
        self._settings = settings
        self._symbols = [s.upper() for s in (symbols or settings.watchlist)]
        self._on_event = on_event
        self._queue: asyncio.Queue[WebSocketEvent] = asyncio.Queue(maxsize=max_queue_size)
        self._heartbeat_timeout_s = heartbeat_timeout_s
        self._stop_event = asyncio.Event()
        self._rng = random.Random(42)
        self.stats = WsStats()

    def parse_message(self, raw_text: str) -> WebSocketEvent:
        payload = json.loads(raw_text)
        msg_type = payload.get("type", "unknown")
        if msg_type not in {"welcome", "snapshot", "quote", "heartbeat", "provider_status", "error"}:
            msg_type = "unknown"
        inst = payload.get("instrument") or {}
        ex_ts = timeutil.parse_iso(payload["exchangeTimestamp"]) if payload.get("exchangeTimestamp") else None
        seq = payload.get("sequence")
        if isinstance(seq, int):
            if self.stats.last_sequence is not None and seq > self.stats.last_sequence + 1:
                self.stats.sequence_gaps += 1
            self.stats.last_sequence = seq
        status_raw = payload.get("dataStatus")
        data_status = ensure_status(status_raw) if status_raw else None
        raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:24]
        return WebSocketEvent(
            type=msg_type,
            provider=payload.get("provider"),
            exchange=inst.get("exchange", payload.get("exchange")),
            symbol=inst.get("underlyingSymbol") or payload.get("symbol"),
            canonical_symbol=inst.get("canonicalSymbol"),
            security_id=str(inst["securityId"]) if inst.get("securityId") is not None else None,
            data_status=data_status,
            exchange_timestamp=ex_ts,
            received_at=timeutil.now_utc(),
            payload=payload,
            raw_hash=raw_hash,
        )

    async def _dispatch(self, event: WebSocketEvent) -> None:
        if self._on_event is not None:
            await self._on_event(event)
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            self.stats.dropped_backpressure += 1

    async def run_forever(self, *, max_reconnects: int | None = None) -> None:
        key = self._settings.mcx_internal_api_key.get_secret_value() if self._settings.mcx_internal_api_key else None
        if not key:
            raise UpstreamAuthRequired("MCX_INTERNAL_API_KEY is required for WebSocket connection")

        attempt = 0
        while not self._stop_event.is_set():
            try:
                self.stats.state = "CONNECTING"
                async with websockets.connect(
                    self._settings.mcx_ws_url,
                    additional_headers={"x-api-key": key},
                    ping_interval=20,
                    ping_timeout=self._heartbeat_timeout_s,
                ) as ws:
                    self.stats.state = "CONNECTED"
                    attempt = 0
                    await ws.send(json.dumps({"action": "subscribe", "symbols": self._symbols}))
                    while not self._stop_event.is_set():
                        raw_msg = await asyncio.wait_for(ws.recv(), timeout=self._heartbeat_timeout_s)
                        self.stats.messages_received += 1
                        event = self.parse_message(str(raw_msg))
                        await self._dispatch(event)
            except asyncio.CancelledError:
                self.stats.state = "STOPPED"
                raise
            except Exception:
                self.stats.state = "RECONNECTING"
                self.stats.reconnect_attempts += 1
                if max_reconnects is not None and self.stats.reconnect_attempts > max_reconnects:
                    self.stats.state = "FAILED"
                    return
                delay = full_jitter_delay(attempt, base_seconds=self._settings.mcx_retry_base_delay_seconds, rng=self._rng)
                attempt += 1
                await asyncio.sleep(delay)

    def stop(self) -> None:
        self._stop_event.set()
        self.stats.state = "STOPPED"

    async def next_event(self, timeout: float | None = None) -> WebSocketEvent:
        if timeout is None:
            return await self._queue.get()
        return await asyncio.wait_for(self._queue.get(), timeout=timeout)

"""Opt-in live WebSocket tick recorder.

Disabled by default (``TICK_RECORDER_ENABLED=false``). When enabled, records
raw WebSocket events to JSONL files tagged as ``LOCAL_CAPTURE`` with explicit
coverage-gap disclosure. Never labelled as complete exchange history.
"""

from __future__ import annotations

import json
from pathlib import Path

from packages.common import timeutil
from packages.common.settings import Settings
from packages.schemas.enums import DataMode
from packages.schemas.market import WebSocketEvent


class TickRecorder:
    def __init__(self, settings: Settings) -> None:
        self._enabled = settings.tick_recorder_enabled
        self._capture_dir = Path(settings.capture_dir)
        self._recorded_count = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def recorded_count(self) -> int:
        return self._recorded_count

    async def record(self, event: WebSocketEvent) -> Path | None:
        if not self._enabled:
            return None
        self._capture_dir.mkdir(parents=True, exist_ok=True)
        day = timeutil.now_utc().strftime("%Y-%m-%d")
        target = self._capture_dir / f"mcx_ticks_{day}.jsonl"
        record = {
            "data_mode": DataMode.LOCAL_CAPTURE.value,
            "coverage_note": "Locally captured WebSocket stream; may contain coverage gaps.",
            "event": event.model_dump(mode="json"),
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")
        self._recorded_count += 1
        return target

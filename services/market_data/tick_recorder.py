"""Opt-in, resource-bounded live WebSocket tick recorder.

Disabled by default (``TICK_RECORDER_ENABLED=false``). Enforces disk quota,
OS/Postgres disk reserve protection, file rotation, and gap/drop tracking.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from packages.common import timeutil
from packages.common.settings import Settings
from packages.schemas.enums import DataMode
from packages.schemas.market import WebSocketEvent


class TickRecorder:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._enabled = settings.tick_recorder_enabled
        self._capture_dir = Path(settings.capture_dir)
        self._recorded_count = 0
        self._dropped_count = 0
        self._last_tick_at: str | None = None
        self._disconnect_count = 0
        self._paused_reason: str | None = None
        self._file_seq = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def recorded_count(self) -> int:
        return self._recorded_count

    def enable(self) -> None:
        self._paused_reason = None
        self._enabled = True

    def disable(self) -> None:
        self._enabled = False

    def record_disconnect(self) -> None:
        self._disconnect_count += 1

    def _disk_stats(self) -> tuple[int, int, float]:
        files = list(self._capture_dir.glob("mcx_ticks_*.jsonl")) if self._capture_dir.exists() else []
        disk_bytes = sum(f.stat().st_size for f in files)
        check_path = self._capture_dir if self._capture_dir.exists() else Path(".")
        free_mb = shutil.disk_usage(check_path).free / (1024 * 1024)
        return len(files), disk_bytes, round(free_mb, 1)

    def status(self) -> dict:
        files_count, disk_bytes, free_mb = self._disk_stats()
        return {
            "enabled": self._enabled,
            "paused_reason": self._paused_reason,
            "recorded_count": self._recorded_count,
            "dropped_count": self._dropped_count,
            "last_tick_at": self._last_tick_at,
            "disconnect_count": self._disconnect_count,
            "files_count": files_count,
            "disk_bytes": disk_bytes,
            "max_disk_mb": self._settings.tick_recorder_max_disk_mb,
            "disk_reserve_mb": self._settings.tick_recorder_disk_reserve_mb,
            "available_disk_mb": free_mb,
            "capture_dir": str(self._capture_dir),
        }

    async def record(self, event: WebSocketEvent) -> Path | None:
        if not self._enabled:
            return None
        self._capture_dir.mkdir(parents=True, exist_ok=True)
        _, disk_bytes, free_mb = self._disk_stats()
        if (disk_bytes / (1024 * 1024)) >= self._settings.tick_recorder_max_disk_mb or free_mb <= self._settings.tick_recorder_disk_reserve_mb:
            self._paused_reason = "disk_quota_or_reserve_reached"
            self._enabled = False
            self._dropped_count += 1
            return None

        day = timeutil.now_utc().strftime("%Y-%m-%d")
        target = self._capture_dir / f"mcx_ticks_{day}_{self._file_seq}.jsonl"
        if target.exists() and (target.stat().st_size / (1024 * 1024)) >= self._settings.tick_recorder_max_file_mb:
            self._file_seq += 1
            target = self._capture_dir / f"mcx_ticks_{day}_{self._file_seq}.jsonl"

        record = {
            "data_mode": DataMode.LOCAL_CAPTURE.value,
            "coverage_note": "Locally captured WebSocket stream; may contain coverage gaps.",
            "event": event.model_dump(mode="json"),
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")
        self._recorded_count += 1
        self._last_tick_at = timeutil.now_utc().isoformat()
        return target

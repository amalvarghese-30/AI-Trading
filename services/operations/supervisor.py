"""Operational service registry, supervision, contract sync, and EOD synthesis."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import desc, func, select

from packages.common import timeutil
from packages.common.ids import new_id
from packages.common.logging import get_logger
from packages.common.settings import Settings
from packages.db.base import Database
from packages.db.models import (
    AuditLog,
    Contract,
    ContractExpiry,
    DailyReportRow,
    DecisionPacketRow,
    EnsembleRunRow,
    LLMDecisionRow,
    MarketCandle,
    ModelEvaluationRow,
    NewsEventRow,
    OptionsChainSnapshotRow,
    OptionsCollectionRunRow,
    ResearchJobRow,
    RiskDecisionRow,
    ShadowDecisionRow,
    SourceHealthRow,
    WorkerHeartbeatRow,
)
from packages.schemas.enums import RiskVerdict
from services.news_intelligence.pipeline import sanitize_untrusted_text
from services.market_data.contract_calendar import is_mcx_session_timestamp

log = get_logger("stillworks.operations")

RESTARTABLE_SERVICE_IDS = frozenset({"market_feed_ws", "tick_recorder", "options_collector", "shadow_observer"})
WORKER_HEARTBEAT_STALE_SECONDS = 120


class ServiceStatus(str, Enum):
    RUNNING = "RUNNING"
    DEGRADED = "DEGRADED"
    STOPPED = "STOPPED"
    BLOCKED_BY_CONFIGURATION = "BLOCKED_BY_CONFIGURATION"
    UNAVAILABLE_BY_PROVIDER = "UNAVAILABLE_BY_PROVIDER"
    FAILED = "FAILED"


@dataclass
class ManagedServiceState:
    service_id: str
    name: str
    category: str
    status: str = ServiceStatus.STOPPED.value
    activity_state: str = "STOPPED"
    enabled: bool = False
    controllable: bool = True
    restartable: bool = False
    owned_by_worker: bool = True
    expected_interval_seconds: int | None = None
    stale_after_seconds: int | None = None
    started_at: str | None = None
    last_heartbeat_at: str | None = None
    last_success_at: str | None = None
    last_attempt_at: str | None = None
    last_data_at: str | None = None
    last_error: str | None = None
    lag_seconds: float | None = None
    queue_depth: int = 0
    retry_count: int = 0
    restart_count: int = 0
    consecutive_failures: int = 0
    data_freshness: str = "UNKNOWN"
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timeutil.UTC) if dt.tzinfo is None else dt


def _parse_iso_safe(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = timeutil.parse_iso(raw)
        return _ensure_utc(dt)
    except Exception:
        return None


class OperationalSupervisor:
    """Single operational control plane for all StillWorks feeds, collectors, and research services."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        now_iso = timeutil.now_utc().isoformat()
        live_creds_ok = settings.market_data_mode != "live" or settings.has_mcx_credentials()
        mcx_block_reason = None if live_creds_ok else "MCX_INTERNAL_API_KEY not configured for live mode"

        def _init_worker_svc(
            sid: str,
            name: str,
            category: str,
            enabled: bool,
            *,
            controllable: bool = True,
            restartable: bool = False,
            blocked_reason: str | None = None,
            interval_s: int | None = None,
            grace_s: int = 120,
            details: dict[str, Any] | None = None,
        ) -> ManagedServiceState:
            if blocked_reason:
                return ManagedServiceState(
                    service_id=sid,
                    name=name,
                    category=category,
                    status=ServiceStatus.BLOCKED_BY_CONFIGURATION.value,
                    activity_state="BLOCKED",
                    enabled=False,
                    controllable=controllable,
                    restartable=restartable,
                    owned_by_worker=True,
                    expected_interval_seconds=interval_s,
                    stale_after_seconds=(interval_s + grace_s) if interval_s else None,
                    last_error=blocked_reason,
                    data_freshness="BLOCKED",
                    details=details or {},
                )
            if not enabled:
                return ManagedServiceState(
                    service_id=sid,
                    name=name,
                    category=category,
                    status=ServiceStatus.STOPPED.value,
                    activity_state="STOPPED",
                    enabled=False,
                    controllable=controllable,
                    restartable=restartable,
                    owned_by_worker=True,
                    expected_interval_seconds=interval_s,
                    stale_after_seconds=(interval_s + grace_s) if interval_s else None,
                    data_freshness="UNKNOWN",
                    details=details or {},
                )
            # Enabled worker-owned services start DEGRADED/AWAITING_FIRST_SUCCESS until first verified attempt
            return ManagedServiceState(
                service_id=sid,
                name=name,
                category=category,
                status=ServiceStatus.DEGRADED.value,
                activity_state="AWAITING_FIRST_SUCCESS",
                enabled=True,
                controllable=controllable,
                restartable=restartable,
                owned_by_worker=True,
                expected_interval_seconds=interval_s,
                stale_after_seconds=(interval_s + grace_s) if interval_s else None,
                data_freshness="NO_DATA_YET",
                details=details or {},
            )

        self._services: dict[str, ManagedServiceState] = {
            "api_service": ManagedServiceState(
                service_id="api_service",
                name="FastAPI Control & Research API",
                category="core",
                status=ServiceStatus.RUNNING.value,
                activity_state="ACTIVE",
                enabled=True,
                controllable=False,
                restartable=False,
                owned_by_worker=False,
                started_at=now_iso,
                last_heartbeat_at=now_iso,
                last_success_at=now_iso,
                data_freshness="LIVE",
            ),
            "research_worker": ManagedServiceState(
                service_id="research_worker",
                name="Durable Async Research Worker",
                category="worker",
                status=ServiceStatus.DEGRADED.value,
                activity_state="AWAITING_FIRST_SUCCESS",
                enabled=True,
                controllable=False,
                restartable=False,
                owned_by_worker=True,
                expected_interval_seconds=15,
                stale_after_seconds=WORKER_HEARTBEAT_STALE_SECONDS,
                data_freshness="NO_DATA_YET",
            ),
            "market_feed_rest": _init_worker_svc(
                "market_feed_rest",
                "MCX REST Quotes & Health Feed",
                "feed",
                live_creds_ok,
                controllable=False,
                blocked_reason=mcx_block_reason,
                interval_s=60,
            ),
            "market_feed_ws": _init_worker_svc(
                "market_feed_ws",
                "MCX WebSocket Stream Consumer",
                "feed",
                bool(settings.ws_stream_enabled and live_creds_ok),
                restartable=True,
                blocked_reason=mcx_block_reason,
                interval_s=60,
            ),
            "contract_calendar_sync": _init_worker_svc(
                "contract_calendar_sync",
                "MCX Contract & Expiry Calendar Sync",
                "feed",
                live_creds_ok,
                blocked_reason=mcx_block_reason,
                interval_s=settings.contract_sync_interval_seconds,
            ),
            "historical_backfill": _init_worker_svc(
                "historical_backfill",
                "Scheduled Candle Backfill & Gap Repair",
                "collector",
                bool(settings.backfill_scheduler_enabled and live_creds_ok),
                blocked_reason=mcx_block_reason,
                interval_s=settings.backfill_interval_seconds,
            ),
            "tick_recorder": _init_worker_svc(
                "tick_recorder",
                "Local WebSocket Tick Capture",
                "collector",
                settings.tick_recorder_enabled,
                restartable=True,
                interval_s=60,
            ),
            "options_collector": _init_worker_svc(
                "options_collector",
                "Prospective Options Chain Collector",
                "collector",
                bool(settings.options_collector_enabled and live_creds_ok),
                restartable=True,
                blocked_reason=mcx_block_reason,
                interval_s=settings.options_collector_interval_seconds,
            ),
            "news_intelligence": _init_worker_svc(
                "news_intelligence",
                "Public News & Event Intelligence Engine",
                "news",
                settings.news_collection_enabled,
                interval_s=settings.news_poll_interval_seconds,
            ),
            "autonomous_research": _init_worker_svc(
                "autonomous_research",
                "20-Agent & DeepSeek Research Cycle",
                "agent",
                settings.autonomous_research_enabled,
                interval_s=settings.autonomous_research_interval_seconds,
                details={"llm_enabled": settings.llm_enabled, "llm_provider": settings.llm_provider},
            ),
            "eod_synthesis": _init_worker_svc(
                "eod_synthesis",
                "Scheduled EOD Research Synthesis",
                "agent",
                settings.eod_synthesis_enabled,
                interval_s=86400,
                grace_s=3600,
            ),
            "shadow_observer": _init_worker_svc(
                "shadow_observer",
                "Prospective Shadow Observer (Observe-Only)",
                "research",
                settings.shadow_observer_enabled,
                restartable=True,
                interval_s=settings.shadow_observer_interval_seconds,
            ),
            "shadow_reconciler": _init_worker_svc(
                "shadow_reconciler",
                "Exact-Contract Shadow Outcome Reconciler",
                "research",
                settings.shadow_observer_enabled,
                interval_s=settings.shadow_reconcile_interval_seconds,
            ),
            "monitoring_alerts": ManagedServiceState(
                service_id="monitoring_alerts",
                name="Health, Lag & Capacity Alert Monitor",
                category="monitoring",
                status=ServiceStatus.RUNNING.value,
                activity_state="ACTIVE",
                enabled=True,
                controllable=False,
                restartable=False,
                owned_by_worker=False,
                started_at=now_iso,
                last_heartbeat_at=now_iso,
                last_success_at=now_iso,
                data_freshness="LIVE",
            ),
        }

    def mark_attempt(
        self,
        service_id: str,
        *,
        success: bool,
        error: str | None = None,
        data_freshness: str | None = None,
        activity_state: str | None = None,
        last_data_at: str | None = None,
        lag_seconds: float | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        svc = self._services.get(service_id)
        if svc is None:
            return
        now_iso = timeutil.now_utc().isoformat()
        svc.last_attempt_at = now_iso
        svc.last_heartbeat_at = now_iso
        if svc.started_at is None:
            svc.started_at = now_iso
        if lag_seconds is not None:
            svc.lag_seconds = round(float(lag_seconds), 2)
        if data_freshness is not None:
            svc.data_freshness = data_freshness
        if last_data_at is not None:
            svc.last_data_at = last_data_at
        if details:
            svc.details.update(details)
        if success:
            svc.last_success_at = now_iso
            svc.last_error = None
            svc.consecutive_failures = 0
            if svc.enabled:
                svc.status = ServiceStatus.RUNNING.value
                svc.activity_state = activity_state or "ACTIVE"
        else:
            svc.consecutive_failures += 1
            svc.retry_count += 1
            svc.last_error = error
            if svc.enabled:
                svc.status = ServiceStatus.FAILED.value if svc.consecutive_failures >= 5 else ServiceStatus.DEGRADED.value
                svc.activity_state = activity_state or ("FAILED" if svc.consecutive_failures >= 5 else "DEGRADED")

    def set_enabled(self, service_id: str, enabled: bool, *, reason: str | None = None, restarted: bool = False) -> ManagedServiceState:
        svc = self._services.get(service_id)
        if svc is None:
            raise ValueError(f"Unknown service_id: {service_id}")
        if not svc.controllable:
            raise ValueError(f"Service {service_id} is not toggleable via control plane")
        svc.enabled = enabled
        if enabled:
            svc.last_error = None
            if restarted:
                svc.restart_count += 1
                svc.last_success_at = None
                svc.status = ServiceStatus.DEGRADED.value
                svc.activity_state = "AWAITING_FIRST_SUCCESS"
                svc.data_freshness = "NO_DATA_YET"
            else:
                svc.status = ServiceStatus.RUNNING.value if svc.last_success_at else ServiceStatus.DEGRADED.value
                svc.activity_state = "ACTIVE" if svc.last_success_at else "AWAITING_FIRST_SUCCESS"
            if svc.started_at is None:
                svc.started_at = timeutil.now_utc().isoformat()
        else:
            svc.status = ServiceStatus.STOPPED.value
            svc.activity_state = "STOPPED"
            if reason:
                svc.last_error = reason
        return svc

    def persist_worker_snapshot(self, db: Database) -> None:
        """Persist current worker-side service states into AuditLog for cross-container visibility."""
        payload = {sid: st.to_dict() for sid, st in self._services.items()}
        with db.session() as s:
            existing = s.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "OPERATIONS_SNAPSHOT", AuditLog.entity_id == "worker")
                .limit(1)
            ).scalar_one_or_none()
            if existing is None:
                s.add(
                    AuditLog(
                        id=new_id("ops"),
                        actor="stillworks.worker",
                        actor_role="SYSTEM",
                        action="SNAPSHOT",
                        entity_type="OPERATIONS_SNAPSHOT",
                        entity_id="worker",
                        after=payload,
                        success=True,
                    )
                )
            else:
                existing.at = timeutil.now_utc()
                existing.after = payload

    def persist_control_override(
        self,
        db: Database,
        service_id: str,
        enabled: bool,
        *,
        actor: str = "owner",
        action: str | None = None,
        restart_nonce: str | None = None,
    ) -> None:
        act = action or ("START" if enabled else "STOP")
        with db.session() as s:
            s.add(
                AuditLog(
                    id=new_id("ctl"),
                    actor=actor,
                    actor_role="OWNER",
                    action=act,
                    entity_type="SERVICE_CONTROL",
                    entity_id=service_id,
                    after={
                        "service_id": service_id,
                        "enabled": enabled,
                        "action": act,
                        "restart_nonce": restart_nonce,
                    },
                    success=True,
                )
            )

    def load_control_overrides(self, db: Database, *, limit: int = 100) -> dict[str, dict[str, Any]]:
        with db.session() as s:
            rows = (
                s.execute(
                    select(AuditLog)
                    .where(AuditLog.entity_type == "SERVICE_CONTROL")
                    .order_by(desc(AuditLog.at), desc(AuditLog.id))
                    .limit(limit)
                )
                .scalars()
                .all()
            )
        overrides: dict[str, dict[str, Any]] = {}
        for r in reversed(rows):
            if r.entity_id and isinstance(r.after, dict) and "enabled" in r.after:
                overrides[r.entity_id] = {
                    "enabled": bool(r.after["enabled"]),
                    "action": r.after.get("action", "START" if r.after["enabled"] else "STOP"),
                    "restart_nonce": r.after.get("restart_nonce"),
                }
        return overrides

    def snapshot(
        self,
        db: Database,
        *,
        container: Any = None,
        clock: Callable[[], datetime] | None = None,
    ) -> dict[str, Any]:
        """Build authoritative operational status combining worker liveness, staleness thresholds, and DB telemetry."""
        now = _ensure_utc((clock or timeutil.now_utc)()) or timeutil.now_utc()
        in_mcx_session, _ = is_mcx_session_timestamp(now)
        merged: dict[str, dict[str, Any]] = {sid: st.to_dict() for sid, st in self._services.items()}
        alerts: list[dict[str, Any]] = []

        with db.session() as s:
            worker_snap = s.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "OPERATIONS_SNAPSHOT", AuditLog.entity_id == "worker")
                .limit(1)
            ).scalar_one_or_none()
            if worker_snap and isinstance(worker_snap.after, dict):
                for sid, wstate in worker_snap.after.items():
                    if sid in merged and sid != "api_service" and isinstance(wstate, dict):
                        merged[sid] = dict(wstate)

            hb = s.execute(
                select(WorkerHeartbeatRow).order_by(desc(WorkerHeartbeatRow.last_heartbeat_at)).limit(1)
            ).scalar_one_or_none()
            queued_jobs = int(
                s.execute(select(func.count()).select_from(ResearchJobRow).where(ResearchJobRow.status == "QUEUED")).scalar_one() or 0
            )
            running_jobs = int(
                s.execute(select(func.count()).select_from(ResearchJobRow).where(ResearchJobRow.status == "RUNNING")).scalar_one() or 0
            )
            source_rows = s.execute(select(SourceHealthRow)).scalars().all()
            latest_candle = s.execute(select(MarketCandle).order_by(desc(MarketCandle.open_time)).limit(1)).scalar_one_or_none()
            latest_decision = s.execute(select(DecisionPacketRow).order_by(desc(DecisionPacketRow.created_at)).limit(1)).scalar_one_or_none()
            latest_shadow = s.execute(select(ShadowDecisionRow).order_by(desc(ShadowDecisionRow.created_at)).limit(1)).scalar_one_or_none()
            latest_opt = s.execute(select(OptionsCollectionRunRow).order_by(desc(OptionsCollectionRunRow.attempted_at)).limit(1)).scalar_one_or_none()
            latest_report = s.execute(select(DailyReportRow).order_by(desc(DailyReportRow.created_at)).limit(1)).scalar_one_or_none()

        # Reconcile worker heartbeat liveness
        worker_alive = False
        worker_stopped = False
        hb_age: float | None = None
        if hb is not None:
            hb_ts = _ensure_utc(hb.last_heartbeat_at)
            hb_age = max(0.0, (now - hb_ts).total_seconds()) if hb_ts else None
            worker_stopped = hb.status == "STOPPED"
            worker_alive = (not worker_stopped) and (hb_age is not None and hb_age <= WORKER_HEARTBEAT_STALE_SECONDS)
            w_status = ServiceStatus.STOPPED.value if worker_stopped else (
                ServiceStatus.RUNNING.value if worker_alive else ServiceStatus.DEGRADED.value
            )
            merged["research_worker"].update(
                {
                    "status": w_status,
                    "activity_state": "STOPPED" if worker_stopped else ("ACTIVE" if worker_alive else "WORKER_STALE"),
                    "last_heartbeat_at": hb_ts.isoformat() if hb_ts else None,
                    "started_at": (_ensure_utc(hb.started_at)).isoformat() if hb.started_at else None,
                    "lag_seconds": round(hb_age, 1) if hb_age is not None else None,
                    "queue_depth": queued_jobs,
                    "last_error": hb.last_error or (None if worker_alive or worker_stopped else f"Worker heartbeat stale ({int(hb_age or 0)}s)"),
                    "data_freshness": "LIVE" if worker_alive else ("STOPPED" if worker_stopped else "STALE"),
                    "details": {
                        "worker_id": hb.worker_id,
                        "worker_state": hb.status,
                        "current_job_id": hb.current_job_id,
                        "last_completed_job_id": hb.last_completed_job_id,
                        "running_jobs": running_jobs,
                    },
                }
            )
        else:
            merged["research_worker"].update(
                {
                    "status": ServiceStatus.DEGRADED.value,
                    "activity_state": "AWAITING_FIRST_SUCCESS",
                    "data_freshness": "NO_DATA_YET",
                    "last_error": "No worker heartbeat recorded yet",
                }
            )

        # Worker snapshot staleness
        snap_age = None
        if worker_snap and worker_snap.at:
            snap_ts = _ensure_utc(worker_snap.at)
            if snap_ts:
                snap_age = max(0.0, (now - snap_ts).total_seconds())
        if not worker_alive:
            # Downgrade all worker-owned services so stale RUNNING never outlives the worker
            for sid, sdata in merged.items():
                if sid == "research_worker" or not sdata.get("owned_by_worker", True):
                    continue
                if sdata.get("status") in (ServiceStatus.RUNNING.value, ServiceStatus.DEGRADED.value):
                    if worker_stopped:
                        sdata["status"] = ServiceStatus.STOPPED.value
                        sdata["activity_state"] = "STOPPED"
                        sdata["data_freshness"] = "STOPPED"
                    else:
                        sdata["status"] = ServiceStatus.DEGRADED.value
                        if sdata.get("activity_state") != "AWAITING_FIRST_SUCCESS":
                            sdata["activity_state"] = "WORKER_STALE"
                            sdata["data_freshness"] = "STALE"
                        if not sdata.get("last_error"):
                            sdata["last_error"] = "Worker heartbeat stale or missing"
            alerts.append(
                {
                    "code": "STALE_WORKER_SNAPSHOT",
                    "severity": "HIGH",
                    "message": "Worker stopped or heartbeat stale; worker-owned services downgraded",
                }
            )
        elif snap_age is not None and snap_age > WORKER_HEARTBEAT_STALE_SECONDS:
            alerts.append(
                {
                    "code": "STALE_WORKER_SNAPSHOT",
                    "severity": "WARNING",
                    "message": f"Operations snapshot age is {int(snap_age)}s",
                }
            )

        # Sync container collector statuses when running in single-process or API mode
        if container is not None:
            tr = container.tick_recorder.status()
            if not merged["tick_recorder"].get("last_success_at") and tr.get("last_tick_at"):
                merged["tick_recorder"]["last_success_at"] = tr["last_tick_at"]
            merged["tick_recorder"].setdefault("details", {}).update(tr)
            oc = container.options_collector.status()
            if not merged["options_collector"].get("last_success_at") and oc.get("last_captured_at"):
                merged["options_collector"]["last_success_at"] = oc.get("last_captured_at")
            so = container.shadow_observer.status() if container.shadow_observer else {"enabled": False}
            if not merged["shadow_observer"].get("last_success_at") and so.get("last_observed_at"):
                merged["shadow_observer"]["last_success_at"] = so.get("last_observed_at")

        # Enrich data freshness from DB rows
        if latest_candle is not None:
            c_ts = _ensure_utc(latest_candle.open_time)
            if c_ts:
                c_age = round(max(0.0, (now - c_ts).total_seconds()), 1)
                merged["historical_backfill"].setdefault("details", {})["latest_candle_at"] = c_ts.isoformat()
                merged["historical_backfill"]["last_data_at"] = c_ts.isoformat()
                merged["historical_backfill"]["lag_seconds"] = c_age
        if latest_decision is not None:
            merged["autonomous_research"].setdefault("details", {})["latest_decision_at"] = (_ensure_utc(latest_decision.created_at)).isoformat()
        if latest_shadow is not None:
            merged["shadow_observer"].setdefault("details", {})["latest_shadow_at"] = (_ensure_utc(latest_shadow.created_at)).isoformat()
        if latest_opt is not None:
            merged["options_collector"].setdefault("details", {})["latest_run_status"] = latest_opt.status
        if latest_report is not None:
            merged["eod_synthesis"].setdefault("details", {})["latest_report_date"] = str(latest_report.report_date)

        # Enforce no-first-success rule & per-service stale thresholds + session-aware alerts
        session_gated_ids = {"market_feed_rest", "market_feed_ws", "tick_recorder", "options_collector", "shadow_observer"}
        stale_alert_codes = {
            "market_feed_ws": "STALE_WS_MESSAGE",
            "market_feed_rest": "STALE_REST_QUOTE",
            "historical_backfill": "STALE_BACKFILL",
            "options_collector": "STALE_OPTIONS_CAPTURE",
            "news_intelligence": "STALE_NEWS_POLL",
            "shadow_observer": "STALLED_SHADOW_OBSERVER",
        }
        for sid, sdata in merged.items():
            if not sdata.get("enabled"):
                continue
            if sdata.get("owned_by_worker", True) and not sdata.get("last_success_at") and sdata.get("status") == ServiceStatus.RUNNING.value:
                sdata["status"] = ServiceStatus.DEGRADED.value
                sdata["activity_state"] = "AWAITING_FIRST_SUCCESS"
                sdata["data_freshness"] = "NO_DATA_YET"
            stale_after = sdata.get("stale_after_seconds")
            last_att = _parse_iso_safe(sdata.get("last_attempt_at") or sdata.get("last_heartbeat_at"))
            if worker_alive and stale_after and last_att is not None:
                att_age = (now - last_att).total_seconds()
                if att_age > stale_after:
                    if sid in session_gated_ids and not in_mcx_session:
                        sdata["activity_state"] = "WAITING_FOR_SESSION"
                        sdata["data_freshness"] = "SESSION_CLOSED"
                    else:
                        sdata["status"] = ServiceStatus.DEGRADED.value
                        sdata["activity_state"] = "STALE"
                        sdata["last_error"] = f"No attempt within {stale_after}s ({int(att_age)}s elapsed)"
                        code = stale_alert_codes.get(sid)
                        if code:
                            alerts.append({"code": code, "severity": "HIGH", "service_id": sid, "message": sdata["last_error"]})

        # News source health breakdown (never count DISABLED as healthy)
        healthy_sources = sum(1 for r in source_rows if r.status == "HEALTHY")
        failed_sources = sum(1 for r in source_rows if r.status == "FAILED")
        disabled_sources = sum(1 for r in source_rows if r.status == "DISABLED")
        if source_rows and healthy_sources == 0:
            alerts.append({"code": "NEWS_SOURCES_UNHEALTHY", "severity": "HIGH", "message": "Zero healthy public news sources on last poll"})

        usage = shutil.disk_usage(".")
        used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total else 0.0
        if used_pct >= 85.0:
            alerts.append(
                {
                    "code": "DISK_CAPACITY",
                    "severity": "CRITICAL" if used_pct >= 95 else ("HIGH" if used_pct >= 90 else "WARNING"),
                    "message": f"Host disk usage is {used_pct}%",
                }
            )
        for sid, sdata in merged.items():
            if sdata.get("status") == ServiceStatus.FAILED.value:
                alerts.append(
                    {
                        "code": "SERVICE_FAILED",
                        "severity": "HIGH",
                        "service_id": sid,
                        "message": f"{sdata.get('name')} failed: {sdata.get('last_error')}",
                    }
                )

        summary = {
            "total": len(merged),
            "running": sum(1 for v in merged.values() if v["status"] == ServiceStatus.RUNNING.value),
            "degraded": sum(1 for v in merged.values() if v["status"] == ServiceStatus.DEGRADED.value),
            "stopped": sum(1 for v in merged.values() if v["status"] == ServiceStatus.STOPPED.value),
            "blocked": sum(1 for v in merged.values() if v["status"] == ServiceStatus.BLOCKED_BY_CONFIGURATION.value),
            "failed": sum(1 for v in merged.values() if v["status"] == ServiceStatus.FAILED.value),
        }

        return {
            "checked_at": now.isoformat(),
            "mcx_session_open": in_mcx_session,
            "safety_boundary": {
                "trading_mode": self._settings.trading_mode.value,
                "live_trading_enabled": self._settings.live_trading_enabled,
                "paper_auto_execute": self._settings.paper_auto_execute,
                "execution_allowed": False,
            },
            "news_sources": {
                "total": len(source_rows),
                "healthy": healthy_sources,
                "failed": failed_sources,
                "disabled": disabled_sources,
            },
            "summary": summary,
            "alerts": alerts,
            "services": list(merged.values()),
        }


async def sync_contracts_to_db(db: Database, market_port, instruments: list[str] | None = None) -> dict[str, int]:
    """Refresh active contracts and expiry calendar from the market provider into PostgreSQL."""
    roots = instruments or ["CRUDEOIL", "CRUDEOILM"]
    contracts_upserted = 0
    expiries_upserted = 0

    for root in roots:
        cs = await market_port.contracts(root, refresh=True)
        with db.session() as s:
            for c in cs:
                inst_type = c.instrument_type.value if hasattr(c.instrument_type, "value") else str(c.instrument_type)
                existing = s.execute(
                    select(Contract).where(
                        Contract.security_id == c.security_id,
                        Contract.expiry_date == c.expiry_date,
                        Contract.instrument_type == inst_type,
                    )
                ).scalar_one_or_none()
                if existing is None:
                    s.add(
                        Contract(
                            id=new_id("ctr"),
                            security_id=c.security_id,
                            underlying_symbol=c.underlying_symbol,
                            trading_symbol=c.trading_symbol,
                            canonical_symbol=c.canonical_symbol,
                            display_name=c.display_name,
                            exchange=c.exchange,
                            exchange_segment=c.exchange_segment,
                            instrument_type=inst_type,
                            asset_class=c.asset_class,
                            currency=c.currency,
                            expiry_date=c.expiry_date,
                            expiry_month=c.expiry_month,
                            lot_units=c.lot_units,
                            contract_size_barrels=c.contract_size_barrels,
                            tick_size_paise=c.tick_size_paise,
                            tick_size_inr=c.tick_size_inr,
                            upper_circuit_limit=c.upper_circuit_limit,
                            lower_circuit_limit=c.lower_circuit_limit,
                            freeze_qty=c.freeze_qty,
                            strike_inr=c.strike_inr,
                            option_type=c.option_type,
                            is_active=True,
                            resolved_at=c.resolved_at,
                            data_mode=c.provenance.data_mode.value if hasattr(c.provenance.data_mode, "value") else str(c.provenance.data_mode),
                            provider=c.provenance.provider,
                            payload=c.model_dump(mode="json"),
                        )
                    )
                    contracts_upserted += 1
                else:
                    existing.resolved_at = c.resolved_at
                    existing.is_active = True
                    existing.payload = c.model_dump(mode="json")

    exp_map = await market_port.contracts_expiries()
    with db.session() as s:
        for root, dates in exp_map.items():
            for d in dates:
                existing_exp = s.execute(
                    select(ContractExpiry).where(ContractExpiry.root == root, ContractExpiry.expiry_date == d)
                ).scalar_one_or_none()
                if existing_exp is None:
                    s.add(
                        ContractExpiry(
                            id=new_id("exp"),
                            root=root,
                            expiry_date=d,
                            is_active=True,
                            observed_at=timeutil.now_utc(),
                        )
                    )
                    expiries_upserted += 1
    return {"contracts_upserted": contracts_upserted, "expiries_upserted": expiries_upserted}


def _norm_float(val: float | None, digits: int = 6) -> float | None:
    if val is None:
        return None
    return round(float(val), digits)


def generate_eod_synthesis_report(
    db: Database,
    settings: Settings,
    instrument: str = "CRUDEOIL",
    *,
    as_of: datetime | None = None,
    options_max_age_seconds: int = 86_400,
) -> dict[str, Any]:
    """Generate and persist a cutoff-safe, fail-closed, content-addressed non-executing EOD synthesis report."""
    cutoff = _ensure_utc(as_of) or timeutil.now_utc()
    ist_date = timeutil.to_ist(cutoff).date()
    inst_upper = instrument.upper()

    with db.session() as s:
        existing = s.execute(select(DailyReportRow).where(DailyReportRow.report_date == ist_date).limit(1)).scalar_one_or_none()
        latest_pkt = s.execute(
            select(DecisionPacketRow)
            .where(DecisionPacketRow.instrument == inst_upper, DecisionPacketRow.created_at <= cutoff)
            .order_by(desc(DecisionPacketRow.created_at), desc(DecisionPacketRow.packet_id))
            .limit(1)
        ).scalar_one_or_none()

        latest_dec = None
        if latest_pkt is not None:
            latest_dec = s.execute(
                select(LLMDecisionRow)
                .where(
                    LLMDecisionRow.instrument == inst_upper,
                    LLMDecisionRow.packet_id == latest_pkt.packet_id,
                    LLMDecisionRow.created_at <= cutoff,
                )
                .order_by(desc(LLMDecisionRow.created_at), desc(LLMDecisionRow.decision_id))
                .limit(1)
            ).scalar_one_or_none()
        if latest_dec is None:
            latest_dec = s.execute(
                select(LLMDecisionRow)
                .where(LLMDecisionRow.instrument == inst_upper, LLMDecisionRow.created_at <= cutoff)
                .order_by(desc(LLMDecisionRow.created_at), desc(LLMDecisionRow.decision_id))
                .limit(1)
            ).scalar_one_or_none()

        latest_ens = None
        if latest_pkt is not None and latest_pkt.ensemble_id:
            latest_ens = s.execute(
                select(EnsembleRunRow)
                .where(
                    EnsembleRunRow.ensemble_id == latest_pkt.ensemble_id,
                    EnsembleRunRow.instrument == inst_upper,
                    EnsembleRunRow.as_of <= cutoff,
                )
                .limit(1)
            ).scalar_one_or_none()
        if latest_ens is None:
            latest_ens = s.execute(
                select(EnsembleRunRow)
                .where(EnsembleRunRow.instrument == inst_upper, EnsembleRunRow.as_of <= cutoff)
                .order_by(desc(EnsembleRunRow.as_of), desc(EnsembleRunRow.ensemble_id))
                .limit(1)
            ).scalar_one_or_none()

        ml_candidates = (
            s.execute(
                select(ModelEvaluationRow)
                .where(ModelEvaluationRow.computed_at <= cutoff)
                .order_by(desc(ModelEvaluationRow.computed_at), desc(ModelEvaluationRow.id))
                .limit(10)
            )
            .scalars()
            .all()
        )
        latest_opt = s.execute(
            select(OptionsChainSnapshotRow)
            .where(OptionsChainSnapshotRow.root == inst_upper, OptionsChainSnapshotRow.captured_at <= cutoff)
            .order_by(desc(OptionsChainSnapshotRow.captured_at), desc(OptionsChainSnapshotRow.snapshot_id))
            .limit(1)
        ).scalar_one_or_none()

        # Risk decision MUST match instrument, cutoff, and latest_dec.decision_id when latest_dec exists
        if latest_dec is not None:
            latest_risk = s.execute(
                select(RiskDecisionRow)
                .where(
                    RiskDecisionRow.instrument == inst_upper,
                    RiskDecisionRow.decision_id == latest_dec.decision_id,
                    RiskDecisionRow.evaluated_at <= cutoff,
                )
                .order_by(desc(RiskDecisionRow.evaluated_at), desc(RiskDecisionRow.risk_decision_id))
                .limit(1)
            ).scalar_one_or_none()
        else:
            latest_risk = s.execute(
                select(RiskDecisionRow)
                .where(RiskDecisionRow.instrument == inst_upper, RiskDecisionRow.evaluated_at <= cutoff)
                .order_by(desc(RiskDecisionRow.evaluated_at), desc(RiskDecisionRow.risk_decision_id))
                .limit(1)
            ).scalar_one_or_none()

        recent_news = (
            s.execute(
                select(NewsEventRow)
                .where(NewsEventRow.retraction_flag.is_(False), NewsEventRow.ingested_at <= cutoff)
                .order_by(desc(NewsEventRow.ingested_at), desc(NewsEventRow.event_id))
                .limit(20)
            )
            .scalars()
            .all()
        )
        shadow_total = int(
            s.execute(
                select(func.count())
                .select_from(ShadowDecisionRow)
                .where(ShadowDecisionRow.instrument == inst_upper, ShadowDecisionRow.created_at <= cutoff)
            ).scalar_one()
            or 0
        )
        shadow_reconciled = int(
            s.execute(
                select(func.count())
                .select_from(ShadowDecisionRow)
                .where(
                    ShadowDecisionRow.instrument == inst_upper,
                    ShadowDecisionRow.created_at <= cutoff,
                    ShadowDecisionRow.status == "RECONCILED",
                )
            ).scalar_one()
            or 0
        )
        candle_total = int(
            s.execute(
                select(func.count())
                .select_from(MarketCandle)
                .where(MarketCandle.symbol == inst_upper, MarketCandle.open_time <= cutoff)
            ).scalar_one()
            or 0
        )

    # Filter ML evaluation for instrument compatibility (reject explicit mismatch like CRUDEOILM vs CRUDEOIL)
    import re
    other_inst = "CRUDEOILM" if inst_upper == "CRUDEOIL" else "CRUDEOIL"
    latest_ml = None
    for cand in ml_candidates:
        lbl = (cand.dataset_label or "").upper()
        has_inst = bool(re.search(rf"(?<![A-Z]){inst_upper}(?![A-Z])", lbl))
        has_other = bool(re.search(rf"(?<![A-Z]){other_inst}(?![A-Z])", lbl))
        if has_other and not has_inst:
            continue
        latest_ml = cand
        break

    missing_evidence: list[str] = []
    disagreements: list[str] = []
    abstention_reasons: list[str] = []
    blockers: list[str] = []
    cutoff_validation: dict[str, dict[str, Any]] = {}

    def _rec_val(key: str, ts: datetime | None, included: bool, reason: str | None = None) -> None:
        ts_utc = _ensure_utc(ts)
        cutoff_validation[key] = {
            "as_of": cutoff.isoformat(),
            "timestamp": ts_utc.isoformat() if ts_utc else None,
            "age_seconds": round((cutoff - ts_utc).total_seconds(), 3) if ts_utc else None,
            "included": included,
            "exclusion_reason": reason,
        }

    # 1. Ensemble & 20 agents
    agent_outputs: list[dict[str, Any]] = []
    consensus_info: dict[str, Any] = {"direction": "NEUTRAL", "net_score": None, "agreement_ratio": None}
    if latest_ens and isinstance(latest_ens.payload, dict):
        _rec_val("ensemble_run", latest_ens.as_of, True)
        agent_outputs = latest_ens.payload.get("agent_outputs") or []
        abstained_agents = sorted([a.get("agent_id") for a in agent_outputs if a.get("status") != "OK" and a.get("agent_id")])
        bulls = sorted([a.get("agent_id") for a in agent_outputs if (a.get("signal") or {}).get("direction") == "BULLISH"])
        bears = sorted([a.get("agent_id") for a in agent_outputs if (a.get("signal") or {}).get("direction") == "BEARISH"])
        if bulls and bears:
            disagreements.append(f"Agent directional split: {len(bulls)} BULLISH vs {len(bears)} BEARISH")
            blockers.append("agent_disagreement")
        consensus_info = {
            "ensemble_id": latest_ens.ensemble_id,
            "direction": latest_ens.direction,
            "net_score": _norm_float(latest_ens.net_score),
            "agreement_ratio": _norm_float(latest_ens.agreement_ratio),
            "bullish_agents": bulls,
            "bearish_agents": bears,
            "abstained_agents": abstained_agents,
        }
    else:
        _rec_val("ensemble_run", None, False, "missing_before_cutoff")
        missing_evidence.append("ensemble_run")
        blockers.append("missing:ensemble_run")

    # 2. DecisionPacket & LLMDecision
    market_status = latest_pkt.market_data_status if latest_pkt else "UNAVAILABLE"
    regime = latest_pkt.market_regime if latest_pkt else "UNKNOWN"
    if not latest_pkt:
        _rec_val("decision_packet", None, False, "missing_before_cutoff")
        missing_evidence.append("decision_packet")
        blockers.append("missing:decision_packet")
    else:
        _rec_val("decision_packet", latest_pkt.created_at, True)
        if market_status != "LIVE":
            abstention_reasons.append(f"market_data_status={market_status}")
            blockers.append(f"market_data_status:{market_status}")
    _rec_val("llm_decision", latest_dec.created_at if latest_dec else None, latest_dec is not None, None if latest_dec else "missing_before_cutoff")

    # 3. ML Edge Release Gate (NO_DEMONSTRATED_EDGE is a hard blocker)
    ml_info: dict[str, Any] = {"available": False, "ml_status": "MISSING"}
    if latest_ml is None:
        _rec_val("ml_evaluation", None, False, "missing_before_cutoff")
        missing_evidence.append("ml_evaluation")
        blockers.append("missing:ml_evaluation")
        ml_status = "MISSING"
    else:
        _rec_val("ml_evaluation", latest_ml.computed_at, True)
        metrics_dict = latest_ml.metrics or {}
        ml_status = str(metrics_dict.get("model_status") or metrics_dict.get("status") or "UNKNOWN")
        ml_info = {
            "available": True,
            "eval_id": latest_ml.id,
            "model_id": latest_ml.model_id,
            "dataset_label": latest_ml.dataset_label,
            "evaluation_type": latest_ml.evaluation_type,
            "sample_size": latest_ml.sample_size,
            "computed_at": (_ensure_utc(latest_ml.computed_at)).isoformat() if latest_ml.computed_at else None,
            "ml_status": ml_status,
            "metrics_summary": {k: _norm_float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for k, v in metrics_dict.items()},
        }
        if ml_status != "EDGE_DEMONSTRATED":
            abstention_reasons.append(f"ml_gate:{ml_status}")
            blockers.append(f"ml_gate:{ml_status}")

    # 4. Options Snapshot & Contract/Freshness Validation
    options_info: dict[str, Any] = {"available": False}
    if latest_opt is None:
        _rec_val("options_chain_snapshot", None, False, "missing_before_cutoff")
        missing_evidence.append("options_chain_snapshot")
        blockers.append("missing:options_chain_snapshot")
    else:
        opt_ts = _ensure_utc(latest_opt.captured_at)
        opt_age = (cutoff - opt_ts).total_seconds() if opt_ts else 0.0
        expiry_mismatch = bool(latest_pkt and latest_pkt.expiry and latest_opt.expiry and latest_opt.expiry != latest_pkt.expiry)
        opt_stale = opt_age > options_max_age_seconds
        _rec_val("options_chain_snapshot", opt_ts, not expiry_mismatch and not opt_stale, "expiry_mismatch" if expiry_mismatch else ("stale_snapshot" if opt_stale else None))
        options_info = {
            "available": True,
            "snapshot_id": latest_opt.snapshot_id,
            "expiry": latest_opt.expiry,
            "captured_at": opt_ts.isoformat() if opt_ts else None,
            "pcr": _norm_float(latest_opt.pcr),
            "atm_strike": _norm_float(latest_opt.atm_strike),
            "data_status": latest_opt.data_status,
        }
        if opt_stale:
            abstention_reasons.append(f"options_snapshot_stale:{int(opt_age)}s")
            blockers.append("options_snapshot_stale")

    # 5. Risk Gate (ONLY RiskVerdict.PASS with authentic_market_data=True & is_simulation=False satisfies gate)
    risk_info: dict[str, Any] = {"evaluated": False, "risk_status_category": "NOT_EVALUATED"}
    if latest_risk is None:
        _rec_val("risk_decision", None, False, "missing_matching_risk_decision")
        missing_evidence.append("risk_decision")
        blockers.append("missing:risk_decision")
    else:
        _rec_val("risk_decision", latest_risk.evaluated_at, True)
        verdict_str = str(latest_risk.verdict or "").upper()
        clean_reason = sanitize_untrusted_text(latest_risk.reason or "")[0]
        if verdict_str == RiskVerdict.PASS.value:
            risk_cat = "PASS"
        elif verdict_str == RiskVerdict.BLOCK.value:
            risk_cat = "BLOCK"
            abstention_reasons.append(f"risk_blocked:{clean_reason}")
            blockers.append("risk_blocked")
        elif verdict_str == RiskVerdict.REVIEW_REQUIRED.value:
            risk_cat = "REVIEW_REQUIRED"
            abstention_reasons.append(f"risk_review_required:{clean_reason}")
            blockers.append("risk_review_required")
        else:
            risk_cat = "UNKNOWN"
            abstention_reasons.append(f"risk_verdict_invalid:{verdict_str}")
            blockers.append("risk_verdict_invalid")

        if not latest_risk.authentic_market_data:
            abstention_reasons.append("risk_non_authentic_market_data")
            blockers.append("risk_non_authentic_market_data")
        if latest_risk.is_simulation:
            abstention_reasons.append("risk_simulation_only")
            blockers.append("risk_simulation_only")

        risk_info = {
            "evaluated": True,
            "risk_decision_id": latest_risk.risk_decision_id,
            "decision_id": latest_risk.decision_id,
            "verdict": verdict_str,
            "risk_status_category": risk_cat,
            "policy_version": latest_risk.policy_version,
            "engine_version": latest_risk.engine_version,
            "evaluated_at": (_ensure_utc(latest_risk.evaluated_at)).isoformat() if latest_risk.evaluated_at else None,
            "authentic_market_data": bool(latest_risk.authentic_market_data),
            "is_simulation": bool(latest_risk.is_simulation),
            "failed_rules": [sanitize_untrusted_text(str(x))[0] for x in (latest_risk.failed_rules or [])],
            "review_rules": [sanitize_untrusted_text(str(x))[0] for x in (latest_risk.review_rules or [])],
            "reason": clean_reason,
        }

    # 6. News Evidence
    if not recent_news:
        _rec_val("news_events", None, False, "missing_before_cutoff")
        missing_evidence.append("news_events")
        blockers.append("missing:news_events")
    else:
        _rec_val("news_events", recent_news[0].ingested_at, True)

    news_refs = [
        {
            "event_id": n.event_id,
            "headline": sanitize_untrusted_text(n.headline)[0],
            "source_grade": n.source_grade,
            "verification_status": n.verification_status,
            "relevance_scope": "instrument" if inst_upper in (n.commodities or []) else ("commodity" if n.commodities else "broad_macro"),
            "commodities": list(n.commodities or []),
            "ingested_at": (_ensure_utc(n.ingested_at)).isoformat() if n.ingested_at else None,
        }
        for n in recent_news
    ]

    # 7. Calculate decision ONLY after all eligibility gates & blockers
    if missing_evidence or abstention_reasons or disagreements or blockers:
        decision = "NO_TRADE"
    else:
        decision = consensus_info.get("direction") if consensus_info.get("direction") in ("BUY", "SELL") else "NO_TRADE"

    # 8. Content-addressed canonical evidence snapshot + full 64-char SHA-256
    canonical_snapshot = {
        "canonical_schema_version": "eod-evidence-v2",
        "prompt_version": "eod-synthesis-v1",
        "as_of": cutoff.isoformat(),
        "instrument": inst_upper,
        "packet": {
            "packet_id": latest_pkt.packet_id,
            "canonical_symbol": latest_pkt.canonical_symbol,
            "security_id": latest_pkt.security_id,
            "expiry": latest_pkt.expiry,
            "market_data_status": latest_pkt.market_data_status,
            "market_regime": latest_pkt.market_regime,
            "created_at": (_ensure_utc(latest_pkt.created_at)).isoformat() if latest_pkt.created_at else None,
        } if latest_pkt else None,
        "decision_record": {
            "decision_id": latest_dec.decision_id,
            "decision": latest_dec.decision,
            "created_at": (_ensure_utc(latest_dec.created_at)).isoformat() if latest_dec.created_at else None,
        } if latest_dec else None,
        "consensus": consensus_info,
        "agent_outputs_summary": [
            {
                "agent_id": a.get("agent_id"),
                "status": a.get("status"),
                "direction": (a.get("signal") or {}).get("direction"),
                "confidence": _norm_float((a.get("signal") or {}).get("confidence")),
            }
            for a in sorted(agent_outputs, key=lambda x: str(x.get("agent_id") or ""))
        ],
        "ml_evaluation": ml_info,
        "options_evidence": options_info,
        "risk_assessment": risk_info,
        "news_refs": news_refs,
        "shadow_summary": {"total": shadow_total, "reconciled": shadow_reconciled},
        "candles_stored_total": candle_total,
    }
    input_hash = hashlib.sha256(
        json.dumps(canonical_snapshot, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()

    report_payload = {
        "report_id": existing.id if existing else new_id("eod"),
        "report_date_ist": str(ist_date),
        "as_of": cutoff.isoformat(),
        "generated_at": timeutil.now_utc().isoformat(),
        "source_label": "EOD_SYNTHESIS",
        "prompt_version": "eod-synthesis-v1",
        "canonical_schema_version": "eod-evidence-v2",
        "input_hash": input_hash,
        "instrument": inst_upper,
        "canonical_symbol": latest_pkt.canonical_symbol if latest_pkt else None,
        "security_id": latest_pkt.security_id if latest_pkt else None,
        "decision": decision,
        "execution_allowed": False,
        "trading_mode": settings.trading_mode.value,
        "live_trading_enabled": settings.live_trading_enabled,
        "market_regime": regime,
        "market_data_status": market_status,
        "consensus": consensus_info,
        "disagreements": disagreements,
        "missing_evidence": missing_evidence,
        "abstention_reasons": abstention_reasons,
        "blockers": blockers,
        "reasons": abstention_reasons + disagreements + [f"missing:{m}" for m in missing_evidence],
        "cutoff_validation": cutoff_validation,
        "ml_status": ml_status,
        "ml_evaluation": ml_info,
        "options_evidence": options_info,
        "risk_assessment": risk_info,
        "news_evidence_count": len(news_refs),
        "news_refs": news_refs,
        "shadow_decisions_total": shadow_total,
        "shadow_reconciled_total": shadow_reconciled,
        "candles_stored_total": candle_total,
        "evidence_inputs": canonical_snapshot,
    }

    with db.session() as s:
        if existing is None:
            s.add(
                DailyReportRow(
                    id=report_payload["report_id"],
                    report_date=ist_date,
                    payload=report_payload,
                    created_at=cutoff,
                )
            )
        else:
            existing.payload = report_payload
    return report_payload

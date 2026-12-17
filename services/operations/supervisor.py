"""Operational service registry, supervision, contract sync, and EOD synthesis."""

from __future__ import annotations

import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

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
    DataCollectionJobRow,
    DecisionPacketRow,
    MarketCandle,
    NewsEventRow,
    OptionsCollectionRunRow,
    ResearchJobRow,
    ShadowDecisionRow,
    SourceHealthRow,
    WorkerHeartbeatRow,
)

log = get_logger("stillworks.operations")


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
    enabled: bool = False
    controllable: bool = True
    started_at: str | None = None
    last_heartbeat_at: str | None = None
    last_success_at: str | None = None
    last_attempt_at: str | None = None
    last_error: str | None = None
    lag_seconds: float | None = None
    queue_depth: int = 0
    retry_count: int = 0
    consecutive_failures: int = 0
    data_freshness: str = "UNKNOWN"
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OperationalSupervisor:
    """Single operational control plane for all StillWorks feeds, collectors, and research services."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        now_iso = timeutil.now_utc().isoformat()
        live_creds_ok = settings.market_data_mode != "live" or settings.has_mcx_credentials()
        mcx_block_reason = None if live_creds_ok else "MCX_INTERNAL_API_KEY not configured for live mode"

        self._services: dict[str, ManagedServiceState] = {
            "api_service": ManagedServiceState(
                service_id="api_service",
                name="FastAPI Control & Research API",
                category="core",
                status=ServiceStatus.RUNNING.value,
                enabled=True,
                controllable=False,
                started_at=now_iso,
                last_heartbeat_at=now_iso,
                last_success_at=now_iso,
                data_freshness="LIVE",
            ),
            "research_worker": ManagedServiceState(
                service_id="research_worker",
                name="Durable Async Research Worker",
                category="worker",
                status=ServiceStatus.STOPPED.value,
                enabled=True,
                controllable=False,
            ),
            "market_feed_rest": ManagedServiceState(
                service_id="market_feed_rest",
                name="MCX REST Quotes & Health Feed",
                category="feed",
                status=ServiceStatus.RUNNING.value if live_creds_ok else ServiceStatus.BLOCKED_BY_CONFIGURATION.value,
                enabled=live_creds_ok,
                controllable=False,
                last_error=mcx_block_reason,
                data_freshness="UNKNOWN" if live_creds_ok else "BLOCKED",
            ),
            "market_feed_ws": ManagedServiceState(
                service_id="market_feed_ws",
                name="MCX WebSocket Stream Consumer",
                category="feed",
                status=(
                    ServiceStatus.BLOCKED_BY_CONFIGURATION.value
                    if not live_creds_ok
                    else (ServiceStatus.RUNNING.value if settings.ws_stream_enabled else ServiceStatus.STOPPED.value)
                ),
                enabled=bool(settings.ws_stream_enabled and live_creds_ok),
                controllable=True,
                last_error=mcx_block_reason,
            ),
            "contract_calendar_sync": ManagedServiceState(
                service_id="contract_calendar_sync",
                name="MCX Contract & Expiry Calendar Sync",
                category="feed",
                status=ServiceStatus.RUNNING.value if live_creds_ok else ServiceStatus.BLOCKED_BY_CONFIGURATION.value,
                enabled=live_creds_ok,
                controllable=True,
                last_error=mcx_block_reason,
            ),
            "historical_backfill": ManagedServiceState(
                service_id="historical_backfill",
                name="Scheduled Candle Backfill & Gap Repair",
                category="collector",
                status=(
                    ServiceStatus.BLOCKED_BY_CONFIGURATION.value
                    if not live_creds_ok
                    else (ServiceStatus.RUNNING.value if settings.backfill_scheduler_enabled else ServiceStatus.STOPPED.value)
                ),
                enabled=bool(settings.backfill_scheduler_enabled and live_creds_ok),
                controllable=True,
                last_error=mcx_block_reason,
            ),
            "tick_recorder": ManagedServiceState(
                service_id="tick_recorder",
                name="Local WebSocket Tick Capture",
                category="collector",
                status=ServiceStatus.RUNNING.value if settings.tick_recorder_enabled else ServiceStatus.STOPPED.value,
                enabled=settings.tick_recorder_enabled,
                controllable=True,
            ),
            "options_collector": ManagedServiceState(
                service_id="options_collector",
                name="Prospective Options Chain Collector",
                category="collector",
                status=(
                    ServiceStatus.BLOCKED_BY_CONFIGURATION.value
                    if not live_creds_ok
                    else (ServiceStatus.RUNNING.value if settings.options_collector_enabled else ServiceStatus.STOPPED.value)
                ),
                enabled=bool(settings.options_collector_enabled and live_creds_ok),
                controllable=True,
                last_error=mcx_block_reason,
            ),
            "news_intelligence": ManagedServiceState(
                service_id="news_intelligence",
                name="Public News & Event Intelligence Engine",
                category="news",
                status=ServiceStatus.RUNNING.value if settings.news_collection_enabled else ServiceStatus.STOPPED.value,
                enabled=settings.news_collection_enabled,
                controllable=True,
            ),
            "autonomous_research": ManagedServiceState(
                service_id="autonomous_research",
                name="20-Agent & DeepSeek Research Cycle",
                category="agent",
                status=ServiceStatus.RUNNING.value if settings.autonomous_research_enabled else ServiceStatus.STOPPED.value,
                enabled=settings.autonomous_research_enabled,
                controllable=True,
                details={"llm_enabled": settings.llm_enabled, "llm_provider": settings.llm_provider},
            ),
            "eod_synthesis": ManagedServiceState(
                service_id="eod_synthesis",
                name="Scheduled EOD Research Synthesis",
                category="agent",
                status=ServiceStatus.RUNNING.value if settings.eod_synthesis_enabled else ServiceStatus.STOPPED.value,
                enabled=settings.eod_synthesis_enabled,
                controllable=True,
            ),
            "shadow_observer": ManagedServiceState(
                service_id="shadow_observer",
                name="Prospective Shadow Observer (Observe-Only)",
                category="research",
                status=ServiceStatus.RUNNING.value if settings.shadow_observer_enabled else ServiceStatus.STOPPED.value,
                enabled=settings.shadow_observer_enabled,
                controllable=True,
            ),
            "shadow_reconciler": ManagedServiceState(
                service_id="shadow_reconciler",
                name="Exact-Contract Shadow Outcome Reconciler",
                category="research",
                status=ServiceStatus.RUNNING.value if settings.shadow_observer_enabled else ServiceStatus.STOPPED.value,
                enabled=settings.shadow_observer_enabled,
                controllable=True,
            ),
            "monitoring_alerts": ManagedServiceState(
                service_id="monitoring_alerts",
                name="Health, Lag & Capacity Alert Monitor",
                category="monitoring",
                status=ServiceStatus.RUNNING.value,
                enabled=True,
                controllable=False,
                started_at=now_iso,
                last_heartbeat_at=now_iso,
                last_success_at=now_iso,
            ),
        }

    def mark_attempt(
        self,
        service_id: str,
        *,
        success: bool,
        error: str | None = None,
        data_freshness: str | None = None,
        lag_seconds: float | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        svc = self._services.get(service_id)
        if svc is None:
            return
        now_iso = timeutil.now_utc().isoformat()
        svc.last_attempt_at = now_iso
        svc.last_heartbeat_at = now_iso
        if lag_seconds is not None:
            svc.lag_seconds = round(float(lag_seconds), 2)
        if data_freshness is not None:
            svc.data_freshness = data_freshness
        if details:
            svc.details.update(details)
        if success:
            svc.last_success_at = now_iso
            svc.last_error = None
            svc.consecutive_failures = 0
            if svc.enabled:
                svc.status = ServiceStatus.RUNNING.value
        else:
            svc.consecutive_failures += 1
            svc.retry_count += 1
            svc.last_error = error
            if svc.enabled:
                svc.status = ServiceStatus.FAILED.value if svc.consecutive_failures >= 5 else ServiceStatus.DEGRADED.value

    def set_enabled(self, service_id: str, enabled: bool, *, reason: str | None = None) -> ManagedServiceState:
        svc = self._services.get(service_id)
        if svc is None:
            raise ValueError(f"Unknown service_id: {service_id}")
        if not svc.controllable:
            raise ValueError(f"Service {service_id} is not toggleable via control plane")
        svc.enabled = enabled
        if enabled:
            svc.status = ServiceStatus.RUNNING.value
            svc.last_error = None
            if svc.started_at is None:
                svc.started_at = timeutil.now_utc().isoformat()
        else:
            svc.status = ServiceStatus.STOPPED.value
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

    def persist_control_override(self, db: Database, service_id: str, enabled: bool, actor: str = "owner") -> None:
        with db.session() as s:
            s.add(
                AuditLog(
                    id=new_id("ctl"),
                    actor=actor,
                    actor_role="OWNER",
                    action="START" if enabled else "STOP",
                    entity_type="SERVICE_CONTROL",
                    entity_id=service_id,
                    after={"service_id": service_id, "enabled": enabled},
                    success=True,
                )
            )

    def load_control_overrides(self, db: Database) -> dict[str, bool]:
        with db.session() as s:
            rows = (
                s.execute(
                    select(AuditLog)
                    .where(AuditLog.entity_type == "SERVICE_CONTROL")
                    .order_by(AuditLog.at.asc())
                )
                .scalars()
                .all()
            )
        overrides: dict[str, bool] = {}
        for r in rows:
            if r.entity_id and isinstance(r.after, dict) and "enabled" in r.after:
                overrides[r.entity_id] = bool(r.after["enabled"])
        return overrides

    def snapshot(self, db: Database, *, container: Any = None) -> dict[str, Any]:
        """Build authoritative operational status combining local state, worker snapshot, and DB telemetry."""
        now = timeutil.now_utc()
        merged: dict[str, dict[str, Any]] = {sid: st.to_dict() for sid, st in self._services.items()}

        with db.session() as s:
            worker_snap = s.execute(
                select(AuditLog)
                .where(AuditLog.entity_type == "OPERATIONS_SNAPSHOT", AuditLog.entity_id == "worker")
                .limit(1)
            ).scalar_one_or_none()
            if worker_snap and isinstance(worker_snap.after, dict):
                for sid, wstate in worker_snap.after.items():
                    if sid in merged and sid != "api_service" and isinstance(wstate, dict):
                        merged[sid] = wstate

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

        # Reconcile worker heartbeat state
        if hb is not None:
            hb_age = max(0.0, (now - hb.last_heartbeat_at).total_seconds())
            w_status = ServiceStatus.RUNNING.value if hb_age <= 120 else ServiceStatus.DEGRADED.value
            if hb.status == "STOPPED":
                w_status = ServiceStatus.STOPPED.value
            merged["research_worker"].update(
                {
                    "status": w_status,
                    "last_heartbeat_at": hb.last_heartbeat_at.isoformat(),
                    "started_at": hb.started_at.isoformat(),
                    "lag_seconds": round(hb_age, 1),
                    "queue_depth": queued_jobs,
                    "last_error": hb.last_error,
                    "details": {
                        "worker_id": hb.worker_id,
                        "worker_state": hb.status,
                        "current_job_id": hb.current_job_id,
                        "last_completed_job_id": hb.last_completed_job_id,
                        "running_jobs": running_jobs,
                    },
                }
            )

        # Sync container collector statuses when running in single-process or API mode
        if container is not None:
            tr = container.tick_recorder.status()
            merged["tick_recorder"].update(
                {
                    "enabled": tr["enabled"],
                    "status": ServiceStatus.RUNNING.value if tr["enabled"] else ServiceStatus.STOPPED.value,
                    "last_success_at": tr["last_tick_at"] or merged["tick_recorder"].get("last_success_at"),
                    "last_error": tr["paused_reason"] or merged["tick_recorder"].get("last_error"),
                    "details": tr,
                }
            )
            oc = container.options_collector.status()
            if not merged["options_collector"].get("last_success_at") and oc.get("last_captured_at"):
                merged["options_collector"]["last_success_at"] = oc.get("last_captured_at")
            so = container.shadow_observer.status() if container.shadow_observer else {"enabled": False}
            if not merged["shadow_observer"].get("last_success_at") and so.get("last_observed_at"):
                merged["shadow_observer"]["last_success_at"] = so.get("last_observed_at")

        # Enrich data freshness from DB rows
        if latest_candle is not None:
            c_age = round(max(0.0, (now - latest_candle.open_time).total_seconds()), 1)
            merged["historical_backfill"].setdefault("details", {})["latest_candle_at"] = latest_candle.open_time.isoformat()
            merged["historical_backfill"]["lag_seconds"] = c_age
        if latest_decision is not None:
            merged["autonomous_research"].setdefault("details", {})["latest_decision_at"] = latest_decision.created_at.isoformat()
        if latest_shadow is not None:
            merged["shadow_observer"].setdefault("details", {})["latest_shadow_at"] = latest_shadow.created_at.isoformat()
        if latest_opt is not None:
            merged["options_collector"].setdefault("details", {})["latest_run_status"] = latest_opt.status
        if latest_report is not None:
            merged["eod_synthesis"].setdefault("details", {})["latest_report_date"] = str(latest_report.report_date)

        # Build alerts
        usage = shutil.disk_usage(".")
        used_pct = round((usage.used / usage.total) * 100.0, 1) if usage.total else 0.0
        alerts: list[dict[str, Any]] = []
        if used_pct >= 85.0:
            alerts.append(
                {
                    "code": "DISK_CAPACITY",
                    "severity": "CRITICAL" if used_pct >= 95 else ("HIGH" if used_pct >= 90 else "WARNING"),
                    "message": f"Host disk usage is {used_pct}%",
                }
            )
        if hb is not None and (now - hb.last_heartbeat_at).total_seconds() > 120:
            alerts.append(
                {
                    "code": "WORKER_HEARTBEAT_STALE",
                    "severity": "HIGH",
                    "message": f"Worker heartbeat stale ({int((now - hb.last_heartbeat_at).total_seconds())}s)",
                }
            )
        if source_rows:
            healthy_sources = sum(1 for r in source_rows if r.status == "HEALTHY")
            if healthy_sources == 0:
                alerts.append(
                    {
                        "code": "NEWS_SOURCES_UNHEALTHY",
                        "severity": "HIGH",
                        "message": "Zero healthy public news sources on last poll",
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
            "safety_boundary": {
                "trading_mode": self._settings.trading_mode.value,
                "live_trading_enabled": self._settings.live_trading_enabled,
                "paper_auto_execute": self._settings.paper_auto_execute,
                "execution_allowed": False,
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


def generate_eod_synthesis_report(db: Database, settings: Settings, instrument: str = "CRUDEOIL") -> dict[str, Any]:
    """Generate and persist a non-executing EOD synthesis report from persisted evidence."""
    now = timeutil.now_utc()
    ist_date = timeutil.to_ist(now).date()

    with db.session() as s:
        existing = s.execute(select(DailyReportRow).where(DailyReportRow.report_date == ist_date).limit(1)).scalar_one_or_none()
        latest_pkt = s.execute(
            select(DecisionPacketRow)
            .where(DecisionPacketRow.instrument == instrument)
            .order_by(desc(DecisionPacketRow.created_at))
            .limit(1)
        ).scalar_one_or_none()
        recent_news = (
            s.execute(select(NewsEventRow).order_by(desc(NewsEventRow.ingested_at)).limit(10)).scalars().all()
        )
        shadow_total = int(s.execute(select(func.count()).select_from(ShadowDecisionRow)).scalar_one() or 0)
        candle_total = int(s.execute(select(func.count()).select_from(MarketCandle)).scalar_one() or 0)

    pkt_payload = latest_pkt.payload if latest_pkt and isinstance(latest_pkt.payload, dict) else {}
    decision = pkt_payload.get("llm_decision", {}).get("action", "NO_TRADE") if pkt_payload else "NO_TRADE"
    reasons = pkt_payload.get("llm_decision", {}).get("reasons", []) if pkt_payload else ["Insufficient recent decision evidence"]

    report_payload = {
        "report_id": existing.id if existing else new_id("eod"),
        "report_date_ist": str(ist_date),
        "generated_at": now.isoformat(),
        "source_label": "EOD_SYNTHESIS",
        "instrument": instrument,
        "decision": decision,
        "execution_allowed": False,
        "trading_mode": settings.trading_mode.value,
        "live_trading_enabled": settings.live_trading_enabled,
        "reasons": reasons,
        "news_evidence_count": len(recent_news),
        "news_refs": [
            {"event_id": n.event_id, "headline": n.headline, "verification_status": n.verification_status}
            for n in recent_news[:5]
        ],
        "shadow_decisions_total": shadow_total,
        "candles_stored_total": candle_total,
        "ml_status": "NO_DEMONSTRATED_EDGE",
    }

    with db.session() as s:
        if existing is None:
            s.add(
                DailyReportRow(
                    id=report_payload["report_id"],
                    report_date=ist_date,
                    payload=report_payload,
                    created_at=now,
                )
            )
        else:
            existing.payload = report_payload
    return report_payload

"""Database persistence repository for full scan, decision, risk, and order lineage."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import desc, select

from packages.common import timeutil
from packages.common.ids import new_id
from packages.db.base import Database
from packages.db.models import (
    DecisionPacketRow,
    EnsembleRunRow,
    FillRow,
    JobRun,
    LLMDecisionRow,
    NewsDocumentRow,
    NewsEventRow,
    OrderRow,
    PositionRow,
    RiskDecisionRow,
)
from packages.schemas.agents import AgentOutput
from packages.schemas.decision import DecisionPacket, LLMDecision, OrchestrationRun
from packages.schemas.enums import NewsCategory, Severity, SourceGrade, VerificationStatus
from packages.schemas.execution import OrderRecord
from packages.schemas.news import EvidenceClaim, NewsDocument, NewsEvent
from packages.schemas.risk import RiskDecision
from services.trader_agents.consensus import EnsembleRun

log = logging.getLogger(__name__)


class AuditRepository:
    """Persists and restores scan, decision, risk, and paper-order lineage."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def save_scan(self, scan_meta: dict, *, started_at: datetime, finished_at: datetime) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    JobRun(
                        id=scan_meta["run_id"],
                        job_name="research_scan",
                        started_at=started_at,
                        finished_at=finished_at,
                        status=scan_meta.get("execution_status", "COMPLETED"),
                        detail=scan_meta,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist scan %s: %s", scan_meta.get("run_id"), exc)

    def save_packet(self, packet: DecisionPacket) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    DecisionPacketRow(
                        packet_id=packet.packet_id,
                        decision_task=packet.decision_task,
                        instrument=packet.instrument,
                        canonical_symbol=packet.canonical_symbol,
                        security_id=packet.security_id,
                        expiry=packet.expiry,
                        market_snapshot_id=packet.market_snapshot_id,
                        market_data_status=packet.market_data_status.value,
                        market_regime=packet.market_regime,
                        horizon=packet.horizon.value,
                        ensemble_id=packet.ensemble_id,
                        prompt_template_version=packet.prompt_template_version,
                        token_estimate=packet.token_estimate,
                        payload=packet.model_dump(mode="json"),
                        created_at=packet.created_at,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist packet %s: %s", packet.packet_id, exc)

    def save_decision(self, dec: LLMDecision, *, packet_id: str | None = None) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    LLMDecisionRow(
                        decision_id=dec.decision_id,
                        packet_id=packet_id,
                        decision=dec.decision.value,
                        instrument=dec.instrument,
                        contract_id=dec.contract_id,
                        horizon_minutes=dec.horizon_minutes,
                        decision_confidence=dec.decision_confidence,
                        confidence_type=dec.confidence_type.value,
                        market_regime=dec.market_regime,
                        thesis_summary=dec.thesis_summary,
                        market_snapshot_id=dec.market_snapshot_id,
                        supporting_signal_ids=dec.supporting_signal_ids,
                        contradicting_signal_ids=dec.contradicting_signal_ids,
                        news_event_ids=dec.news_event_ids,
                        invalidation_conditions=dec.invalidation_conditions,
                        uncertainties=dec.uncertainties,
                        proposed_entry_condition=dec.proposed_entry_condition,
                        proposed_stop_condition=dec.proposed_stop_condition,
                        proposed_target_logic=dec.proposed_target_logic,
                        requires_risk_validation=dec.requires_risk_validation,
                        fallback_reason=dec.fallback_reason,
                        provider=dec.llm.provider if dec.llm else None,
                        model=dec.llm.model if dec.llm else None,
                        prompt_template_version=dec.llm.prompt_template_version if dec.llm else None,
                        prompt_hash=dec.llm.prompt_hash if dec.llm else None,
                        usage=dec.usage.model_dump(mode="json") if dec.usage else None,
                        payload=dec.model_dump(mode="json"),
                        created_at=dec.created_at,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist decision %s: %s", dec.decision_id, exc)

    def save_risk_decision(self, risk_dec: RiskDecision) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    RiskDecisionRow(
                        risk_decision_id=risk_dec.risk_decision_id,
                        verdict=risk_dec.verdict.value,
                        instrument=risk_dec.instrument,
                        side=risk_dec.side.value if risk_dec.side else None,
                        strategy_id=risk_dec.strategy_id,
                        decision_id=risk_dec.decision_id,
                        reason=risk_dec.reason,
                        lots=risk_dec.sizing.lots,
                        sizing=risk_dec.sizing.model_dump(mode="json"),
                        context=risk_dec.context.model_dump(mode="json") if risk_dec.context else None,
                        failed_rules=risk_dec.failed_rules,
                        review_rules=risk_dec.review_rules,
                        policy_version=risk_dec.policy_version,
                        engine_version=risk_dec.engine_version,
                        config_fingerprint=risk_dec.config_fingerprint,
                        authentic_market_data=risk_dec.authentic_market_data,
                        is_simulation=risk_dec.is_simulation,
                        evaluated_at=risk_dec.evaluated_at,
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist risk decision %s: %s", risk_dec.risk_decision_id, exc)

    def save_order(self, order: OrderRecord) -> None:
        try:
            with self._db.session() as s:
                s.merge(
                    OrderRow(
                        client_order_id=order.client_order_id,
                        exchange_order_id=order.exchange_order_id,
                        idempotency_key=getattr(order, "idempotency_key", None),
                        instrument=order.instrument,
                        canonical_symbol=order.canonical_symbol,
                        security_id=order.security_id,
                        expiry=getattr(order, "expiry", None) or "",
                        asset_class=getattr(order, "asset_class", None) or "option",
                        option_type=getattr(order, "option_type", None),
                        strike_inr=getattr(order, "strike_inr", None),
                        trading_symbol=getattr(order, "trading_symbol", None),
                        position_effect=(order.position_effect.value if getattr(order, "position_effect", None) is not None else None),
                        units_per_lot=getattr(order, "units_per_lot", None),
                        tick_size_inr=getattr(order, "tick_size_inr", None),
                        exit_trigger=getattr(order, "exit_trigger", None),
                        side=order.side.value,
                        order_type=order.order_type.value,
                        lots=order.lots,
                        limit_price=order.limit_price,
                        reference_price=order.reference_price,
                        stop_price=getattr(order, "stop_price", None),
                        target_price=getattr(order, "target_price", None),
                        status=order.status.value,
                        origin=order.origin.value,
                        trade_proposal_id=getattr(order, "trade_proposal_id", None),
                        risk_decision_id=getattr(order, "risk_decision_id", None),
                        filled_lots=order.filled_lots,
                        average_fill_price=order.average_fill_price,
                        fees_inr=getattr(order, "fees_inr", 0.0) or 0.0,
                        reject_reason=order.reject_reason,
                        simulated_data=getattr(order, "simulated_data", False),
                        created_at=getattr(order, "created_at", None) or getattr(order, "placed_at", None) or timeutil.now_utc(),
                        submitted_at=getattr(order, "submitted_at", None),
                        acknowledged_at=getattr(order, "acknowledged_at", None),
                        completed_at=getattr(order, "completed_at", None),
                        payload=order.model_dump(mode="json"),
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist order %s: %s", order.client_order_id, exc)

    def has_open_option_position(self, instrument: str, option_type: str | None = None) -> bool:
        """Durable DB check preventing duplicate same-side option stacking across restarts."""
        try:
            with self._db.session() as s:
                stmt = select(PositionRow).where(
                    PositionRow.instrument == instrument.upper(),
                    PositionRow.status == "OPEN",
                )
                if option_type:
                    stmt = stmt.where(PositionRow.option_type == option_type.upper())
                return s.execute(stmt.limit(1)).scalar_one_or_none() is not None
        except Exception as exc:
            log.warning("Failed to check open option position for %s: %s", instrument, exc)
            return False

    def save_order_execution(
        self,
        order: OrderRecord,
        *,
        stop_price: float | None = None,
        target_price: float | None = None,
        close_position_id: str | None = None,
        exit_reason: str | None = None,
    ) -> dict | None:
        """Persist OrderRow, FillRow, and open/close PositionRow atomically for FILLED orders."""
        self.save_order(order)
        if order.status.value not in ("FILLED", "PARTIALLY_FILLED") or not order.filled_lots or not order.average_fill_price:
            return None
        mult = int(order.units_per_lot or (100 if order.instrument.upper() == "CRUDEOIL" else 10))
        eff = order.position_effect.value if order.position_effect is not None else None
        fill_px = float(order.average_fill_price)
        fees = float(order.fees_inr or 0.0)
        now = order.completed_at or timeutil.now_utc()
        try:
            with self._db.session() as s:
                s.merge(
                    FillRow(
                        fill_id=new_id("fill"),
                        client_order_id=order.client_order_id,
                        exchange_order_id=order.exchange_order_id,
                        instrument=order.instrument,
                        security_id=order.security_id,
                        canonical_symbol=order.canonical_symbol,
                        trading_symbol=order.trading_symbol,
                        option_type=order.option_type,
                        strike_inr=order.strike_inr,
                        position_effect=eff,
                        side=order.side.value,
                        lots=order.filled_lots,
                        price=fill_px,
                        fees_inr=fees,
                        is_partial=(order.status.value == "PARTIALLY_FILLED"),
                        filled_at=now,
                    )
                )

                # Closing an existing position
                if close_position_id or eff in ("CLOSE_LONG", "CLOSE_SHORT"):
                    pos = None
                    if close_position_id:
                        pos = s.execute(select(PositionRow).where(PositionRow.position_id == close_position_id)).scalar_one_or_none()
                    if pos is None:
                        pos = s.execute(
                            select(PositionRow)
                            .where(PositionRow.security_id == order.security_id, PositionRow.status == "OPEN")
                            .order_by(PositionRow.opened_at)
                            .limit(1)
                        ).scalar_one_or_none()
                    if pos is not None:
                        close_lots = min(int(pos.lots), int(order.filled_lots))
                        entry_px = float(pos.entry_average_price)
                        pos_mult = int(pos.units_per_lot or mult)
                        gross_pnl = (fill_px - entry_px) * close_lots * pos_mult if pos.side == "BUY" else (entry_px - fill_px) * close_lots * pos_mult
                        total_fees = float(pos.fees_inr or 0.0) + fees
                        pos.exit_average_price = fill_px
                        pos.exit_reason = exit_reason or order.exit_trigger or "CLOSE"
                        pos.realized_pnl_inr = round(float(pos.realized_pnl_inr or 0.0) + gross_pnl, 2)
                        pos.fees_inr = round(total_fees, 2)
                        if close_lots >= int(pos.lots):
                            pos.status = "CLOSED"
                            pos.closed_at = now
                        else:
                            pos.lots = int(pos.lots) - close_lots
                        return {
                            "action": "CLOSED",
                            "position_id": pos.position_id,
                            "entry_price": entry_px,
                            "exit_price": fill_px,
                            "gross_pnl_inr": round(gross_pnl, 2),
                            "total_fees_inr": round(total_fees, 2),
                            "net_pnl_inr": round(gross_pnl - total_fees, 2),
                            "exit_reason": pos.exit_reason,
                        }

                # Opening a new position
                sl = stop_price if stop_price is not None else order.stop_price
                tg = target_price if target_price is not None else order.target_price
                pos_id = new_id("pos")
                s.add(
                    PositionRow(
                        position_id=pos_id,
                        instrument=order.instrument,
                        canonical_symbol=order.canonical_symbol,
                        trading_symbol=order.trading_symbol,
                        security_id=order.security_id,
                        expiry=order.expiry or "",
                        asset_class=order.asset_class or "option",
                        option_type=order.option_type,
                        strike_inr=order.strike_inr,
                        position_effect=eff or "OPEN_LONG",
                        units_per_lot=mult,
                        side=order.side.value,
                        lots=order.filled_lots,
                        entry_average_price=fill_px,
                        stop_price=sl,
                        target_price=tg,
                        realized_pnl_inr=0.0,
                        fees_inr=fees,
                        origin=order.origin.value,
                        status="OPEN",
                        opened_at=now,
                    )
                )
                return {"action": "OPENED", "position_id": pos_id, "entry_price": fill_px, "stop_price": sl, "target_price": tg}
        except Exception as exc:
            log.warning("Failed to persist fill/position for %s: %s", order.client_order_id, exc)
            return None

    def save_ensemble_and_agents(
        self,
        ensemble: EnsembleRun,
        outputs: list[AgentOutput],
        orchestration: OrchestrationRun | None = None,
        *,
        data_status: str = "UNKNOWN",
    ) -> None:
        try:
            as_of_ts = (getattr(outputs[0], "finished_at", None) or getattr(outputs[0], "started_at", None) or timeutil.now_utc()) if outputs else timeutil.now_utc()
            d_status = data_status
            with self._db.session() as s:
                s.merge(
                    EnsembleRunRow(
                        ensemble_id=ensemble.ensemble_id,
                        instrument=ensemble.instrument,
                        horizon="INTRADAY_30M",
                        as_of=as_of_ts,
                        aggregation="weighted_consensus",
                        net_score=ensemble.consensus_score,
                        direction=ensemble.consensus_direction.value if hasattr(ensemble.consensus_direction, "value") else str(ensemble.consensus_direction),
                        agreement_ratio=round(1.0 - float(ensemble.disagreement_ratio or 0.0), 4),
                        dispersion=ensemble.disagreement_ratio,
                        effective_participants=float(max(ensemble.total_agents - ensemble.abstained_count, 0)),
                        veto_triggered=bool(ensemble.vetoed_by),
                        data_status=d_status,
                        members=[o.agent_id for o in outputs],
                        payload={
                            "schema_version": "1.0.0",
                            "ensemble": ensemble.model_dump(mode="json"),
                            "agent_outputs": [o.model_dump(mode="json") for o in outputs],
                            "orchestration": orchestration.model_dump(mode="json") if orchestration else None,
                        },
                    )
                )
        except Exception as exc:
            log.warning("Failed to persist ensemble %s: %s", ensemble.ensemble_id, exc)

    @staticmethod
    def _ensure_utc(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timeutil.UTC)
        return dt

    def query_news_events(
        self,
        *,
        as_of: datetime,
        limit: int = 50,
        relevant_only: bool = False,
    ) -> list[NewsEvent]:
        """Query persisted NewsEventRow records point-in-time safely."""
        try:
            with self._db.session() as s:
                rows = (
                    s.execute(
                        select(NewsEventRow)
                        .where(
                            NewsEventRow.retraction_flag.is_(False),
                            NewsEventRow.ingested_at <= as_of,
                        )
                        .order_by(
                            desc(NewsEventRow.published_at),
                            desc(NewsEventRow.ingested_at),
                            desc(NewsEventRow.event_id),
                        )
                        .limit(max(limit * 4, 200))
                    )
                    .scalars()
                    .all()
                )
            events: list[NewsEvent] = []
            seen_ids: set[str] = set()
            for r in rows:
                if r.event_id in seen_ids:
                    continue
                first_rep = self._ensure_utc(r.first_report_at)
                if first_rep is not None and first_rep > as_of:
                    continue
                commodities = list(r.commodities or [])
                if relevant_only and not commodities:
                    continue
                seen_ids.add(r.event_id)
                try:
                    cat = NewsCategory(r.category)
                except ValueError:
                    cat = NewsCategory.OTHER
                try:
                    sev = Severity(r.severity) if r.severity else Severity.MEDIUM
                except ValueError:
                    sev = Severity.MEDIUM
                try:
                    grade = SourceGrade(r.source_grade) if r.source_grade else SourceGrade.ESTABLISHED_PUBLISHER
                except ValueError:
                    grade = SourceGrade.ESTABLISHED_PUBLISHER
                try:
                    vstat = VerificationStatus(r.verification_status)
                except ValueError:
                    vstat = VerificationStatus.SINGLE_SOURCE
                events.append(
                    NewsEvent(
                        event_id=r.event_id,
                        category=cat,
                        headline=r.headline,
                        event_occurred_at=self._ensure_utc(r.event_occurred_at),
                        first_report_at=first_rep,
                        published_at=self._ensure_utc(r.published_at),
                        updated_at=self._ensure_utc(r.updated_at),
                        ingested_at=self._ensure_utc(r.ingested_at) or timeutil.now_utc(),
                        regions=list(r.regions or []),
                        entities=list(r.entities or []),
                        commodities=commodities,
                        severity=sev,
                        confidence=r.confidence,
                        verification_status=vstat,
                        source_grade=grade,
                        independent_source_count=int(r.independent_source_count or 1),
                        official_confirmation=bool(r.official_confirmation),
                        retraction_flag=bool(r.retraction_flag),
                        is_social_unverified=(grade == SourceGrade.SOCIAL_UNVERIFIED and not r.official_confirmation),
                    )
                )
            events.sort(
                key=lambda e: (
                    bool(e.commodities),
                    e.published_at or e.first_report_at or e.ingested_at,
                    e.ingested_at,
                    e.event_id,
                ),
                reverse=True,
            )
            return events[:limit]
        except Exception as exc:
            log.warning("Failed to query persisted news events: %s", exc)
            return []

    def hydrate_news_archive(self, archive, *, limit: int = 300) -> int:
        """Hydrate in-memory NewsArchive from persisted DB documents & events on startup."""
        loaded = 0
        try:
            with self._db.session() as s:
                doc_rows = (
                    s.execute(select(NewsDocumentRow).order_by(desc(NewsDocumentRow.ingested_at)).limit(limit))
                    .scalars()
                    .all()
                )
                skipped_docs = 0
                for dr in doc_rows:
                    try:
                        try:
                            grade = SourceGrade(dr.source_grade)
                        except ValueError:
                            grade = SourceGrade.ESTABLISHED_PUBLISHER
                        pub_at = self._ensure_utc(dr.published_at)
                        first_seen = self._ensure_utc(dr.first_seen_at) or timeutil.now_utc()
                        if pub_at is not None and first_seen < pub_at:
                            first_seen = pub_at
                        doc = NewsDocument(
                            document_id=dr.document_id,
                            source_slug=dr.source_slug,
                            source_grade=grade,
                            url=dr.url,
                            canonical_url=dr.canonical_url,
                            title=dr.title,
                            summary=dr.summary,
                            language=dr.language or "en",
                            published_at=pub_at,
                            first_seen_at=first_seen,
                            fetched_at=self._ensure_utc(dr.fetched_at) or timeutil.now_utc(),
                            article_hash=dr.article_hash,
                            extraction_method=dr.extraction_method or "rss",
                            is_syndicated=bool(dr.is_syndicated),
                        )
                        archive._docs_by_url.setdefault(doc.canonical_url, doc)
                        archive._docs_by_hash.setdefault(doc.article_hash, doc)
                    except Exception as row_exc:
                        skipped_docs += 1
                        log.debug("Skipping malformed news doc %s during hydrate: %s", getattr(dr, "document_id", "?"), row_exc)
                if skipped_docs:
                    log.debug("Hydrate news archive skipped %d malformed document(s)", skipped_docs)
            for ev in self.query_news_events(as_of=timeutil.now_utc(), limit=limit, relevant_only=False):
                archive._events.setdefault(ev.event_id, ev)
                loaded += 1
        except Exception as exc:
            log.warning("Failed to hydrate news archive: %s", exc)
        return loaded

    def load_latest_agents_and_ensemble(self) -> dict:
        """Return latest persisted agent outputs and ensemble directly from PostgreSQL/SQLite."""
        try:
            with self._db.session() as s:
                row = s.execute(
                    select(EnsembleRunRow)
                    .order_by(desc(EnsembleRunRow.as_of), desc(EnsembleRunRow.ensemble_id))
                    .limit(1)
                ).scalar_one_or_none()
                if row and isinstance(row.payload, dict):
                    return {
                        "schema_version": row.payload.get("schema_version", "1.0.0"),
                        "latest_outputs": row.payload.get("agent_outputs") or [],
                        "latest_ensemble": row.payload.get("ensemble"),
                    }
        except Exception as exc:
            log.warning("Failed to load latest agents/ensemble: %s", exc)
        return {"schema_version": "1.0.0", "latest_outputs": [], "latest_ensemble": None}

    def load_latest_decision_bundle(self) -> dict:
        """Return latest persisted scan, packet, decision, and orchestration on every request."""
        out: dict = {"scan": None, "packet": None, "decision": None, "orchestration": None}
        try:
            with self._db.session() as s:
                job = s.execute(
                    select(JobRun)
                    .where(JobRun.job_name == "research_scan")
                    .order_by(desc(JobRun.started_at), desc(JobRun.id))
                    .limit(1)
                ).scalar_one_or_none()
                if job and job.detail:
                    out["scan"] = job.detail
                pkt = s.execute(
                    select(DecisionPacketRow)
                    .order_by(desc(DecisionPacketRow.created_at), desc(DecisionPacketRow.packet_id))
                    .limit(1)
                ).scalar_one_or_none()
                if pkt and pkt.payload:
                    out["packet"] = DecisionPacket.model_validate(pkt.payload).model_dump(mode="json")
                dec = s.execute(
                    select(LLMDecisionRow)
                    .order_by(desc(LLMDecisionRow.created_at), desc(LLMDecisionRow.decision_id))
                    .limit(1)
                ).scalar_one_or_none()
                if dec and dec.payload:
                    out["decision"] = LLMDecision.model_validate(dec.payload).model_dump(mode="json")
                ens = s.execute(
                    select(EnsembleRunRow)
                    .order_by(desc(EnsembleRunRow.as_of), desc(EnsembleRunRow.ensemble_id))
                    .limit(1)
                ).scalar_one_or_none()
                if ens and isinstance(ens.payload, dict) and ens.payload.get("orchestration"):
                    out["orchestration"] = OrchestrationRun.model_validate(ens.payload["orchestration"]).model_dump(mode="json")
        except Exception as exc:
            log.warning("Failed to load latest decision bundle: %s", exc)
        return out

    def load_latest_state(self) -> dict:
        out: dict = {"scan": None, "packet": None, "decision": None, "orders": []}
        try:
            with self._db.session() as s:
                job = s.execute(select(JobRun).where(JobRun.job_name == "research_scan").order_by(desc(JobRun.started_at)).limit(1)).scalar_one_or_none()
                if job and job.detail:
                    out["scan"] = job.detail
                pkt = s.execute(select(DecisionPacketRow).order_by(desc(DecisionPacketRow.created_at)).limit(1)).scalar_one_or_none()
                if pkt and pkt.payload:
                    out["packet"] = DecisionPacket.model_validate(pkt.payload)
                dec = s.execute(select(LLMDecisionRow).order_by(desc(LLMDecisionRow.created_at)).limit(1)).scalar_one_or_none()
                if dec and dec.payload:
                    out["decision"] = LLMDecision.model_validate(dec.payload)
                ord_rows = s.execute(select(OrderRow).order_by(desc(OrderRow.created_at)).limit(50)).scalars().all()
                out["orders"] = [OrderRecord.model_validate(r.payload) for r in ord_rows if r.payload]
        except Exception as exc:
            log.warning("Failed to load persisted state: %s", exc)
        return out

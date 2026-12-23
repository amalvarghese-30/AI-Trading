"""Application dependency container for StillWorks AI Trading Intelligence."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from packages.common import timeutil
from packages.common.settings import Settings, get_settings
from packages.integrations.mcx import MarketDataPort, build_market_data_adapter
from packages.schemas.agents import AgentOutput, AgentRunContext
from services.trader_agents.consensus import AgentRunManager, EnsembleRun
from packages.schemas.decision import DecisionPacket, LLMDecision, OrchestrationRun
from packages.schemas.enums import DecisionAction, OrderOrigin, OrderSide, RiskVerdict, SourceGrade, TradingMode
from packages.schemas.execution import OrderRequest
from packages.schemas.risk import RiskContext, RiskDecision
from services.execution.paper_broker import PaperBroker
from services.feature_engine.indicators import FeatureVector, compute_features
from services.market_data.contract_resolver import ContractResolver
from services.market_data.provider_registry import ProviderCapabilityRegistry
from services.market_data.tick_recorder import TickRecorder
from services.news_intelligence.pipeline import NewsArchive
from services.news_intelligence.sources import poll_official_feeds
from services.orchestration.orchestrator import ResearchOrchestrator, build_decision_packet
from services.results.ledger import ResultLedger
from services.risk_engine.engine import RiskEngine
from services.strategies.ml_baseline import LogisticDirectionModel, build_feature_matrix
from services.strategies.simulation import run_bootstrap_time_machine


@dataclass
class AppContainer:
    settings: Settings
    market_port: MarketDataPort
    contract_resolver: ContractResolver
    provider_registry: ProviderCapabilityRegistry
    tick_recorder: TickRecorder
    news_archive: NewsArchive
    agent_manager: AgentRunManager
    orchestrator: ResearchOrchestrator
    risk_engine: RiskEngine
    paper_broker: PaperBroker
    result_ledger: ResultLedger
    latest_agent_outputs: list[AgentOutput] = field(default_factory=list)
    latest_ensemble: EnsembleRun | None = None
    latest_packet: DecisionPacket | None = None
    latest_decision: LLMDecision | None = None
    latest_orchestration: OrchestrationRun | None = None
    latest_risk_decisions: list[RiskDecision] = field(default_factory=list)
    latest_features: FeatureVector | None = None
    latest_ml_calibration: dict | None = None
    latest_scan: dict | None = None
    db: object | None = None
    repo: object | None = None
    backfill_service: object | None = None
    options_collector: object | None = None
    shadow_observer: object | None = None
    supervisor: object | None = None
    _prev_options_total_oi: dict[str, float] = field(default_factory=dict)

    @classmethod
    def create(cls, settings: Settings | None = None) -> AppContainer:
        from packages.db.base import Database
        from packages.db.repository import AuditRepository
        from services.market_data.backfill import HistoricalBackfillService
        from services.operations.supervisor import OperationalSupervisor
        from services.research.lab import OptionsSnapshotCollector
        from services.research.phase8_prospective import ProspectiveShadowObserver

        cfg = settings or get_settings()
        db = Database(cfg)
        if cfg.app_env == "test" or cfg.database_url.startswith("sqlite"):
            db.create_all()
        repo = AuditRepository(db)
        port = build_market_data_adapter(cfg)
        resolver = ContractResolver(port)
        backfill = HistoricalBackfillService(db, port, resolver)
        opt_col = OptionsSnapshotCollector(db, port, enabled=cfg.options_collector_enabled, interval_seconds=cfg.options_collector_interval_seconds)
        shadow_obs = ProspectiveShadowObserver(db, backfill, enabled=cfg.shadow_observer_enabled, interval_seconds=cfg.shadow_observer_interval_seconds)
        supervisor = OperationalSupervisor(cfg)
        archive = NewsArchive()
        # Seed one verified public-domain fixture notice in fixture/synthetic mode only
        if cfg.market_data_mode in ("fixture", "synthetic"):
            doc, _ = archive.ingest_document(
                source_slug="eia_petroleum",
                source_grade=SourceGrade.OFFICIAL_PRIMARY,
                url="https://www.eia.gov/petroleum/supply/weekly/",
                title="EIA Weekly Petroleum Status Report (Fixture Reference)",
                summary="Sample official EIA inventory fixture for offline research.",
                published_at=datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc),
                fetched_at=datetime(2026, 12, 10, 9, 5, tzinfo=timezone.utc),
            )
            archive.build_event_from_docs([doc], event_occurred_at=datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc))

        broker = PaperBroker(cfg)
        repo.hydrate_news_archive(archive)
        restored = repo.load_latest_state()
        for o in reversed(restored.get("orders") or []):
            broker._orders[o.client_order_id] = o

        return cls(
            settings=cfg,
            market_port=port,
            contract_resolver=resolver,
            provider_registry=ProviderCapabilityRegistry(port),
            tick_recorder=TickRecorder(cfg),
            news_archive=archive,
            agent_manager=AgentRunManager(),
            orchestrator=ResearchOrchestrator(cfg),
            risk_engine=RiskEngine(cfg),
            paper_broker=broker,
            result_ledger=ResultLedger(fees_configured=cfg.fees_configured),
            latest_scan=restored.get("scan"),
            latest_packet=restored.get("packet"),
            latest_decision=restored.get("decision"),
            db=db,
            repo=repo,
            backfill_service=backfill,
            options_collector=opt_col,
            shadow_observer=shadow_obs,
            supervisor=supervisor,
        )

    async def poll_news(self) -> int:
        if not self.settings.news_collection_enabled or self.settings.app_env == "test":
            return 0
        added = await poll_official_feeds(self.settings, self.news_archive)
        if self.db is not None:
            from sqlalchemy import select
            from packages.db.models import NewsDocumentRow, NewsEventRow, SourceHealthRow

            with self.db.session() as s:
                seen_doc_keys: set[tuple[str, str]] = set()
                for doc in list(self.news_archive._docs_by_url.values()):
                    pair = (doc.source_slug, doc.article_hash)
                    if pair in seen_doc_keys:
                        continue
                    seen_doc_keys.add(pair)
                    existing_doc = s.execute(
                        select(NewsDocumentRow)
                        .where(NewsDocumentRow.source_slug == doc.source_slug, NewsDocumentRow.article_hash == doc.article_hash)
                        .limit(1)
                    ).scalar_one_or_none()
                    if existing_doc is None and s.get(NewsDocumentRow, doc.document_id) is None:
                        s.add(
                            NewsDocumentRow(
                                document_id=doc.document_id,
                                source_slug=doc.source_slug,
                                source_grade=doc.source_grade.value if hasattr(doc.source_grade, "value") else str(doc.source_grade),
                                url=doc.url,
                                canonical_url=doc.canonical_url,
                                title=doc.title[:500],
                                summary=doc.summary,
                                language=doc.language,
                                published_at=doc.published_at,
                                fetched_at=doc.fetched_at,
                                article_hash=doc.article_hash,
                                ingested_at=timeutil.now_utc(),
                            )
                        )
                for ev_id, ev in list(self.news_archive._events.items()):
                    if s.get(NewsEventRow, ev_id) is None:
                        s.add(
                            NewsEventRow(
                                event_id=ev.event_id,
                                category=ev.category.value,
                                headline=ev.headline[:500],
                                event_occurred_at=ev.event_occurred_at,
                                first_report_at=ev.first_report_at,
                                published_at=ev.published_at,
                                updated_at=ev.updated_at,
                                ingested_at=ev.ingested_at,
                                regions=ev.regions,
                                entities=ev.entities,
                                commodities=ev.commodities,
                                severity=ev.severity.value if ev.severity else None,
                                confidence=ev.confidence,
                                verification_status=ev.verification_status.value,
                                source_grade=ev.source_grade.value if ev.source_grade else None,
                                independent_source_count=ev.independent_source_count,
                                official_confirmation=ev.official_confirmation,
                            )
                        )
                for slug, hinfo in getattr(self.news_archive, "_source_health", {}).items():
                    row = s.get(SourceHealthRow, slug)
                    now_utc = timeutil.now_utc()
                    if row is None:
                        row = SourceHealthRow(source_slug=slug)
                        s.add(row)
                    row.status = hinfo["status"]
                    row.checked_at = hinfo.get("checked_at") or now_utc
                    if hinfo["status"] == "HEALTHY":
                        row.last_success_at = now_utc
                        row.last_error = None
                        row.consecutive_failures = 0
                        row.documents_last_24h = (row.documents_last_24h or 0) + int(hinfo.get("added", 0))
                    elif hinfo["status"] == "FAILED":
                        row.last_error_at = now_utc
                        row.last_error = hinfo.get("error")
                        row.consecutive_failures = (row.consecutive_failures or 0) + 1
        return added

    async def run_research_cycle(self, symbol: str = "CRUDEOIL") -> dict:
        """Execute one end-to-end research -> agents -> orchestrator -> risk cycle."""
        from packages.common.ids import new_id

        scan_id = new_id("run")
        started_at = timeutil.now_utc()
        market_snapshot_id = new_id("msnap")
        news_snapshot_id = new_id("nsnap")

        contract = await self.contract_resolver.resolve_active(symbol, as_of_date=timeutil.to_ist(timeutil.now_utc()).date())
        quote = await self.market_port.quote(symbol)
        series = await self.market_port.history_candles(symbol, "15m", limit=200)
        fv = compute_features(series.candles, symbol=symbol, depth=quote.depth, tick_size_inr=contract.tick_size_inr)
        self.latest_features = fv

        as_of_now = timeutil.now_utc()
        news_events = (
            self.repo.query_news_events(as_of=as_of_now, limit=10, relevant_only=True)
            if self.repo is not None
            else []
        )
        if not news_events:
            news_events = self.news_archive.retrieve_point_in_time(as_of=as_of_now, limit=10, relevant_only=True)
        numeric_features = {k: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None for k, v in fv.values.items()}

        import logging

        log = logging.getLogger(__name__)
        stage_statuses: dict[str, dict[str, str | None]] = {
            "market_feed": {"status": "SUCCESS", "error": None},
            "options_chain": {"status": "PENDING", "error": None},
            "ml_baseline": {"status": "PENDING", "error": None},
            "monte_carlo": {"status": "PENDING", "error": None},
            "historical_analogue": {"status": "PENDING", "error": None},
            "news_intelligence": {"status": "SUCCESS" if news_events else "UNAVAILABLE", "error": None},
            "agents": {"status": "PENDING", "error": None},
            "llm_orchestrator": {"status": "PENDING", "error": None},
            "risk_gate": {"status": "PENDING", "error": None},
        }

        # Enrich with live Options PCR, OI fallback, News Sentiment, ML Direction & Calibration, Monte Carlo, Analogue
        try:
            chain = await self.market_port.options_chain(symbol)
            if chain.pcr is not None:
                numeric_features["options_pcr"] = float(chain.pcr)
            total_oi = float((chain.total_call_oi or 0.0) + (chain.total_put_oi or 0.0))
            if numeric_features.get("oi_pct_change_5") is None and total_oi > 0:
                prev_oi = self._prev_options_total_oi.get(symbol)
                if prev_oi and prev_oi > 0:
                    numeric_features["oi_pct_change_5"] = round(((total_oi - prev_oi) / prev_oi) * 100.0, 4)
                self._prev_options_total_oi[symbol] = total_oi
            stage_statuses["options_chain"] = {"status": "SUCCESS" if chain.legs else "PARTIAL", "error": None if chain.legs else "empty_option_legs"}
        except Exception as exc:
            log.warning("Options chain enrichment failed for %s: %s", symbol, exc)
            stage_statuses["options_chain"] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}

        if news_events:
            bull_kws = ("attack", "strike", "houthi", "disruption", "outage", "sanction", "embargo", "opec cut", "production cut", "draw", "rebound", "rally", "shortage", "hormuz", "red sea", "blockade", "hurricane")
            bear_kws = ("glut", "build", "surplus", "ceasefire", "truce", "output hike", "opec increase", "demand slump", "recession", "selloff", "fall", "drop")
            geo_cats = {"conflict", "shipping_chokepoint", "sanctions", "supply_disruption", "weather"}
            fund_cats = {"opec_policy", "inventory", "refinery", "regulatory"}

            def _score_subset(ev_list):
                sc, cnt = 0.0, 0
                for ev in ev_list:
                    if ev.is_social_unverified:
                        continue
                    txt = ev.headline.lower()
                    b = sum(1 for k in bull_kws if k in txt)
                    s = sum(1 for k in bear_kws if k in txt)
                    if b != s:
                        sc += 1.0 if b > s else -1.0
                        cnt += 1
                return round(sc / max(cnt, 1), 3) if cnt else 0.0

            numeric_features["news_sentiment_score"] = _score_subset(news_events)
            numeric_features["geo_sentiment_score"] = _score_subset([e for e in news_events if e.category.value in geo_cats])
            numeric_features["oil_fund_sentiment_score"] = _score_subset([e for e in news_events if e.category.value in fund_cats])

        closed_bars = [c for c in series.candles if c.closed]
        if len(closed_bars) >= 30:
            try:
                from services.strategies.ml_baseline import evaluate_walk_forward
                X, y, _ = build_feature_matrix(closed_bars)
                if len(X) >= 12:
                    mdl = LogisticDirectionModel()
                    mdl.fit(X[:-1], y[:-1])
                    pred = mdl.predict_one(X[-1])
                    numeric_features["ml_prob_up"] = pred.prob_up
                self.latest_ml_calibration = evaluate_walk_forward(X, y)
                stage_statuses["ml_baseline"] = {"status": "SUCCESS", "error": None}
            except Exception as exc:
                log.warning("ML baseline failed for %s: %s", symbol, exc)
                stage_statuses["ml_baseline"] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
            try:
                last_px = closed_bars[-1].close
                sim = run_bootstrap_time_machine(
                    closed_bars,
                    entry_price=last_px,
                    target_price=last_px + 30.0,
                    stop_price=last_px - 10.0,
                    scenarios=200,
                    seed=7,
                )
                numeric_features["mc_target_first_rate"] = sim.target_first_rate
                numeric_features["mc_stop_first_rate"] = sim.stop_first_rate
                stage_statuses["monte_carlo"] = {"status": "SUCCESS", "error": None}
            except Exception as exc:
                log.warning("Monte Carlo simulation failed for %s: %s", symbol, exc)
                stage_statuses["monte_carlo"] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
            try:
                # Simple nearest-return analogue over past windows
                cur_r = (closed_bars[-1].close - closed_bars[-4].close) / closed_bars[-4].close
                fwds = []
                for idx in range(4, len(closed_bars) - 4):
                    r = (closed_bars[idx].close - closed_bars[idx - 3].close) / closed_bars[idx - 3].close
                    if abs(r - cur_r) < 0.005:
                        fwds.append((closed_bars[idx + 4].close - closed_bars[idx].close) / closed_bars[idx].close)
                if fwds:
                    numeric_features["analogue_fwd_ret"] = sum(fwds) / len(fwds)
                stage_statuses["historical_analogue"] = {"status": "SUCCESS" if fwds else "UNAVAILABLE", "error": None if fwds else "no_matching_analogues"}
            except Exception as exc:
                log.warning("Historical analogue failed for %s: %s", symbol, exc)
                stage_statuses["historical_analogue"] = {"status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
        else:
            for st_key in ("ml_baseline", "monte_carlo", "historical_analogue"):
                stage_statuses[st_key] = {"status": "UNAVAILABLE", "error": f"insufficient_bars:{len(closed_bars)}"}

        ctx = AgentRunContext(
            as_of=quote.exchange_timestamp,
            instrument=symbol,
            canonical_symbol=contract.canonical_symbol,
            security_id=contract.security_id,
            expiry=contract.expiry_date.isoformat(),
            lot_size=1,
            contract_size_barrels=contract.contract_size_barrels,
            tick_size=contract.tick_size_inr,
            market_snapshot_id=market_snapshot_id,
            market_data_status=quote.data_status,
            features=numeric_features,
            market_regime=fv.regime.value,
            news_event_ids=[e.event_id for e in news_events],
        )
        outputs, ensemble = self.agent_manager.run_all(ctx)
        self.latest_agent_outputs = outputs
        self.latest_ensemble = ensemble
        stage_statuses["agents"] = {"status": "SUCCESS" if ensemble.abstained_count == 0 else "PARTIAL", "error": None}

        packet = build_decision_packet(
            instrument=symbol,
            canonical_symbol=contract.canonical_symbol,
            security_id=contract.security_id,
            expiry=contract.expiry_date.isoformat(),
            market_snapshot_id=market_snapshot_id,
            news_snapshot_id=news_snapshot_id,
            market_data_status=quote.data_status,
            market_regime=fv.regime.value,
            outputs=outputs,
            ensemble=ensemble,
            news_events=news_events,
            key_features={k: numeric_features.get(k) for k in ("ema_9", "ema_20", "rsi_14", "atr_14", "vwap")},
        )
        self.latest_packet = packet

        decision, orch = await self.orchestrator.decide(packet)
        self.latest_decision = decision
        self.latest_orchestration = orch

        # Risk gate: only evaluate when AI proposes BUY or SELL; NO_TRADE => NOT_EVALUATED
        risk_dec = None
        risk_status = "NOT_EVALUATED"
        auto_order = None
        if decision.decision in (DecisionAction.BUY, DecisionAction.SELL):
            from services.research.backtester import default_mcx_cost_model, estimate_round_trip_cost_per_lot_inr

            ref_px = quote.data.ltp or 5840.0
            side = OrderSide.SELL if decision.decision.value == "SELL" else OrderSide.BUY
            est_cost = estimate_round_trip_cost_per_lot_inr(
                default_mcx_cost_model(),
                ref_px,
                contract.contract_size_barrels,
                contract.tick_size_inr,
            )
            stop_pts = 6.0 if contract.contract_size_barrels >= 100 else 10.0
            stop_px = (ref_px - stop_pts) if side == OrderSide.BUY else (ref_px + stop_pts)
            target_px = (ref_px + stop_pts * 3.0) if side == OrderSide.BUY else (ref_px - stop_pts * 3.0)
            open_pos_list = await self.paper_broker.get_positions()
            has_same_side_open = any(p.instrument == symbol and p.side == side and p.lots > 0 for p in open_pos_list)
            r_ctx = RiskContext(
                instrument=symbol,
                canonical_symbol=contract.canonical_symbol,
                security_id=contract.security_id,
                expiry=contract.expiry_date.isoformat(),
                side=side,
                data_status=quote.data_status.value,
                data_age_seconds=max(0.0, (quote.received_at - quote.exchange_timestamp).total_seconds()),
                is_authentic_market_data=quote.provenance.is_authentic_market_data,
                market_snapshot_id=market_snapshot_id,
                reference_price=ref_px,
                bid=quote.data.bid,
                ask=quote.data.ask,
                spread_ticks=quote.spread_ticks,
                proposed_stop=stop_px,
                proposed_target=target_px,
                open_positions=len(open_pos_list),
                kill_switch_active=self.settings.kill_switch_enabled,
            )
            risk_dec = self.risk_engine.evaluate(
                ctx=r_ctx,
                contract=contract,
                decision_id=decision.decision_id,
                estimated_round_trip_cost_per_lot_inr=est_cost,
            )
            risk_status = risk_dec.verdict.value
            self.latest_risk_decisions.insert(0, risk_dec)
            self.latest_risk_decisions = self.latest_risk_decisions[:100]

            if (
                self.settings.paper_auto_execute
                and self.settings.trading_mode == TradingMode.PAPER
                and not self.settings.live_trading_enabled
                and risk_dec.verdict == RiskVerdict.PASS
                and risk_dec.sizing.lots > 0
                and not has_same_side_open
            ):
                # Phase 10 options-only auto-execution:
                # Bullish (BUY) -> BUY ATM CALL (CE) [OPEN_LONG]
                # Bearish (SELL) -> BUY ATM PUT (PE) [OPEN_LONG] (never naked short)
                try:
                    from services.execution.options_engine import resolve_exact_option_contract

                    opt_type_str = "CE" if side == OrderSide.BUY else "PE"
                    if self.repo is not None and self.repo.has_open_option_position(symbol, opt_type_str):
                        log.info("Auto-order skipped: open %s %s option position already exists", symbol, opt_type_str)
                    else:
                        chain_auto = chain or await self.market_port.options_chain(symbol)
                        atm_strike = chain_auto.atm_strike if chain_auto else None
                        if atm_strike is not None and atm_strike > 0:
                            opt_contract = await resolve_exact_option_contract(
                                self.market_port,
                                root=symbol,
                                option_type=opt_type_str,
                                strike_inr=float(atm_strike),
                                expiry=chain_auto.expiry if chain_auto else None,
                            )
                            opt_sym = opt_contract.trading_symbol or opt_contract.canonical_symbol
                            opt_quote = await self.market_port.quote(opt_sym)
                            opt_ref = opt_quote.data.ltp
                            opt_bid = opt_quote.data.bid if opt_quote.data.bid is not None else opt_ref
                            opt_ask = opt_quote.data.ask if opt_quote.data.ask is not None else opt_ref
                            if opt_ref is not None and opt_ref > 0:
                                from packages.schemas.enums import PositionEffect

                                opt_stop = round(max(0.1, opt_ref * 0.75), 2)
                                opt_target = round(opt_ref * 1.50, 2)
                                req = OrderRequest(
                                    instrument=symbol,
                                    canonical_symbol=opt_contract.canonical_symbol,
                                    security_id=opt_contract.security_id,
                                    expiry=opt_contract.expiry_date.isoformat(),
                                    asset_class="option",
                                    option_type=opt_type_str,
                                    strike_inr=float(atm_strike),
                                    trading_symbol=opt_contract.trading_symbol,
                                    position_effect=PositionEffect.OPEN_LONG,
                                    units_per_lot=opt_contract.contract_size_barrels,
                                    total_units=risk_dec.sizing.lots * opt_contract.contract_size_barrels,
                                    tick_size_inr=opt_contract.tick_size_inr,
                                    side=OrderSide.BUY,
                                    lots=risk_dec.sizing.lots,
                                    limit_price=opt_ref,
                                    reference_price=opt_ref,
                                    stop_price=opt_stop,
                                    target_price=opt_target,
                                    idempotency_key=f"auto-{decision.decision_id}",
                                    origin=OrderOrigin.PAPER,
                                    risk_decision_id=risk_dec.risk_decision_id,
                                )
                                auto_rec = await self.paper_broker.place_order(
                                    req,
                                    market_bid=opt_bid,
                                    market_ask=opt_ask,
                                    contract_multiplier=opt_contract.contract_size_barrels,
                                    tick_size_inr=opt_contract.tick_size_inr,
                                )
                                auto_order = auto_rec.model_dump(mode="json")
                                if self.repo is not None:
                                    self.repo.save_order_execution(auto_rec, stop_price=opt_stop, target_price=opt_target)
                                if self.settings.whatsapp_notifications_enabled:
                                    try:
                                        from services.notifications.whatsapp import WhatsAppNotifier

                                        await WhatsAppNotifier(self.settings).notify_order(auto_order, is_auto=True)
                                    except Exception as wa_exc:
                                        log.debug("WhatsApp auto-order notify skipped: %s", wa_exc)
                            else:
                                log.warning("Auto-order skipped: no valid option quote for %s", opt_sym)
                        else:
                            log.warning("Auto-order skipped: no ATM strike available for %s", symbol)
                except Exception as exc:
                    log.warning("Auto-order options-only routing skipped for %s: %s", symbol, exc)

        _llm_reason = orch.fallback_reason or ""
        if orch.llm_status == "COMPLETED" or _llm_reason in ("llm_disabled_quant_passthrough",):
            _llm_stage = "SUCCESS"
        elif _llm_reason in ("llm_disabled_and_quant_neutral", "llm_disabled"):
            _llm_stage = "NEUTRAL"
        else:
            _llm_stage = orch.llm_status
        stage_statuses["llm_orchestrator"] = {"status": _llm_stage, "error": orch.fallback_reason}
        stage_statuses["risk_gate"] = {"status": "SUCCESS" if risk_dec else "UNAVAILABLE", "error": None if risk_dec else "not_evaluated_no_trade"}
        result_id = new_id("res")
        completed_at = timeutil.now_utc()
        scan_meta = {
            "run_id": scan_id,
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "execution_status": "COMPLETED",
            "market_snapshot_id": market_snapshot_id,
            "news_snapshot_id": news_snapshot_id,
            "agent_run_ids": ensemble.agent_run_ids,
            "llm_request_id": orch.llm_request_id,
            "llm_status": orch.llm_status,
            "risk_evaluation_id": risk_dec.risk_decision_id if risk_dec else None,
            "risk_status": risk_status,
            "decision_id": decision.decision_id,
            "result_id": result_id,
            "stage_statuses": stage_statuses,
        }
        self.latest_scan = scan_meta

        if self.repo is not None:
            self.repo.save_scan(scan_meta, started_at=started_at, finished_at=completed_at)
            self.repo.save_ensemble_and_agents(ensemble, outputs, orch, data_status=quote.data_status.value)
            self.repo.save_packet(packet)
            self.repo.save_decision(decision, packet_id=packet.packet_id)
            if risk_dec is not None:
                self.repo.save_risk_decision(risk_dec)
            if auto_order is not None:
                from packages.schemas.execution import OrderRecord
                self.repo.save_order(OrderRecord.model_validate(auto_order))

        return {
            "symbol": symbol,
            "scan": scan_meta,
            "ensemble": ensemble.model_dump(mode="json"),
            "decision": decision.model_dump(mode="json"),
            "orchestration": orch.model_dump(mode="json"),
            "risk": risk_dec.model_dump(mode="json") if risk_dec else None,
            "risk_status": risk_status,
            "auto_paper_order": auto_order,
        }

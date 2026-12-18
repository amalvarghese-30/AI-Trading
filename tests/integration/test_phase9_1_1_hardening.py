"""Phase 9.1.1 integration tests: adversarial EOD gates, worker budgets, shutdown safety, and worker-process restarts."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from apps.api.state import AppContainer
from apps.worker.main import run_worker
from packages.common.settings import Settings
from packages.db.models import (
    DecisionPacketRow,
    EnsembleRunRow,
    LLMDecisionRow,
    ModelEvaluationRow,
    NewsEventRow,
    OptionsChainSnapshotRow,
    OrderRow,
    ResearchJobRow,
    RiskDecisionRow,
    ShadowDecisionRow,
    WorkerHeartbeatRow,
)
from packages.schemas.enums import TradingMode
from services.operations.supervisor import generate_eod_synthesis_report


def _test_settings(tmp_path: Path, **overrides) -> Settings:
    db_path = tmp_path / "phase9_1_1.db"
    base = dict(
        _env_file=None,
        app_env="test",
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        market_data_mode="fixture",
        database_url=f"sqlite+pysqlite:///{db_path}",
        session_secret="phase9-1-1-test-secret",
        owner_password="owner-test-password",
        researcher_password="researcher-test-password",
        viewer_password="viewer-test-password",
        news_collection_enabled=False,
        llm_enabled=False,
        risk_capital_inr=100_000.0,
        risk_max_risk_per_trade_inr=1_000.0,
        risk_max_daily_loss_inr=1_000.0,
        risk_max_weekly_loss_inr=3_000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=2,
        risk_max_gross_exposure_inr=200_000.0,
        risk_min_reward_risk_ratio=3.0,
        risk_max_spread_ticks=5.0,
    )
    base.update(overrides)
    return Settings(**base)


def _seed_directional_eod_baseline(db, t0: datetime, *, instrument: str = "CRUDEOIL") -> dict[str, str]:
    """Seed a clean directional BUY ensemble + packet + decision + options + news at t0."""
    ens_id = f"ens_{instrument}"
    pkt_id = f"dpkt_{instrument}"
    dec_id = f"dec_{instrument}"
    opt_id = f"opt_{instrument}"
    evt_id = f"evt_{instrument}"
    with db.session() as s:
        s.add(
            EnsembleRunRow(
                ensemble_id=ens_id,
                instrument=instrument,
                horizon="INTRADAY_30M",
                as_of=t0,
                aggregation="weighted_consensus",
                net_score=0.75,
                direction="BUY",
                agreement_ratio=1.0,
                dispersion=0.0,
                effective_participants=2.0,
                veto_triggered=False,
                data_status="LIVE",
                members=["trend_follower", "breakout"],
                payload={
                    "schema_version": "1.0.0",
                    "ensemble": {"ensemble_id": ens_id, "consensus_direction": "BULLISH", "consensus_score": 0.75},
                    "agent_outputs": [
                        {"agent_id": "trend_follower", "status": "OK", "signal": {"direction": "BULLISH", "confidence": 0.8}},
                        {"agent_id": "breakout", "status": "OK", "signal": {"direction": "BULLISH", "confidence": 0.7}},
                    ],
                },
            )
        )
        s.add(
            DecisionPacketRow(
                packet_id=pkt_id,
                decision_task="Evaluate setup",
                instrument=instrument,
                canonical_symbol=f"{instrument}@2026-12-18",
                security_id="576264",
                expiry="2026-12-18",
                market_snapshot_id="msnap_1",
                market_data_status="LIVE",
                market_regime="TRENDING_UP",
                horizon="INTRADAY_30M",
                ensemble_id=ens_id,
                payload={"packet_id": pkt_id},
                created_at=t0,
            )
        )
        s.add(
            LLMDecisionRow(
                decision_id=dec_id,
                packet_id=pkt_id,
                decision="BUY",
                instrument=instrument,
                contract_id=f"{instrument}@2026-12-18",
                horizon_minutes=30,
                confidence_type="NOT_AVAILABLE",
                thesis_summary="Directional test",
                requires_risk_validation=True,
                payload={"decision_id": dec_id},
                created_at=t0,
            )
        )
        s.add(
            OptionsChainSnapshotRow(
                snapshot_id=opt_id,
                root=instrument,
                expiry="2026-12-18",
                underlying_ltp=7500.0,
                atm_strike=7500.0,
                pcr=1.05,
                data_status="LIVE",
                captured_at=t0,
            )
        )
        s.add(
            NewsEventRow(
                event_id=evt_id,
                category="inventory",
                headline="EIA Crude Stocks Draw",
                published_at=t0,
                first_report_at=t0,
                ingested_at=t0,
                commodities=[instrument],
                severity="HIGH",
                verification_status="OFFICIALLY_CONFIRMED",
                source_grade="OFFICIAL_PRIMARY",
                independent_source_count=1,
                official_confirmation=True,
            )
        )
    return {"ens_id": ens_id, "pkt_id": pkt_id, "dec_id": dec_id, "opt_id": opt_id, "evt_id": evt_id}


def _add_ml_eval(db, eval_id: str, t0: datetime, status: str, *, dataset_label: str = "CRUDEOIL_15m") -> None:
    with db.session() as s:
        s.add(
            ModelEvaluationRow(
                id=eval_id,
                model_id="mdl_logreg_1",
                dataset_label=dataset_label,
                evaluation_type="walk_forward",
                sample_size=1200,
                metrics={"model_status": status, "accuracy": 0.54},
                computed_at=t0,
            )
        )


def _add_risk(
    db,
    risk_id: str,
    dec_id: str,
    t0: datetime,
    verdict: str,
    *,
    instrument: str = "CRUDEOIL",
    authentic: bool = True,
    is_sim: bool = False,
) -> None:
    with db.session() as s:
        s.add(
            RiskDecisionRow(
                risk_decision_id=risk_id,
                verdict=verdict,
                instrument=instrument,
                side="BUY",
                decision_id=dec_id,
                reason=f"verdict={verdict}",
                lots=1 if verdict == "PASS" else 0,
                policy_version="mcx-risk-v1",
                engine_version="1.0.0",
                authentic_market_data=authentic,
                is_simulation=is_sim,
                evaluated_at=t0,
            )
        )


def test_eod_1_to_6_adversarial_risk_and_ml_gates(tmp_path: Path) -> None:
    """EOD synthesis fails closed for missing/BLOCK/REVIEW_REQUIRED/non-authentic/sim risk and NO_DEMONSTRATED_EDGE/missing ML."""
    t0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)

    # 1. Missing risk row => NO_TRADE
    cfg1 = _test_settings(tmp_path / "c1")
    c1 = AppContainer.create(cfg1)
    ids1 = _seed_directional_eod_baseline(c1.db, t0)
    _add_ml_eval(c1.db, "eval_1", t0, "EDGE_DEMONSTRATED")
    rep1 = generate_eod_synthesis_report(c1.db, cfg1, "CRUDEOIL", as_of=t0)
    assert rep1["decision"] == "NO_TRADE"
    assert "risk_decision" in rep1["missing_evidence"]
    assert rep1["risk_assessment"]["risk_status_category"] == "NOT_EVALUATED"
    assert rep1["execution_allowed"] is False

    # 2. REVIEW_REQUIRED risk => NO_TRADE
    cfg2 = _test_settings(tmp_path / "c2")
    c2 = AppContainer.create(cfg2)
    ids2 = _seed_directional_eod_baseline(c2.db, t0)
    _add_ml_eval(c2.db, "eval_2", t0, "EDGE_DEMONSTRATED")
    _add_risk(c2.db, "r_rev", ids2["dec_id"], t0, "REVIEW_REQUIRED")
    rep2 = generate_eod_synthesis_report(c2.db, cfg2, "CRUDEOIL", as_of=t0)
    assert rep2["decision"] == "NO_TRADE"
    assert "risk_review_required" in rep2["blockers"]
    assert rep2["risk_assessment"]["risk_status_category"] == "REVIEW_REQUIRED"

    # 3. BLOCK risk => NO_TRADE
    cfg3 = _test_settings(tmp_path / "c3")
    c3 = AppContainer.create(cfg3)
    ids3 = _seed_directional_eod_baseline(c3.db, t0)
    _add_ml_eval(c3.db, "eval_3", t0, "EDGE_DEMONSTRATED")
    _add_risk(c3.db, "r_blk", ids3["dec_id"], t0, "BLOCK")
    rep3 = generate_eod_synthesis_report(c3.db, cfg3, "CRUDEOIL", as_of=t0)
    assert rep3["decision"] == "NO_TRADE"
    assert "risk_blocked" in rep3["blockers"]

    # 4. PASS risk + NO_DEMONSTRATED_EDGE => NO_TRADE
    cfg4 = _test_settings(tmp_path / "c4")
    c4 = AppContainer.create(cfg4)
    ids4 = _seed_directional_eod_baseline(c4.db, t0)
    _add_ml_eval(c4.db, "eval_4", t0, "NO_DEMONSTRATED_EDGE")
    _add_risk(c4.db, "r_pass4", ids4["dec_id"], t0, "PASS")
    rep4 = generate_eod_synthesis_report(c4.db, cfg4, "CRUDEOIL", as_of=t0)
    assert rep4["decision"] == "NO_TRADE"
    assert "ml_gate:NO_DEMONSTRATED_EDGE" in rep4["blockers"]

    # 5. PASS risk + missing ML => NO_TRADE
    cfg5 = _test_settings(tmp_path / "c5")
    c5 = AppContainer.create(cfg5)
    ids5 = _seed_directional_eod_baseline(c5.db, t0)
    _add_risk(c5.db, "r_pass5", ids5["dec_id"], t0, "PASS")
    rep5 = generate_eod_synthesis_report(c5.db, cfg5, "CRUDEOIL", as_of=t0)
    assert rep5["decision"] == "NO_TRADE"
    assert "ml_evaluation" in rep5["missing_evidence"]

    # 6. PASS risk + EDGE_DEMONSTRATED + non-authentic/simulation risk => NO_TRADE
    cfg6 = _test_settings(tmp_path / "c6")
    c6 = AppContainer.create(cfg6)
    ids6 = _seed_directional_eod_baseline(c6.db, t0)
    _add_ml_eval(c6.db, "eval_6", t0, "EDGE_DEMONSTRATED")
    _add_risk(c6.db, "r_sim6", ids6["dec_id"], t0, "PASS", authentic=False, is_sim=True)
    rep6 = generate_eod_synthesis_report(c6.db, cfg6, "CRUDEOIL", as_of=t0)
    assert rep6["decision"] == "NO_TRADE"
    assert "risk_non_authentic_market_data" in rep6["blockers"]
    assert "risk_simulation_only" in rep6["blockers"]

    with c6.db.session() as s:
        assert s.query(OrderRow).count() == 0


def test_eod_7_to_14_cutoff_isolation_mismatches_and_content_hash(tmp_path: Path) -> None:
    """Cutoff boundary, mismatched decision/instrument isolation, content-addressed SHA-256, and zero orders."""
    cfg = _test_settings(tmp_path)
    c = AppContainer.create(cfg)
    t0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    t_after = t0 + timedelta(minutes=1)
    ids = _seed_directional_eod_baseline(c.db, t0, instrument="CRUDEOIL")

    # Seed future rows after cutoff that must be excluded + mismatched decision_id risk + CRUDEOILM ML/options
    _add_ml_eval(c.db, "eval_wrong_inst", t0, "EDGE_DEMONSTRATED", dataset_label="CRUDEOILM_15m")
    _add_ml_eval(c.db, "eval_future", t_after, "EDGE_DEMONSTRATED", dataset_label="CRUDEOIL_15m")
    _add_risk(c.db, "r_wrong_dec", "dec_OTHER_DECISION", t0, "PASS", instrument="CRUDEOIL")
    with c.db.session() as s:
        s.add(
            OptionsChainSnapshotRow(
                snapshot_id="opt_wrong_inst",
                root="CRUDEOILM",
                expiry="2026-12-18",
                pcr=2.5,
                captured_at=t0,
            )
        )
        s.add(
            NewsEventRow(
                event_id="evt_after",
                category="inventory",
                headline="Future Event After Cutoff",
                published_at=t_after,
                first_report_at=t_after,
                ingested_at=t_after,
                commodities=["CRUDEOIL"],
                verification_status="OFFICIALLY_CONFIRMED",
                source_grade="OFFICIAL_PRIMARY",
            )
        )

    rep_a = generate_eod_synthesis_report(c.db, cfg, "CRUDEOIL", as_of=t0)
    assert rep_a["decision"] == "NO_TRADE"
    assert "ml_evaluation" in rep_a["missing_evidence"]
    assert "risk_decision" in rep_a["missing_evidence"]
    assert rep_a["options_evidence"]["snapshot_id"] == ids["opt_id"]
    assert all(n["event_id"] != "evt_after" for n in rep_a["news_refs"])
    assert rep_a["cutoff_validation"]["decision_packet"]["included"] is True
    assert len(rep_a["input_hash"]) == 64

    # Repeating with identical inputs produces identical digest
    rep_b = generate_eod_synthesis_report(c.db, cfg, "CRUDEOIL", as_of=t0)
    assert rep_b["input_hash"] == rep_a["input_hash"]

    # Mutating an evidence field without changing its row ID changes input_hash
    with c.db.session() as s:
        opt_row = s.get(OptionsChainSnapshotRow, ids["opt_id"])
        opt_row.pcr = 1.99
    rep_c = generate_eod_synthesis_report(c.db, cfg, "CRUDEOIL", as_of=t0)
    assert rep_c["input_hash"] != rep_a["input_hash"]

    with c.db.session() as s:
        assert s.query(OrderRow).count() == 0


def test_worker_budget_stalled_backfill_cooperative_thread_and_shutdown(tmp_path: Path, monkeypatch) -> None:
    """Stalled backfill respects batch budget; heartbeat stays live; shutdown with active job thread writes STOP_PENDING."""
    cfg = _test_settings(
        tmp_path,
        backfill_scheduler_enabled=True,
        news_collection_enabled=True,
        news_poll_interval_seconds=30,
    )
    container = AppContainer.create(cfg)

    with container.db.session() as s:
        s.add(
            ResearchJobRow(
                job_id="rjob_long",
                job_type="strategy_compare",
                instrument="CRUDEOIL",
                timeframe="15m",
                status="QUEUED",
                request_hash="h_long",
                params_json={},
            )
        )

    job_release = threading.Event()

    def _blocking_job(db, job, worker_id):
        job_release.wait(timeout=2.0)

    monkeypatch.setattr("apps.worker.main.execute_research_job", _blocking_job)

    async def _stalled_backfill(*, instrument: str, timeframe: str, days_back: int = 7):
        await asyncio.sleep(0.5)
        return {}

    news_count = 0

    async def _fast_news():
        nonlocal news_count
        news_count += 1
        return 0

    monkeypatch.setattr(container.backfill_service, "run_backfill", _stalled_backfill)
    monkeypatch.setattr(container, "poll_news", _fast_news)

    async def _drive():
        stop_ev = asyncio.Event()
        task = asyncio.create_task(
            run_worker(
                poll_seconds=0.03,
                container=container,
                stop_event=stop_ev,
                heartbeat_interval_s=0.05,
                snapshot_interval_s=0.05,
                per_call_timeout_s=0.1,
                backfill_batch_budget_s=0.12,
                shutdown_grace_s=0.05,
            )
        )
        await asyncio.sleep(0.28)
        stop_ev.set()
        res = await task
        return res

    exit_info = asyncio.run(_drive())
    job_release.set()

    assert news_count >= 1
    assert exit_info["clean_shutdown"] is False
    assert exit_info["final_status"] == "STOP_PENDING"
    with container.db.session() as s:
        hb = s.query(WorkerHeartbeatRow).order_by(WorkerHeartbeatRow.last_heartbeat_at.desc()).first()
        assert hb is not None
        assert hb.status == "STOP_PENDING"


def test_worker_restart_nonce_semantics_for_restartable_services(tmp_path: Path) -> None:
    """Worker applies restart_nonce once, triggers second restart on new nonce, and respects disable precedence."""
    cfg = _test_settings(
        tmp_path,
        tick_recorder_enabled=True,
        options_collector_enabled=True,
        shadow_observer_enabled=True,
    )
    container = AppContainer.create(cfg)
    sup = container.supervisor

    # Pre-seed a seen bucket in options_collector and last_attempt_at in shadow_observer
    container.options_collector._seen_buckets.add("CRUDEOIL:2026-12-18T00:00")
    container.shadow_observer._last_attempt_at = datetime.now(timezone.utc)

    sup.persist_control_override(container.db, "options_collector", True, action="RESTART", restart_nonce="rst_1")
    sup.persist_control_override(container.db, "shadow_observer", True, action="RESTART", restart_nonce="rst_2")
    sup.persist_control_override(container.db, "tick_recorder", False, action="STOP", restart_nonce=None)

    async def _drive():
        stop_ev = asyncio.Event()
        task = asyncio.create_task(
            run_worker(
                poll_seconds=0.05,
                container=container,
                stop_event=stop_ev,
                heartbeat_interval_s=0.05,
                snapshot_interval_s=0.05,
                per_call_timeout_s=0.5,
            )
        )
        await asyncio.sleep(0.25)
        # Issue a second distinct nonce for options_collector
        sup.persist_control_override(container.db, "options_collector", True, action="RESTART", restart_nonce="rst_3")
        await asyncio.sleep(0.20)
        stop_ev.set()
        await task

    asyncio.run(_drive())

    assert "CRUDEOIL:2026-12-18T00:00" not in container.options_collector._seen_buckets
    assert sup._services["options_collector"].restart_count == 2
    assert sup._services["shadow_observer"].restart_count == 1
    assert container.tick_recorder.enabled is False
    assert sup._services["tick_recorder"].enabled is False
    assert cfg.live_trading_enabled is False
    with container.db.session() as s:
        assert s.query(OrderRow).count() == 0

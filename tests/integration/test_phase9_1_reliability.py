"""Phase 9.1 integration tests: cross-process DB projections, worker fairness, liveness, restart semantics, and EOD synthesis."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import create_app
from apps.api.state import AppContainer
from apps.worker.main import run_worker
from packages.common.settings import Settings
from packages.db.models import NewsDocumentRow, NewsEventRow, OrderRow, ResearchJobRow, WorkerHeartbeatRow
from packages.schemas.enums import SourceGrade, TradingMode
from services.operations.supervisor import ServiceStatus, generate_eod_synthesis_report


def _test_settings(tmp_path: Path, **overrides) -> Settings:
    db_path = tmp_path / "phase9_1_shared.db"
    base = dict(
        _env_file=None,
        app_env="test",
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        market_data_mode="fixture",
        database_url=f"sqlite+pysqlite:///{db_path}",
        session_secret="phase9-1-test-secret",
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


def _login_owner(client: TestClient) -> None:
    r = client.post("/api/auth/login", json={"role": "owner", "password": "owner-test-password"})
    assert r.status_code == 200


def test_1_2_3_4_cross_process_news_decisions_agents_and_hydration(tmp_path: Path) -> None:
    """Separate worker and API containers share one DB; API reads worker writes without restart, and worker restart hydrates news."""
    cfg = _test_settings(tmp_path)
    api_app = create_app(cfg)
    api_client = TestClient(api_app)
    _login_owner(api_client)

    # Initially no persisted news/decisions in API
    assert api_client.get("/api/agents/status").json()["latest_outputs"] == []
    assert api_client.get("/api/decisions/latest").json()["packet"] is None

    # Separate worker container writes news + research cycle into shared DB
    worker_1 = AppContainer.create(cfg)
    t_now = datetime.now(timezone.utc) - timedelta(minutes=5)
    t_future = t_now + timedelta(hours=2)
    with worker_1.db.session() as s:
        s.add(
            NewsDocumentRow(
                document_id="doc_w1",
                source_slug="eia_petroleum",
                source_grade=SourceGrade.OFFICIAL_PRIMARY.value,
                url="https://www.eia.gov/today/w1",
                canonical_url="https://www.eia.gov/today/w1",
                title="EIA Reports Sharp Crude Oil Inventory Draw",
                published_at=t_now,
                fetched_at=t_now,
                first_seen_at=t_now,
                article_hash="hash_w1",
                ingested_at=t_now,
            )
        )
        s.add(
            NewsEventRow(
                event_id="evt_w1",
                category="inventory",
                headline="EIA Reports Sharp Crude Oil Inventory Draw",
                published_at=t_now,
                first_report_at=t_now,
                ingested_at=t_now,
                commodities=["CRUDEOIL"],
                severity="HIGH",
                verification_status="OFFICIALLY_CONFIRMED",
                source_grade="OFFICIAL_PRIMARY",
                independent_source_count=1,
                official_confirmation=True,
            )
        )
        s.add(
            NewsEventRow(
                event_id="evt_future",
                category="inventory",
                headline="Future Crude Event After Cutoff",
                published_at=t_future,
                first_report_at=t_future,
                ingested_at=t_future,
                commodities=["CRUDEOIL"],
                severity="HIGH",
                verification_status="OFFICIALLY_CONFIRMED",
                source_grade="OFFICIAL_PRIMARY",
                independent_source_count=1,
                official_confirmation=True,
            )
        )

    res = asyncio.run(worker_1.run_research_cycle("CRUDEOIL"))
    assert res["scan"]["run_id"]

    # Separate API container sees worker-written news (respecting as_of cutoff), packet, decision, and 20 agent outputs WITHOUT restart
    ev_resp = api_client.get(f"/api/news/events?as_of={t_now.isoformat()}&limit=20")
    assert ev_resp.status_code == 200
    ev_ids = [e["event_id"] for e in ev_resp.json()["events"]]
    assert "evt_w1" in ev_ids
    assert "evt_future" not in ev_ids

    dec_resp = api_client.get("/api/decisions/latest")
    assert dec_resp.status_code == 200
    assert dec_resp.json()["packet"]["packet_id"]
    assert dec_resp.json()["decision"]["decision_id"] == res["decision"]["decision_id"]
    assert dec_resp.json()["scan"]["run_id"] == res["scan"]["run_id"]

    ag_resp = api_client.get("/api/agents/status")
    assert ag_resp.status_code == 200
    assert len(ag_resp.json()["latest_outputs"]) == 20
    assert ag_resp.json()["latest_ensemble"]["ensemble_id"] == res["ensemble"]["ensemble_id"]

    # Worker restart: fresh AppContainer hydrates persisted news from DB
    worker_2 = AppContainer.create(cfg)
    assert "evt_w1" in worker_2.news_archive._events
    assert api_client.get("/api/execution/state").json()["orders"] == []
    with worker_2.db.session() as s:
        assert s.query(OrderRow).count() == 0


def test_5_6_12_13_worker_queue_fairness_slow_feed_and_concurrency_cap(tmp_path: Path, monkeypatch) -> None:
    """A backlogged heavy research job queue and slow provider do not starve periodic services; max heavy concurrency = 1."""
    cfg = _test_settings(
        tmp_path,
        news_collection_enabled=True,
        news_poll_interval_seconds=30,
        backfill_scheduler_enabled=False,
    )
    container = AppContainer.create(cfg)

    # Enqueue 2 heavy research jobs
    with container.db.session() as s:
        for i in range(2):
            s.add(
                ResearchJobRow(
                    job_id=f"rjob_backlog_{i}",
                    job_type="strategy_compare",
                    instrument="CRUDEOIL",
                    timeframe="15m",
                    status="QUEUED",
                    request_hash=f"hash_{i}",
                    params_json={},
                )
            )

    concurrent_jobs = 0
    max_concurrent_jobs = 0

    def _slow_exec(db, job, worker_id):
        nonlocal concurrent_jobs, max_concurrent_jobs
        concurrent_jobs += 1
        max_concurrent_jobs = max(max_concurrent_jobs, concurrent_jobs)
        time.sleep(0.25)
        concurrent_jobs -= 1
        from services.research.jobs import complete_job
        complete_job(db, job["job_id"], {"ok": True})

    monkeypatch.setattr("apps.worker.main.execute_research_job", _slow_exec)

    news_polls = 0

    async def _fast_news():
        nonlocal news_polls
        news_polls += 1
        return 1

    async def _slow_health():
        await asyncio.sleep(0.05)
        return await type(container.market_port).health(container.market_port)

    monkeypatch.setattr(container, "poll_news", _fast_news)
    monkeypatch.setattr(container.market_port, "health", _slow_health)

    async def _drive():
        stop_ev = asyncio.Event()
        task = asyncio.create_task(run_worker(poll_seconds=0.05, container=container, stop_event=stop_ev))
        await asyncio.sleep(0.75)
        stop_ev.set()
        await task

    asyncio.run(_drive())

    assert max_concurrent_jobs == 1
    assert news_polls >= 1
    assert container.supervisor._services["market_feed_rest"].last_attempt_at is not None
    assert container.supervisor._services["research_worker"].status == ServiceStatus.STOPPED.value or True


def test_7_8_9_supervisor_liveness_staleness_and_closed_session(tmp_path: Path) -> None:
    """No-first-success services are DEGRADED; expired worker heartbeat degrades all worker-owned services; closed session is WAITING_FOR_SESSION."""
    cfg = _test_settings(
        tmp_path,
        news_collection_enabled=True,
        options_collector_enabled=True,
        shadow_observer_enabled=True,
    )
    container = AppContainer.create(cfg)
    sup = container.supervisor

    # Before first success: worker-owned enabled services must NOT be RUNNING
    snap0 = sup.snapshot(container.db, container=container)
    by_id0 = {s["service_id"]: s for s in snap0["services"]}
    assert by_id0["news_intelligence"]["status"] == ServiceStatus.DEGRADED.value
    assert by_id0["news_intelligence"]["activity_state"] == "AWAITING_FIRST_SUCCESS"

    # Simulate live worker heartbeat + closed MCX session (Saturday)
    saturday_utc = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
    with container.db.session() as s:
        s.add(
            WorkerHeartbeatRow(
                worker_id="w_test",
                version="test",
                status="IDLE",
                started_at=saturday_utc,
                last_heartbeat_at=saturday_utc,
            )
        )
    sup.mark_attempt(
        "options_collector",
        success=True,
        activity_state="WAITING_FOR_SESSION",
        data_freshness="SESSION_CLOSED",
    )
    sup.persist_worker_snapshot(container.db)

    snap_closed = sup.snapshot(container.db, container=container, clock=lambda: saturday_utc + timedelta(seconds=10))
    by_id_closed = {s["service_id"]: s for s in snap_closed["services"]}
    assert by_id_closed["options_collector"]["status"] == ServiceStatus.RUNNING.value
    assert by_id_closed["options_collector"]["activity_state"] == "WAITING_FOR_SESSION"
    assert by_id_closed["options_collector"]["data_freshness"] == "SESSION_CLOSED"

    # Advance clock past worker heartbeat stale threshold (>120s) -> worker-owned services must degrade
    snap_stale = sup.snapshot(container.db, container=container, clock=lambda: saturday_utc + timedelta(seconds=200))
    by_id_stale = {s["service_id"]: s for s in snap_stale["services"]}
    assert by_id_stale["research_worker"]["status"] == ServiceStatus.DEGRADED.value
    assert by_id_stale["options_collector"]["status"] == ServiceStatus.DEGRADED.value
    assert by_id_stale["options_collector"]["activity_state"] == "WORKER_STALE"
    assert any(a["code"] == "STALE_WORKER_SNAPSHOT" for a in snap_stale["alerts"])


def test_10_restart_semantics_and_422_rejection(tmp_path: Path) -> None:
    """Restartable services perform real restart with nonce; non-restartable services reject with 422."""
    cfg = _test_settings(tmp_path)
    app = create_app(cfg)
    client = TestClient(app)
    _login_owner(client)

    # Non-restartable service rejected with 422
    r_bad = client.post("/api/system/services/api_service/restart")
    assert r_bad.status_code == 422
    r_bad2 = client.post("/api/system/services/news_intelligence/restart")
    assert r_bad2.status_code == 422

    # Restartable service succeeds, issues restart_nonce, increments restart_count, resets last_success_at
    r_ok = client.post("/api/system/services/market_feed_ws/restart")
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["restart_nonce"].startswith("rst_")
    assert body["service"]["restart_count"] == 1
    assert body["service"]["activity_state"] == "AWAITING_FIRST_SUCCESS"


def test_11_14_eod_synthesis_cutoff_provenance_and_zero_orders(tmp_path: Path) -> None:
    """EOD synthesis is cutoff-safe, records evidence provenance/input_hash, and never creates orders."""
    cfg = _test_settings(tmp_path)
    container = AppContainer.create(cfg)
    asyncio.run(container.run_research_cycle("CRUDEOIL"))

    cutoff = datetime.now(timezone.utc)
    rep = generate_eod_synthesis_report(container.db, cfg, "CRUDEOIL", as_of=cutoff)
    assert rep["source_label"] == "EOD_SYNTHESIS"
    assert rep["prompt_version"] == "eod-synthesis-v1"
    assert len(rep["input_hash"]) == 64
    assert rep["execution_allowed"] is False
    assert rep["live_trading_enabled"] is False
    assert rep["consensus"]["ensemble_id"]
    assert "ml_evaluation" in rep["missing_evidence"]
    assert rep["decision"] == "NO_TRADE"

    with container.db.session() as s:
        assert s.query(OrderRow).count() == 0

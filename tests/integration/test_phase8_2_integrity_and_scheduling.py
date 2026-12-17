"""Phase 8.2 regression tests: latest-candle retrieval, contract isolation, outcome reconciliation & observer scheduling."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import MarketCandle, OrderRow, ShadowDecisionRow
from packages.schemas.market import Candle
from services.market_data.backfill import HistoricalBackfillService
from services.research.phase7_validation import reconcile_shadow_outcomes
from services.research.phase8_prospective import (
    ProspectiveShadowObserver,
    _resolve_verified_security_id,
    record_idempotent_shadow_decision,
    shadow_readiness_summary,
)


def _settings(tmp_path, **overrides) -> Settings:
    defaults = dict(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'p82.db'}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        shadow_observer_interval_seconds=900,
        risk_capital_inr=50000.0,
        risk_max_risk_per_trade_inr=1000.0,
        risk_max_daily_loss_inr=1000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=1,
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _seed_candles(
    db: Database,
    *,
    canonical_symbol: str,
    security_id: str,
    start: datetime,
    count: int,
    base_price: float = 6000.0,
    timeframe: str = "15m",
    closed: bool = True,
    last_unclosed: bool = False,
) -> list[Candle]:
    out: list[Candle] = []
    with db.session() as s:
        for i in range(count):
            ts = start + timedelta(minutes=15 * i)
            px = base_price + float(i) * 1.5
            is_closed = False if (last_unclosed and i == count - 1) else closed
            s.add(
                MarketCandle(
                    id=f"c_{security_id}_{timeframe}_{i}_{int(ts.timestamp())}",
                    symbol="CRUDEOIL",
                    canonical_symbol=canonical_symbol,
                    security_id=security_id,
                    timeframe=timeframe,
                    open_time=ts,
                    close_time=ts + timedelta(minutes=15),
                    open=px,
                    high=px + 4.0,
                    low=px - 3.0,
                    close=px + 1.0,
                    volume=100 + i,
                    closed=is_closed,
                    locally_built=False,
                    data_status="HISTORICAL",
                    data_mode="live",
                    provider="test_fixture",
                )
            )
            if is_closed:
                out.append(
                    Candle(
                        time_ms=int(ts.timestamp() * 1000),
                        timestamp=ts,
                        open=px,
                        high=px + 4.0,
                        low=px - 3.0,
                        close=px + 1.0,
                        volume=100 + i,
                        closed=True,
                        security_id=security_id,
                        canonical_symbol=canonical_symbol,
                    )
                )
    return out


# --------------------------------------------------------- Latest history retrieval
def test_load_latest_candles_returns_latest_closed_window_in_chronological_order(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)

    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=240, base_price=6000.0)

    latest_120 = backfill.load_latest_candles(instrument="CRUDEOIL", timeframe="15m", limit=120, security_id="576264")
    assert len(latest_120) == 120
    # Window must span indices 120..239 in ascending chronological order
    assert latest_120[0].timestamp == t0 + timedelta(minutes=15 * 120)
    assert latest_120[-1].timestamp == t0 + timedelta(minutes=15 * 239)
    assert all(latest_120[i].timestamp < latest_120[i + 1].timestamp for i in range(len(latest_120) - 1))

    # Legacy load_candles() ascending behavior must remain unchanged
    oldest_120 = backfill.load_candles(instrument="CRUDEOIL", timeframe="15m", limit=120)
    assert len(oldest_120) == 120
    assert oldest_120[0].timestamp == t0
    assert oldest_120[-1].timestamp == t0 + timedelta(minutes=15 * 119)


def test_latest_candle_query_excludes_unclosed_bar(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)

    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_candles(
        db,
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        start=t0,
        count=210,
        last_unclosed=True,
    )
    latest_120 = backfill.load_latest_candles(instrument="CRUDEOIL", timeframe="15m", limit=120, security_id="576264")
    assert len(latest_120) == 120
    # Index 209 is unclosed, so newest closed candle must be index 208
    assert latest_120[-1].timestamp == t0 + timedelta(minutes=15 * 208)
    assert all(c.closed for c in latest_120)


def test_observer_uses_newest_closed_candle_when_history_exceeds_limit(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)

    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_candles(
        db,
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        start=t0,
        count=241,
        last_unclosed=True,
    )
    expected_newest_closed = t0 + timedelta(minutes=15 * 239)

    obs = ProspectiveShadowObserver(db, backfill, enabled=True, interval_seconds=900)
    r1 = obs.observe_once("CRUDEOIL", "15m", force=True)
    assert r1["deduplicated"] is False
    assert r1["feature_cutoff_at"] == expected_newest_closed.isoformat()

    r2 = obs.observe_once("CRUDEOIL", "15m", force=True)
    assert r2["deduplicated"] is True


# --------------------------------------------------------- Contract isolation
def test_observer_selects_and_records_exact_verified_contract(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=50, base_price=6000.0)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0, count=50, base_price=6500.0)

    obs = ProspectiveShadowObserver(db, backfill, enabled=True, interval_seconds=900)
    res_a = obs.observe_once("CRUDEOIL", "15m", security_id="576264", force=True)
    assert res_a["security_id"] == "576264"
    assert res_a["canonical_symbol"] == "CRUDEOIL@2026-12-18"
    assert obs.status()["selected_security_id"] == "576264"

    res_b = obs.observe_once("CRUDEOIL", "15m", security_id="576999", force=True)
    assert res_b["security_id"] == "576999"
    assert res_b["canonical_symbol"] == "CRUDEOIL@2027-01-19"
    assert obs.status()["selected_security_id"] == "576999"

    with db.session() as ses:
        rows = ses.query(ShadowDecisionRow).all()
        assert {r.security_id for r in rows} == {"576264", "576999"}


def test_observer_never_mixes_candles_across_expiries(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=50, base_price=6000.0)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0 + timedelta(minutes=5), count=50, base_price=6800.0)

    win_a = backfill.load_latest_candles(instrument="CRUDEOIL", timeframe="15m", limit=120, security_id="576264")
    win_b = backfill.load_latest_candles(instrument="CRUDEOIL", timeframe="15m", limit=120, security_id="576999")
    assert len(win_a) == 50 and all(c.security_id == "576264" and c.close < 6200.0 for c in win_a)
    assert len(win_b) == 50 and all(c.security_id == "576999" and c.close > 6700.0 for c in win_b)


def test_ambiguous_contract_resolution_fails_closed(tmp_path):
    import pytest

    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=40)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0, count=40)

    with pytest.raises(ValueError, match="CONTRACT_AMBIGUOUS"):
        _resolve_verified_security_id(db, "CRUDEOIL", "15m", None)

    obs = ProspectiveShadowObserver(db, backfill, enabled=True, interval_seconds=900)
    res = obs.observe_once("CRUDEOIL", "15m", force=True)
    assert res["status"] == "CONTRACT_AMBIGUOUS"


def test_shadow_reconciliation_filters_future_candles_by_security_id(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    ca = _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=10, base_price=6000.0)
    cb = _seed_candles(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0, count=10, base_price=7000.0)

    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=ca[0].close,
        feature_cutoff_at=ca[0].timestamp,
        horizon_bars=4,
    )
    # Pass B candles first in combined list to ensure A is not matched against B
    rec = reconcile_shadow_outcomes(db, cb + ca, horizon_bars=4)
    assert rec["reconciled_count"] == 1
    with db.session() as ses:
        row = ses.query(ShadowDecisionRow).one()
        assert row.exit_price == ca[4].close
        assert row.exit_price < 6100.0


def test_shadow_reconciliation_does_not_borrow_future_bars_from_another_expiry(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    ca = _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=2, base_price=6000.0)
    cb = _seed_candles(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0, count=10, base_price=7000.0)

    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=ca[0].close,
        feature_cutoff_at=ca[0].timestamp,
        horizon_bars=4,
    )
    rec = reconcile_shadow_outcomes(db, cb + ca, horizon_bars=4)
    assert rec["reconciled_count"] == 0
    with db.session() as ses:
        assert ses.query(ShadowDecisionRow).one().status == "OPEN"


def test_shadow_reconciliation_leaves_insufficient_contract_history_open(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    ca = _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=3, base_price=6000.0)
    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576264",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=ca[0].close,
        feature_cutoff_at=ca[0].timestamp,
        horizon_bars=4,
    )
    assert reconcile_shadow_outcomes(db, ca, horizon_bars=4)["reconciled_count"] == 0


def test_shadow_record_api_rejects_unverified_contract_id(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    client = TestClient(app)
    _seed_candles(
        app.state.container.db,
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        start=datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc),
        count=40,
    )
    bad = client.post("/api/research/shadow/record", json={"instrument": "CRUDEOIL", "timeframe": "15m", "security_id": "forged_999"})
    assert bad.status_code == 422


# --------------------------------------------------------- Scheduling
def test_shadow_observer_respects_configured_interval(tmp_path):
    s = _settings(tmp_path)
    app = create_app(s)
    client = TestClient(app)
    db = app.state.container.db
    backfill = app.state.container.backfill_service

    # Monday 2026-12-14 06:00 UTC = 11:30 IST (inside MCX session)
    now_box = [datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)]
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=now_box[0] - timedelta(hours=15), count=50)

    obs = ProspectiveShadowObserver(db, backfill, enabled=False, interval_seconds=900, clock=lambda: now_box[0])
    assert obs.enabled is False
    assert obs.observe_once("CRUDEOIL", "15m") is None

    obs.start()
    assert obs.enabled is True

    # First run after enablement executes immediately
    r1 = obs.observe_once("CRUDEOIL", "15m")
    assert r1["status"] in ("OPEN", "ABSTAINED")
    assert obs.status()["last_attempt_at"] is not None
    assert obs.status()["next_eligible_at"] is not None

    # Call at +60s (<900s) must be skipped without loading candles
    now_box[0] = now_box[0] + timedelta(seconds=60)
    r2 = obs.observe_once("CRUDEOIL", "15m")
    assert r2["status"] == "SKIPPED_INTERVAL"
    assert obs.status()["last_outcome"] == "SKIPPED_INTERVAL"

    # Call at +900s becomes eligible
    now_box[0] = now_box[0] + timedelta(seconds=840)
    r3 = obs.observe_once("CRUDEOIL", "15m")
    assert r3["status"] in ("OPEN", "ABSTAINED")

    # Verify API endpoints expose scheduling state
    st_ep = client.get("/api/research/shadow/observer/status")
    assert st_ep.status_code == 200 and "interval_seconds" in st_ep.json()
    ops_ep = client.get("/api/system/operations")
    assert ops_ep.status_code == 200 and "next_eligible_at" in ops_ep.json()["shadow_observer"]


def test_shadow_observer_interval_retry_policy_is_deterministic(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()

    class _FailingBackfill:
        calls = 0

        def load_latest_candles(self, **_kw):
            self.calls += 1
            raise RuntimeError("transient db blip")

    now_box = [datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)]
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=now_box[0] - timedelta(hours=5), count=5)
    fb = _FailingBackfill()
    obs = ProspectiveShadowObserver(db, fb, enabled=True, interval_seconds=900, clock=lambda: now_box[0])

    r1 = obs.observe_once("CRUDEOIL", "15m")
    assert r1["status"] == "ERROR"
    assert fb.calls == 1

    # 60s later must NOT create a tight retry loop
    now_box[0] = now_box[0] + timedelta(seconds=60)
    r2 = obs.observe_once("CRUDEOIL", "15m")
    assert r2["status"] == "SKIPPED_INTERVAL"
    assert fb.calls == 1


def test_shadow_observer_stop_prevents_future_observations(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)
    obs = ProspectiveShadowObserver(db, backfill, enabled=True, interval_seconds=900)
    obs.stop()
    assert obs.enabled is False
    assert obs.observe_once("CRUDEOIL", "15m") is None
    assert obs.status()["last_outcome"] == "STOPPED"


def test_shadow_observer_restart_defaults_to_disabled(tmp_path):
    s = _settings(tmp_path)
    app1 = create_app(s)
    TestClient(app1).post("/api/research/shadow/observer/start")
    assert app1.state.container.shadow_observer.enabled is True

    # Simulated process restart creates a fresh container with default settings
    app2 = create_app(_settings(tmp_path))
    assert app2.state.container.shadow_observer.enabled is False


def test_shadow_observer_concurrent_invocation_is_safe(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    t0 = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0 - timedelta(hours=15), count=50)

    class _SlowBackfill(HistoricalBackfillService):
        def load_latest_candles(self, **kw):
            time.sleep(0.15)
            return super().load_latest_candles(**kw)

    backfill = _SlowBackfill(db, None, None)
    obs = ProspectiveShadowObserver(db, backfill, enabled=True, interval_seconds=900, clock=lambda: t0)

    results: list[dict | None] = []
    t1 = threading.Thread(target=lambda: results.append(obs.observe_once("CRUDEOIL", "15m")))
    t2 = threading.Thread(target=lambda: results.append(obs.observe_once("CRUDEOIL", "15m")))
    t1.start()
    time.sleep(0.03)
    t2.start()
    t1.join()
    t2.join()

    statuses = {r["status"] for r in results if r}
    assert "SKIPPED_CONCURRENT" in statuses
    with db.session() as ses:
        assert ses.query(ShadowDecisionRow).count() == 1


# --------------------------------------------------------- Regression & safety
def test_phase8_readiness_thresholds_remain_60_sessions_and_100_outcomes(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    t0 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
    c1 = _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=12)
    c2 = _seed_candles(db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0, count=12)

    # Two strategies on same contract share stream -> counted as 1 non-overlapping outcome for that window
    for strat in ("trend_follower", "mean_reversion"):
        record_idempotent_shadow_decision(
            db,
            instrument="CRUDEOIL",
            timeframe="15m",
            security_id="576264",
            regime="TRENDING_UP",
            direction="BUY",
            entry_price=c1[0].close,
            feature_cutoff_at=c1[0].timestamp,
            strategy_id=strat,
            horizon_bars=4,
        )
    # Second contract has independent stream -> +1 non-overlapping outcome
    record_idempotent_shadow_decision(
        db,
        instrument="CRUDEOIL",
        timeframe="15m",
        security_id="576999",
        regime="TRENDING_UP",
        direction="BUY",
        entry_price=c2[0].close,
        feature_cutoff_at=c2[0].timestamp,
        strategy_id="trend_follower",
        horizon_bars=4,
    )
    reconcile_shadow_outcomes(db, c1 + c2, horizon_bars=4)
    rd = shadow_readiness_summary(db)
    assert rd["reconciled_outcomes"] == 3
    assert rd["non_overlapping_outcomes"] == 2
    assert rd["thresholds"] == {"min_sessions": 60, "min_non_overlapping_outcomes": 100}
    assert rd["readiness_status"] == "COLLECTING"


def test_shadow_observer_never_creates_paper_or_live_orders(tmp_path):
    s = _settings(tmp_path)
    db = Database(s)
    db.create_all()
    backfill = HistoricalBackfillService(db, None, None)
    _seed_candles(db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc), count=50)
    obs = ProspectiveShadowObserver(db, backfill, enabled=True, interval_seconds=900)
    obs.observe_once("CRUDEOIL", "15m", force=True)
    with db.session() as ses:
        assert ses.query(OrderRow).count() == 0


def test_live_trading_remains_disabled_and_paper_auto_execute_remains_false(tmp_path):
    s = Settings(_env_file=None)
    assert s.trading_mode == TradingMode.PAPER
    assert s.live_trading_enabled is False
    assert s.paper_auto_execute is False
    assert s.shadow_observer_enabled is False

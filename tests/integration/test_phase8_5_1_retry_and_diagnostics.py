"""Phase 8.5.1 tests: MCX REST/WS full_jitter_delay retries, fixture-exclusive readiness & stream diagnostics."""

from __future__ import annotations

import asyncio
import random
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from packages.common.errors import UpstreamUnavailable
from packages.common.settings import Settings, TradingMode
from packages.db.base import Database
from packages.db.models import Contract as ContractRow, MarketCandle
from packages.integrations.mcx.client import McxClient
from packages.integrations.mcx.resilience import full_jitter_delay
from packages.integrations.mcx.ws_client import McxWebSocketClient
from services.market_data.contract_calendar import evaluate_multi_expiry_readiness


def _settings(tmp_path=None, **overrides) -> Settings:
    defaults = dict(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{(tmp_path / 'p851.db').as_posix()}" if tmp_path else "sqlite:///:memory:",
        market_data_mode="live",
        mcx_api_base_url="https://mcx.example.invalid",
        mcx_internal_api_key="test-internal-key",
        mcx_max_retries=2,
        mcx_retry_base_delay_seconds=0.05,
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        tick_recorder_enabled=False,
        options_collector_enabled=False,
    )
    defaults.update(overrides)
    return Settings(**defaults)


# --------------------------------------------------------- Workstream A: Retry & Full Jitter
def test_full_jitter_delay_deterministic_with_injected_rng():
    d0 = full_jitter_delay(0, base_delay=0.5, cap_seconds=4.0, rng=random.Random(123))
    d0_repeat = full_jitter_delay(0, base_delay=0.5, cap_seconds=4.0, rng=random.Random(123))
    assert d0 == d0_repeat
    assert 0.0 <= d0 <= 0.5

    d5 = full_jitter_delay(5, base_delay=0.5, cap_seconds=4.0, rng=random.Random(99))
    assert 0.0 <= d5 <= 4.0


@pytest.mark.asyncio
async def test_mcx_rest_timeout_retries_without_type_error_and_sleeps_outside_semaphore(monkeypatch):
    s = _settings()
    sleeps: list[float] = []
    sem_locked_during_sleep: list[bool] = []
    acquire_calls = {"n": 0}

    async def _fake_sleep(sec: float):
        sleeps.append(sec)
        sem_locked_during_sleep.append(client._semaphore.locked())

    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    client = McxClient(s)
    client._rng = random.Random(42)
    orig_acquire = client._rate_limiter.acquire

    async def _spy_acquire(*a, **kw):
        acquire_calls["n"] += 1
        return await orig_acquire(*a, **kw)

    monkeypatch.setattr(client._rate_limiter, "acquire", _spy_acquire)

    attempts = {"n": 0}

    async def _fake_request(method, path, headers=None, params=None):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ReadTimeout("simulated timeout")
        return httpx.Response(200, json={"status": "ok"})

    monkeypatch.setattr(client._client, "request", _fake_request)
    try:
        res = await client._request("GET", "/api/v1/health", require_auth=False)
        assert res == {"status": "ok"}
        assert attempts["n"] == 2
        assert acquire_calls["n"] == 2
        assert len(sleeps) == 1 and 0.0 <= sleeps[0] <= 0.05
        assert sem_locked_during_sleep == [False]
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_mcx_rest_5xx_retries_and_succeeds(monkeypatch):
    s = _settings()
    sleeps: list[float] = []

    async def _fake_sleep(sec: float):
        sleeps.append(sec)

    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    client = McxClient(s)
    client._rng = random.Random(7)
    attempts = {"n": 0}

    async def _fake_request(method, path, headers=None, params=None):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(503, json={"detail": "busy"})
        return httpx.Response(200, json={"expiries": {}})

    monkeypatch.setattr(client._client, "request", _fake_request)
    try:
        res = await client._request("GET", "/api/v1/contracts/expiries")
        assert res == {"expiries": {}}
        assert attempts["n"] == 2
        assert len(sleeps) == 1
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_mcx_rest_exhausts_retries_raises_upstream_unavailable_not_type_error(monkeypatch):
    s = _settings(mcx_max_retries=2)
    sleeps: list[float] = []

    async def _fake_sleep(sec: float):
        sleeps.append(sec)

    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    client = McxClient(s)
    client._rng = random.Random(11)
    attempts = {"n": 0}

    async def _fake_request(method, path, headers=None, params=None):
        attempts["n"] += 1
        raise httpx.ConnectTimeout("timeout")

    monkeypatch.setattr(client._client, "request", _fake_request)
    try:
        with pytest.raises(UpstreamUnavailable, match="ConnectTimeout"):
            await client._request("GET", "/api/v1/contracts/active")
        assert attempts["n"] == 3
        assert len(sleeps) == 2
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_mcx_ws_reconnect_calls_full_jitter_delay_without_type_error(monkeypatch):
    s = _settings()
    sleeps: list[float] = []

    async def _fake_sleep(sec: float):
        sleeps.append(sec)

    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    ws = McxWebSocketClient(s, ["CRUDEOIL"])
    ws._rng = random.Random(5)

    def _boom_connect(*_a, **_kw):
        raise OSError("ws down")

    monkeypatch.setattr("packages.integrations.mcx.ws_client.websockets.connect", _boom_connect)
    await ws.run_forever(max_reconnects=1)
    assert ws.stats.reconnect_attempts == 2
    assert ws.stats.state == "FAILED"
    assert len(sleeps) == 1 and 0.0 <= sleeps[0] <= 0.05


# --------------------------------------------------------- Workstreams B & C: Readiness & Diagnostics
def _seed_contract(db: Database, cid: str, sec_id: str, can_sym: str, expiry: date) -> None:
    with db.session() as s:
        s.add(
            ContractRow(
                id=cid,
                security_id=sec_id,
                underlying_symbol="CRUDEOIL",
                trading_symbol=can_sym.replace("@", ""),
                canonical_symbol=can_sym,
                expiry_date=expiry,
                expiry_month=expiry.strftime("%Y-%m"),
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
            )
        )


def _seed_bar(
    db: Database,
    *,
    bar_id: str,
    sec_id: str,
    can_sym: str,
    ts: datetime,
    provider: str,
    data_mode: str,
    ingested_at: datetime | None = None,
) -> None:
    with db.session() as s:
        s.add(
            MarketCandle(
                id=bar_id,
                symbol="CRUDEOIL",
                canonical_symbol=can_sym,
                security_id=sec_id,
                timeframe="15m",
                open_time=ts,
                close_time=ts + timedelta(minutes=15),
                open=6000.0,
                high=6005.0,
                low=5995.0,
                close=6001.0,
                volume=100,
                closed=True,
                locally_built=False,
                data_status="HISTORICAL",
                data_mode=data_mode,
                provider=provider,
                ingested_at=ingested_at or ts,
            )
        )


def test_mixed_one_real_bar_plus_fixture_bars_stays_insufficient(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    # 1 genuine bar per contract + 35 fixture bars across 3 sessions per contract
    _seed_bar(db, bar_id="real_1", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=t0, provider="angelone", data_mode="LIVE_UPSTREAM")
    _seed_bar(db, bar_id="real_2", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", ts=t0, provider="angelone", data_mode="LIVE_UPSTREAM")
    for d in range(3):
        for b in range(12):
            ts = t0 + timedelta(days=d + 1, minutes=15 * b)
            _seed_bar(db, bar_id=f"fx1_{d}_{b}", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=ts, provider="test_fixture", data_mode="fixture")
            _seed_bar(db, bar_id=f"fx2_{d}_{b}", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", ts=ts, provider="test_fixture", data_mode="fixture")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "INSUFFICIENT_MULTI_EXPIRY_HISTORY"
    for c in res["contracts"]:
        assert c["real_bar_count"] == 1
        assert c["real_sessions_ist"] == 1
        assert c["fixture_bar_count"] == 36


def test_one_real_contract_plus_fixture_only_second_contract_stays_blocked(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    for d in range(3):
        for b in range(12):
            ts = t0 + timedelta(days=d, minutes=15 * b)
            _seed_bar(db, bar_id=f"r1_{d}_{b}", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=ts, provider="angelone", data_mode="LIVE_UPSTREAM")
            _seed_bar(db, bar_id=f"fx2_{d}_{b}", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", ts=ts, provider="fixture", data_mode="fixture")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "BLOCKED_BY_DATA_AVAILABILITY"
    assert res["inventory"]["distinct_real_security_ids"] == 1


def test_two_qualifying_real_contracts_plus_extra_fixture_bars_and_conflict_isolation(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))
    _seed_contract(db, "c2", "576999", "CRUDEOIL@2027-01-19", date(2027, 1, 19))

    t0 = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    for d in range(3):
        for b in range(12):
            _seed_bar(db, bar_id=f"r1_{d}_{b}", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=t0 + timedelta(days=d, minutes=15 * b), provider="angelone", data_mode="LIVE_UPSTREAM")
            _seed_bar(db, bar_id=f"r2_{d}_{b}", sec_id="576999", can_sym="CRUDEOIL@2027-01-19", ts=t0 + timedelta(days=d + 30, minutes=15 * b), provider="angelone", data_mode="LIVE_UPSTREAM")

    # Fixture bar with conflicting canonical_symbol must NOT poison authoritative real identity
    _seed_bar(db, bar_id="fx_bad", sec_id="576264", can_sym="CRUDEOIL@2099-01-01", ts=t0 + timedelta(days=10), provider="fixture", data_mode="fixture")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    assert res["readiness_state"] == "READY_FOR_RESEARCH_VALIDATION"
    assert res["inventory"]["real_bars"] == 72
    assert res["inventory"]["fixture_bars"] == 1


def test_invalid_thresholds_rejected(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    with pytest.raises(ValueError, match="positive"):
        evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m", min_bars_per_contract=0)
    with pytest.raises(ValueError, match="positive"):
        evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m", min_sessions_per_contract=-1)


def test_ordering_not_measurable_cross_mode_overlap_and_live_gap_not_closed_by_fixture(tmp_path):
    db = Database(_settings(tmp_path))
    db.create_all()
    _seed_contract(db, "c1", "576264", "CRUDEOIL@2026-12-18", date(2026, 12, 18))

    t0 = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)
    # Insert live bar at t0 and t0+45m (2-bar gap at +15m and +30m), ingested in inverted order
    _seed_bar(db, bar_id="l_later", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=t0 + timedelta(minutes=45), provider="angelone", data_mode="LIVE_UPSTREAM", ingested_at=t0)
    _seed_bar(db, bar_id="l_earlier", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=t0, provider="angelone", data_mode="LIVE_UPSTREAM", ingested_at=t0 + timedelta(minutes=5))

    # Insert fixture bars at t0, t0+15m, t0+30m, t0+45m (overlapping t0 and t0+45m across data_mode, and filling gap in fixture mode)
    for b in range(4):
        _seed_bar(db, bar_id=f"fx_{b}", sec_id="576264", can_sym="CRUDEOIL@2026-12-18", ts=t0 + timedelta(minutes=15 * b), provider="fixture", data_mode="fixture")

    res = evaluate_multi_expiry_readiness(db, "CRUDEOIL", "15m")
    inv = res["inventory"]
    assert inv["out_of_order_timestamps"] is None
    assert inv["ordering_status"] == "NOT_MEASURABLE_FROM_NORMALIZED_TABLE"
    assert inv["duplicate_candles"] == 0
    assert inv["cross_mode_timestamp_overlaps"] == 2
    assert inv["live_intraday_gap_bars"] == 2
    assert inv["intraday_gap_bars"] == 2

"""Phase 8.3 Workstream A tests: contract-pure GET /api/research/regimes/current."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.common.settings import Settings, TradingMode
from packages.db.models import Contract as ContractRow, MarketCandle
from packages.schemas.market import Candle


def _settings(tmp_path, **overrides) -> Settings:
    defaults = dict(
        _env_file=None,
        app_env="test",
        auth_enabled=False,
        database_url=f"sqlite:///{tmp_path / 'p83_regime.db'}",
        market_data_mode="fixture",
        llm_enabled=False,
        trading_mode=TradingMode.PAPER,
        live_trading_enabled=False,
        paper_auto_execute=False,
        shadow_observer_enabled=False,
        risk_capital_inr=50000.0,
        risk_max_risk_per_trade_inr=1000.0,
        risk_max_daily_loss_inr=1000.0,
        risk_max_open_positions=2,
        risk_max_lots_per_order=1,
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _seed_contract_candles(
    db,
    *,
    canonical_symbol: str,
    security_id: str,
    start: datetime,
    count: int,
    base_price: float,
    slope: float = 1.0,
    last_unclosed: bool = False,
) -> None:
    with db.session() as s:
        for i in range(count):
            ts = start + timedelta(minutes=15 * i)
            px = base_price + i * slope
            is_closed = False if (last_unclosed and i == count - 1) else True
            s.add(
                MarketCandle(
                    id=f"r_{security_id}_{i}_{int(ts.timestamp())}",
                    symbol="CRUDEOIL",
                    canonical_symbol=canonical_symbol,
                    security_id=security_id,
                    timeframe="15m",
                    open_time=ts,
                    close_time=ts + timedelta(minutes=15),
                    open=px,
                    high=px + 5.0,
                    low=px - 4.0,
                    close=px + 1.0,
                    volume=120 + i,
                    closed=is_closed,
                    locally_built=False,
                    data_status="HISTORICAL",
                    data_mode="live",
                    provider="test_fixture",
                )
            )


def test_single_verified_contract_omitted_id_resolves_deterministically(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=50, base_price=6000.0)

    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m")
    assert r.status_code == 200
    body = r.json()
    assert body["instrument"] == "CRUDEOIL"
    assert body["timeframe"] == "15m"
    assert body["security_id"] == "576264"
    assert body["canonical_symbol"] == "CRUDEOIL@2026-12-18"
    assert body["candles_analysed"] == 50
    assert body["feature_cutoff_at"] == (t0 + timedelta(minutes=15 * 49)).isoformat()
    assert "current" in body


def test_multiple_contracts_omitted_id_fails_closed_without_analysing_candles(tmp_path, monkeypatch):
    import services.research.regime as regime_mod

    called = {"count": 0}
    orig = regime_mod.analyze_regimes

    def _spy(*a, **kw):
        called["count"] += 1
        return orig(*a, **kw)

    monkeypatch.setattr(regime_mod, "analyze_regimes", _spy)

    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=40, base_price=6000.0)
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0, count=40, base_price=7200.0)

    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "CONTRACT_AMBIGUOUS"
    assert called["count"] == 0


def test_multiple_contracts_explicit_valid_ids_isolate_each_contract(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    # Contract A trends up from 6000; Contract B trends down from 7500
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=45, base_price=6000.0, slope=4.0)
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2027-01-19", security_id="576999", start=t0 + timedelta(minutes=5), count=55, base_price=7500.0, slope=-4.0)

    ra = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m&security_id=576264")
    assert ra.status_code == 200
    ba = ra.json()
    assert ba["security_id"] == "576264"
    assert ba["canonical_symbol"] == "CRUDEOIL@2026-12-18"
    assert ba["candles_analysed"] == 45

    rb = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m&security_id=576999")
    assert rb.status_code == 200
    bb = rb.json()
    assert bb["security_id"] == "576999"
    assert bb["canonical_symbol"] == "CRUDEOIL@2027-01-19"
    assert bb["candles_analysed"] == 55


def test_forged_or_unknown_security_id_returns_422(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=40, base_price=6000.0)

    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m&security_id=forged_123")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "CONTRACT_UNVERIFIED"


def test_verified_contract_with_no_candles_returns_422(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    with app.state.container.db.session() as s:
        s.add(
            ContractRow(
                id="cnt_empty",
                security_id="576888",
                underlying_symbol="CRUDEOIL",
                trading_symbol="CRUDEOIL26DEC",
                canonical_symbol="CRUDEOIL@2026-12-18",
                expiry_date=date(2026, 12, 18),
                expiry_month="2026-12",
                contract_size_barrels=100,
                tick_size_paise=100,
                tick_size_inr=1.0,
            )
        )

    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m&security_id=576888")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "NO_CONTRACT_CANDLES"


def test_unclosed_latest_candle_excluded_from_regime_and_cutoff(tmp_path):
    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_contract_candles(
        app.state.container.db,
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        start=t0,
        count=46,
        base_price=6000.0,
        last_unclosed=True,
    )

    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m")
    assert r.status_code == 200
    body = r.json()
    assert body["candles_analysed"] == 45
    assert body["feature_cutoff_at"] == (t0 + timedelta(minutes=15 * 44)).isoformat()


def test_contaminated_candle_window_fails_closed(tmp_path, monkeypatch):
    import services.research.regime as regime_mod

    called = {"count": 0}

    def _spy(*_a, **_kw):
        called["count"] += 1
        return {}

    monkeypatch.setattr(regime_mod, "analyze_regimes", _spy)

    app = create_app(_settings(tmp_path))
    client = TestClient(app)
    t0 = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    _seed_contract_candles(app.state.container.db, canonical_symbol="CRUDEOIL@2026-12-18", security_id="576264", start=t0, count=40, base_price=6000.0)

    def _contaminated(**_kw):
        return [
            Candle(time_ms=int(t0.timestamp() * 1000), timestamp=t0, open=6000.0, high=6005.0, low=5995.0, close=6001.0, security_id="576264"),
            Candle(time_ms=int((t0 + timedelta(minutes=15)).timestamp() * 1000), timestamp=t0 + timedelta(minutes=15), open=6001.0, high=6006.0, low=5996.0, close=6002.0, security_id="576999"),
        ]

    monkeypatch.setattr(app.state.container.backfill_service, "load_latest_candles", _contaminated)

    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m&security_id=576264")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "CONTRACT_CONTAMINATION"
    assert called["count"] == 0


def test_regime_current_preserves_auth_requirement(tmp_path):
    app = create_app(_settings(tmp_path, auth_enabled=True, owner_password="pw-owner"))
    client = TestClient(app)
    r = client.get("/api/research/regimes/current?instrument=CRUDEOIL&timeframe=15m")
    assert r.status_code == 401

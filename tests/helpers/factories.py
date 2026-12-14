"""Deterministic fixture factories shared by every test suite.

These produce *synthetic* test objects. They are never used as real market data
and every object they build is labelled ``SYNTHETIC_DEMO`` or
``RECORDED_FIXTURE`` so nothing can be mistaken for authentic MCX data.

Do not modify this module from a feature branch -- add local helpers instead, so
parallel work does not collide.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from packages.common import timeutil
from packages.schemas.common import Provenance
from packages.schemas.enums import DataMode, DataStatus, Direction, Horizon
from packages.schemas.market import (
    Candle,
    CandleSeries,
    Contract,
    Depth,
    DepthLevel,
    MarketQuote,
    QuoteData,
)
from packages.schemas.risk import RiskContext

CRUDEOIL_TICK = 1.0
CRUDEOIL_CONTRACT_SIZE_BARRELS = 100
CRUDEOILM_CONTRACT_SIZE_BARRELS = 10


def make_contract(
    *,
    root: str = "CRUDEOIL",
    security_id: str = "576264",
    expiry: date | None = None,
    provenance: Provenance | None = None,
) -> Contract:
    expiry = expiry or date(2026, 12, 18)
    size = CRUDEOIL_CONTRACT_SIZE_BARRELS if root == "CRUDEOIL" else CRUDEOILM_CONTRACT_SIZE_BARRELS
    month = f"{expiry.year}-{expiry.month:02d}"
    return Contract(
        security_id=security_id,
        underlying_symbol=root,
        trading_symbol=f"{root}-18Dec2026-FUT",
        canonical_symbol=f"{root}@{expiry.isoformat()}",
        display_name=f"{root} DEC FUT",
        expiry_date=expiry,
        expiry_month=month,
        lot_units=1,
        contract_size_barrels=size,
        tick_size_paise=100,
        tick_size_inr=CRUDEOIL_TICK,
        upper_circuit_limit=8026.0,
        lower_circuit_limit=7410.0,
        freeze_qty=100,
        provenance=provenance or Provenance.fixture("unit-test-contract"),
    )


def make_quote(
    *,
    ltp: float = 6160.0,
    bid: float | None = 6159.0,
    ask: float | None = 6161.0,
    data_status: DataStatus = DataStatus.LIVE,
    contract: Contract | None = None,
    at: datetime | None = None,
    provenance: Provenance | None = None,
    depth: Depth | None = None,
) -> MarketQuote:
    contract = contract or make_contract()
    if provenance is None:
        if data_status is DataStatus.LIVE:
            provenance = Provenance.live(provider="fixture-test", endpoint="/market/quote")
        else:
            provenance = Provenance.fixture("unit-test-quote")
    at = at or timeutil.now_utc()
    return MarketQuote(
        symbol=contract.underlying_symbol,
        contract=contract,
        data=QuoteData(
            ltp=ltp,
            ltq=5,
            bid=bid,
            ask=ask,
            bid_size=10,
            ask_size=15,
            open=6100.0,
            high=6150.0,
            low=6090.0,
            close=6080.0,
            previous_close=6080.0,
            average_price=6155.0,
            volume=42000,
            open_interest=15000,
            change=80.0,
            percent_change=1.32,
            upper_circuit_limit=8026.0,
            lower_circuit_limit=7410.0,
        ),
        depth=depth
        or Depth(
            levels=2,
            buy=[DepthLevel(price=6159, quantity=10, orders=1)],
            sell=[DepthLevel(price=6161, quantity=15, orders=2)],
        ),
        exchange_timestamp=at,
        received_at=at,
        data_status=data_status,
        provenance=provenance,
    )


def make_candles(
    *,
    count: int = 300,
    start_price: float = 6100.0,
    timeframe_minutes: int = 15,
    start_at: datetime | None = None,
    seed: int = 7,
    trend: float = 0.15,
    noise: float = 6.0,
    closed_last: bool = True,
) -> list[Candle]:
    """Deterministic synthetic OHLC series (seeded, reproducible)."""

    import math
    import random

    rng = random.Random(seed)
    start_at = start_at or (timeutil.now_utc() - timedelta(minutes=timeframe_minutes * count))
    start_at = timeutil.floor_to_timeframe(start_at, timeframe_minutes)
    candles: list[Candle] = []
    price = start_price
    for index in range(count):
        open_price = price
        drift = trend + noise * math.sin(index / 11.0) * 0.35
        close_price = max(1.0, open_price + drift + rng.gauss(0, noise))
        high = max(open_price, close_price) + abs(rng.gauss(0, noise * 0.6))
        low = min(open_price, close_price) - abs(rng.gauss(0, noise * 0.6))
        low = max(0.5, low)
        ts = start_at + timedelta(minutes=timeframe_minutes * index)
        candles.append(
            Candle(
                time_ms=timeutil.epoch_ms(ts),
                timestamp=ts,
                timestamp_ist=timeutil.to_ist(ts),
                open=round(open_price, 2),
                high=round(high, 2),
                low=round(low, 2),
                close=round(close_price, 2),
                volume=float(rng.randint(500, 5000)),
                open_interest=float(rng.randint(9000, 20000)),
                closed=closed_last if index == count - 1 else True,
            )
        )
        price = close_price
    return candles


def make_series(
    *,
    count: int = 300,
    timeframe_minutes: int = 15,
    contract: Contract | None = None,
    **kwargs,
) -> CandleSeries:
    from packages.schemas.enums import Timeframe

    mapping = {1: "1m", 3: "3m", 5: "5m", 10: "10m", 15: "15m", 30: "30m", 60: "1h", 1440: "1d"}
    return CandleSeries(
        symbol=(contract or make_contract()).underlying_symbol,
        contract=contract or make_contract(),
        timeframe=Timeframe(mapping[timeframe_minutes]),
        data_status=DataStatus.HISTORICAL,
        candles=make_candles(count=count, timeframe_minutes=timeframe_minutes, **kwargs),
        provenance=Provenance.fixture("unit-test-series"),
    )


def make_risk_context(
    *,
    side: str = "BUY",
    reference_price: float = 6160.0,
    stop: float = 6150.0,
    target: float = 6185.0,
    data_status: DataStatus = DataStatus.LIVE,
    is_authentic: bool = True,
    days_to_expiry: int = 5,
    session_open: bool = True,
) -> RiskContext:
    from packages.schemas.enums import OrderSide

    return RiskContext(
        instrument="CRUDEOIL",
        canonical_symbol="CRUDEOIL@2026-12-18",
        security_id="576264",
        expiry="2026-12-18",
        expiry_date_iso="2026-12-18",
        side=OrderSide(side),
        data_status=str(data_status),
        data_age_seconds=0.5 if data_status is DataStatus.LIVE else 120.0,
        is_authentic_market_data=is_authentic,
        market_snapshot_id="snap-test",
        reference_price=reference_price,
        bid=reference_price - 0.5,
        ask=reference_price + 0.5,
        spread_ticks=1.0,
        proposed_stop=stop,
        proposed_target=target,
        days_to_expiry=days_to_expiry,
        session_open=session_open,
        session_phase="OPEN" if session_open else "CLOSED",
        broker_healthy=True,
    )


def make_direction(value: str = "BULLISH") -> Direction:
    return Direction(value)


def make_horizon(value: str = "15m") -> Horizon:
    return Horizon(value)


def fixture_provenance(fixture_id: str = "unit-test") -> Provenance:
    return Provenance.fixture(fixture_id)


def synthetic_provenance(seed: int = 7) -> Provenance:
    return Provenance.synthetic(seed)


def assert_not_authentic(provenance: Provenance) -> None:
    assert provenance.is_authentic_market_data is False
    assert provenance.data_mode in {DataMode.RECORDED_FIXTURE, DataMode.SYNTHETIC_DEMO}

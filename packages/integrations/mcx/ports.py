"""Structural port shared by every MCX market-data adapter.

Three adapters implement :class:`MarketDataPort`:

``packages.integrations.mcx.client.McxClient``
    Live REST client for ``https://mcx.stillworks.in`` (also exported as
    ``LiveAdapter`` from :mod:`packages.integrations.mcx`).
``packages.integrations.mcx.fixture.FixtureAdapter``
    Deterministic replay of JSON fixtures shipped in ``tests/fixtures/mcx``.
``packages.integrations.mcx.synthetic.SyntheticMarketDataAdapter``
    Deterministic, clearly-labelled demo generator.

Every method returns one of the pydantic contracts in
:mod:`packages.schemas.market` (or a small immutable dataclass defined here for
payloads that have no cross-module schema). Adapters never fabricate a value:
when upstream data is genuinely unavailable they raise
:class:`packages.common.errors.DataUnavailable` (or a more specific error from
:mod:`packages.common.errors`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from packages.schemas.enums import DataStatus, OptionType, Timeframe
from packages.schemas.market import (
    CandleSeries,
    Contract,
    Depth,
    HealthState,
    IndicatorSeries,
    InstrumentSpec,
    MarketQuote,
    OptionChain,
    ProviderCapabilities,
    ProviderConfigSnapshot,
    ServiceStatus,
)
from packages.schemas.common import Provenance

#: MCX_COMM is documented as a 5-level order book. The platform never asks for
#: more and never presents fewer levels as a full book.
MCX_MAX_DEPTH_LEVELS = 5


@dataclass(frozen=True, slots=True)
class HealthProbe:
    """Result of the public ``GET /api/v1/health`` liveness probe."""

    ok: bool
    service: str | None
    status: str | None
    uptime_seconds: int | None
    timestamp: datetime | None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ActiveContractRef:
    """The front-month reference returned by ``GET /api/v1/contracts/active``.

    This is only a pointer (security id + expiry). The full tradable
    specification is resolved by :class:`services.market_data.contract_resolver.ContractResolver`
    through ``GET /api/v1/instruments/:symbol`` so multipliers are never guessed.
    """

    root: str
    security_id: str
    trading_symbol: str | None
    expiry_date: date | None
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class DepthSnapshot:
    """Order-book snapshot with the timestamps needed for honest persistence."""

    symbol: str
    contract: Contract | None
    depth: Depth
    data_status: DataStatus
    exchange_timestamp: datetime
    received_at: datetime
    total_buy_quantity: float | None = None
    total_sell_quantity: float | None = None
    provider: str | None = None
    provenance: Provenance | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OhlcSnapshot:
    """Current-session OHLC from ``GET /api/v1/market/ohlc/:symbol``."""

    symbol: str
    contract: Contract | None
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    previous_close: float | None
    ltp: float | None
    average_price: float | None
    volume: float | None
    data_status: DataStatus
    exchange_timestamp: datetime
    received_at: datetime
    provider: str | None = None
    provenance: Provenance | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HistoryAvailability:
    """``GET /api/v1/history/available/:symbol`` -- observed at runtime."""

    symbol: str
    supported_timeframes: tuple[str, ...] = ()
    intraday_max_lookback_years: int | None = None
    max_window_days_per_request: int | None = None
    daily_lookback: str | None = None
    historical_trades_supported: bool | None = None
    cached: dict = field(default_factory=dict)
    provider: str | None = None
    provenance: Provenance | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderConnection:
    """``GET /api/v1/provider/connection`` -- observed auth + feed state."""

    provider: str | None
    connected: bool | None
    websocket_state: str | None
    token_expired: bool | None = None
    last_tick_at: datetime | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderSnapshot:
    """Combined ``/provider`` capability + non-secret config observation."""

    capabilities: ProviderCapabilities
    config: ProviderConfigSnapshot | None = None
    connection: ProviderConnection | None = None
    history: HistoryAvailability | None = None


class MarketDataPort(Protocol):
    """Every market-data source the platform can consume implements this."""

    readonly_provider_name: str

    async def health(self) -> HealthState: ...

    async def probe_health(self) -> HealthProbe: ...

    async def status(self) -> ServiceStatus: ...

    async def provider_snapshot(self) -> ProviderSnapshot: ...

    async def provider_connection(self, *, verify: bool = False) -> ProviderConnection: ...

    async def instruments(self) -> list[InstrumentSpec]: ...

    async def instrument(self, symbol: str) -> Contract: ...

    async def contracts(self, root: str | None = None, *, refresh: bool = False) -> list[Contract]: ...

    async def contracts_active(self) -> dict[str, ActiveContractRef]: ...

    async def contracts_expiries(self) -> dict[str, list[date]]: ...

    async def quote(self, symbol: str, *, rest: bool = True) -> MarketQuote: ...

    async def ticker(self, symbol: str) -> MarketQuote: ...

    async def depth(self, symbol: str) -> DepthSnapshot: ...

    async def ohlc(self, symbol: str) -> OhlcSnapshot: ...

    async def history_candles(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        start: datetime | str | None = None,
        end: datetime | str | None = None,
        limit: int = 200,
        use_cache: bool = True,
    ) -> CandleSeries: ...

    async def history_trades(self, symbol: str) -> None: ...

    async def history_available(self, symbol: str) -> HistoryAvailability: ...

    async def indicator(
        self,
        kind: str,
        symbol: str,
        timeframe: Timeframe | str,
        *,
        params: dict[str, int | float] | None = None,
        limit: int = 200,
    ) -> IndicatorSeries: ...

    async def options_expiries(self, root: str | None = None) -> list[date]: ...

    async def options_contracts(
        self,
        root: str,
        *,
        expiry: date | str | None = None,
        option_type: OptionType | str | None = None,
    ) -> list[Contract]: ...

    async def options_chain(
        self,
        root: str,
        *,
        expiry: date | str | None = None,
        strikes: int = 12,
    ) -> OptionChain: ...

    async def aclose(self) -> None: ...


def coerce_timeframe(value: Timeframe | str) -> Timeframe:
    """Return the canonical :class:`Timeframe` or raise ``NotSupported``.

    Our canonical timeframe set is deliberately narrower than any single
    provider's interval list (for example DhanHQ also serves ``25m`` and Angel
    One ``3m``/``10m``); anything outside the canonical set is reported as
    genuinely unsupported rather than silently resampled.
    """

    from packages.common.errors import NotSupported

    if isinstance(value, Timeframe):
        return value
    try:
        return Timeframe(str(value))
    except ValueError as exc:
        supported = ", ".join(tf.value for tf in Timeframe)
        raise NotSupported(
            f"timeframe {value!r} is not supported by this platform (supported: {supported})",
            details={"requested_timeframe": str(value), "supported_timeframes": supported.split(", ")},
        ) from exc


def ensure_status(value: DataStatus | str | None, *, default: DataStatus = DataStatus.UNAVAILABLE) -> DataStatus:
    """Coerce an upstream ``dataStatus`` into the canonical enum."""

    from packages.common.errors import DataQualityFailure

    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, DataStatus):
        return value
    try:
        return DataStatus(str(value).strip().upper())
    except ValueError as exc:
        raise DataQualityFailure(
            f"unknown upstream dataStatus {value!r}",
            details={"raw_data_status": str(value)},
        ) from exc


def manifest_dict() -> dict[str, Any]:
    """Small helper used by adapters that expose a capabilities manifest."""

    return {"max_depth_levels": MCX_MAX_DEPTH_LEVELS}

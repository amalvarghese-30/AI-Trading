"""Market data contracts mirroring the documented MCX market-data service.

Field names follow the upstream document so the mapping is auditable; see
``docs/integrations/mcx-api-mapping.md``.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from packages.common import timeutil
from packages.schemas.common import Provenance, StrictModel
from packages.schemas.enums import AssetClass, DataStatus, InstrumentRoot, OptionType, Timeframe


class InstrumentSpec(StrictModel):
    """Static contract specification. Never assume universal multipliers."""

    symbol: str
    name: str
    exchange: str = "MCX"
    exchange_segment: str = "MCX_COMM"
    instrument_type: str = "FUTCOM"
    currency: str = "INR"
    price_unit: str = "INR / barrel"
    contract_size_barrels: int
    tick_size_inr: float
    tick_value_inr: float
    asset_class: AssetClass = AssetClass.FUTURE

    @model_validator(mode="after")
    def _positive_specs(self) -> InstrumentSpec:
        if self.contract_size_barrels <= 0:
            raise ValueError("contract_size_barrels must be positive")
        if self.tick_size_inr <= 0:
            raise ValueError("tick_size_inr must be positive")
        return self


class Contract(StrictModel):
    """A resolved, tradable futures/options contract for a specific expiry."""

    exchange: str = "MCX"
    exchange_segment: str = "MCX_COMM"
    security_id: str
    underlying_symbol: str
    trading_symbol: str
    canonical_symbol: str
    display_name: str | None = None
    instrument_type: str = "FUTCOM"
    asset_class: AssetClass = AssetClass.FUTURE
    currency: str = "INR"
    expiry_date: date
    expiry_month: str
    lot_units: int = 1
    contract_size_barrels: int
    tick_size_paise: int
    tick_size_inr: float
    upper_circuit_limit: float | None = None
    lower_circuit_limit: float | None = None
    freeze_qty: int | None = None
    #: Options only.
    strike_inr: float | None = None
    option_type: OptionType | None = None
    resolved_at: datetime = Field(default_factory=timeutil.now_utc)
    provenance: Provenance

    @property
    def instrument_root(self) -> str:
        return self.underlying_symbol

    @property
    def multiplier(self) -> float:
        """INR P&L per 1.00 INR price move per lot."""

        return float(self.contract_size_barrels)


class DepthLevel(StrictModel):
    price: float
    quantity: float
    orders: int | None = None


class Depth(StrictModel):
    levels: int = 5
    buy: list[DepthLevel] = Field(default_factory=list)
    sell: list[DepthLevel] = Field(default_factory=list)

    @model_validator(mode="after")
    def _mcx_depth_cap(self) -> Depth:
        if self.levels > 5:
            raise ValueError("MCX depth is documented as capped at 5 levels")
        if len(self.buy) > 5 or len(self.sell) > 5:
            raise ValueError("more than 5 depth levels supplied for MCX_COMM")
        return self

    def best_bid(self) -> float | None:
        return self.buy[0].price if self.buy else None

    def best_ask(self) -> float | None:
        return self.sell[0].price if self.sell else None

    def spread(self) -> float | None:
        bid, ask = self.best_bid(), self.best_ask()
        if bid is None or ask is None:
            return None
        return ask - bid


class QuoteData(StrictModel):
    ltp: float | None = None
    ltq: float | None = None
    bid: float | None = None
    ask: float | None = None
    bid_size: float | None = None
    ask_size: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    previous_close: float | None = None
    average_price: float | None = None
    volume: float | None = None
    total_buy_quantity: float | None = None
    total_sell_quantity: float | None = None
    open_interest: float | None = None
    previous_open_interest: float | None = None
    oi_day_high: float | None = None
    oi_day_low: float | None = None
    change: float | None = None
    percent_change: float | None = None
    upper_circuit_limit: float | None = None
    lower_circuit_limit: float | None = None


class MarketQuote(StrictModel):
    """Normalised quote. Missing values stay ``None`` -- never zero-filled."""

    symbol: str
    contract: Contract
    data: QuoteData
    depth: Depth | None = None
    exchange_timestamp: datetime
    timestamp_ist: datetime | None = None
    last_trade_timestamp: datetime | None = None
    received_at: datetime
    timezone: str = "Asia/Kolkata"
    source: str | None = None
    data_status: DataStatus
    provenance: Provenance
    provider: str | None = None

    @model_validator(mode="after")
    def _timestamps_aware(self) -> MarketQuote:
        for label in ("exchange_timestamp", "received_at", "last_trade_timestamp"):
            value = getattr(self, label)
            if value is not None and value.tzinfo is None:
                raise ValueError(f"{label} must be timezone-aware")
        return self

    @property
    def age_ms(self) -> int:
        return int((self.received_at - self.exchange_timestamp).total_seconds() * 1000)

    @property
    def spread(self) -> float | None:
        if self.data.bid is None or self.data.ask is None:
            return None
        return self.data.ask - self.data.bid

    @property
    def spread_ticks(self) -> float | None:
        spread = self.spread
        if spread is None or self.contract.tick_size_inr <= 0:
            return None
        return spread / self.contract.tick_size_inr

    @property
    def is_realtime_qualifying(self) -> bool:
        return self.data_status is DataStatus.LIVE and self.provenance.is_authentic_market_data


class Candle(StrictModel):
    time_ms: int
    timestamp: datetime
    timestamp_ist: datetime | None = None
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None
    open_interest: float | None = None
    closed: bool = True
    #: True when the bar was aggregated locally from captured ticks rather than
    #: served by the provider.
    locally_built: bool = False
    security_id: str | None = None
    canonical_symbol: str | None = None

    @model_validator(mode="after")
    def _ohlc_consistency(self) -> Candle:
        values = [self.open, self.high, self.low, self.close]
        if any(v is None for v in values):
            raise ValueError("OHLC values must be present")
        if any(v <= 0 for v in values):
            raise ValueError("OHLC values must be positive")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high is below another OHLC value")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low is above another OHLC value")
        if self.ticket_invalid():
            raise ValueError("volume cannot be negative")
        return self

    def ticket_invalid(self) -> bool:
        return self.volume is not None and self.volume < 0


class CandleSeries(StrictModel):
    symbol: str
    contract: Contract | None = None
    timeframe: Timeframe
    data_status: DataStatus
    candles: list[Candle] = Field(default_factory=list)
    quality: dict = Field(default_factory=dict)
    provenance: Provenance
    provider: str | None = None
    fetched_at: datetime = Field(default_factory=timeutil.now_utc)

    @property
    def closed_candles(self) -> list[Candle]:
        return [c for c in self.candles if c.closed]


class IndicatorPoint(StrictModel):
    timestamp: datetime
    close: float | None = None
    value: float | dict[str, float] | None = None


class IndicatorSeries(StrictModel):
    indicator: str
    params: dict[str, float | int] = Field(default_factory=dict)
    timeframe: Timeframe
    series: list[IndicatorPoint] = Field(default_factory=list)
    latest: IndicatorPoint | None = None
    data_status: DataStatus
    provenance: Provenance
    #: Number of bars consumed; used to enforce warm-up before a strategy may
    #: consume the latest value.
    warmup_bars: int | None = None


class OptionLeg(StrictModel):
    security_id: str | None = None
    trading_symbol: str | None = None
    canonical_symbol: str | None = None
    strike_inr: float
    option_type: OptionType
    ltp: float | None = None
    bid: float | None = None
    ask: float | None = None
    volume: float | None = None
    open_interest: float | None = None
    change: float | None = None
    percent_change: float | None = None
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None
    theta_per_day: float | None = None
    vega: float | None = None
    greeks_unavailable_reason: str | None = None


class OptionChain(StrictModel):
    root: InstrumentRoot
    expiry: date
    underlying_ltp: float | None
    atm_strike: float | None = None
    pcr: float | None = None
    max_pain_strike: float | None = None
    total_call_oi: float | None = None
    total_put_oi: float | None = None
    greeks_source: Literal["black76-derived", "provider", "unavailable"] = "unavailable"
    risk_free_rate: float | None = None
    legs: list[OptionLeg] = Field(default_factory=list)
    data_status: DataStatus
    provenance: Provenance
    fetched_at: datetime = Field(default_factory=timeutil.now_utc)


class ProviderCapabilities(StrictModel):
    """Observed provider capability registry. Conflicts with reviewed config fail closed."""

    provider: str
    name: str
    docs_url: str | None = None
    exchange: str = "MCX"
    segment: str = "MCX_COMM"
    realtime_websocket: bool = False
    rest_quotes: bool = False
    market_depth_levels: int = 0
    historical_daily: bool = False
    historical_intraday: bool = False
    historical_intraday_intervals: list[str] = Field(default_factory=list)
    historical_trades_archive: bool = False
    supported_candle_timeframes: list[str] = Field(default_factory=list)
    observed_at: datetime = Field(default_factory=timeutil.now_utc)
    raw: dict = Field(default_factory=dict)


class ProviderConfigSnapshot(StrictModel):
    provider: str
    exchange: str = "MCX"
    auth_mode: str | None = None
    has_client_id: bool = False
    has_access_token: bool = False
    has_totp_credentials: bool = False
    has_oauth_app_credentials: bool = False
    internal_auth_configured: bool = False
    stale_threshold_ms: int = 15_000
    request_timeout_ms: int = 15_000
    default_subscription_mode: str | None = None


class SessionState(StrictModel):
    exchange: str = "MCX"
    segment: str = "MCX_COMM"
    timezone: str = "Asia/Kolkata"
    ist_now: datetime | None = None
    is_open: bool
    phase: str
    is_weekday: bool
    us_dst_active: bool | None = None
    session_window_ist: str | None = None


class ServiceStatus(StrictModel):
    """Parsed ``/api/v1/status`` payload used for health monitoring."""

    service: str | None = None
    uptime_seconds: int | None = None
    timestamp: datetime | None = None
    tickwire_providers: list[str] = Field(default_factory=list)
    session: SessionState | None = None
    provider_connected: bool | None = None
    stale_threshold_ms: int | None = None
    websocket_state: str | None = None
    last_tick_at: datetime | None = None
    accepted_ticks: int | None = None
    duplicate_ticks_dropped: int | None = None
    invalid_ticks_rejected: int | None = None
    tracked_contracts: list[dict] = Field(default_factory=list)
    raw: dict = Field(default_factory=dict)


class HealthState(StrictModel):
    """Platform-level market-data health, aggregated across checks."""

    upstream_reachable: bool
    authenticated: bool
    provider: str | None = None
    provider_connected: bool | None = None
    websocket_state: str | None = None
    session_open: bool | None = None
    session_phase: str | None = None
    data_status: DataStatus
    last_tick_at: datetime | None = None
    seconds_since_last_tick: float | None = None
    stale_threshold_ms: int = 15_000
    degradation_reasons: list[str] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=timeutil.now_utc)


class WebSocketEvent(StrictModel):
    """Normalised downstream websocket event (from /ws/v1/market)."""

    type: Literal["welcome", "snapshot", "quote", "heartbeat", "provider_status", "error", "unknown"]
    provider: str | None = None
    exchange: str | None = None
    symbol: str | None = None
    canonical_symbol: str | None = None
    security_id: str | None = None
    data_status: DataStatus | None = None
    exchange_timestamp: datetime | None = None
    received_at: datetime = Field(default_factory=timeutil.now_utc)
    payload: dict = Field(default_factory=dict)
    raw_hash: str | None = None

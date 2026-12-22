"""ORM models covering every domain in the specification.

Design notes
------------
* Every instant is stored through :class:`UTCDateTime` so SQLite and PostgreSQL
  behave identically and naive datetimes can never enter the store.
* Queryable fields get real columns; full upstream payloads are preserved in a
  ``payload`` JSON column so the raw archive is never lossy.
* Immutable history: corrections create new rows (versions/adjustment events)
  instead of mutating prior records.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from packages.common import timeutil
from packages.db.base import Base, JSONColumn, UTCDateTime

ID = String(64)
SHORT = String(64)
MID = String(160)
LONG = String(512)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)


# --------------------------------------------------------------------------- #
# Market data
# --------------------------------------------------------------------------- #
class Instrument(Base, CreatedAtMixin):
    __tablename__ = "instruments"

    symbol: Mapped[str] = mapped_column(SHORT, primary_key=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    exchange: Mapped[str] = mapped_column(SHORT, default="MCX")
    exchange_segment: Mapped[str] = mapped_column(SHORT, default="MCX_COMM")
    instrument_type: Mapped[str] = mapped_column(SHORT, default="FUTCOM")
    currency: Mapped[str] = mapped_column(SHORT, default="INR")
    price_unit: Mapped[str] = mapped_column(SHORT, default="INR / barrel")
    contract_size_barrels: Mapped[int] = mapped_column(Integer, nullable=False)
    tick_size_inr: Mapped[float] = mapped_column(Float, nullable=False)
    tick_value_inr: Mapped[float] = mapped_column(Float, nullable=False)
    asset_class: Mapped[str] = mapped_column(SHORT, default="future")
    source: Mapped[str | None] = mapped_column(MID, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class Contract(Base, CreatedAtMixin):
    __tablename__ = "contracts"
    __table_args__ = (
        UniqueConstraint("security_id", "expiry_date", "instrument_type", name="uq_contract_identity"),
        Index("ix_contracts_root_expiry", "underlying_symbol", "expiry_date"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False, index=True)
    underlying_symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    trading_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    display_name: Mapped[str | None] = mapped_column(MID, nullable=True)
    exchange: Mapped[str] = mapped_column(SHORT, default="MCX")
    exchange_segment: Mapped[str] = mapped_column(SHORT, default="MCX_COMM")
    instrument_type: Mapped[str] = mapped_column(SHORT, default="FUTCOM")
    asset_class: Mapped[str] = mapped_column(SHORT, default="future")
    currency: Mapped[str] = mapped_column(SHORT, default="INR")
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_month: Mapped[str] = mapped_column(String(16), nullable=False)
    lot_units: Mapped[int] = mapped_column(Integer, default=1)
    contract_size_barrels: Mapped[int] = mapped_column(Integer, nullable=False)
    tick_size_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    tick_size_inr: Mapped[float] = mapped_column(Float, nullable=False)
    upper_circuit_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    lower_circuit_limit: Mapped[float | None] = mapped_column(Float, nullable=True)
    freeze_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    strike_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    option_type: Mapped[str | None] = mapped_column(String(4), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    resolved_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    data_mode: Mapped[str] = mapped_column(SHORT, default="LIVE_UPSTREAM")
    provider: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class ContractExpiry(Base, CreatedAtMixin):
    __tablename__ = "contract_expiries"
    __table_args__ = (UniqueConstraint("root", "expiry_date", name="uq_expiry_root_date"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    root: Mapped[str] = mapped_column(SHORT, nullable=False, index=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class ProviderCapability(Base):
    __tablename__ = "provider_capabilities"
    __table_args__ = (Index("ix_provider_caps_observed", "provider", "observed_at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    provider: Mapped[str] = mapped_column(SHORT, nullable=False)
    name: Mapped[str | None] = mapped_column(MID, nullable=True)
    exchange: Mapped[str] = mapped_column(SHORT, default="MCX")
    segment: Mapped[str] = mapped_column(SHORT, default="MCX_COMM")
    realtime_websocket: Mapped[bool] = mapped_column(Boolean, default=False)
    rest_quotes: Mapped[bool] = mapped_column(Boolean, default=False)
    market_depth_levels: Mapped[int] = mapped_column(Integer, default=0)
    historical_daily: Mapped[bool] = mapped_column(Boolean, default=False)
    historical_intraday: Mapped[bool] = mapped_column(Boolean, default=False)
    historical_trades_archive: Mapped[bool] = mapped_column(Boolean, default=False)
    supported_candle_timeframes: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    stale_threshold_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    auth_configured: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class MarketEventRaw(Base):
    """Immutable raw event archive (one row per received upstream payload)."""

    __tablename__ = "market_events_raw"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_market_raw_idem"),
        Index("ix_market_raw_received", "received_at"),
        Index("ix_market_raw_symbol", "symbol", "exchange_timestamp"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    event_type: Mapped[str] = mapped_column(SHORT, nullable=False)
    symbol: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    canonical_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    security_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    source: Mapped[str] = mapped_column(MID, default="mcx")
    provider: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    data_status: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    data_mode: Mapped[str] = mapped_column(SHORT, default="LIVE_UPSTREAM")
    exchange_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0.0")
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class CaptureSession(Base):
    """An opt-in local recording session of live websocket events."""

    __tablename__ = "capture_sessions"

    capture_session_id: Mapped[str] = mapped_column(ID, primary_key=True)
    label: Mapped[str] = mapped_column(MID, default="local-capture")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    symbols: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    events_captured: Mapped[int] = mapped_column(Integer, default=0)
    ticks_captured: Mapped[int] = mapped_column(Integer, default=0)
    gaps_detected: Mapped[int] = mapped_column(Integer, default=0)
    coverage_note: Mapped[str | None] = mapped_column(
        Text, default="Locally captured live-stream history; coverage gaps possible."
    )
    status: Mapped[str] = mapped_column(SHORT, default="RUNNING")


class MarketTickCaptured(Base):
    __tablename__ = "market_ticks_captured"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_tick_idem"),
        Index("ix_ticks_symbol_ts", "security_id", "exchange_timestamp"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    capture_session_id: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    security_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    expiry: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ltp: Mapped[float | None] = mapped_column(Float, nullable=True)
    ltq: Mapped[float | None] = mapped_column(Float, nullable=True)
    bid: Mapped[float | None] = mapped_column(Float, nullable=True)
    ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    bid_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    ask_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    open_interest: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_status: Mapped[str] = mapped_column(SHORT, default="LIVE")
    data_mode: Mapped[str] = mapped_column(SHORT, default="LOCAL_CAPTURE")
    exchange_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class MarketQuoteRow(Base):
    __tablename__ = "market_quotes"
    __table_args__ = (Index("ix_quotes_symbol_received", "security_id", "received_at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ID, nullable=False, unique=True)
    symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    exchange_segment: Mapped[str] = mapped_column(SHORT, default="MCX_COMM")
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    ltp: Mapped[float | None] = mapped_column(Float, nullable=True)
    bid: Mapped[float | None] = mapped_column(Float, nullable=True)
    ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    spread_ticks: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    open_interest: Mapped[float | None] = mapped_column(Float, nullable=True)
    percent_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_status: Mapped[str] = mapped_column(SHORT, nullable=False)
    data_mode: Mapped[str] = mapped_column(SHORT, default="LIVE_UPSTREAM")
    is_authentic_market_data: Mapped[bool] = mapped_column(Boolean, default=False)
    provider: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    exchange_timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class MarketDepthSnapshot(Base):
    __tablename__ = "market_depth_snapshots"
    __table_args__ = (Index("ix_depth_symbol_ts", "security_id", "received_at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    levels: Mapped[int] = mapped_column(Integer, default=5)
    buy: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    sell: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    total_buy_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_sell_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    imbalance: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_status: Mapped[str] = mapped_column(SHORT, nullable=False)
    exchange_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class MarketCandle(Base):
    __tablename__ = "market_candles"
    __table_args__ = (
        UniqueConstraint("security_id", "timeframe", "open_time", "data_mode", name="uq_candle"),
        Index("ix_candles_lookup", "canonical_symbol", "timeframe", "open_time"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    open_time: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    close_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    open_interest: Mapped[float | None] = mapped_column(Float, nullable=True)
    closed: Mapped[bool] = mapped_column(Boolean, default=True)
    locally_built: Mapped[bool] = mapped_column(Boolean, default=False)
    data_status: Mapped[str] = mapped_column(SHORT, default="HISTORICAL")
    data_mode: Mapped[str] = mapped_column(SHORT, default="LIVE_UPSTREAM")
    provider: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class IndicatorSnapshot(Base):
    __tablename__ = "indicator_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "security_id", "timeframe", "indicator", "params_hash", "bar_time", name="uq_indicator"
        ),
        Index("ix_indicator_lookup", "symbol", "timeframe", "indicator"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    indicator: Mapped[str] = mapped_column(SHORT, nullable=False)
    params: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    params_hash: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_json: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    bar_time: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    warmup_bars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engine_version: Mapped[str] = mapped_column(String(16), default="1.0.0")
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class DataQualityEvent(Base):
    __tablename__ = "data_quality_events"
    __table_args__ = (Index("ix_dq_symbol_at", "symbol", "observed_at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    symbol: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    security_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    check_name: Mapped[str] = mapped_column(SHORT, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="warning")
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class MarketSession(Base):
    __tablename__ = "market_sessions"
    __table_args__ = (UniqueConstraint("exchange", "trading_date", name="uq_session_date"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    exchange: Mapped[str] = mapped_column(SHORT, default="MCX")
    trading_date: Mapped[date] = mapped_column(Date, nullable=False)
    session_open_ist: Mapped[str] = mapped_column(String(8), default="09:00")
    session_close_ist: Mapped[str] = mapped_column(String(8), default="23:55")
    us_dst_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    phase: Mapped[str] = mapped_column(SHORT, default="CLOSED")
    is_open: Mapped[bool] = mapped_column(Boolean, default=False)
    is_holiday: Mapped[bool] = mapped_column(Boolean, default=False)
    holiday_note: Mapped[str | None] = mapped_column(MID, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    source: Mapped[str] = mapped_column(MID, default="runtime")


# --------------------------------------------------------------------------- #
# News and event intelligence
# --------------------------------------------------------------------------- #
class NewsSource(Base, CreatedAtMixin):
    __tablename__ = "news_sources"

    slug: Mapped[str] = mapped_column(SHORT, primary_key=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    source_grade: Mapped[str] = mapped_column(SHORT, nullable=False)
    homepage_url: Mapped[str | None] = mapped_column(LONG, nullable=True)
    feed_url: Mapped[str | None] = mapped_column(LONG, nullable=True)
    access_method: Mapped[MID] = mapped_column(MID, nullable=False)
    licence_note: Mapped[str] = mapped_column(Text, nullable=False)
    terms_url: Mapped[str | None] = mapped_column(LONG, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_credentials: Mapped[bool] = mapped_column(Boolean, default=False)
    quota_note: Mapped[str | None] = mapped_column(MID, nullable=True)
    retain_content: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class NewsDocumentRow(Base):
    __tablename__ = "news_documents"
    __table_args__ = (
        UniqueConstraint("source_slug", "article_hash", name="uq_doc_source_hash"),
        Index("ix_docs_published", "published_at"),
        Index("ix_docs_canonical", "canonical_url"),
    )

    document_id: Mapped[str] = mapped_column(ID, primary_key=True)
    source_slug: Mapped[str] = mapped_column(SHORT, nullable=False, index=True)
    source_grade: Mapped[str] = mapped_column(SHORT, nullable=False)
    url: Mapped[str] = mapped_column(LONG, nullable=False)
    canonical_url: Mapped[str] = mapped_column(LONG, nullable=False)
    title: Mapped[str] = mapped_column(LONG, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    author: Mapped[str | None] = mapped_column(MID, nullable=True)
    publisher: Mapped[str | None] = mapped_column(MID, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    article_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    extraction_method: Mapped[str] = mapped_column(MID, default="rss")
    is_syndicated: Mapped[bool] = mapped_column(Boolean, default=False)
    syndication_of_url: Mapped[str | None] = mapped_column(LONG, nullable=True)
    rights_metadata: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    raw_payload_ref: Mapped[str | None] = mapped_column(LONG, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class NewsDocumentVersion(Base):
    __tablename__ = "news_document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_no", name="uq_doc_version"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    document_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str | None] = mapped_column(LONG, nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    change_type: Mapped[str] = mapped_column(MID, default="initial")


class NewsEventRow(Base):
    __tablename__ = "news_events"
    __table_args__ = (
        Index("ix_events_time", "published_at"),
        Index("ix_events_category", "category"),
    )

    event_id: Mapped[str] = mapped_column(ID, primary_key=True)
    category: Mapped[str] = mapped_column(SHORT, nullable=False)
    headline: Mapped[str] = mapped_column(LONG, nullable=False)
    event_occurred_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    first_report_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    regions: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    entities: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    commodities: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    severity_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(SHORT, default="unverified")
    source_grade: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    expected_direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    expected_horizon: Mapped[str | None] = mapped_column(String(16), nullable=True)
    independent_source_count: Mapped[int] = mapped_column(Integer, default=0)
    official_confirmation: Mapped[bool] = mapped_column(Boolean, default=False)
    correction_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    retraction_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    is_social_unverified: Mapped[bool] = mapped_column(Boolean, default=False)
    extraction_model: Mapped[str | None] = mapped_column(MID, nullable=True)
    extraction_prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    deterministic_validators_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class NewsEvidenceRow(Base):
    __tablename__ = "news_evidence"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    event_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    document_id: Mapped[str] = mapped_column(ID, nullable=False)
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(LONG, nullable=False)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class NewsEventRelation(Base):
    __tablename__ = "news_event_relations"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    event_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    related_event_id: Mapped[str] = mapped_column(ID, nullable=False)
    relation: Mapped[str] = mapped_column(SHORT, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class NewsEmbedding(Base):
    __tablename__ = "news_embeddings"
    __table_args__ = (Index("ix_embedding_object", "object_type", "object_id"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    object_type: Mapped[str] = mapped_column(SHORT, nullable=False)
    object_id: Mapped[str] = mapped_column(ID, nullable=False)
    model: Mapped[str] = mapped_column(MID, nullable=False)
    dim: Mapped[int] = mapped_column(Integer, nullable=False)
    vector: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class SourceHealthRow(Base):
    __tablename__ = "source_health"

    source_slug: Mapped[str] = mapped_column(SHORT, primary_key=True)
    status: Mapped[str] = mapped_column(SHORT, default="UNKNOWN")
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    documents_last_24h: Mapped[int] = mapped_column(Integer, default=0)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


# --------------------------------------------------------------------------- #
# Quant / agents / LLM
# --------------------------------------------------------------------------- #
class FeatureSetRow(Base, CreatedAtMixin):
    __tablename__ = "feature_sets"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    definition: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    engine_version: Mapped[str] = mapped_column(String(16), default="1.0.0")
    point_in_time_compliant: Mapped[bool] = mapped_column(Boolean, default=True)


class ModelRegistryRow(Base):
    __tablename__ = "model_registry"
    __table_args__ = (Index("ix_model_stage", "name", "stage"),)

    model_id: Mapped[str] = mapped_column(ID, primary_key=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    family: Mapped[str] = mapped_column(MID, nullable=False)
    target: Mapped[str] = mapped_column(MID, nullable=False)
    feature_set_version: Mapped[str] = mapped_column(String(32), nullable=False)
    training_data_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trained_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    stage: Mapped[str] = mapped_column(SHORT, default="CANDIDATE")
    metrics: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    calibration: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    hyperparameters: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    artifact_path: Mapped[str | None] = mapped_column(LONG, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_synthetic_training_data: Mapped[bool] = mapped_column(Boolean, default=False)


class ModelRun(Base):
    __tablename__ = "model_runs"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    model_id: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    run_type: Mapped[str] = mapped_column(MID, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, default="RUNNING")
    metrics: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    params: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    data_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class StrategyDefinition(Base, CreatedAtMixin):
    __tablename__ = "strategy_definitions"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    slug: Mapped[str] = mapped_column(MID, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    family: Mapped[str] = mapped_column(MID, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(MID, default="deterministic_persona")


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"
    __table_args__ = (UniqueConstraint("strategy_id", "version", name="uq_strategy_version"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    strategy_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    code_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parameters: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AgentDefinition(Base, CreatedAtMixin):
    __tablename__ = "agent_definitions"

    agent_id: Mapped[str] = mapped_column(ID, primary_key=True)
    slug: Mapped[str] = mapped_column(MID, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    spec: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    implementation_status: Mapped[str] = mapped_column(SHORT, default="IMPLEMENTED")


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_run_agent_time", "agent_id", "as_of"),)

    run_id: Mapped[str] = mapped_column(ID, primary_key=True)
    agent_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    as_of: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    market_snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    market_data_status: Mapped[str] = mapped_column(SHORT, default="UNAVAILABLE")
    status: Mapped[str] = mapped_column(SHORT, nullable=False)
    abstain_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_features: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    stale_data: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    features_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    produced_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class AgentSignalRow(Base):
    __tablename__ = "agent_signals"
    __table_args__ = (Index("ix_signals_agent_time", "agent_id", "event_time"),)

    signal_id: Mapped[str] = mapped_column(ID, primary_key=True)
    run_id: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    source_type: Mapped[str] = mapped_column(SHORT, nullable=False)
    source_name: Mapped[str] = mapped_column(MID, nullable=False)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    strategy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    direction: Mapped[str] = mapped_column(SHORT, nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    model_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    calibrated_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_type: Mapped[str] = mapped_column(SHORT, default="not_available")
    data_status: Mapped[str] = mapped_column(SHORT, nullable=False)
    provenance_is_authentic: Mapped[bool] = mapped_column(Boolean, default=False)
    event_time: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    market_snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class EnsembleRunRow(Base):
    __tablename__ = "ensemble_runs"

    ensemble_id: Mapped[str] = mapped_column(ID, primary_key=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    as_of: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    aggregation: Mapped[str] = mapped_column(MID, nullable=False)
    net_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    direction: Mapped[str] = mapped_column(SHORT, nullable=False)
    agreement_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    dispersion: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_participants: Mapped[float | None] = mapped_column(Float, nullable=True)
    veto_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    data_status: Mapped[str] = mapped_column(SHORT, nullable=False)
    members: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    correlation_matrix: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class DecisionPacketRow(Base):
    __tablename__ = "decision_packets"

    packet_id: Mapped[str] = mapped_column(ID, primary_key=True)
    decision_task: Mapped[str] = mapped_column(Text, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    market_snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    market_data_status: Mapped[str] = mapped_column(SHORT, nullable=False)
    market_regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    ensemble_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    prompt_template_version: Mapped[str] = mapped_column(String(32), default="decision-v1")
    token_estimate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class LLMDecisionRow(Base):
    __tablename__ = "llm_decisions"
    __table_args__ = (Index("ix_llm_decision_time", "created_at"),)

    decision_id: Mapped[str] = mapped_column(ID, primary_key=True)
    packet_id: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    decision: Mapped[str] = mapped_column(SHORT, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    contract_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    horizon_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decision_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_type: Mapped[str] = mapped_column(SHORT, default="not_available")
    market_regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    thesis_summary: Mapped[str] = mapped_column(Text, nullable=False)
    market_snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    supporting_signal_ids: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    contradicting_signal_ids: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    news_event_ids: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    invalidation_conditions: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    uncertainties: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    proposed_entry_condition: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_stop_condition: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_target_logic: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_risk_validation: Mapped[bool] = mapped_column(Boolean, default=True)
    fallback_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    model: Mapped[str | None] = mapped_column(MID, nullable=True)
    prompt_template_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    prompt_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    usage: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class LLMProviderUsageRow(Base):
    __tablename__ = "llm_provider_usage"
    __table_args__ = (Index("ix_llm_usage_time", "at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    provider: Mapped[str] = mapped_column(SHORT, nullable=False)
    model: Mapped[str | None] = mapped_column(MID, nullable=True)
    operation: Mapped[str] = mapped_column(MID, nullable=False)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error_code: Mapped[str | None] = mapped_column(MID, nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


# --------------------------------------------------------------------------- #
# Risk / execution / results
# --------------------------------------------------------------------------- #
class RiskProfileRow(Base):
    __tablename__ = "risk_profiles"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    name: Mapped[str] = mapped_column(MID, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    policy: Mapped[dict] = mapped_column(JSONColumn, nullable=False)
    config_fingerprint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class RiskCheckRow(Base):
    __tablename__ = "risk_checks"
    __table_args__ = (Index("ix_risk_check_decision", "risk_decision_id"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    risk_decision_id: Mapped[str] = mapped_column(ID, nullable=False)
    rule_id: Mapped[str] = mapped_column(MID, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    verdict_if_failed: Mapped[str] = mapped_column(SHORT, default="BLOCK")
    observed: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    threshold: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class RiskDecisionRow(Base):
    __tablename__ = "risk_decisions"
    __table_args__ = (Index("ix_risk_dec_verdict", "verdict", "evaluated_at"),)

    risk_decision_id: Mapped[str] = mapped_column(ID, primary_key=True)
    verdict: Mapped[str] = mapped_column(SHORT, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    side: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    decision_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    lots: Mapped[int] = mapped_column(Integer, default=0)
    sizing: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    context: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    failed_rules: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    review_rules: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(16), default="1.0.0")
    config_fingerprint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    authentic_market_data: Mapped[bool] = mapped_column(Boolean, default=False)
    is_simulation: Mapped[bool] = mapped_column(Boolean, default=False)
    evaluated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class TradeProposalRow(Base):
    __tablename__ = "trade_proposals"

    trade_proposal_id: Mapped[str] = mapped_column(ID, primary_key=True)
    decision_id: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    risk_decision_id: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    side: Mapped[str] = mapped_column(SHORT, nullable=False)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), default="LIMIT")
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    reference_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_risk_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_cost_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    agent_ids: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    market_snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    simulated_data: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class ApprovalEventRow(Base):
    __tablename__ = "approval_events"
    __table_args__ = (Index("ix_approval_order", "client_order_id"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    client_order_id: Mapped[str] = mapped_column(ID, nullable=False)
    action: Mapped[str] = mapped_column(SHORT, nullable=False)
    ticket_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(MID, nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    ticket_snapshot: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class OrderRow(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_order_idem"),
        Index("ix_order_status", "status", "created_at"),
    )

    client_order_id: Mapped[str] = mapped_column(ID, primary_key=True)
    exchange_order_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    asset_class: Mapped[str | None] = mapped_column(String(16), nullable=True, default="option")
    option_type: Mapped[str | None] = mapped_column(String(4), nullable=True)
    strike_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    trading_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    position_effect: Mapped[str | None] = mapped_column(String(16), nullable=True)
    units_per_lot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tick_size_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_trigger: Mapped[str | None] = mapped_column(String(32), nullable=True)
    side: Mapped[str] = mapped_column(SHORT, nullable=False)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    reference_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, nullable=False)
    origin: Mapped[str] = mapped_column(SHORT, default="PAPER")
    trade_proposal_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    risk_decision_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    filled_lots: Mapped[int] = mapped_column(Integer, default=0)
    average_fill_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    fees_inr: Mapped[float] = mapped_column(Float, default=0.0)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    simulated_data: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class OrderEventRow(Base):
    __tablename__ = "order_events"
    __table_args__ = (Index("ix_order_event_order", "client_order_id", "at"),)

    event_id: Mapped[str] = mapped_column(ID, primary_key=True)
    client_order_id: Mapped[str] = mapped_column(ID, nullable=False)
    event_type: Mapped[str] = mapped_column(MID, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, nullable=False)
    exchange_order_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    source: Mapped[str] = mapped_column(MID, default="paper_broker")
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class FillRow(Base):
    __tablename__ = "fills"
    __table_args__ = (Index("ix_fill_order", "client_order_id"),)

    fill_id: Mapped[str] = mapped_column(ID, primary_key=True)
    client_order_id: Mapped[str] = mapped_column(ID, nullable=False)
    exchange_order_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    trading_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    option_type: Mapped[str | None] = mapped_column(String(4), nullable=True)
    strike_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    position_effect: Mapped[str | None] = mapped_column(String(16), nullable=True)
    side: Mapped[str] = mapped_column(SHORT, nullable=False)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    fees_inr: Mapped[float] = mapped_column(Float, default=0.0)
    slippage_ticks: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_partial: Mapped[bool] = mapped_column(Boolean, default=False)
    liquidity: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    filled_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class PositionRow(Base):
    __tablename__ = "positions"
    __table_args__ = (Index("ix_position_status", "status", "opened_at"),)

    position_id: Mapped[str] = mapped_column(ID, primary_key=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    canonical_symbol: Mapped[str] = mapped_column(MID, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    asset_class: Mapped[str | None] = mapped_column(String(16), nullable=True, default="option")
    option_type: Mapped[str | None] = mapped_column(String(4), nullable=True)
    strike_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    trading_symbol: Mapped[str | None] = mapped_column(MID, nullable=True)
    position_effect: Mapped[str | None] = mapped_column(String(16), nullable=True)
    units_per_lot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    realized_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True, default=0.0)
    fees_inr: Mapped[float | None] = mapped_column(Float, nullable=True, default=0.0)
    origin: Mapped[str | None] = mapped_column(SHORT, nullable=True, default="PAPER")
    side: Mapped[str] = mapped_column(SHORT, nullable=False)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_average_price: Mapped[float] = mapped_column(Float, nullable=False)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    agent_ids: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    exit_average_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(MID, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, default="OPEN")
    market_snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    trade_proposal_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    simulated_data: Mapped[bool] = mapped_column(Boolean, default=False)
    mae_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mfe_inr: Mapped[float | None] = mapped_column(Float, nullable=True)


class PositionMarkRow(Base):
    __tablename__ = "position_marks"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    position_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    marked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    ltp: Mapped[float | None] = mapped_column(Float, nullable=True)
    unrealized_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mae_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mfe_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_status: Mapped[str | None] = mapped_column(SHORT, nullable=True)


class TradeLot(Base):
    __tablename__ = "trade_lots"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    position_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    entry_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TradeResultRow(Base):
    __tablename__ = "trade_results"
    __table_args__ = (Index("ix_trade_result_time", "closed_at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    position_id: Mapped[str] = mapped_column(ID, nullable=False, unique=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    side: Mapped[str] = mapped_column(SHORT, nullable=False)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_average_price: Mapped[float] = mapped_column(Float, nullable=False)
    exit_average_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    costs_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mae_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mfe_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    holding_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(MID, nullable=True)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    agent_ids: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    market_regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    costs_configured: Mapped[bool] = mapped_column(Boolean, default=False)
    data_status: Mapped[str] = mapped_column(SHORT, default="UNAVAILABLE")
    simulated_data: Mapped[bool] = mapped_column(Boolean, default=False)
    opened_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class PnlLedger(Base):
    __tablename__ = "pnl_ledger"
    __table_args__ = (Index("ix_pnl_time", "at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    entry_type: Mapped[str] = mapped_column(MID, nullable=False)
    amount_inr: Mapped[float] = mapped_column(Float, nullable=False)
    balance_after_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    reference_type: Mapped[str | None] = mapped_column(MID, nullable=True)
    reference_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class FeeRow(Base):
    __tablename__ = "fees"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    order_ref: Mapped[str | None] = mapped_column(ID, nullable=True, index=True)
    fill_ref: Mapped[str | None] = mapped_column(ID, nullable=True)
    fee_type: Mapped[str] = mapped_column(MID, nullable=False)
    amount_inr: Mapped[float] = mapped_column(Float, nullable=False)
    rate_bps: Mapped[float | None] = mapped_column(Float, nullable=True)
    config_source: Mapped[str | None] = mapped_column(MID, nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    run_id: Mapped[str] = mapped_column(ID, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    matched_orders: Mapped[int] = mapped_column(Integer, default=0)
    matched_fills: Mapped[int] = mapped_column(Integer, default=0)
    matched_positions: Mapped[int] = mapped_column(Integer, default=0)
    discrepancy_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(SHORT, default="OK")
    discrepancies: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    notes: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)


class KillSwitchEvent(Base):
    __tablename__ = "kill_switch_events"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor: Mapped[str | None] = mapped_column(MID, nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


# --------------------------------------------------------------------------- #
# Research / learning
# --------------------------------------------------------------------------- #
class BacktestRunRow(Base):
    __tablename__ = "backtest_runs"

    run_id: Mapped[str] = mapped_column(ID, primary_key=True)
    run_label: Mapped[str] = mapped_column(MID, nullable=False)
    strategy_id: Mapped[str] = mapped_column(MID, nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, default="COMPLETED")
    engine: Mapped[str] = mapped_column(MID, default="stillworks-event-backtester")
    engine_version: Mapped[str] = mapped_column(String(16), default="1.0.0")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cost_model_configured: Mapped[bool] = mapped_column(Boolean, default=False)
    leakage_checks_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    config: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    metrics: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    warnings: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    simulated_data: Mapped[bool] = mapped_column(Boolean, default=True)


class BacktestTradeRow(Base):
    __tablename__ = "backtest_trades"
    __table_args__ = (Index("ix_bt_trade_run", "run_id", "entry_time"),)

    trade_id: Mapped[str] = mapped_column(ID, primary_key=True)
    run_id: Mapped[str] = mapped_column(ID, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    side: Mapped[str] = mapped_column(SHORT, nullable=False)
    lots: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_time: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    exit_time: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_reason: Mapped[str | None] = mapped_column(MID, nullable=True)
    gross_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    costs_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mae_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    mfe_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    holding_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    market_regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    slippage_ticks: Mapped[float | None] = mapped_column(Float, nullable=True)
    partial_fills: Mapped[int] = mapped_column(Integer, default=0)


class SimulationRunRow(Base):
    __tablename__ = "simulation_runs"

    sim_id: Mapped[str] = mapped_column(ID, primary_key=True)
    sim_label: Mapped[str] = mapped_column(MID, nullable=False)
    strategy_id: Mapped[str] = mapped_column(MID, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    method: Mapped[str] = mapped_column(MID, nullable=False)
    paths: Mapped[int] = mapped_column(Integer, default=0)
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    config: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    outcome: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    is_calibrated_probability: Mapped[bool] = mapped_column(Boolean, default=False)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class SimulationPathSummary(Base):
    __tablename__ = "simulation_paths_summary"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    sim_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    bucket: Mapped[str] = mapped_column(MID, nullable=False)
    paths: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)


class WalkForwardRunRow(Base):
    __tablename__ = "walk_forward_runs"

    run_id: Mapped[str] = mapped_column(ID, primary_key=True)
    strategy_id: Mapped[str] = mapped_column(MID, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, default="COMPLETED")
    folds: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    aggregate_validation_metric: Mapped[float | None] = mapped_column(Float, nullable=True)
    holdout_metric: Mapped[float | None] = mapped_column(Float, nullable=True)
    holdout_untouched: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class ModelEvaluationRow(Base):
    __tablename__ = "model_evaluations"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    model_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    dataset_label: Mapped[str] = mapped_column(MID, nullable=False)
    evaluation_type: Mapped[str] = mapped_column(MID, default="holdout")
    metrics: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    sample_size: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    notes: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)


class StrategyPerformanceSnapshot(Base):
    __tablename__ = "strategy_performance_snapshots"
    __table_args__ = (
        Index("ix_perf_lookup", "strategy_id", "agent_id", "regime", "horizon"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    strategy_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    agent_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    horizon: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    period_start: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_status: Mapped[str] = mapped_column(SHORT, default="UNAVAILABLE")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class ModelPromotionRow(Base):
    __tablename__ = "model_promotions"

    promotion_id: Mapped[str] = mapped_column(ID, primary_key=True)
    model_id: Mapped[str] = mapped_column(ID, nullable=False, index=True)
    from_stage: Mapped[str] = mapped_column(SHORT, nullable=False)
    to_stage: Mapped[str] = mapped_column(SHORT, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, nullable=False)
    requested_by: Mapped[str | None] = mapped_column(MID, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(MID, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    evidence: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    rollback_of: Mapped[str | None] = mapped_column(ID, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class DailyReportRow(Base):
    __tablename__ = "daily_reports"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


# --------------------------------------------------------------------------- #
# Ops / audit / auth
# --------------------------------------------------------------------------- #
class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_at", "at"), Index("ix_audit_entity", "entity_type", "entity_id"))

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    actor: Mapped[str | None] = mapped_column(MID, nullable=True)
    actor_role: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    action: Mapped[str] = mapped_column(MID, nullable=False)
    entity_type: Mapped[str] = mapped_column(MID, nullable=False)
    entity_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    before: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(MID, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)


class UserAccount(Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(SHORT, primary_key=True)
    display_name: Mapped[str | None] = mapped_column(MID, nullable=True)
    role: Mapped[str] = mapped_column(SHORT, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(MID, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    session_id: Mapped[str] = mapped_column(ID, primary_key=True)
    username: Mapped[str] = mapped_column(SHORT, nullable=False, index=True)
    role: Mapped[str] = mapped_column(SHORT, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    ip_address: Mapped[str | None] = mapped_column(MID, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(LONG, nullable=True)


class JobRun(Base):
    __tablename__ = "job_runs"
    __table_args__ = (Index("ix_job_name_time", "job_name", "started_at"),)

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    job_name: Mapped[str] = mapped_column(MID, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, default="RUNNING")
    detail: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ConfigChange(Base):
    __tablename__ = "config_changes"

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    actor: Mapped[str | None] = mapped_column(MID, nullable=True)
    setting_key: Mapped[str] = mapped_column(MID, nullable=False)
    old_value: Mapped[str | None] = mapped_column(LONG, nullable=True)
    new_value: Mapped[str | None] = mapped_column(LONG, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class FeatureSnapshotRow(Base):
    """Point-in-time feature snapshot used by agents and backtests."""

    __tablename__ = "feature_snapshots"
    __table_args__ = (
        UniqueConstraint("security_id", "timeframe", "as_of", "feature_set_version", name="uq_feature_snap"),
    )

    id: Mapped[str] = mapped_column(ID, primary_key=True)
    symbol: Mapped[str] = mapped_column(SHORT, nullable=False)
    security_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    as_of: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    feature_set_version: Mapped[str] = mapped_column(String(32), nullable=False)
    values: Mapped[dict] = mapped_column(JSONColumn, nullable=False)
    missing: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    market_regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    data_status: Mapped[str] = mapped_column(SHORT, default="HISTORICAL")
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class DataCollectionJobRow(Base):
    """Resumable historical candle backfill job state."""

    __tablename__ = "data_collection_jobs"
    __table_args__ = (Index("ix_dcj_inst_tf", "instrument", "timeframe", "started_at"),)

    job_id: Mapped[str] = mapped_column(ID, primary_key=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    contract_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    requested_start: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    requested_end: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    actual_start: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    actual_end: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cursor_end: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    records_received: Mapped[int] = mapped_column(Integer, default=0)
    records_inserted: Mapped[int] = mapped_column(Integer, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_detected: Mapped[int] = mapped_column(Integer, default=0)
    invalid_records: Mapped[int] = mapped_column(Integer, default=0)
    missing_intervals: Mapped[int] = mapped_column(Integer, default=0)
    source_provider: Mapped[str] = mapped_column(SHORT, default="mcx-live")
    status: Mapped[str] = mapped_column(SHORT, default="QUEUED")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class OptionsChainSnapshotRow(Base):
    """Timestamped MCX option chain snapshot (never retroactively fabricated)."""

    __tablename__ = "options_chain_snapshots"
    __table_args__ = (Index("ix_opt_snap_root_time", "root", "captured_at"),)

    snapshot_id: Mapped[str] = mapped_column(ID, primary_key=True)
    root: Mapped[str] = mapped_column(SHORT, nullable=False)
    expiry: Mapped[str] = mapped_column(String(16), nullable=False)
    underlying_ltp: Mapped[float | None] = mapped_column(Float, nullable=True)
    atm_strike: Mapped[float | None] = mapped_column(Float, nullable=True)
    pcr: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_pain_strike: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_call_oi: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_put_oi: Mapped[float | None] = mapped_column(Float, nullable=True)
    iv_skew: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_status: Mapped[str] = mapped_column(SHORT, default="LIVE")
    legs_payload: Mapped[list | None] = mapped_column(JSONColumn, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class DatasetVersionRow(Base):
    """Reproducible point-in-time feature dataset version."""

    __tablename__ = "dataset_versions"

    dataset_id: Mapped[str] = mapped_column(ID, primary_key=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    feature_version: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    start_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    end_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class AgentAttributionRunRow(Base):
    """Persisted 20-agent performance, correlation & leave-one-out attribution run."""

    __tablename__ = "agent_attribution_runs"

    run_id: Mapped[str] = mapped_column(ID, primary_key=True)
    dataset_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


class NewsMarketReactionRow(Base):
    """Event-study market reaction over configurable post-event horizons."""

    __tablename__ = "news_market_reactions"
    __table_args__ = (Index("ix_nmr_event_horizon", "event_id", "horizon"),)

    reaction_id: Mapped[str] = mapped_column(ID, primary_key=True)
    event_id: Mapped[str] = mapped_column(ID, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    initial_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    subsequent_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_favorable_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_adverse_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    regime: Mapped[str | None] = mapped_column(MID, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc)


# --------------------------------------------------------------------------- #
# Phase 6: Durable Async Research Jobs & Collector Operations
# --------------------------------------------------------------------------- #
class ResearchJobRow(Base):
    """Durable, lease-managed asynchronous research job."""

    __tablename__ = "research_jobs"
    __table_args__ = (
        Index("ix_rjob_status_created", "status", "created_at"),
        Index("ix_rjob_type_created", "job_type", "created_at"),
        Index("ix_rjob_lease", "status", "lease_expires_at"),
    )

    job_id: Mapped[str] = mapped_column(ID, primary_key=True)
    job_type: Mapped[str] = mapped_column(SHORT, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, nullable=False, default="QUEUED")
    actor: Mapped[str] = mapped_column(SHORT, nullable=False, default="system")
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False, default="CRUDEOIL")
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False, default="15m")
    dataset_version: Mapped[str | None] = mapped_column(ID, nullable=True)
    cost_schedule_version: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    code_version: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    params_json: Mapped[dict] = mapped_column(JSONColumn, nullable=False)
    progress_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    stage: Mapped[str | None] = mapped_column(MID, nullable=True)
    stage_detail: Mapped[str | None] = mapped_column(LONG, nullable=True)
    worker_id: Mapped[str | None] = mapped_column(MID, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_summary: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    result_ref: Mapped[str | None] = mapped_column(ID, nullable=True)
    runtime_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)


class ResearchJobEventRow(Base):
    """Ordered stage/checkpoint log for a durable research job."""

    __tablename__ = "research_job_events"
    __table_args__ = (Index("ix_rjob_ev_job_at", "job_id", "at"),)

    event_id: Mapped[str] = mapped_column(ID, primary_key=True)
    job_id: Mapped[str] = mapped_column(ID, ForeignKey("research_jobs.job_id", ondelete="CASCADE"), nullable=False)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)
    stage: Mapped[str] = mapped_column(MID, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, nullable=False)
    progress_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str | None] = mapped_column(LONG, nullable=True)


class WorkerHeartbeatRow(Base):
    """Latest health & concurrency state for each research worker instance."""

    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(MID, primary_key=True)
    version: Mapped[str] = mapped_column(SHORT, nullable=False, default="unknown")
    status: Mapped[str] = mapped_column(SHORT, nullable=False, default="IDLE")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)
    last_heartbeat_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)
    current_job_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_completed_job_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    last_error: Mapped[str | None] = mapped_column(LONG, nullable=True)


class OptionsCollectionRunRow(Base):
    """Durable prospective options snapshot collection audit & restart-safe deduplication."""

    __tablename__ = "options_collection_runs"
    __table_args__ = (
        UniqueConstraint("bucket_key", name="uq_opt_col_bucket"),
        Index("ix_opt_col_root_at", "root", "attempted_at"),
    )

    run_id: Mapped[str] = mapped_column(ID, primary_key=True)
    root: Mapped[str] = mapped_column(SHORT, nullable=False)
    bucket_key: Mapped[str] = mapped_column(MID, nullable=False)
    snapshot_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, nullable=False)
    legs_requested: Mapped[int] = mapped_column(Integer, default=0)
    legs_validated: Mapped[int] = mapped_column(Integer, default=0)
    legs_rejected: Mapped[int] = mapped_column(Integer, default=0)
    source_provider: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    error_message: Mapped[str | None] = mapped_column(LONG, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)


class TickRecordingSessionRow(Base):
    """Durable recording session metadata for local tick capture."""

    __tablename__ = "tick_recording_sessions"

    session_id: Mapped[str] = mapped_column(ID, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, nullable=False, default="RUNNING")
    stop_reason: Mapped[str | None] = mapped_column(MID, nullable=True)
    recorded_count: Mapped[int] = mapped_column(Integer, default=0)
    dropped_count: Mapped[int] = mapped_column(Integer, default=0)
    bytes_written: Mapped[int] = mapped_column(Integer, default=0)
    files_count: Mapped[int] = mapped_column(Integer, default=0)
    last_tick_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ShadowDecisionRow(Base):
    """Gate 6: Immutable shadow observation decision & point-in-time outcome ledger."""

    __tablename__ = "shadow_decisions"
    __table_args__ = (Index("ix_shd_inst_status", "instrument", "status", "created_at"),)

    decision_id: Mapped[str] = mapped_column(ID, primary_key=True)
    decision_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    security_id: Mapped[str | None] = mapped_column(SHORT, nullable=True)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    dataset_version: Mapped[str | None] = mapped_column(ID, nullable=True)
    regime: Mapped[str] = mapped_column(SHORT, nullable=False)
    regime_version: Mapped[str] = mapped_column(SHORT, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    entry_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_horizon_bars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overlap_group_id: Mapped[str | None] = mapped_column(ID, nullable=True)
    hypothetical_gross_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    hypothetical_net_pnl_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_schedule_version: Mapped[str] = mapped_column(SHORT, nullable=False)
    risk_verdict: Mapped[str] = mapped_column(SHORT, nullable=False, default="NOT_EVALUATED")
    no_trade_reason: Mapped[str | None] = mapped_column(LONG, nullable=True)
    status: Mapped[str] = mapped_column(SHORT, nullable=False, default="OPEN")
    feature_cutoff_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    outcome_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)


class HypothesisRegistryRow(Base):
    """Gate 4: Pre-registered strategy/ML evaluation hypothesis."""

    __tablename__ = "hypothesis_registry"
    __table_args__ = (Index("ix_hyp_family_created", "family", "created_at"),)

    hypothesis_id: Mapped[str] = mapped_column(ID, primary_key=True)
    family: Mapped[str] = mapped_column(SHORT, nullable=False)
    title: Mapped[str] = mapped_column(LONG, nullable=False)
    strategy_id: Mapped[str] = mapped_column(SHORT, nullable=False)
    instrument: Mapped[str] = mapped_column(SHORT, nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    primary_metric: Mapped[str] = mapped_column(SHORT, nullable=False, default="net_expectancy_inr")
    cost_schedule_version: Mapped[str] = mapped_column(SHORT, nullable=False, default="mcx-crude-2026-v1")
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    params_json: Mapped[dict] = mapped_column(JSONColumn, nullable=False)
    status: Mapped[str] = mapped_column(SHORT, nullable=False, default="REGISTERED")
    result_summary: Mapped[dict | None] = mapped_column(JSONColumn, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=timeutil.now_utc, nullable=False)

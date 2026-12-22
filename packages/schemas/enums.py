"""Canonical enumerations shared across every bounded context.

These enums are part of the public cross-module contract. Additions are
backwards compatible; renames/removals require a schema-version bump and a
migration note in ``docs/architecture/contracts.md``.
"""

from __future__ import annotations

from enum import StrEnum

SCHEMA_VERSION = "1.0.0"


class TradingMode(StrEnum):
    """Server-side operating modes.

    There is deliberately no ``AUTO_LIVE`` mode in this project phase.
    """

    RESEARCH_ONLY = "RESEARCH_ONLY"
    PAPER = "PAPER"
    LIVE_DISABLED = "LIVE_DISABLED"
    LIVE_APPROVAL_REQUIRED = "LIVE_APPROVAL_REQUIRED"


class DataStatus(StrEnum):
    """Upstream market-data freshness status."""

    LIVE = "LIVE"
    STALE = "STALE"
    HISTORICAL = "HISTORICAL"
    DELAYED = "DELAYED"
    UNAVAILABLE = "UNAVAILABLE"
    #: StillWorks extension. Used only by the synthetic/fixture market-data
    #: adapter. A SIMULATED quote is never authentic market data and can never
    #: authorise a live order.
    SIMULATED = "SIMULATED"


#: Statuses whose prices may be used for real-time signal generation.
REALTIME_QUALIFYING_STATUSES: frozenset[DataStatus] = frozenset({DataStatus.LIVE})
#: Statuses that must block any order proposal.
BLOCKING_DATA_STATUSES: frozenset[DataStatus] = frozenset(
    {DataStatus.STALE, DataStatus.UNAVAILABLE, DataStatus.DELAYED, DataStatus.SIMULATED}
)


class DataMode(StrEnum):
    """Where a record came from. Drives honesty labelling in the UI and API."""

    #: Authentic market data from the MCX market-data service.
    LIVE_UPSTREAM = "LIVE_UPSTREAM"
    #: Captured by this platform from the live socket (locally captured history).
    LOCAL_CAPTURE = "LOCAL_CAPTURE"
    #: Replayed from a recorded, anonymised fixture bundle.
    RECORDED_FIXTURE = "RECORDED_FIXTURE"
    #: Deterministically generated demo data. Never authentic market data.
    SYNTHETIC_DEMO = "SYNTHETIC_DEMO"
    #: Operator supplied data file (imported for research).
    IMPORTED = "IMPORTED"


AUTHENTIC_DATA_MODES: frozenset[DataMode] = frozenset({DataMode.LIVE_UPSTREAM, DataMode.LOCAL_CAPTURE})


class Exchange(StrEnum):
    MCX = "MCX"


class ExchangeSegment(StrEnum):
    MCX_COMM = "MCX_COMM"


class InstrumentRoot(StrEnum):
    CRUDEOIL = "CRUDEOIL"
    CRUDEOILM = "CRUDEOILM"


class AssetClass(StrEnum):
    FUTURE = "future"
    OPTION = "option"


class OptionType(StrEnum):
    CE = "CE"
    PE = "PE"


class Timeframe(StrEnum):
    """Candle timeframes documented as supported by the active provider."""

    M1 = "1m"
    M3 = "3m"
    M5 = "5m"
    M10 = "10m"
    M15 = "15m"
    M30 = "30m"
    H1 = "1h"
    D1 = "1d"


class Direction(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    NO_TRADE = "NO_TRADE"


class DecisionAction(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    NO_TRADE = "NO_TRADE"


class ConfidenceType(StrEnum):
    UNCALIBRATED = "uncalibrated"
    CALIBRATED = "calibrated"
    NOT_AVAILABLE = "not_available"


class Horizon(StrEnum):
    INTRADAY_5M = "5m"
    INTRADAY_15M = "15m"
    INTRADAY_30M = "30m"
    INTRADAY_60M = "60m"
    SESSION = "session"
    MULTI_SESSION = "multi_session"


class RiskVerdict(StrEnum):
    PASS = "PASS"
    BLOCK = "BLOCK"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class OrderSide(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class PositionEffect(StrEnum):
    OPEN_LONG = "OPEN_LONG"
    CLOSE_LONG = "CLOSE_LONG"
    OPEN_SHORT = "OPEN_SHORT"
    CLOSE_SHORT = "CLOSE_SHORT"


class OrderType(StrEnum):
    #: Deliberately small allowlist. MCX algo rules restrict order types; the
    #: allowlist is configured from verified broker/exchange documentation.
    LIMIT = "LIMIT"
    MARKET = "MARKET"


class OrderStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUBMITTED = "SUBMITTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


class OrderOrigin(StrEnum):
    PAPER = "PAPER"
    LIVE = "LIVE"


class ExitReason(StrEnum):
    TARGET = "TARGET"
    STOP = "STOP"
    TIME_EXIT = "TIME_EXIT"
    MANUAL = "MANUAL"
    RISK_FORCED = "RISK_FORCED"
    KILL_SWITCH = "KILL_SWITCH"
    EXPIRY = "EXPIRY"
    SESSION_CLOSE = "SESSION_CLOSE"


class NewsCategory(StrEnum):
    SUPPLY_DISRUPTION = "supply_disruption"
    INVENTORY = "inventory"
    PRODUCTION = "production"
    OPEC_POLICY = "opec_policy"
    SANCTIONS = "sanctions"
    CONFLICT = "conflict"
    SHIPPING_CHOKEPOINT = "shipping_chokepoint"
    REFINERY = "refinery"
    WEATHER = "weather"
    MACRO_FX = "macro_fx"
    DEMAND = "demand"
    REGULATORY = "regulatory"
    LOGISTICS = "logistics"
    OTHER = "other"


class SourceGrade(StrEnum):
    """Source hierarchy used for corroboration accounting."""

    OFFICIAL_PRIMARY = "official_primary"
    ESTABLISHED_PUBLISHER = "established_publisher"
    SECONDARY_REPORT = "secondary_report"
    SOCIAL_UNVERIFIED = "social_unverified"


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    SINGLE_SOURCE = "single_source"
    CORROBORATED = "corroborated"
    OFFICIALLY_CONFIRMED = "officially_confirmed"
    CONTRADICTED = "contradicted"
    RETRACTED = "retracted"
    CORRECTED = "corrected"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TradingSessionPhase(StrEnum):
    CLOSED = "CLOSED"
    PRE_OPEN = "PRE_OPEN"
    OPEN = "OPEN"
    CLOSING = "CLOSING"
    HOLIDAY = "HOLIDAY"


class AgentStatus(StrEnum):
    OK = "OK"
    ABSTAINED = "ABSTAINED"
    STALE_DATA = "STALE_DATA"
    ERROR = "ERROR"
    DISABLED = "DISABLED"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


class ModelStage(StrEnum):
    CANDIDATE = "CANDIDATE"
    CHALLENGER = "CHALLENGER"
    CHAMPION = "CHAMPION"
    RETIRED = "RETIRED"


class PromotionStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ROLLED_BACK = "ROLLED_BACK"


class CapabilityStatus(StrEnum):
    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    UNKNOWN = "UNKNOWN"
    UNCONFIGURED = "UNCONFIGURED"

"""Timezone-safe time helpers.

Rules enforced everywhere in the platform:

* Every persisted instant is an aware UTC ``datetime``.
* Exchange time and local receive time are stored separately.
* Display time uses ``settings.display_timezone`` (default ``Asia/Kolkata``).
* Naive datetimes are rejected at the schema boundary -- never silently
  assumed to be UTC or IST.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC_TZ = UTC

#: MCX crude oil session windows in IST (documented by the market-data service).
SESSION_START_IST = time(9, 0)
#: US daylight-saving active window uses 23:30 IST close, otherwise 23:55 IST.
SESSION_END_IST_DST = time(23, 30)
SESSION_END_IST_STD = time(23, 55)


def now_utc() -> datetime:
    return datetime.now(UTC_TZ)


def to_utc(value: datetime) -> datetime:
    """Convert an aware datetime to UTC. Reject naive datetimes."""

    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise ValueError("naive datetime rejected: timestamps must be timezone-aware")
    return value.astimezone(UTC_TZ)


def to_ist(value: datetime) -> datetime:
    return to_utc(value).astimezone(IST)


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 string into an aware UTC datetime.

    Accepts a trailing ``Z``. Naive input raises ``ValueError``.
    """

    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return to_utc(parsed)


def iso_utc(value: datetime) -> str:
    return to_utc(value).isoformat().replace("+00:00", "Z")


def iso_ist(value: datetime) -> str:
    return to_ist(value).isoformat()


def epoch_ms(value: datetime) -> int:
    return int(to_utc(value).timestamp() * 1000)


def from_epoch_ms(value: int | float) -> datetime:
    return datetime.fromtimestamp(float(value) / 1000.0, tz=UTC_TZ)


def is_weekday_ist(value: datetime) -> bool:
    return to_ist(value).weekday() < 5


def ist_date(value: datetime) -> date:
    return to_ist(value).date()


def session_end_ist(us_dst_active: bool) -> time:
    return SESSION_END_IST_DST if us_dst_active else SESSION_END_IST_STD


def session_window_ist(us_dst_active: bool) -> tuple[time, time]:
    return SESSION_START_IST, session_end_ist(us_dst_active)


def in_session_ist(value: datetime, us_dst_active: bool) -> bool:
    """Return True when the IST clock time of ``value`` is inside the session.

    Weekends are excluded. Public holidays are handled by the trading
    calendar module (this helper is calendar-agnostic on purpose).
    """

    local = to_ist(value)
    if local.weekday() >= 5:
        return False
    start, end = session_window_ist(us_dst_active)
    return start <= local.time() <= end


def us_dst_active(value: datetime) -> bool:
    """Best-effort US Eastern DST detection used only for the IST close time.

    The authoritative close time is verified from the market-data service
    ``/api/v1/status`` payload at runtime; this helper is a documented
    fallback for offline/replay mode.
    """

    # US DST: second Sunday in March 02:00 -> first Sunday in November 02:00.
    local_date = ist_date(value)
    year = local_date.year
    march_first = date(year, 3, 1)
    second_sunday_march = march_first + timedelta(days=(6 - march_first.weekday()) % 7 + 7)
    nov_first = date(year, 11, 1)
    first_sunday_nov = nov_first + timedelta(days=(6 - nov_first.weekday()) % 7)
    return second_sunday_march <= local_date < first_sunday_nov


def floor_to_timeframe(value: datetime, minutes: int) -> datetime:
    """Floor an instant to the start of a ``minutes``-wide candle bucket."""

    if minutes <= 0:
        raise ValueError("minutes must be positive")
    utc_value = to_utc(value)
    total = utc_value.hour * 60 + utc_value.minute
    floored = (total // minutes) * minutes
    return utc_value.replace(hour=floored // 60, minute=floored % 60, second=0, microsecond=0)


TIMEFRAME_MINUTES: dict[str, int] = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "1d": 1440,
}


def timeframe_minutes(timeframe: str) -> int:
    try:
        return TIMEFRAME_MINUTES[timeframe]
    except KeyError as exc:
        raise ValueError(f"unsupported timeframe: {timeframe}") from exc

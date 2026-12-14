"""Deterministic market-data quality validators.

Checks OHLC consistency, duplicates, out-of-order timestamps, gaps,
stale feeds, price spikes, and closed/unclosed bar enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from packages.common import timeutil
from packages.schemas.enums import DataStatus, REALTIME_QUALIFYING_STATUSES
from packages.schemas.market import Candle, MarketQuote


@dataclass(frozen=True)
class QualityCheckResult:
    ok: bool
    issues: list[str] = field(default_factory=list)
    duplicates_removed: int = 0
    out_of_order_count: int = 0
    gap_count: int = 0
    unclosed_count: int = 0


def validate_quote_freshness(
    quote: MarketQuote,
    *,
    now: datetime | None = None,
    stale_threshold_ms: int = 15_000,
    allow_simulated: bool = False,
) -> QualityCheckResult:
    issues: list[str] = []
    ref_now = now or timeutil.now_utc()
    age_ms = int((ref_now - quote.exchange_timestamp).total_seconds() * 1000)

    if quote.data_status not in REALTIME_QUALIFYING_STATUSES:
        if not (allow_simulated and quote.data_status == DataStatus.SIMULATED):
            issues.append(f"non_qualifying_data_status:{quote.data_status.value}")

    if age_ms > stale_threshold_ms and not (allow_simulated and quote.data_status == DataStatus.SIMULATED):
        issues.append(f"stale_quote:age_ms={age_ms}>threshold={stale_threshold_ms}")

    if quote.data.ltp is None or quote.data.ltp <= 0:
        issues.append("missing_or_invalid_ltp")

    if quote.data.bid is not None and quote.data.ask is not None and quote.data.bid > quote.data.ask:
        issues.append("crossed_book:bid>ask")

    return QualityCheckResult(ok=len(issues) == 0, issues=issues)


def validate_candle_series(
    candles: list[Candle],
    *,
    expected_step_seconds: int | None = None,
    max_single_bar_return_pct: float = 0.25,
    require_closed: bool = True,
) -> tuple[list[Candle], QualityCheckResult]:
    """Validate, deduplicate, and check ordering/gaps/spikes on candles."""

    issues: list[str] = []
    seen_ms: set[int] = set()
    deduped: list[Candle] = []
    duplicates = 0
    out_of_order = 0
    gaps = 0
    unclosed = 0

    prev_ms: int | None = None
    prev_close: float | None = None

    for c in candles:
        if not c.closed:
            unclosed += 1
            if require_closed:
                issues.append(f"unclosed_bar_excluded:{c.time_ms}")
                continue
        if c.time_ms in seen_ms:
            duplicates += 1
            issues.append(f"duplicate_bar:{c.time_ms}")
            continue
        seen_ms.add(c.time_ms)

        if prev_ms is not None:
            if c.time_ms < prev_ms:
                out_of_order += 1
                issues.append(f"out_of_order_bar:{c.time_ms}<{prev_ms}")
            elif expected_step_seconds is not None and (c.time_ms - prev_ms) > expected_step_seconds * 1000 * 1.5:
                gaps += 1
                issues.append(f"candle_gap:{prev_ms}->{c.time_ms}")

        if prev_close is not None and prev_close > 0:
            ret = abs(c.close - prev_close) / prev_close
            if ret > max_single_bar_return_pct:
                issues.append(f"spike_detected:{c.time_ms}:ret={ret:.4f}")

        prev_ms = c.time_ms
        prev_close = c.close
        deduped.append(c)

    deduped.sort(key=lambda x: x.time_ms)
    return deduped, QualityCheckResult(
        ok=len(issues) == 0,
        issues=issues,
        duplicates_removed=duplicates,
        out_of_order_count=out_of_order,
        gap_count=gaps,
        unclosed_count=unclosed,
    )

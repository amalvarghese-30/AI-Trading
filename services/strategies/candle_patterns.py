"""Deterministic closed-bar candle and price-action setup detector."""

from __future__ import annotations

from dataclasses import dataclass

from packages.schemas.enums import Direction
from packages.schemas.market import Candle


@dataclass(frozen=True)
class CandleSetup:
    pattern: str
    direction: Direction
    entry_price: float
    stop_price: float
    target_price: float
    rationale: str


def detect_candle_setups(candles: list[Candle], *, tick_size_inr: float = 1.0) -> list[CandleSetup]:
    """Detect price-action setups strictly on closed candles."""

    closed = [c for c in candles if c.closed]
    if len(closed) < 4:
        return []

    prev2, prev1, curr = closed[-3], closed[-2], closed[-1]
    setups: list[CandleSetup] = []
    body = abs(curr.close - curr.open)
    rng = max(curr.high - curr.low, tick_size_inr)

    # 1. Inside-bar breakout (prev1 inside prev2, curr breaks out)
    if prev1.high <= prev2.high and prev1.low >= prev2.low:
        if curr.close > prev1.high:
            stop = prev1.low - tick_size_inr
            risk = max(curr.close - stop, tick_size_inr)
            setups.append(
                CandleSetup(
                    pattern="inside_bar_breakout_bull",
                    direction=Direction.BULLISH,
                    entry_price=curr.close,
                    stop_price=stop,
                    target_price=curr.close + 2.0 * risk,
                    rationale="Closed bar broke above inside-bar high",
                )
            )
        elif curr.close < prev1.low:
            stop = prev1.high + tick_size_inr
            risk = max(stop - curr.close, tick_size_inr)
            setups.append(
                CandleSetup(
                    pattern="inside_bar_breakout_bear",
                    direction=Direction.BEARISH,
                    entry_price=curr.close,
                    stop_price=stop,
                    target_price=curr.close - 2.0 * risk,
                    rationale="Closed bar broke below inside-bar low",
                )
            )

    # 2. Bullish / Bearish Engulfing
    if prev1.close < prev1.open and curr.close > curr.open and curr.close >= prev1.open and curr.open <= prev1.close:
        stop = min(curr.low, prev1.low) - tick_size_inr
        risk = max(curr.close - stop, tick_size_inr)
        setups.append(
            CandleSetup(
                pattern="bullish_engulfing",
                direction=Direction.BULLISH,
                entry_price=curr.close,
                stop_price=stop,
                target_price=curr.close + 1.8 * risk,
                rationale="Bullish engulfing on closed candle",
            )
        )
    elif prev1.close > prev1.open and curr.close < curr.open and curr.close <= prev1.open and curr.open >= prev1.close:
        stop = max(curr.high, prev1.high) + tick_size_inr
        risk = max(stop - curr.close, tick_size_inr)
        setups.append(
            CandleSetup(
                pattern="bearish_engulfing",
                direction=Direction.BEARISH,
                entry_price=curr.close,
                stop_price=stop,
                target_price=curr.close - 1.8 * risk,
                rationale="Bearish engulfing on closed candle",
            )
        )

    # 3. Pin bar (long wick >= 60% of range, small body <= 30%)
    upper_wick = curr.high - max(curr.open, curr.close)
    lower_wick = min(curr.open, curr.close) - curr.low
    if body / rng <= 0.30:
        if lower_wick / rng >= 0.60:
            stop = curr.low - tick_size_inr
            risk = max(curr.close - stop, tick_size_inr)
            setups.append(
                CandleSetup(
                    pattern="bullish_pin_bar",
                    direction=Direction.BULLISH,
                    entry_price=curr.close,
                    stop_price=stop,
                    target_price=curr.close + 1.5 * risk,
                    rationale="Rejection of lower prices (long lower wick)",
                )
            )
        elif upper_wick / rng >= 0.60:
            stop = curr.high + tick_size_inr
            risk = max(stop - curr.close, tick_size_inr)
            setups.append(
                CandleSetup(
                    pattern="bearish_pin_bar",
                    direction=Direction.BEARISH,
                    entry_price=curr.close,
                    stop_price=stop,
                    target_price=curr.close - 1.5 * risk,
                    rationale="Rejection of higher prices (long upper wick)",
                )
            )

    return setups

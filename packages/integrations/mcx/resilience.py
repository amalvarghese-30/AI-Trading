"""Resilience primitives for the MCX REST client.

Everything here is deterministic and clock-injectable so it can be unit tested
without sleeping or touching the network:

* :class:`TokenBucket` -- 120 req/min style client-side pacing.
* :class:`CircuitBreaker` -- stop hammering an upstream that is down.
* :func:`full_jitter_delay` -- exponential backoff with *full* jitter.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class TokenBucket:
    """A monotonic-clock token bucket.

    ``rate_per_minute`` tokens are available per minute; the bucket capacity
    equals one minute of traffic so a short burst is allowed and then the client
    paces itself. This is a *client-side* courtesy limiter -- the upstream limit
    is still authoritative and a ``429`` is always surfaced as
    :class:`packages.common.errors.RateLimited`.
    """

    rate_per_minute: int
    capacity: float | None = None
    clock: Callable[[], float] = time.monotonic
    _tokens: float = field(init=False, repr=False)
    _updated_at: float = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if self.rate_per_minute <= 0:
            raise ValueError("rate_per_minute must be positive")
        self.capacity = float(self.capacity if self.capacity is not None else self.rate_per_minute)
        self._tokens = float(self.capacity)
        self._updated_at = self.clock()

    @property
    def refill_per_second(self) -> float:
        return self.rate_per_minute / 60.0

    def _refill(self) -> None:
        now = self.clock()
        elapsed = max(0.0, now - self._updated_at)
        if elapsed:
            self._tokens = min(float(self.capacity), self._tokens + elapsed * self.refill_per_second)
            self._updated_at = now

    def available(self) -> float:
        self._refill()
        return self._tokens

    def try_acquire(self, tokens: float = 1.0) -> float | None:
        """Take a token. Returns ``None`` on success or seconds-to-wait."""

        if tokens <= 0:
            raise ValueError("tokens must be positive")
        self._refill()
        if self._tokens >= tokens:
            self._tokens -= tokens
            return None
        missing = tokens - self._tokens
        return missing / self.refill_per_second

    async def acquire(self, tokens: float = 1.0, *, sleep: Callable[[float], object] | None = None) -> float:
        """Wait until a token is available. Returns total seconds waited."""

        import asyncio

        sleeper = sleep or asyncio.sleep
        waited = 0.0
        while True:
            wait_for = self.try_acquire(tokens)
            if wait_for is None:
                return waited
            waited += wait_for
            await sleeper(wait_for)


class CircuitState:
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


@dataclass
class CircuitBreaker:
    """Trip after ``failure_threshold`` consecutive failures, cool down, retry once."""

    failure_threshold: int = 5
    cooldown_seconds: float = 30.0
    clock: Callable[[], float] = time.monotonic
    _failures: int = field(default=0, init=False)
    _state: str = field(default=CircuitState.CLOSED, init=False)
    _opened_at: float | None = field(default=None, init=False)
    _trial_in_flight: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if self.cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive")

    @property
    def state(self) -> str:
        # Lazily transition OPEN -> HALF_OPEN once the cooldown elapses.
        if self._state == CircuitState.OPEN and self._opened_at is not None:
            if (self.clock() - self._opened_at) >= self.cooldown_seconds:
                self._state = CircuitState.HALF_OPEN
                self._trial_in_flight = False
        return self._state

    @property
    def consecutive_failures(self) -> int:
        return self._failures

    def allow_request(self) -> bool:
        state = self.state
        if state == CircuitState.CLOSED:
            return True
        if state == CircuitState.HALF_OPEN and not self._trial_in_flight:
            self._trial_in_flight = True
            return True
        return False

    def record_success(self) -> None:
        self._failures = 0
        self._state = CircuitState.CLOSED
        self._opened_at = None
        self._trial_in_flight = False

    def record_failure(self) -> None:
        self._failures += 1
        self._trial_in_flight = False
        if self._state == CircuitState.HALF_OPEN:
            self._open()
            return
        if self._failures >= self.failure_threshold:
            self._open()

    def _open(self) -> None:
        self._state = CircuitState.OPEN
        self._opened_at = self.clock()

    def reset(self) -> None:
        self._failures = 0
        self._state = CircuitState.CLOSED
        self._opened_at = None
        self._trial_in_flight = False

    def retry_after_seconds(self) -> float:
        if self._state != CircuitState.OPEN or self._opened_at is None:
            return 0.0
        return max(0.0, self.cooldown_seconds - (self.clock() - self._opened_at))


def full_jitter_delay(
    attempt: int,
    *,
    base_delay: float,
    cap_seconds: float = 30.0,
    rng: random.Random | None = None,
) -> float:
    """Exponential backoff with full jitter (AWS-style).

    ``attempt`` is zero-based: attempt 0 draws uniformly from ``[0, base]``,
    attempt 1 from ``[0, 2*base]`` and so on, capped at ``cap_seconds``.
    Full jitter is what prevents a thundering herd after an upstream outage.
    """

    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    if base_delay <= 0:
        raise ValueError("base_delay must be positive")
    generator = rng or random.Random()
    ceiling = min(cap_seconds, base_delay * (2.0**attempt))
    return generator.uniform(0.0, ceiling)


def parse_retry_after(value: str | None, *, default: float | None = None) -> float | None:
    """Parse a ``Retry-After`` header (delta-seconds form).

    The HTTP-date form is accepted as ``default`` because parsing dates adds no
    safety here -- we only need *some* honest wait duration.
    """

    if value is None:
        return default
    text = str(value).strip()
    if not text:
        return default
    try:
        seconds = float(text)
    except ValueError:
        return default
    if seconds < 0:
        return default
    return min(seconds, 300.0)

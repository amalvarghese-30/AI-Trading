"""Black-76 commodity futures option valuation and Greeks.

Research-only module for MCX Crude Oil options. Never outputs Greeks when
inputs or contract terms are invalid; returns ``greeks_unavailable_reason``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from packages.schemas.enums import OptionType


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


@dataclass(frozen=True)
class Black76Result:
    price: float | None
    delta: float | None
    gamma: float | None
    theta_per_day: float | None
    vega: float | None
    iv: float | None = None
    unavailable_reason: str | None = None


def black76_price_and_greeks(
    *,
    futures_price: float,
    strike: float,
    time_to_expiry_years: float,
    risk_free_rate: float,
    volatility: float,
    option_type: OptionType | str,
) -> Black76Result:
    """Compute Black-76 futures option price and Greeks."""

    if futures_price <= 0 or strike <= 0:
        return Black76Result(None, None, None, None, None, unavailable_reason="non_positive_price_or_strike")
    if time_to_expiry_years <= 0:
        return Black76Result(None, None, None, None, None, unavailable_reason="expired_or_zero_time_to_expiry")
    if volatility <= 0:
        return Black76Result(None, None, None, None, None, unavailable_reason="non_positive_volatility")

    opt = OptionType(option_type) if not isinstance(option_type, OptionType) else option_type
    sqrt_t = math.sqrt(time_to_expiry_years)
    vol_sqrt_t = volatility * sqrt_t
    d1 = (math.log(futures_price / strike) + 0.5 * volatility * volatility * time_to_expiry_years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    df = math.exp(-risk_free_rate * time_to_expiry_years)

    if opt == OptionType.CE:
        price = df * (futures_price * _norm_cdf(d1) - strike * _norm_cdf(d2))
        delta = df * _norm_cdf(d1)
    else:
        price = df * (strike * _norm_cdf(-d2) - futures_price * _norm_cdf(-d1))
        delta = -df * _norm_cdf(-d1)

    pdf_d1 = _norm_pdf(d1)
    gamma = df * pdf_d1 / (futures_price * vol_sqrt_t)
    vega = futures_price * df * pdf_d1 * sqrt_t / 100.0  # per 1% vol move
    theta_annual = (
        -futures_price * df * pdf_d1 * volatility / (2.0 * sqrt_t)
        + risk_free_rate * price
    )
    theta_per_day = theta_annual / 365.0

    return Black76Result(
        price=round(price, 4),
        delta=round(delta, 6),
        gamma=round(gamma, 8),
        theta_per_day=round(theta_per_day, 4),
        vega=round(vega, 4),
        iv=volatility,
    )


def implied_volatility_black76(
    *,
    market_price: float,
    futures_price: float,
    strike: float,
    time_to_expiry_years: float,
    risk_free_rate: float,
    option_type: OptionType | str,
    max_iter: int = 80,
    tol: float = 1e-6,
) -> tuple[float | None, str | None]:
    """Solve Black-76 implied volatility via safeguarded bisection."""

    if market_price <= 0 or futures_price <= 0 or strike <= 0 or time_to_expiry_years <= 0:
        return None, "invalid_inputs_for_iv"

    opt = OptionType(option_type) if not isinstance(option_type, OptionType) else option_type
    df = math.exp(-risk_free_rate * time_to_expiry_years)
    intrinsic = df * max(0.0, (futures_price - strike) if opt == OptionType.CE else (strike - futures_price))
    if market_price < intrinsic - 1e-6:
        return None, "market_price_below_intrinsic_arbitrage"

    low, high = 1e-4, 5.0
    for _ in range(max_iter):
        mid = 0.5 * (low + high)
        res = black76_price_and_greeks(
            futures_price=futures_price,
            strike=strike,
            time_to_expiry_years=time_to_expiry_years,
            risk_free_rate=risk_free_rate,
            volatility=mid,
            option_type=opt,
        )
        if res.price is None:
            return None, res.unavailable_reason
        diff = res.price - market_price
        if abs(diff) < tol:
            return round(mid, 6), None
        if diff > 0:
            high = mid
        else:
            low = mid
    return round(0.5 * (low + high), 6), None

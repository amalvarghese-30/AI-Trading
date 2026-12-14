from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest

from packages.schemas.enums import OptionType
from packages.schemas.market import Candle
from services.data_quality.validators import validate_candle_series
from services.feature_engine.indicators import compute_features
from services.strategies.black76 import black76_price_and_greeks, implied_volatility_black76
from services.strategies.ml_baseline import LogisticDirectionModel, build_feature_matrix, purged_walk_forward_splits
from services.strategies.simulation import run_bootstrap_time_machine


def _make_candles(n: int = 40, *, include_unclosed: bool = False) -> list[Candle]:
    base = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    out = []
    px = 5800.0
    for i in range(n):
        ts = base + timedelta(minutes=15 * i)
        o = px
        c = px + (2.0 if i % 3 != 0 else -1.0)
        h = max(o, c) + 3.0
        l = min(o, c) - 3.0
        px = c
        out.append(
            Candle(
                time_ms=int(ts.timestamp() * 1000),
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=1000.0 + i * 10,
                open_interest=12000.0 + i * 5,
                closed=False if (include_unclosed and i == n - 1) else True,
            )
        )
    return out


def test_data_quality_dedupe_and_unclosed():
    candles = _make_candles(10, include_unclosed=True)
    candles.append(candles[0])  # duplicate
    cleaned, res = validate_candle_series(candles, expected_step_seconds=900, require_closed=True)
    assert res.duplicates_removed == 1
    assert res.unclosed_count == 1
    assert len(cleaned) == 9


def test_feature_warmup_and_missingness():
    candles = _make_candles(12)
    fv = compute_features(candles)
    assert fv.values["ema_9"] is not None
    assert fv.values["ema_20"] is None  # warmup not met -> must stay None
    assert fv.values["depth_imbalance"] is None


def test_black76_pricing_iv_and_invalid_guards():
    res = black76_price_and_greeks(
        futures_price=5842.0,
        strike=5850.0,
        time_to_expiry_years=6.0 / 365.0,
        risk_free_rate=0.065,
        volatility=0.33,
        option_type=OptionType.CE,
    )
    assert res.price is not None and res.price > 0
    assert 0.4 < res.delta < 0.6

    iv, err = implied_volatility_black76(
        market_price=res.price,
        futures_price=5842.0,
        strike=5850.0,
        time_to_expiry_years=6.0 / 365.0,
        risk_free_rate=0.065,
        option_type=OptionType.CE,
    )
    assert err is None
    assert iv is not None and abs(iv - 0.33) < 1e-3

    bad = black76_price_and_greeks(
        futures_price=5842.0,
        strike=5850.0,
        time_to_expiry_years=0.0,
        risk_free_rate=0.065,
        volatility=0.33,
        option_type=OptionType.CE,
    )
    assert bad.price is None and bad.unavailable_reason == "expired_or_zero_time_to_expiry"


def test_ml_purged_walk_forward_and_time_machine():
    candles = _make_candles(45)
    X, y, _ = build_feature_matrix(candles)
    splits = purged_walk_forward_splits(len(X), train_size=15, test_size=5, embargo=2)
    assert len(splits) >= 1
    tr, te = splits[0]
    assert te.start - tr.stop == 2  # embargo enforced

    model = LogisticDirectionModel()
    model.fit(X[tr], y[tr])
    pred = model.predict_one(X[te][0])
    assert 0.0 <= pred.prob_up <= 1.0

    sim1 = run_bootstrap_time_machine(candles, entry_price=5840.0, target_price=5870.0, stop_price=5820.0, scenarios=100, seed=7)
    sim2 = run_bootstrap_time_machine(candles, entry_price=5840.0, target_price=5870.0, stop_price=5820.0, scenarios=100, seed=7)
    assert sim1.target_first_rate == sim2.target_first_rate

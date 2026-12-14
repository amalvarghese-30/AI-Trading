"""Point-in-time feature and indicator computation engine.

Rules:
* Never consume unclosed (``closed=False``) bars for closed-bar features.
* Missing or warm-up-insufficient features remain ``None`` (never zero-filled).
* Every feature name matches :data:`packages.schemas.features.FEATURE_SPECS`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from packages.common import timeutil
from packages.schemas.features import MarketRegime
from packages.schemas.market import Candle, Depth


@dataclass(frozen=True)
class FeatureVector:
    as_of: datetime
    symbol: str
    bar_count: int
    regime: MarketRegime
    values: dict[str, float | bool | None] = field(default_factory=dict)
    missing_features: list[str] = field(default_factory=list)


def _ema(arr: np.ndarray, period: int) -> float | None:
    if len(arr) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    val = float(np.mean(arr[:period]))
    for x in arr[period:]:
        val = alpha * float(x) + (1.0 - alpha) * val
    return val


def _ema_series(arr: np.ndarray, period: int) -> np.ndarray | None:
    if len(arr) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    out = np.empty(len(arr), dtype=float)
    out[:period] = np.nan
    out[period - 1] = float(np.mean(arr[:period]))
    for i in range(period, len(arr)):
        out[i] = alpha * float(arr[i]) + (1.0 - alpha) * out[i - 1]
    return out


def _wilder_rsi(closes: np.ndarray, period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)
    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + float(gains[i])) / period
        avg_loss = (avg_loss * (period - 1) + float(losses[i])) / period
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _wilder_atr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    tr = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])),
    )
    atr = float(np.mean(tr[:period]))
    for i in range(period, len(tr)):
        atr = (atr * (period - 1) + float(tr[i])) / period
    return atr


def compute_features(
    candles: list[Candle],
    *,
    symbol: str = "CRUDEOIL",
    depth: Depth | None = None,
    tick_size_inr: float = 1.0,
    total_buy_quantity: float | None = None,
    total_sell_quantity: float | None = None,
) -> FeatureVector:
    """Compute point-in-time features using strictly closed bars."""

    closed = [c for c in candles if c.closed]
    if not closed:
        return FeatureVector(
            as_of=timeutil.now_utc(),
            symbol=symbol,
            bar_count=0,
            regime=MarketRegime.UNKNOWN,
            values={},
            missing_features=["no_closed_bars"],
        )

    closed.sort(key=lambda c: c.time_ms)
    n = len(closed)
    closes = np.array([c.close for c in closed], dtype=float)
    highs = np.array([c.high for c in closed], dtype=float)
    lows = np.array([c.low for c in closed], dtype=float)
    vols = np.array([c.volume if c.volume is not None else np.nan for c in closed], dtype=float)
    ois = np.array([c.open_interest if c.open_interest is not None else np.nan for c in closed], dtype=float)

    vals: dict[str, float | bool | None] = {}

    for k in (1, 3, 5, 10, 20):
        vals[f"ret_{k}"] = float((closes[-1] - closes[-1 - k]) / closes[-1 - k]) if n > k else None
    vals["log_ret_1"] = float(math.log(closes[-1] / closes[-2])) if n >= 2 else None
    vals["mom_10"] = float(closes[-1] - np.mean(closes[-10:])) if n >= 11 else None
    vals["mom_20"] = float(closes[-1] - np.mean(closes[-20:])) if n >= 21 else None
    vals["roc_5"] = float(((closes[-1] - closes[-6]) / closes[-6]) * 100.0) if n >= 6 else None

    atr_14 = _wilder_atr(highs, lows, closes, 14)
    vals["atr_14"] = atr_14
    vals["true_range"] = (
        float(max(highs[-1] - lows[-1], abs(highs[-1] - closes[-2]), abs(lows[-1] - closes[-2])))
        if n >= 2
        else None
    )
    vals["range_pct"] = float(((highs[-1] - lows[-1]) / closes[-1]) * 100.0) if closes[-1] > 0 else None

    log_rets = np.diff(np.log(closes)) if n >= 2 else np.array([])
    vals["realized_vol_20"] = float(np.std(log_rets[-20:], ddof=1) * math.sqrt(252 * 56)) if len(log_rets) >= 20 else None
    vals["realized_vol_60"] = float(np.std(log_rets[-60:], ddof=1) * math.sqrt(252 * 56)) if len(log_rets) >= 60 else None
    if len(log_rets) >= 20:
        rv5 = float(np.std(log_rets[-5:], ddof=1))
        rv20 = float(np.std(log_rets[-20:], ddof=1))
        vals["vol_ratio_5_20"] = (rv5 / rv20) if rv20 > 0 else None
    else:
        vals["vol_ratio_5_20"] = None

    vals["bb_width_20"] = float(4.0 * np.std(closes[-20:], ddof=1)) if n >= 21 else None

    ema9 = _ema(closes, 9)
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200)
    vals["ema_9"] = ema9
    vals["ema_20"] = ema20
    vals["ema_50"] = ema50
    vals["ema_200"] = ema200

    ema20_ser = _ema_series(closes, 20)
    vals["ema_slope_20"] = float(ema20_ser[-1] - ema20_ser[-2]) if ema20_ser is not None and n >= 22 else None
    vals["price_vs_ema20_atr"] = float((closes[-1] - ema20) / atr_14) if (ema20 is not None and atr_14 and n >= 22) else None
    vals["price_vs_ema50_atr"] = float((closes[-1] - ema50) / atr_14) if (ema50 is not None and atr_14 and n >= 52) else None
    vals["ema_stack_bull"] = bool(ema9 > ema20 > ema50) if (ema9 is not None and ema20 is not None and ema50 is not None) else None

    ema12_ser = _ema_series(closes, 12)
    ema26_ser = _ema_series(closes, 26)
    if ema12_ser is not None and ema26_ser is not None and n >= 35:
        macd_line = ema12_ser - ema26_ser
        valid_macd = macd_line[~np.isnan(macd_line)]
        sig_ser = _ema_series(valid_macd, 9)
        if sig_ser is not None:
            vals["macd"] = float(valid_macd[-1])
            vals["macd_signal"] = float(sig_ser[-1])
            vals["macd_hist"] = float(valid_macd[-1] - sig_ser[-1])
        else:
            vals["macd"] = vals["macd_signal"] = vals["macd_hist"] = None
    else:
        vals["macd"] = vals["macd_signal"] = vals["macd_hist"] = None

    vals["rsi_14"] = _wilder_rsi(closes, 14)
    vals["rsi_7"] = _wilder_rsi(closes, 7)

    if n >= 15:
        ll = float(np.min(lows[-14:]))
        hh = float(np.max(highs[-14:]))
        vals["stoch_k_14"] = ((closes[-1] - ll) / (hh - ll) * 100.0) if hh > ll else 50.0
    else:
        vals["stoch_k_14"] = None

    vals["volume"] = float(vols[-1]) if not np.isnan(vols[-1]) else None
    if n >= 20 and not np.any(np.isnan(vols[-20:])):
        v_mean = float(np.mean(vols[-20:]))
        v_std = float(np.std(vols[-20:], ddof=1))
        vals["volume_ma_20"] = v_mean
        vals["volume_zscore_20"] = ((float(vols[-1]) - v_mean) / v_std) if v_std > 0 else 0.0
    else:
        vals["volume_ma_20"] = None
        vals["volume_zscore_20"] = None

    if n >= 2 and not np.any(np.isnan(vols)):
        typical = (highs + lows + closes) / 3.0
        vol_sum = float(np.sum(vols))
        vals["vwap"] = float(np.sum(typical * vols) / vol_sum) if vol_sum > 0 else None
        vals["price_vs_vwap_atr"] = (
            float((closes[-1] - vals["vwap"]) / atr_14) if (vals["vwap"] is not None and atr_14 and atr_14 > 0) else None
        )
    else:
        vals["vwap"] = None
        vals["price_vs_vwap_atr"] = None

    vals["open_interest"] = float(ois[-1]) if not np.isnan(ois[-1]) else None
    vals["oi_change_1"] = float(ois[-1] - ois[-2]) if n >= 2 and not np.isnan(ois[-1]) and not np.isnan(ois[-2]) else None
    vals["oi_change_5"] = float(ois[-1] - ois[-6]) if n >= 6 and not np.isnan(ois[-1]) and not np.isnan(ois[-6]) else None
    vals["oi_pct_change_5"] = (
        float((ois[-1] - ois[-6]) / ois[-6] * 100.0)
        if n >= 6 and not np.isnan(ois[-1]) and not np.isnan(ois[-6]) and ois[-6] > 0
        else None
    )

    if depth is not None and depth.best_bid() is not None and depth.best_ask() is not None:
        spread = depth.spread()
        vals["spread_ticks"] = (spread / tick_size_inr) if (spread is not None and tick_size_inr > 0) else None
        b_qty = total_buy_quantity if total_buy_quantity is not None else sum(l.quantity for l in depth.buy)
        s_qty = total_sell_quantity if total_sell_quantity is not None else sum(l.quantity for l in depth.sell)
        vals["total_buy_quantity"] = float(b_qty)
        vals["total_sell_quantity"] = float(s_qty)
        denom = b_qty + s_qty
        vals["depth_imbalance"] = float((b_qty - s_qty) / denom) if denom > 0 else None
        vals["bid_depth_ratio"] = float(b_qty / denom) if denom > 0 else None
    else:
        vals["spread_ticks"] = None
        vals["total_buy_quantity"] = None
        vals["total_sell_quantity"] = None
        vals["depth_imbalance"] = None
        vals["bid_depth_ratio"] = None

    # Regime classification
    regime = MarketRegime.UNKNOWN
    if vals.get("vol_ratio_5_20") is not None and vals["vol_ratio_5_20"] > 1.35:
        regime = MarketRegime.VOLATILE_EXPANSION
    elif ema9 is not None and ema20 is not None:
        if closes[-1] > ema9 > ema20:
            regime = MarketRegime.TRENDING_UP
        elif closes[-1] < ema9 < ema20:
            regime = MarketRegime.TRENDING_DOWN
        else:
            regime = MarketRegime.RANGING

    missing = [k for k, v in vals.items() if v is None]
    return FeatureVector(
        as_of=closed[-1].timestamp,
        symbol=symbol,
        bar_count=n,
        regime=regime,
        values=vals,
        missing_features=missing,
    )

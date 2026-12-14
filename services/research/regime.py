"""Gate 2: Strictly causal market-regime intelligence for MCX crude futures."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from packages.common import timeutil
from packages.schemas.market import Candle

REGIME_METHOD_VERSION = "causal-regime-v1"

REGIME_TAXONOMY = (
    "TREND_UP",
    "TREND_DOWN",
    "RANGE_BOUND",
    "HIGH_VOLATILITY",
    "LOW_VOLATILITY_COMPRESSION",
    "BREAKOUT_TRANSITION",
    "EVENT_DRIVEN",
    "UNKNOWN_OR_INSUFFICIENT_DATA",
)


@dataclass(frozen=True)
class RegimePoint:
    timestamp: str
    timestamp_ist: str
    regime: str
    confidence: float
    reason_codes: list[str]
    features: dict[str, float | None]
    feature_cutoff_at: str
    regime_computed_at: str
    method_version: str = REGIME_METHOD_VERSION


def _classify_causal_bar(
    candles: list[Candle],
    idx: int,
    *,
    vol_high_thresh: float = 1.6,
    vol_low_thresh: float = 0.6,
    eff_trend_thresh: float = 0.35,
    event_active: bool = False,
) -> RegimePoint:
    """Classify bar `idx` using ONLY `candles[:idx + 1]` (zero future leakage)."""

    c = candles[idx]
    ts_iso = c.timestamp.isoformat()
    ist_iso = timeutil.to_ist(c.timestamp).isoformat()
    now_iso = timeutil.now_utc().isoformat()

    if idx < 30 or not c.closed:
        return RegimePoint(
            timestamp=ts_iso,
            timestamp_ist=ist_iso,
            regime="UNKNOWN_OR_INSUFFICIENT_DATA",
            confidence=0.0,
            reason_codes=["INSUFFICIENT_TRAILING_HISTORY" if idx < 30 else "UNCLOSED_BAR"],
            features={"trailing_bars": float(idx + 1)},
            feature_cutoff_at=ts_iso,
            regime_computed_at=now_iso,
        )

    closes = np.array([x.close for x in candles[: idx + 1]], dtype=float)
    rets = np.diff(np.log(np.maximum(closes, 1e-6)))
    ret20 = float((closes[-1] - closes[-21]) / closes[-21])
    path20 = float(np.sum(np.abs(np.diff(closes[-21:]))))
    eff20 = abs(float(closes[-1] - closes[-21])) / max(path20, 1e-9)

    vol20 = float(np.std(rets[-20:]))
    long_win = min(len(rets), 80)
    vol_ref = float(np.median([np.std(rets[max(0, k - 20) : k]) for k in range(20, long_win + 1)])) if long_win >= 25 else vol20
    vol_ratio = vol20 / max(vol_ref, 1e-9)

    hi20 = float(max(x.high for x in candles[idx - 20 : idx]))
    lo20 = float(min(x.low for x in candles[idx - 20 : idx]))
    breakout_up = closes[-1] > hi20
    breakout_dn = closes[-1] < lo20

    feats: dict[str, float | None] = {
        "ret_20": round(ret20, 5),
        "efficiency_20": round(eff20, 4),
        "vol_20": round(vol20, 6),
        "vol_ratio": round(vol_ratio, 4),
    }

    reasons: list[str] = []
    if event_active:
        regime = "EVENT_DRIVEN"
        conf = 0.75
        reasons.append("POINT_IN_TIME_EVENT_ACTIVE")
    elif vol_ratio >= vol_high_thresh:
        regime = "HIGH_VOLATILITY"
        conf = min(0.95, 0.55 + 0.15 * (vol_ratio - vol_high_thresh))
        reasons.append(f"VOL_RATIO_{vol_ratio:.2f}_GE_{vol_high_thresh}")
    elif (breakout_up or breakout_dn) and eff20 >= 0.28:
        regime = "BREAKOUT_TRANSITION"
        conf = min(0.9, 0.55 + 0.4 * eff20)
        reasons.append("TRAILING_20BAR_BREAKOUT_UP" if breakout_up else "TRAILING_20BAR_BREAKOUT_DOWN")
    elif eff20 >= eff_trend_thresh and ret20 > 0:
        regime = "TREND_UP"
        conf = min(0.95, 0.5 + 0.5 * eff20)
        reasons.append(f"POSITIVE_RET20_EFF_{eff20:.2f}")
    elif eff20 >= eff_trend_thresh and ret20 < 0:
        regime = "TREND_DOWN"
        conf = min(0.95, 0.5 + 0.5 * eff20)
        reasons.append(f"NEGATIVE_RET20_EFF_{eff20:.2f}")
    elif vol_ratio <= vol_low_thresh:
        regime = "LOW_VOLATILITY_COMPRESSION"
        conf = min(0.9, 0.55 + 0.3 * (vol_low_thresh - vol_ratio))
        reasons.append(f"VOL_RATIO_{vol_ratio:.2f}_LE_{vol_low_thresh}")
    else:
        regime = "RANGE_BOUND"
        conf = min(0.85, 0.5 + 0.3 * (eff_trend_thresh - eff20))
        reasons.append("LOW_DIRECTIONAL_EFFICIENCY")

    return RegimePoint(
        timestamp=ts_iso,
        timestamp_ist=ist_iso,
        regime=regime,
        confidence=round(float(conf), 4),
        reason_codes=reasons,
        features=feats,
        feature_cutoff_at=ts_iso,
        regime_computed_at=now_iso,
    )


def classify_regime_series(candles: list[Candle], *, min_persist: int = 3) -> list[RegimePoint]:
    """Classify an ordered closed-candle series with causal hysteresis."""

    closed = sorted((c for c in candles if c.closed), key=lambda c: c.time_ms)
    raw = [_classify_causal_bar(closed, i) for i in range(len(closed))]
    if not raw:
        return []

    out: list[RegimePoint] = [raw[0]]
    candidate_label: str | None = None
    candidate_streak = 0
    for pt in raw[1:]:
        prev = out[-1].regime
        if pt.regime in ("UNKNOWN_OR_INSUFFICIENT_DATA", "HIGH_VOLATILITY", "EVENT_DRIVEN") or pt.regime == prev:
            candidate_label = None
            candidate_streak = 0
            out.append(pt)
            continue
        if pt.regime == candidate_label:
            candidate_streak += 1
        else:
            candidate_label = pt.regime
            candidate_streak = 1
        if candidate_streak >= min_persist:
            out.append(pt)
            candidate_label = None
            candidate_streak = 0
        else:
            out.append(
                RegimePoint(
                    timestamp=pt.timestamp,
                    timestamp_ist=pt.timestamp_ist,
                    regime=prev,
                    confidence=pt.confidence,
                    reason_codes=[*pt.reason_codes, f"HYSTERESIS_HOLD_{candidate_streak}/{min_persist}"],
                    features=pt.features,
                    feature_cutoff_at=pt.feature_cutoff_at,
                    regime_computed_at=pt.regime_computed_at,
                )
            )
    return out


def analyze_regimes(candles: list[Candle], *, instrument: str = "CRUDEOIL", timeframe: str = "15m") -> dict[str, Any]:
    """Compute causal regime timeline, distribution, durations, and transition matrix."""

    pts = classify_regime_series(candles)
    if not pts:
        return {"instrument": instrument, "timeframe": timeframe, "method_version": REGIME_METHOD_VERSION, "observations": 0}

    counts: dict[str, int] = {}
    transitions: dict[str, dict[str, int]] = {}
    durations: dict[str, list[int]] = {}
    cur_label = pts[0].regime
    cur_len = 0
    for i, p in enumerate(pts):
        counts[p.regime] = counts.get(p.regime, 0) + 1
        if i > 0:
            prev_l = pts[i - 1].regime
            transitions.setdefault(prev_l, {})[p.regime] = transitions.get(prev_l, {}).get(p.regime, 0) + 1
        if p.regime == cur_label:
            cur_len += 1
        else:
            durations.setdefault(cur_label, []).append(cur_len)
            cur_label = p.regime
            cur_len = 1
    durations.setdefault(cur_label, []).append(cur_len)

    total = len(pts)
    summary = {
        k: {
            "count": v,
            "pct": round((v / total) * 100.0, 2),
            "median_duration_bars": float(np.median(durations.get(k, [0]))),
        }
        for k, v in sorted(counts.items())
    }
    latest = pts[-1]
    return {
        "instrument": instrument.upper(),
        "timeframe": timeframe,
        "method_version": REGIME_METHOD_VERSION,
        "observations": total,
        "current": {
            "regime": latest.regime,
            "confidence": latest.confidence,
            "reason_codes": latest.reason_codes,
            "features": latest.features,
            "feature_cutoff_at": latest.feature_cutoff_at,
            "timestamp_ist": latest.timestamp_ist,
        },
        "distribution": summary,
        "transition_counts": transitions,
        "recent_timeline": [
            {"timestamp_ist": p.timestamp_ist, "regime": p.regime, "confidence": p.confidence}
            for p in pts[-30:]
        ],
    }

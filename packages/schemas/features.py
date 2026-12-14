"""Canonical feature-name registry.

Every consumer of features (personas, ML models, backtests, the dashboard) uses
these names. A missing value is ``None``; it is never zero-filled, because
``0.0`` is a legitimate, tradeable observation for many of these features.

Registration here is the contract. ``FEATURE_SPECS`` documents each feature's
unit, family, warm-up requirement and look-ahead safety.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class FeatureFamily(StrEnum):
    RETURNS = "returns"
    VOLATILITY = "volatility"
    TREND = "trend"
    MOMENTUM = "momentum"
    VOLUME_OI = "volume_oi"
    DEPTH_FLOW = "depth_flow"
    SESSION = "session"
    CONTRACT = "contract"
    PRICE_ACTION = "price_action"
    PATTERN = "pattern"
    MACRO = "macro"
    NEWS = "news"
    ML = "ml"
    OPTIONS = "options"
    REGIME = "regime"


class MarketRegime(StrEnum):
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGING = "ranging"
    VOLATILE_EXPANSION = "volatile_expansion"
    VOLATILE_CONTRACTION = "volatile_contraction"
    QUIET = "quiet"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    name: str
    family: FeatureFamily
    unit: str
    description: str
    warmup_bars: int
    #: True when the value is only knowable after the bar has closed. A
    #: strategy that needs closed bars must not consume a forming bar.
    requires_closed_bar: bool = True
    #: True when the feature needs depth/order-book data (may be unavailable).
    requires_depth: bool = False
    #: True when the feature needs news/event data.
    requires_news: bool = False


FEATURE_SPECS: tuple[FeatureSpec, ...] = (
    # returns / momentum
    FeatureSpec("ret_1", FeatureFamily.RETURNS, "fraction", "1-bar simple return", 2),
    FeatureSpec("ret_3", FeatureFamily.RETURNS, "fraction", "3-bar simple return", 4),
    FeatureSpec("ret_5", FeatureFamily.RETURNS, "fraction", "5-bar simple return", 6),
    FeatureSpec("ret_10", FeatureFamily.RETURNS, "fraction", "10-bar simple return", 11),
    FeatureSpec("ret_20", FeatureFamily.RETURNS, "fraction", "20-bar simple return", 21),
    FeatureSpec("log_ret_1", FeatureFamily.RETURNS, "log", "1-bar log return", 2),
    FeatureSpec("mom_10", FeatureFamily.MOMENTUM, "INR", "close minus 10-bar SMA", 11),
    FeatureSpec("mom_20", FeatureFamily.MOMENTUM, "INR", "close minus 20-bar SMA", 21),
    FeatureSpec("roc_5", FeatureFamily.MOMENTUM, "percent", "5-bar rate of change", 6),
    # volatility
    FeatureSpec("atr_14", FeatureFamily.VOLATILITY, "INR", "Wilder ATR(14)", 15),
    FeatureSpec("true_range", FeatureFamily.VOLATILITY, "INR", "latest true range", 2),
    FeatureSpec("realized_vol_20", FeatureFamily.VOLATILITY, "annualised_frac", "20-bar realised vol", 21),
    FeatureSpec("realized_vol_60", FeatureFamily.VOLATILITY, "annualised_frac", "60-bar realised vol", 61),
    FeatureSpec("range_pct", FeatureFamily.VOLATILITY, "percent", "(high-low)/close", 1),
    FeatureSpec("bb_width_20", FeatureFamily.VOLATILITY, "INR", "Bollinger band width(20,2)", 21),
    FeatureSpec("vol_ratio_5_20", FeatureFamily.VOLATILITY, "ratio", "short/long realised vol", 21),
    FeatureSpec("atr_percentile_100", FeatureFamily.VOLATILITY, "fraction", "ATR percentile vs 100 bars", 101),
    # trend
    FeatureSpec("ema_9", FeatureFamily.TREND, "INR", "EMA(9)", 9),
    FeatureSpec("ema_20", FeatureFamily.TREND, "INR", "EMA(20)", 20),
    FeatureSpec("ema_50", FeatureFamily.TREND, "INR", "EMA(50)", 50),
    FeatureSpec("ema_200", FeatureFamily.TREND, "INR", "EMA(200)", 200),
    FeatureSpec("ema_slope_20", FeatureFamily.TREND, "INR/bar", "20-EMA slope", 22),
    FeatureSpec("price_vs_ema20_atr", FeatureFamily.TREND, "atr_units", "(close-ema20)/atr14", 22),
    FeatureSpec("price_vs_ema50_atr", FeatureFamily.TREND, "atr_units", "(close-ema50)/atr14", 52),
    FeatureSpec("ema_stack_bull", FeatureFamily.TREND, "bool", "ema9>ema20>ema50", 50),
    FeatureSpec("macd", FeatureFamily.TREND, "INR", "MACD(12,26)", 27),
    FeatureSpec("macd_signal", FeatureFamily.TREND, "INR", "MACD signal(9)", 35),
    FeatureSpec("macd_hist", FeatureFamily.TREND, "INR", "MACD histogram", 35),
    FeatureSpec("adx_14", FeatureFamily.TREND, "index", "ADX(14)", 28),
    # momentum oscillators
    FeatureSpec("rsi_14", FeatureFamily.MOMENTUM, "index", "Wilder RSI(14)", 15),
    FeatureSpec("rsi_7", FeatureFamily.MOMENTUM, "index", "Wilder RSI(7)", 8),
    FeatureSpec("stoch_k_14", FeatureFamily.MOMENTUM, "percent", "Stochastic %K(14)", 15),
    FeatureSpec("stoch_d_3", FeatureFamily.MOMENTUM, "percent", "Stochastic %D(3)", 17),
    # volume and open interest
    FeatureSpec("volume", FeatureFamily.VOLUME_OI, "contracts", "bar volume", 1),
    FeatureSpec("volume_ma_20", FeatureFamily.VOLUME_OI, "contracts", "20-bar volume mean", 20),
    FeatureSpec("volume_zscore_20", FeatureFamily.VOLUME_OI, "z", "volume z-score(20)", 20),
    FeatureSpec("vwap", FeatureFamily.VOLUME_OI, "INR", "session VWAP", 2),
    FeatureSpec("price_vs_vwap_atr", FeatureFamily.VOLUME_OI, "atr_units", "(close-vwap)/atr14", 15),
    FeatureSpec("open_interest", FeatureFamily.VOLUME_OI, "contracts", "open interest", 1),
    FeatureSpec("oi_change_1", FeatureFamily.VOLUME_OI, "contracts", "OI 1-bar change", 2),
    FeatureSpec("oi_change_5", FeatureFamily.VOLUME_OI, "contracts", "OI 5-bar change", 6),
    FeatureSpec("oi_pct_change_5", FeatureFamily.VOLUME_OI, "percent", "OI 5-bar % change", 6),
    FeatureSpec("volume_oi_ratio", FeatureFamily.VOLUME_OI, "ratio", "volume/open interest", 1),
    FeatureSpec("oi_price_divergence", FeatureFamily.VOLUME_OI, "signal", "OI up while price down etc.", 6),
    # depth / flow (may be unavailable)
    FeatureSpec("spread_ticks", FeatureFamily.DEPTH_FLOW, "ticks", "best ask - best bid in ticks", 1, True, True),
    FeatureSpec("depth_imbalance", FeatureFamily.DEPTH_FLOW, "ratio", "(bid-ask)/(bid+ask) qty", 1, True, True),
    FeatureSpec("bid_depth_ratio", FeatureFamily.DEPTH_FLOW, "ratio", "bid depth share", 1, True, True),
    FeatureSpec("total_buy_quantity", FeatureFamily.DEPTH_FLOW, "contracts", "aggregate bid qty", 1, True, True),
    FeatureSpec("total_sell_quantity", FeatureFamily.DEPTH_FLOW, "contracts", "aggregate ask qty", 1, True, True),
    FeatureSpec("microprice_delta", FeatureFamily.DEPTH_FLOW, "ticks", "microprice vs mid", 1, True, True),
    # session / calendar
    FeatureSpec("minutes_since_open", FeatureFamily.SESSION, "minutes", "minutes since session open", 1, False),
    FeatureSpec("minutes_to_close", FeatureFamily.SESSION, "minutes", "minutes to session close", 1, False),
    FeatureSpec("session_progress", FeatureFamily.SESSION, "fraction", "0..1 progress through session", 1, False),
    FeatureSpec("is_first_30m", FeatureFamily.SESSION, "bool", "first 30 minutes of session", 1, False),
    FeatureSpec("is_last_30m", FeatureFamily.SESSION, "bool", "last 30 minutes of session", 1, False),
    FeatureSpec("day_of_week", FeatureFamily.SESSION, "index", "0=Mon .. 4=Fri", 1, False),
    FeatureSpec("is_us_dst", FeatureFamily.SESSION, "bool", "US daylight saving active", 1, False),
    # contract / expiry
    FeatureSpec("days_to_expiry", FeatureFamily.CONTRACT, "days", "calendar days to expiry", 1, False),
    FeatureSpec("hours_to_expiry", FeatureFamily.CONTRACT, "hours", "hours to expiry", 1, False),
    FeatureSpec("expiry_roll_proximity", FeatureFamily.CONTRACT, "fraction", "0..1 closeness to expiry", 1, False),
    FeatureSpec("contract_month_index", FeatureFamily.CONTRACT, "index", "0=front month", 1, False),
    # price action
    FeatureSpec("gap_ticks", FeatureFamily.PRICE_ACTION, "ticks", "open vs previous close", 2),
    FeatureSpec("high_low_pct", FeatureFamily.PRICE_ACTION, "percent", "(high-low)/close", 1),
    FeatureSpec("close_position_in_range", FeatureFamily.PRICE_ACTION, "fraction", "0=low 1=high", 1),
    FeatureSpec("consecutive_up_bars", FeatureFamily.PRICE_ACTION, "count", "consecutive up closes", 2),
    FeatureSpec("consecutive_down_bars", FeatureFamily.PRICE_ACTION, "count", "consecutive down closes", 2),
    FeatureSpec("donchian_20_position", FeatureFamily.PRICE_ACTION, "fraction", "position in 20-bar range", 21),
    FeatureSpec("donchian_55_position", FeatureFamily.PRICE_ACTION, "fraction", "position in 55-bar range", 56),
    FeatureSpec("dist_to_20_high_ticks", FeatureFamily.PRICE_ACTION, "ticks", "distance to 20-bar high", 21),
    FeatureSpec("dist_to_20_low_ticks", FeatureFamily.PRICE_ACTION, "ticks", "distance to 20-bar low", 21),
    # patterns
    FeatureSpec("inside_bar", FeatureFamily.PATTERN, "bool", "bar inside previous bar", 2),
    FeatureSpec("engulfing_bull", FeatureFamily.PATTERN, "bool", "bullish engulfing", 2),
    FeatureSpec("engulfing_bear", FeatureFamily.PATTERN, "bool", "bearish engulfing", 2),
    FeatureSpec("pin_bar_bull", FeatureFamily.PATTERN, "bool", "bullish pin/hammer", 2),
    FeatureSpec("pin_bar_bear", FeatureFamily.PATTERN, "bool", "bearish pin/shooting star", 2),
    FeatureSpec("higher_high", FeatureFamily.PATTERN, "bool", "high > previous high", 2),
    FeatureSpec("lower_low", FeatureFamily.PATTERN, "bool", "low < previous low", 2),
    FeatureSpec("breakout_20", FeatureFamily.PATTERN, "direction", "1 up / -1 down / 0 none", 21),
    FeatureSpec("false_breakout_20", FeatureFamily.PATTERN, "direction", "failed 20-bar breakout", 22),
    # news (may be unavailable)
    FeatureSpec("news_event_count_24h", FeatureFamily.NEWS, "count", "events in last 24h", 1, False, False, True),
    FeatureSpec("news_severity_score_24h", FeatureFamily.NEWS, "score", "summed severity weight 24h", 1, False, False, True),
    FeatureSpec("news_official_count_24h", FeatureFamily.NEWS, "count", "official-primary events 24h", 1, False, False, True),
    FeatureSpec("news_net_direction_24h", FeatureFamily.NEWS, "score", "-1..1 hypothesis direction", 1, False, False, True),
    FeatureSpec("minutes_since_high_severity_event", FeatureFamily.NEWS, "minutes", "recency of critical event", 1, False, False, True),
    # macro (may be unavailable)
    FeatureSpec("dxy_return_1d", FeatureFamily.MACRO, "fraction", "DXY daily return", 1, False),
    FeatureSpec("brent_return_1d", FeatureFamily.MACRO, "fraction", "Brent daily return", 1, False),
    FeatureSpec("wti_return_1d", FeatureFamily.MACRO, "fraction", "WTI daily return", 1, False),
    FeatureSpec("inr_usd_return_1d", FeatureFamily.MACRO, "fraction", "USDINR daily return", 1, False),
    FeatureSpec("us10y_change", FeatureFamily.MACRO, "percent_points", "US10Y daily change", 1, False),
    # ml outputs
    FeatureSpec("ml_direction_prob_30m", FeatureFamily.ML, "probability", "calibrated P(up) 30m", 0),
    FeatureSpec("ml_vol_forecast_30m", FeatureFamily.ML, "INR", "forecasted 30m range", 0),
    FeatureSpec("ml_setup_expectancy", FeatureFamily.ML, "INR", "modelled net expectancy", 0),
    # options
    FeatureSpec("pcr", FeatureFamily.OPTIONS, "ratio", "put/call OI ratio", 1, False),
    FeatureSpec("atm_iv", FeatureFamily.OPTIONS, "percent", "ATM implied vol", 1, False),
    FeatureSpec("iv_skew_25d", FeatureFamily.OPTIONS, "percent", "25-delta skew", 1, False),
    FeatureSpec("max_pain_distance_ticks", FeatureFamily.OPTIONS, "ticks", "spot vs max-pain strike", 1, False),
    # regime
    FeatureSpec("regime_trend_strength", FeatureFamily.REGIME, "score", "-1..1 trend strength", 50),
    FeatureSpec("regime_vol_percentile", FeatureFamily.REGIME, "fraction", "vol percentile", 101),
)

FEATURE_REGISTRY: dict[str, FeatureSpec] = {spec.name: spec for spec in FEATURE_SPECS}

FEATURE_NAMES: tuple[str, ...] = tuple(FEATURE_REGISTRY)

FEATURE_SET_VERSION = "features-1.0.0"


def get_feature_spec(name: str) -> FeatureSpec:
    try:
        return FEATURE_REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"unregistered feature name: {name!r}") from exc


def features_by_family(family: FeatureFamily) -> tuple[str, ...]:
    return tuple(s.name for s in FEATURE_SPECS if s.family is family)


def required_warmup(names: list[str]) -> int:
    return max((FEATURE_REGISTRY[n].warmup_bars for n in names if n in FEATURE_REGISTRY), default=0)

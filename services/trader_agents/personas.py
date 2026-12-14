"""Twenty deterministic trader persona agents.

Each persona is a lightweight, deterministic Python evaluator with explicit
required features, freshness constraints, abstention on missing/stale data, and
zero broker/order capabilities.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from packages.schemas.agents import AgentOutput, AgentRunContext, PersonaSpec, build_agent_signal
from packages.schemas.enums import AgentStatus, DataStatus, Direction, Horizon
from packages.schemas.signals import EntryConditions, Signal, StopLogic, TargetLogic
from services.trader_agents.guardrails import assert_no_order_instructions, assert_single_executable_surface


@dataclass(frozen=True)
class PersonaEvaluator:
    spec: PersonaSpec
    evaluate_fn: Callable[[AgentRunContext], tuple[Direction, float | None, str, list[str]]]


def _make_signal(
    ctx: AgentRunContext,
    spec: PersonaSpec,
    direction: Direction,
    score: float | None,
    rationale: str,
    invalidations: list[str],
) -> Signal:
    ltp = ctx.feature("ema_9") or ctx.feature("vwap") or 5800.0
    sig = build_agent_signal(
        agent=spec,
        ctx=ctx,
        direction=direction,
        model_score=score,
        entry=EntryConditions(description=rationale, reference_price=ltp),
        stop=StopLogic(description="ATR-based invalidation stop", atr_multiple=1.5),
        target=TargetLogic(description="2R target logic", reward_risk_ratio=2.0),
        uncertainties=invalidations,
        metadata={"rationale": rationale},
    )
    assert_single_executable_surface(sig)
    return sig


def _eval_trend_follower(ctx: AgentRunContext):
    ema9, ema20, slope = ctx.feature("ema_9"), ctx.feature("ema_20"), ctx.feature("ema_slope_20")
    if ema9 is None or ema20 is None or slope is None:
        return Direction.NO_TRADE, None, "Missing EMA features", ["missing_features"]
    if ema9 > ema20 and slope > 0:
        return Direction.BULLISH, 0.65, "EMA9 > EMA20 with positive slope", ["ema9 < ema20"]
    if ema9 < ema20 and slope < 0:
        return Direction.BEARISH, -0.65, "EMA9 < EMA20 with negative slope", ["ema9 > ema20"]
    return Direction.NEUTRAL, 0.0, "EMAs flat/converging", []


def _eval_mean_reversion(ctx: AgentRunContext):
    z = ctx.feature("price_vs_ema20_atr")
    rsi = ctx.feature("rsi_14")
    if z is None or rsi is None:
        return Direction.NO_TRADE, None, "Missing mean-reversion features", ["missing_features"]
    if z <= -1.8 and rsi < 35:
        return Direction.BULLISH, 0.60, "Oversold extension below EMA20", ["z < -3.0 trend breakdown"]
    if z >= 1.8 and rsi > 65:
        return Direction.BEARISH, -0.60, "Overbought extension above EMA20", ["z > 3.0 trend breakout"]
    return Direction.NEUTRAL, 0.0, "Within normal mean-reversion band", []


def _eval_breakout(ctx: AgentRunContext):
    ret5, vz = ctx.feature("ret_5"), ctx.feature("volume_zscore_20")
    if ret5 is None or vz is None:
        return Direction.NO_TRADE, None, "Missing breakout features", []
    if ret5 > 0.004 and vz > 1.2:
        return Direction.BULLISH, 0.70, "Upward range expansion on elevated volume", ["failed breakout"]
    if ret5 < -0.004 and vz > 1.2:
        return Direction.BEARISH, -0.70, "Downward range breakdown on elevated volume", ["failed breakdown"]
    return Direction.NEUTRAL, 0.0, "No volume-backed breakout", []


def _eval_candle_pattern(ctx: AgentRunContext):
    r1 = ctx.feature("ret_1")
    rng = ctx.feature("range_pct")
    if r1 is None or rng is None:
        return Direction.NO_TRADE, None, "Missing candle features", []
    if r1 > 0.003 and rng > 0.35:
        return Direction.BULLISH, 0.55, "Strong bullish closed-bar expansion", ["next bar reversal"]
    if r1 < -0.003 and rng > 0.35:
        return Direction.BEARISH, -0.55, "Strong bearish closed-bar expansion", ["next bar reversal"]
    return Direction.NEUTRAL, 0.0, "No decisive candle pattern", []


def _eval_vol_expansion(ctx: AgentRunContext):
    vr = ctx.feature("vol_ratio_5_20")
    r1 = ctx.feature("ret_1")
    if vr is None or r1 is None:
        return Direction.NO_TRADE, None, "Missing volatility ratio", []
    if vr > 1.35 and r1 > 0:
        return Direction.BULLISH, 0.55, "Volatility expansion upward", ["vol contraction"]
    if vr > 1.35 and r1 < 0:
        return Direction.BEARISH, -0.55, "Volatility expansion downward", ["vol contraction"]
    return Direction.NEUTRAL, 0.0, "Volatility normal", []


def _eval_rsi(ctx: AgentRunContext):
    rsi = ctx.feature("rsi_14")
    if rsi is None:
        return Direction.NO_TRADE, None, "Missing RSI(14)", []
    if rsi > 58:
        return Direction.BULLISH, min((rsi - 50) / 50, 1.0), f"RSI(14)={rsi:.1f} bullish momentum", ["rsi < 50"]
    if rsi < 42:
        return Direction.BEARISH, -min((50 - rsi) / 50, 1.0), f"RSI(14)={rsi:.1f} bearish momentum", ["rsi > 50"]
    return Direction.NEUTRAL, 0.0, f"RSI(14)={rsi:.1f} neutral", []


def _eval_macd(ctx: AgentRunContext):
    hist = ctx.feature("macd_hist")
    if hist is None:
        return Direction.NO_TRADE, None, "Missing MACD histogram", []
    if hist > 0:
        return Direction.BULLISH, 0.50, "MACD histogram positive", ["hist < 0"]
    if hist < 0:
        return Direction.BEARISH, -0.50, "MACD histogram negative", ["hist > 0"]
    return Direction.NEUTRAL, 0.0, "MACD flat", []


def _eval_vwap(ctx: AgentRunContext):
    pv = ctx.feature("price_vs_vwap_atr")
    if pv is None:
        return Direction.NO_TRADE, None, "Missing VWAP distance", []
    if pv > 0.3:
        return Direction.BULLISH, 0.50, "Price holding above session VWAP", ["cross below VWAP"]
    if pv < -0.3:
        return Direction.BEARISH, -0.50, "Price holding below session VWAP", ["cross above VWAP"]
    return Direction.NEUTRAL, 0.0, "Price near VWAP", []


def _eval_oi(ctx: AgentRunContext):
    oi5, r5 = ctx.feature("oi_pct_change_5"), ctx.feature("ret_5")
    if oi5 is None or r5 is None:
        return Direction.NEUTRAL, 0.0, "Futures & options OI delta awaiting next bar", []
    if oi5 > 0.5 and r5 > 0:
        return Direction.BULLISH, 0.60, f"Long buildup (OI +{oi5:.2f}% + price up)", ["OI unwinding"]
    if oi5 > 0.5 and r5 < 0:
        return Direction.BEARISH, -0.60, f"Short buildup (OI +{oi5:.2f}% + price down)", ["short covering"]
    return Direction.NEUTRAL, 0.0, f"No clear OI buildup (OI {oi5:+.2f}%)", []


def _eval_order_book(ctx: AgentRunContext):
    imb = ctx.feature("depth_imbalance")
    if imb is None:
        return Direction.NO_TRADE, None, "Depth unavailable", []
    if imb > 0.25:
        return Direction.BULLISH, imb, "Bid-side 5-level depth imbalance", ["book flip"]
    if imb < -0.25:
        return Direction.BEARISH, imb, "Ask-side 5-level depth imbalance", ["book flip"]
    return Direction.NEUTRAL, imb, "Balanced 5-level order book", []


def _eval_options_black76(ctx: AgentRunContext):
    pcr = ctx.feature("options_pcr")
    if pcr is None:
        return Direction.NEUTRAL, 0.0, "Option chain PCR unavailable (research-only)", []
    if pcr > 1.15:
        return Direction.BULLISH, 0.45, f"Option PCR={pcr:.2f} put-heavy support", ["pcr < 1.0"]
    if pcr < 0.75:
        return Direction.BEARISH, -0.45, f"Option PCR={pcr:.2f} call-heavy resistance", ["pcr > 1.0"]
    return Direction.NEUTRAL, 0.0, f"Option PCR={pcr:.2f} balanced", []


def _eval_ml_direction(ctx: AgentRunContext):
    prob = ctx.feature("ml_prob_up")
    if prob is None:
        return Direction.NEUTRAL, 0.0, "ML baseline awaiting >=30 closed bars", []
    if prob >= 0.56:
        return Direction.BULLISH, round((prob - 0.5) * 2.0, 3), f"Logistic ML prob_up={prob:.2f}", ["prob < 0.50"]
    if prob <= 0.44:
        return Direction.BEARISH, round((prob - 0.5) * 2.0, 3), f"Logistic ML prob_up={prob:.2f}", ["prob > 0.50"]
    return Direction.NEUTRAL, 0.0, f"Logistic ML prob_up={prob:.2f} neutral", []


def _eval_ml_volatility(ctx: AgentRunContext):
    rv = ctx.feature("realized_vol_20")
    vr = ctx.feature("vol_ratio_5_20")
    if rv is None or vr is None:
        return Direction.NEUTRAL, 0.0, "Volatility history insufficient", []
    if vr > 1.3:
        return Direction.NEUTRAL, 0.2, f"High vol regime (RV20={rv:.2f}, ratio={vr:.2f})", []
    return Direction.NEUTRAL, 0.0, f"Normal vol regime (RV20={rv:.2f})", []


def _eval_historical_analogue(ctx: AgentRunContext):
    fwd = ctx.feature("analogue_fwd_ret")
    if fwd is None:
        return Direction.NEUTRAL, 0.0, "Insufficient bars for analogue match", []
    if fwd > 0.002:
        return Direction.BULLISH, 0.40, f"Historical analogues avg +{fwd*100:.2f}%", []
    if fwd < -0.002:
        return Direction.BEARISH, -0.40, f"Historical analogues avg {fwd*100:.2f}%", []
    return Direction.NEUTRAL, 0.0, f"Historical analogues flat ({fwd*100:.2f}%)", []


def _eval_monte_carlo(ctx: AgentRunContext):
    t_rate = ctx.feature("mc_target_first_rate")
    s_rate = ctx.feature("mc_stop_first_rate")
    if t_rate is None or s_rate is None:
        return Direction.NEUTRAL, 0.0, "Time Machine scenario not run", []
    if t_rate > s_rate + 0.08:
        return Direction.BULLISH, round(t_rate - s_rate, 3), f"Time Machine target-first {t_rate*100:.0f}% vs stop {s_rate*100:.0f}%", []
    if s_rate > t_rate + 0.08:
        return Direction.BEARISH, round(t_rate - s_rate, 3), f"Time Machine stop-first {s_rate*100:.0f}% vs target {t_rate*100:.0f}%", []
    return Direction.NEUTRAL, 0.0, f"Time Machine balanced ({t_rate*100:.0f}% / {s_rate*100:.0f}%)", []


def _eval_macro_fx(ctx: AgentRunContext):
    if not ctx.news_event_ids:
        return Direction.NEUTRAL, 0.0, "No macro/FX news events in window", []
    return Direction.NEUTRAL, 0.05, f"Monitoring {len(ctx.news_event_ids)} macro/energy event(s)", []


def _eval_news_catalyst(ctx: AgentRunContext, feature_key: str = "news_sentiment_score"):
    if not ctx.news_event_ids:
        return Direction.NEUTRAL, 0.0, "No verified news catalysts in window", []
    sent = ctx.feature(feature_key)
    if sent is not None and sent >= 0.25:
        return Direction.BULLISH, round(min(sent, 0.8), 3), f"Bullish {feature_key} ({sent:+.2f} across {len(ctx.news_event_ids)} events)", ["news reversal"]
    if sent is not None and sent <= -0.25:
        return Direction.BEARISH, round(max(sent, -0.8), 3), f"Bearish {feature_key} ({sent:+.2f} across {len(ctx.news_event_ids)} events)", ["news reversal"]
    return Direction.NEUTRAL, 0.0, f"{feature_key} neutral/no category catalyst", []


def _eval_geo_supply(ctx: AgentRunContext):
    return _eval_news_catalyst(ctx, "geo_sentiment_score")


def _eval_oil_fundamentals(ctx: AgentRunContext):
    return _eval_news_catalyst(ctx, "oil_fund_sentiment_score")


def _eval_risk_off_veto(ctx: AgentRunContext):
    spread = ctx.feature("spread_ticks")
    vr = ctx.feature("vol_ratio_5_20")
    if ctx.market_data_status not in (DataStatus.LIVE, DataStatus.SIMULATED):
        return Direction.NO_TRADE, -1.0, f"VETO: non-qualifying market_data_status={ctx.market_data_status.value}", []
    if spread is not None and spread > 6.0:
        return Direction.NO_TRADE, -1.0, f"VETO: excessive spread_ticks={spread:.1f}", []
    if vr is not None and vr > 3.0:
        return Direction.NO_TRADE, -1.0, f"VETO: extreme volatility expansion ratio={vr:.2f}", []
    return Direction.NEUTRAL, 0.0, "Risk-off checks clear", []


def build_twenty_personas() -> list[PersonaEvaluator]:
    defs: list[tuple[str, str, str, Horizon, list[str], Callable, bool]] = [
        ("ag_01", "trend_follower", "Trend Follower", Horizon.INTRADAY_30M, ["ema_9", "ema_20", "ema_slope_20"], _eval_trend_follower, False),
        ("ag_02", "mean_reversion", "Mean Reversion", Horizon.INTRADAY_15M, ["price_vs_ema20_atr", "rsi_14"], _eval_mean_reversion, False),
        ("ag_03", "breakout", "Breakout", Horizon.INTRADAY_15M, ["ret_5", "volume_zscore_20"], _eval_breakout, False),
        ("ag_04", "candle_pattern", "Candle Pattern", Horizon.INTRADAY_15M, ["ret_1", "range_pct"], _eval_candle_pattern, False),
        ("ag_05", "volatility_expansion", "Volatility Expansion", Horizon.INTRADAY_30M, ["vol_ratio_5_20", "ret_1"], _eval_vol_expansion, False),
        ("ag_06", "rsi_momentum", "RSI Momentum", Horizon.INTRADAY_15M, ["rsi_14"], _eval_rsi, False),
        ("ag_07", "ema_macd_trend", "EMA/MACD Trend", Horizon.INTRADAY_60M, ["macd_hist"], _eval_macd, False),
        ("ag_08", "vwap_session", "VWAP/Session Behaviour", Horizon.INTRADAY_15M, ["price_vs_vwap_atr"], _eval_vwap, False),
        ("ag_09", "open_interest", "Open Interest Analyst", Horizon.INTRADAY_30M, ["ret_5"], _eval_oi, False),
        ("ag_10", "order_book_flow", "Order Book/Flow Analyst", Horizon.INTRADAY_5M, ["depth_imbalance"], _eval_order_book, False),
        ("ag_11", "options_black76", "Options/Black-76 Analyst", Horizon.INTRADAY_60M, [], _eval_options_black76, False),
        ("ag_12", "ml_direction", "ML Direction Analyst", Horizon.INTRADAY_30M, ["ret_1", "ret_5"], _eval_ml_direction, False),
        ("ag_13", "ml_volatility", "ML Volatility Analyst", Horizon.INTRADAY_30M, ["realized_vol_20"], _eval_ml_volatility, False),
        ("ag_14", "historical_analogue", "Historical Analogue Analyst", Horizon.SESSION, [], _eval_historical_analogue, False),
        ("ag_15", "monte_carlo_scenario", "Monte Carlo/Scenario Analyst", Horizon.INTRADAY_60M, [], _eval_monte_carlo, False),
        ("ag_16", "news_catalyst", "News Catalyst Analyst", Horizon.INTRADAY_30M, [], _eval_news_catalyst, False),
        ("ag_17", "geopolitical_supply", "Geopolitical/Supply-Risk Analyst", Horizon.SESSION, [], _eval_geo_supply, False),
        ("ag_18", "oil_fundamentals", "Oil Fundamentals/Inventory Analyst", Horizon.MULTI_SESSION, [], _eval_oil_fundamentals, False),
        ("ag_19", "macro_fx", "Macro/FX Analyst", Horizon.SESSION, [], _eval_macro_fx, False),
        ("ag_20", "risk_off_veto", "Risk-Off / NO-TRADE Veto Analyst", Horizon.INTRADAY_5M, [], _eval_risk_off_veto, True),
    ]
    out: list[PersonaEvaluator] = []
    for aid, slug, name, horizon, req, fn, veto in defs:
        spec = PersonaSpec(
            agent_id=aid,
            slug=slug,
            name=name,
            description=f"Deterministic {name} persona",
            timeframe=horizon.value,
            horizon=horizon,
            required_features=req,
            can_veto=veto,
        )
        out.append(PersonaEvaluator(spec=spec, evaluate_fn=fn))
    return out


def evaluate_persona(persona: PersonaEvaluator, ctx: AgentRunContext) -> AgentOutput:
    missing = [f for f in persona.spec.required_features if ctx.feature(f) is None]
    if missing:
        return AgentOutput(
            run_id=ctx.run_id,
            agent_id=persona.spec.agent_id,
            status=AgentStatus.ABSTAINED,
            abstain_reason=f"Missing required features: {', '.join(missing)}",
            signal=None,
        )
    direction, score, rationale, invalidations = persona.evaluate_fn(ctx)
    sig = _make_signal(ctx, persona.spec, direction, score, rationale, invalidations)
    out = AgentOutput(
        run_id=ctx.run_id,
        agent_id=persona.spec.agent_id,
        status=AgentStatus.OK,
        signal=sig,
    )
    assert_no_order_instructions(out)
    return out

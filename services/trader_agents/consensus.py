"""Agent run manager and signal consensus/disagreement engine."""

from __future__ import annotations

from pydantic import Field

from packages.common.ids import new_id
from packages.schemas.agents import AgentOutput, AgentRunContext
from packages.schemas.common import StrictModel
from packages.schemas.enums import AgentStatus, Direction
from services.trader_agents.personas import PersonaEvaluator, build_twenty_personas, evaluate_persona


class EnsembleRun(StrictModel):
    ensemble_id: str = Field(default_factory=lambda: new_id("ens"))
    instrument: str
    canonical_symbol: str
    market_snapshot_id: str | None = None
    agent_run_ids: list[str] = Field(default_factory=list)
    signal_ids: list[str] = Field(default_factory=list)
    consensus_direction: Direction
    consensus_score: float = 0.0
    disagreement_ratio: float = 0.0
    vetoed_by: list[str] = Field(default_factory=list)
    supporting_count: int = 0
    contradicting_count: int = 0
    neutral_count: int = 0
    abstained_count: int = 0
    total_agents: int = 0
    weighted_bullish_score: float = 0.0
    weighted_bearish_score: float = 0.0
    min_threshold: float = 0.05
    weights_used: dict[str, float] = Field(default_factory=dict)


DEFAULT_AGENT_WEIGHTS: dict[str, float] = {
    "trend_follower": 0.6,
    "ema_macd_trend": 0.6,
    "mean_reversion": 1.0,
    "breakout": 1.1,
    "candle_pattern": 0.8,
    "volatility_expansion": 0.9,
    "rsi_momentum": 0.9,
    "vwap_session": 1.0,
    "open_interest": 1.1,
    "order_book_flow": 1.0,
    "options_black76": 1.0,
    "ml_direction": 0.7,
    "ml_volatility": 0.5,
    "historical_analogue": 0.9,
    "monte_carlo_scenario": 0.8,
    "news_catalyst": 1.0,
    "geopolitical_supply": 1.0,
    "oil_fundamentals": 1.0,
    "macro_fx": 0.8,
    "risk_off_veto": 1.0,
}


class AgentRunManager:
    def __init__(self, personas: list[PersonaEvaluator] | None = None, weights: dict[str, float] | None = None) -> None:
        self._personas = personas or build_twenty_personas()
        self._weights = weights or dict(DEFAULT_AGENT_WEIGHTS)

    @property
    def specs(self):
        return [p.spec for p in self._personas]

    def run_all(self, ctx: AgentRunContext) -> tuple[list[AgentOutput], EnsembleRun]:
        outputs: list[AgentOutput] = []
        bullish = 0
        bearish = 0
        neutral = 0
        no_trade = 0
        abstained = 0
        veto_reasons: list[str] = []
        supporting: list[str] = []
        contradicting: list[str] = []

        bull_weight_score = 0.0
        bear_weight_score = 0.0
        total_weight = 0.0
        min_threshold = 0.05

        for p in self._personas:
            out = evaluate_persona(p, ctx)
            outputs.append(out)
            w = self._weights.get(p.spec.slug, 1.0)
            if out.status != AgentStatus.OK or out.signal is None:
                abstained += 1
                continue
            d = out.signal.direction
            strength = abs(float(out.signal.model_score)) if out.signal.model_score is not None else 0.5
            if d == Direction.BULLISH:
                bullish += 1
                bull_weight_score += w * strength
                total_weight += w
                supporting.append(out.signal.signal_id)
            elif d == Direction.BEARISH:
                bearish += 1
                bear_weight_score += w * strength
                total_weight += w
                contradicting.append(out.signal.signal_id)
            elif d == Direction.NO_TRADE:
                no_trade += 1
                total_weight += w
                if p.spec.can_veto:
                    veto_reasons.append(str(out.signal.model_metadata.get("rationale") or p.spec.slug))
            else:
                neutral += 1
                total_weight += w

        active_votes = bullish + bearish
        net_score = round((bull_weight_score - bear_weight_score) / max(total_weight, 1e-9), 4)
        if veto_reasons:
            consensus_dir = Direction.NO_TRADE
            disagreement = 1.0
        elif active_votes == 0:
            consensus_dir = Direction.NO_TRADE
            disagreement = 0.0
        else:
            disagreement = round(1.0 - abs(bullish - bearish) / active_votes, 4)
            if net_score >= min_threshold and bullish > bearish:
                consensus_dir = Direction.BULLISH
            elif net_score <= -min_threshold and bearish > bullish:
                consensus_dir = Direction.BEARISH
                supporting, contradicting = contradicting, supporting
            else:
                consensus_dir = Direction.NO_TRADE
        ensemble = EnsembleRun(
            instrument=ctx.instrument,
            canonical_symbol=ctx.canonical_symbol,
            market_snapshot_id=ctx.market_snapshot_id,
            agent_run_ids=[ctx.run_id],
            signal_ids=[o.signal.signal_id for o in outputs if o.signal is not None],
            consensus_direction=consensus_dir,
            consensus_score=net_score,
            disagreement_ratio=disagreement,
            vetoed_by=veto_reasons,
            supporting_count=bullish,
            contradicting_count=bearish,
            neutral_count=neutral,
            abstained_count=abstained,
            total_agents=len(self._personas),
            weighted_bullish_score=round(bull_weight_score, 4),
            weighted_bearish_score=round(bear_weight_score, 4),
            min_threshold=min_threshold,
            weights_used=self._weights,
        )
        return outputs, ensemble

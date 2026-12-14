"""Deterministic, independent Risk Engine (hard execution boundary).

Rules:
* Rejects by default if any required check is missing or uncertain.
* No guessed capital or risk limits: unconfigured -> ``lots = 0``, ``BLOCK``.
* LLM cannot override any ``BLOCK`` verdict.
"""

from __future__ import annotations

import math

from packages.common.settings import Settings
from packages.schemas.enums import DataStatus, RiskVerdict, TradingMode
from packages.schemas.market import Contract
from packages.schemas.risk import OrderSizing, RiskCheck, RiskContext, RiskDecision, RiskPolicy


def compute_capital_split(settings: Settings) -> tuple[float | None, float | None]:
    """Rule 01: Split total capital into active trading half and locked backup half."""
    if settings.risk_capital_inr is None:
        return None, None
    frac = settings.risk_active_capital_fraction if settings.risk_use_half_capital_rule else 1.0
    active = round(settings.risk_capital_inr * frac, 2)
    backup = round(settings.risk_capital_inr - active, 2)
    return active, backup


def policy_from_settings(settings: Settings) -> RiskPolicy:
    active_cap, _ = compute_capital_split(settings)
    derived_daily_loss = (
        round(active_cap * settings.risk_daily_loss_pct_of_active, 2)
        if (active_cap is not None and settings.risk_use_half_capital_rule)
        else None
    )
    max_daily = settings.risk_max_daily_loss_inr if settings.risk_max_daily_loss_inr is not None else derived_daily_loss
    max_trade = settings.risk_max_risk_per_trade_inr if settings.risk_max_risk_per_trade_inr is not None else max_daily

    return RiskPolicy(
        capital_inr=active_cap,
        max_risk_per_trade_inr=max_trade,
        max_daily_loss_inr=max_daily,
        max_weekly_loss_inr=settings.risk_max_weekly_loss_inr,
        max_open_positions=settings.risk_max_open_positions,
        max_lots_per_order=settings.risk_max_lots_per_order,
        max_gross_exposure_inr=settings.risk_max_gross_exposure_inr,
        min_reward_risk_ratio=settings.risk_min_reward_risk_ratio,
        max_spread_ticks=settings.risk_max_spread_ticks,
        max_data_age_seconds=max(1, settings.mcx_stale_threshold_ms // 1000),
        max_orders_per_minute=settings.execution_max_orders_per_minute,
        order_type_allowlist=list(settings.execution_order_type_allowlist),
        config_fingerprint=settings.config_fingerprint(),
    )


class RiskEngine:
    """Deterministic risk validator and position sizer."""

    def __init__(self, settings: Settings, policy: RiskPolicy | None = None) -> None:
        self._settings = settings
        self._policy = policy or policy_from_settings(settings)
        self._seen_idempotency_keys: set[str] = set()

    def evaluate(
        self,
        *,
        ctx: RiskContext,
        contract: Contract,
        strategy_id: str | None = None,
        decision_id: str | None = None,
        agent_ids: list[str] | None = None,
        estimated_round_trip_cost_per_lot_inr: float = 0.0,
    ) -> RiskDecision:
        checks: list[RiskCheck] = []

        def _add(rule_id: str, passed: bool, message: str, *, observed=None, threshold=None, review: bool = False) -> None:
            checks.append(
                RiskCheck(
                    rule_id=rule_id,
                    passed=passed,
                    verdict_if_failed="REVIEW_REQUIRED" if review else "BLOCK",
                    observed=observed,
                    threshold=threshold,
                    message=message,
                    blocking=not review,
                )
            )

        # 1. Kill switch & operating mode
        _add("kill_switch", not (ctx.kill_switch_active or self._settings.kill_switch_enabled), "Global kill switch active" if (ctx.kill_switch_active or self._settings.kill_switch_enabled) else "Kill switch clear")

        mode_ok = self._settings.trading_mode != TradingMode.RESEARCH_ONLY
        _add("broker_health", mode_ok and (ctx.broker_healthy is not False), "Trading mode or broker health blocks orders")

        # 2. Data freshness & authenticity
        is_paper = self._settings.trading_mode == TradingMode.PAPER
        sim_allowed = is_paper and self._settings.risk_allow_simulated_data_for_paper
        status_ok = ctx.data_status == DataStatus.LIVE.value or (sim_allowed and ctx.data_status == DataStatus.SIMULATED.value)
        age_ok = ctx.data_age_seconds is not None and ctx.data_age_seconds <= self._policy.max_data_age_seconds
        if sim_allowed and ctx.data_status == DataStatus.SIMULATED.value:
            age_ok = True
        _add("feed_freshness", status_ok and age_ok, f"data_status={ctx.data_status}, age={ctx.data_age_seconds}s", observed=ctx.data_status, threshold="LIVE")

        # 3. Contract validity
        contract_ok = (
            bool(ctx.security_id)
            and ctx.security_id == contract.security_id
            and (ctx.days_to_expiry is None or ctx.days_to_expiry >= self._policy.min_contract_days_to_expiry)
        )
        _add("contract_validity", contract_ok, "Contract security_id and expiry check")

        # 4. Allowlists
        _add("instrument_allowlist", ctx.instrument in self._policy.approved_instruments, f"Instrument {ctx.instrument} allowlist check")
        if self._policy.approved_strategies:
            _add("strategy_allowlist", bool(strategy_id and strategy_id in self._policy.approved_strategies), "Strategy allowlist check")

        # 5. Duplicate & rate limit
        dup_ok = not (ctx.duplicate_fingerprint and ctx.duplicate_fingerprint in self._seen_idempotency_keys)
        _add("duplicate_order_guard", dup_ok, "Duplicate order fingerprint guard")
        _add("order_rate_cap", ctx.orders_last_minute < self._policy.max_orders_per_minute, "Order rate cap", observed=ctx.orders_last_minute, threshold=self._policy.max_orders_per_minute)

        # 6. Event pause & spread
        _add("event_pause_window", not ctx.event_pause_active, ctx.event_pause_reason or "No active event pause")
        if self._policy.max_spread_ticks is not None and ctx.spread_ticks is not None:
            _add("spread_liquidity", ctx.spread_ticks <= self._policy.max_spread_ticks, "Spread within limit", observed=ctx.spread_ticks, threshold=self._policy.max_spread_ticks)

        # 7. Entry / Stop / Target validity
        entry = ctx.reference_price
        stop = ctx.proposed_stop
        entry_stop_ok = entry is not None and stop is not None and entry > 0 and stop > 0 and abs(entry - stop) >= contract.tick_size_inr
        _add("entry_stop_target_validity", entry_stop_ok, "Entry and stop prices must be valid and distinct")

        if entry_stop_ok and self._policy.min_reward_risk_ratio is not None:
            if ctx.proposed_target is None:
                _add("reward_risk_threshold", False, "Target required to verify minimum Risk:Reward ratio", observed=None, threshold=self._policy.min_reward_risk_ratio)
            else:
                rr = abs(ctx.proposed_target - entry) / abs(entry - stop)
                _add("reward_risk_threshold", rr >= self._policy.min_reward_risk_ratio, f"Risk:Reward 1:{rr:.2f} (min 1:{self._policy.min_reward_risk_ratio:.1f})", observed=round(rr, 2), threshold=self._policy.min_reward_risk_ratio)

        # 8. Capital & risk limits must be explicitly configured (NO GUESSED DEFAULTS)
        cap_ok = self._policy.is_fully_configured()
        _add("capital_configured", cap_ok, "Explicit capital and risk limits configured" if cap_ok else "Risk limits unconfigured (no guessed defaults)")

        # 9. Loss limits ("Screen Off" lockout when daily loss hit) & open positions
        if self._policy.max_daily_loss_inr is not None:
            daily_ok = ctx.realized_pnl_today_inr > -self._policy.max_daily_loss_inr
            msg = (
                "Daily loss within 2% limit"
                if daily_ok
                else f"SCREEN OFF: Daily loss limit reached ({ctx.realized_pnl_today_inr:.0f} / -{self._policy.max_daily_loss_inr:.0f} INR)"
            )
            _add("daily_loss_limit", daily_ok, msg, observed=ctx.realized_pnl_today_inr, threshold=-self._policy.max_daily_loss_inr)
        if self._policy.max_weekly_loss_inr is not None:
            _add("weekly_loss_limit", ctx.realized_pnl_week_inr > -self._policy.max_weekly_loss_inr, "Weekly loss limit check", observed=ctx.realized_pnl_week_inr, threshold=-self._policy.max_weekly_loss_inr)
        if self._policy.max_open_positions is not None:
            _add("max_open_positions", (ctx.open_positions + ctx.pending_orders) < self._policy.max_open_positions, "Max open positions check")

        failed_rules = [c.rule_id for c in checks if not c.passed and c.blocking]
        review_rules = [c.rule_id for c in checks if not c.passed and not c.blocking]

        # Deterministic position sizing
        sizing = OrderSizing(lots=0)
        if not failed_rules and entry is not None and stop is not None and cap_ok:
            risk_per_lot = abs(entry - stop) * contract.multiplier + estimated_round_trip_cost_per_lot_inr
            max_trade = self._policy.max_risk_per_trade_inr or 0.0
            rem_daily = (self._policy.max_daily_loss_inr or 0.0) + ctx.realized_pnl_today_inr
            avail_budget = ctx.available_funds_inr if ctx.available_funds_inr is not None else (self._policy.capital_inr or 0.0)
            budget = min(max_trade, rem_daily, avail_budget)

            if risk_per_lot <= 0 or budget <= 0:
                failed_rules.append("risk_budget_positive")
            else:
                raw_lots = math.floor(budget / risk_per_lot)
                capped_lots = min(raw_lots, self._policy.max_lots_per_order or raw_lots)
                if self._policy.max_gross_exposure_inr is not None:
                    lot_notional = entry * contract.multiplier
                    rem_exp = max(0.0, self._policy.max_gross_exposure_inr - ctx.gross_exposure_inr)
                    capped_lots = min(capped_lots, math.floor(rem_exp / lot_notional)) if lot_notional > 0 else 0
                if capped_lots <= 0:
                    failed_rules.append("max_risk_per_trade")
                else:
                    sizing = OrderSizing(
                        lots=int(capped_lots),
                        risk_per_lot_inr=round(risk_per_lot, 2),
                        max_trade_risk_inr=max_trade,
                        remaining_daily_risk_inr=round(rem_daily, 2),
                        available_risk_budget_inr=round(budget, 2),
                        binding_constraint="max_lots_per_order" if capped_lots == self._policy.max_lots_per_order else "risk_budget",
                    )

        if failed_rules:
            verdict = RiskVerdict.BLOCK
            sizing = OrderSizing(lots=0, reasons=failed_rules)
            reason = f"BLOCKED: {', '.join(failed_rules)}"
        elif review_rules:
            verdict = RiskVerdict.REVIEW_REQUIRED
            reason = f"REVIEW_REQUIRED: {', '.join(review_rules)}"
        else:
            verdict = RiskVerdict.PASS
            if ctx.duplicate_fingerprint:
                self._seen_idempotency_keys.add(ctx.duplicate_fingerprint)
            reason = f"PASS: sized {sizing.lots} lot(s)"

        return RiskDecision(
            verdict=verdict,
            instrument=ctx.instrument,
            side=ctx.side,
            strategy_id=strategy_id,
            agent_ids=agent_ids or [],
            decision_id=decision_id,
            checks=checks,
            failed_rules=failed_rules,
            review_rules=review_rules,
            reason=reason,
            sizing=sizing,
            context=ctx,
            policy_version=self._policy.policy_version,
            config_fingerprint=self._policy.config_fingerprint,
            authentic_market_data=ctx.is_authentic_market_data,
            is_simulation=not ctx.is_authentic_market_data,
        )

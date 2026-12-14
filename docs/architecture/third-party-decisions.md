# ADR: Third-Party Engine & Dependency Decisions

## Status
Accepted

## Context
StillWorks AI Trading Intelligence requires an auditable, leakage-free MCX Crude Oil (`CRUDEOIL` / `CRUDEOILM`) research and paper-trading platform. External trading frameworks (`Lean`, `NautilusTrader`, `vn.py`, `backtesting.py`, `OpenBB`) carry either copyleft licenses (`AGPL-3.0`, `LGPL-3.0`), heavy C++/Rust/.NET runtime footprints, or US/Chinese equity assumptions that conflict with MCX contract specs (`100 BBL` / `10 BBL`, `MCX_COMM`, IST session boundaries, 5-level depth cap).

## Decision
1. **Modular Monolith in Python 3.12 + FastAPI + SQLAlchemy 2.0**: Bounded contexts (`market_data`, `data_quality`, `news_intelligence`, `feature_engine`, `strategies`, `trader_agents`, `orchestration`, `risk_engine`, `execution`, `results`, `research`) communicate via versioned Pydantic v2 contracts (`packages/schemas`).
2. **In-House Deterministic Quant & Backtest Engine**: Implemented using NumPy and strict chronological next-bar execution so there is zero hidden lookahead, full support for MCX multipliers/tick rounding/slippage/fees, and no copyleft dependencies.
3. **Pattern-Only Reuse of AI Agent Repos**: Adopt `TradingAgents` (lead/specialist isolation, evidence citations) and `Vibe-Trading` (session replay, skill/tool allowlists) as architectural patterns only.
4. **React + TypeScript + Vite + Tailwind Dashboard**: Clean dark-mode terminal with explicit `LIVE` / `STALE` / `SIMULATED` / `UNAVAILABLE` states.

## Consequences
- Minimal, permissive dependency tree (`MIT` / `BSD-3` / `Apache-2.0`).
- Zero opaque third-party execution paths; every risk check and paper fill is unit-tested and replayable.

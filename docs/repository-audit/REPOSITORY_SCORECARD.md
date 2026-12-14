# Repository Scorecard

> [!NOTE]
> The 145-link directory text file referenced in the master prompt was not present in the workspace `reference/` folder (only `reference/MCX_API_DOC_extracted.md` was present). Below is the scorecard for all 22 named must-inspect repositories and the 4 core agent/trading skill repositories, evaluated for compatibility with MCX Crude Oil (`CRUDEOIL` / `CRUDEOILM`) and our Python 3.12 / React TypeScript stack.

| Repository / Package | Purpose & Key Modules | Language / Stack | License | Compatibility & Reuse Mode | Rationale & Adaptation Required |
|---|---|---|---|---|---|
| `HKUDS/Vibe-Trading` | Agent kernel, session replay, tool/skill loading, Research Lab | Python | MIT (verify upstream) | **Pattern-only** | Broad multi-asset/crypto/US assumptions; adapt session replay & evidence artifacts for MCX |
| `TauricResearch/TradingAgents` | Lead/specialist research orchestration, context isolation | Python | Apache-2.0 | **Pattern-only** | Explicitly research-only; adapt specialist roles (Macro, Geopolitics, Quant, Risk) |
| `Jakeschincariol/day-trader-skill` | Scanner, entry timer, exit planner, Time Machine, risk sizing | Markdown/Scripts | Permissive (verify) | **Pattern-only** | US-equity/Alpaca/Yahoo assumptions; replace with MCX contract & paper-first rules |
| `Jakeschincariol/trader-skill` | Portfolio, rebalancing, tax-lot, disclosure monitor | Markdown/Scripts | Permissive (verify) | **Pattern-only** | US-equity assumptions; adapt lot-tracking & position ledger concepts |
| `QuantConnect/Lean` | Event-driven multi-asset engine | C# / Python | Apache-2.0 | **Reject (for Phase 1-9)** | Heavy C#/.NET runtime; unnecessary complexity for single-exchange MCX research |
| `nautechsystems/nautilus_trader` | High-performance event-driven trading engine | Rust / Python | LGPL-3.0 | **Defer** | LGPL-3.0 & steep operational footprint; in-house Python backtester is clearer & auditable |
| `kernc/backtesting.py` | Lightweight vectorized/event backtester | Python | AGPL-3.0 | **Reject** | AGPL-3.0 copyleft incompatible with proprietary platform; build clean in-house engine |
| `polakowo/vectorbt` | Fast vectorized backtesting | Python / Numba | Apache-2.0 (v0.x) | **Defer** | Pro version is commercial; simple next-bar in-house Python engine avoids hidden lookahead |
| `microsoft/qlib` | Quantitative ML research platform | Python | MIT | **Pattern-only** | Useful point-in-time feature & walk-forward patterns; too heavy as direct dependency |
| `vnpy/vnpy` | Chinese futures/CTA trading framework | Python / C++ | MIT | **Reject** | CTP/Chinese exchange assumptions; incompatible with MCX/Dhan/Angel One |
| `lballabio/QuantLib` | Derivatives pricing & Greeks | C++ / SWIG | BSD-3 | **Defer** | Heavy C++ build; in-house NumPy Black-76 validated against fixtures suffices |
| `domokane/FinancePy` | Financial derivatives pricing | Python / Numba | MIT | **Pattern-only** | Reference formulas for Black-76 futures options validation |
| `ranaroussi/quantstats` | Portfolio analytics & tearsheets | Python | Apache-2.0 | **Pattern-only** | Reference Sharpe/Sortino/drawdown definitions; adapt for single-instrument MCX futures |
| `dcajasn/Riskfolio-Lib` | Portfolio optimization | Python | BSD-3 | **Defer** | Multi-asset allocation not needed for single-commodity CRUDEOIL/CRUDEOILM |
| `akfamily/akshare` | Chinese financial data | Python | MIT | **Reject** | Irrelevant market focus |
| `OpenBB-finance/OpenBB` | Financial data terminal | Python | AGPL-3.0 | **Reject** | AGPL-3.0 license and US-centric providers |
| `ProsusAI/finBERT` | Financial sentiment NLP | Python / PyTorch | Apache-2.0 | **Defer** | Requires PyTorch/GPU footprint; rule/LLM bounded extraction used initially |
| `microsoft/LightGBM` | Gradient boosted trees | C++ / Python | MIT | **Defer (optional ML)** | Good candidate once sufficient clean MCX candle history is captured; baseline uses NumPy |
| `dmlc/xgboost` | Gradient boosted trees | C++ / Python | Apache-2.0 | **Defer (optional ML)** | Same as LightGBM; baseline logistic/ridge implemented in pure NumPy |
| `TA-Lib/ta-lib-python` | Technical indicators | C / Python | BSD | **Pattern-only** | C library build friction on Windows/VPS; deterministic NumPy indicators implemented directly |
| `paperswithbacktest/awesome-systematic-trading` | Curated systematic trading links | Docs | N/A | **Research-only** | Reference literature only |
| `anthropics/oss-scanner` | Open-source security/code scanner | Python | Apache-2.0 | **Research-only** | Reference for security auditing patterns |

# Agent Topology

## 20 Deterministic Trader Persona Agents
All 20 personas run as fast, deterministic Python modules—never 20 parallel LLM calls. Each persona outputs a canonical `Signal` (`BULLISH | BEARISH | NEUTRAL | NO_TRADE`) and passes `assert_no_order_instructions()` and `assert_single_executable_surface()`.

1. **Trend Follower** (`trend_follower`)
2. **Mean Reversion** (`mean_reversion`)
3. **Breakout** (`breakout`)
4. **Candle Pattern** (`candle_pattern`)
5. **Volatility Expansion** (`volatility_expansion`)
6. **RSI Momentum** (`rsi_momentum`)
7. **EMA/MACD Trend** (`ema_macd_trend`)
8. **VWAP/Session Behaviour** (`vwap_session`)
9. **Open Interest Analyst** (`open_interest`)
10. **Order Book/Flow Analyst** (`order_book_flow`)
11. **Options/Black-76 Analyst** (`options_black76`)
12. **ML Direction Analyst** (`ml_direction`)
13. **ML Volatility Analyst** (`ml_volatility`)
14. **Historical Analogue Analyst** (`historical_analogue`)
15. **Monte Carlo/Scenario Analyst** (`monte_carlo_scenario`)
16. **News Catalyst Analyst** (`news_catalyst`)
17. **Geopolitical/Supply-Risk Analyst** (`geopolitical_supply`)
18. **Oil Fundamentals/Inventory Analyst** (`oil_fundamentals`)
19. **Macro/FX Analyst** (`macro_fx`)
20. **Risk-Off / NO_TRADE Veto Analyst** (`risk_off_veto`)

## Lead & Specialist LLM Orchestrator
- **Specialists** (Market Structure, Quant Research, Oil Fundamentals, Macro/FX, Geopolitical/Supply News, Options Research, Risk Review) produce compact evidence-backed summaries.
- **Lead Research Orchestrator** synthesizes the consensus packet into a strict JSON `LLMDecision`.
- Any timeout, budget overrun, schema error, prompt-injection flag, or missing evidence falls back deterministically to `NO_TRADE`.

# System Overview

StillWorks AI Trading Intelligence is structured as a modular monolith with clear bounded contexts and optional background workers.

```mermaid
flowchart LR
    MCX["MCX Market Data Service\n(REST + WS)"] --> MD["Market Data & Contract Resolver"]
    NEWS["Public News & Macro\n(EIA, OPEC, Open-Meteo, GDACS, GDELT)"] --> NI["News Intelligence\n(SSRF Guard, Dedupe, Event Time)"]
    MD --> DQ["Data Quality Validators"]
    DQ --> FE["Feature Engine\n(Point-in-Time Indicators)"]
    FE --> QE["Quant Engines\n(ML, Black-76, Candle, Time Machine)"]
    NI --> TA["20 Deterministic Persona Agents"]
    QE --> TA
    FE --> TA
    TA --> CON["Signal Normaliser & Consensus"]
    CON --> ORCH["Research Orchestrator & LLM\n(Bounded Specialists -> NO_TRADE Fallback)"]
    ORCH --> RISK["Independent Risk Engine\n(Deterministic Hard Gate)"]
    RISK --> EXEC["Paper Broker & Execution\n(LIVE_DISABLED by Default)"]
    EXEC --> LEDGER["Immutable Result Ledger &\nStrategy Attribution"]
    LEDGER --> UI["StillWorks Trading Terminal\n(React + FastAPI)"]
```

## Key Invariants
- **Paper-First**: `TRADING_MODE=PAPER` and `LIVE_TRADING_ENABLED=false` by default.
- **Single Executable Surface**: Trader agents and LLMs emit research evidence/recommendations only; only the deterministic Risk Engine + Execution service can size and simulate orders.
- **Honest Data Provenance**: Every record carries `data_status` (`LIVE`, `STALE`, `HISTORICAL`, `DELAYED`, `UNAVAILABLE`, `SIMULATED`) and `data_mode`.

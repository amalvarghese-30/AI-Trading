# Data Flow & Persistence

```mermaid
sequenceDiagram
    participant MCX as MCX API / WS
    participant GW as MarketDataGateway
    participant DQ as DataQuality
    participant DB as PostgreSQL / SQLite
    participant FE as FeatureEngine
    participant AG as 20 Personas + Consensus
    participant LLM as Orchestrator
    participant RK as RiskEngine
    participant PB as PaperBroker

    MCX->>GW: Quote / Depth / Candle (UTC + IST)
    GW->>DQ: Validate OHLC, freshness, contract expiry
    DQ->>DB: Persist market_events_raw & canonical tables
    DB->>FE: Point-in-time closed bars & depth
    FE->>AG: Deterministic FeatureVector
    AG->>LLM: Compact DecisionPacket (signals + news_event_ids)
    LLM->>RK: Structured Decision (or NO_TRADE fallback)
    RK->>RK: Deterministic checks (freshness, limits, kill switch)
    alt PASS
        RK->>PB: Approved TradeProposal (lots > 0)
        PB->>DB: Order, Fill, Position, ResultLedger
    else BLOCK / REVIEW_REQUIRED
        RK->>DB: Persist blocked RiskCheck audit
    end
```

## Timezone & Timestamp Policy
- All timestamps are persisted in **UTC** via `UTCDateTime`.
- Display layers convert to **Asia/Kolkata (IST, UTC+05:30)**.
- `exchange_timestamp` and `received_at` are recorded separately.
- Forming candles have `closed=false` and are excluded from closed-bar strategies.

# StillWorks AI Trading Intelligence

**MCX Crude Oil Quantitative Research & Paper-Trading Platform**

> [!IMPORTANT]
> **Paper-Trading by Default (`TRADING_MODE=PAPER`, `LIVE_TRADING_ENABLED=false`)**
> Live broker execution is hard-disabled by default. No LLM, strategy agent, news collector, or dashboard control can place a live exchange order. All research, agent signals, and risk checks are strictly auditable and replayable.

## Overview

StillWorks AI Trading Intelligence is a modular quantitative research and paper-trading platform focused on:
- **MCX CRUDEOIL** Futures (100 BBL/lot, ₹1.00/BBL tick = ₹100/tick)
- **MCX CRUDEOILM** Mini Futures (10 BBL/lot, ₹1.00/BBL tick = ₹10/tick)
- **MCX Crude Oil Options** (research-only Black-76 valuation & Greeks)

### Core Architecture Flow
`MCX REST/WS + Public News/Macro Sources` → `Data Quality & Contract Resolver` → `Immutable Raw Archive & Point-in-Time Features` → `Quant Engines (ML, Black-76, Candle, Simulation)` → `20 Deterministic Trader Persona Agents` → `Consensus & Lead/Specialist LLM Decision Support` → `Deterministic Risk Gate` → `Paper Broker Simulation` → `Immutable Result Ledger & Attribution` → `React Trading Terminal`

## Operating Modes
| Mode | Description | Default |
|---|---|---|
| `PAPER` | Full simulated paper execution with conservative fills, latency & fees | **Default** |
| `RESEARCH_ONLY` | Market/news collection and research only; no order placement | Available |
| `LIVE_DISABLED` | Hard block on all live broker adapters | **Enforced** |
| `LIVE_APPROVAL_REQUIRED` | Gated live path requiring explicit owner config, broker/MCX verification & exact-ticket hash approval | Disabled |

## Quickstart (Local Development)

### 1. Backend & Workers (Python 3.12+)
```powershell
# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Copy environment template and configure safe defaults
Copy-Item .env.example .env

# Run database migrations
alembic upgrade head

# Start API server (FastAPI)
uvicorn apps.api.main:app --reload --port 8000
```

### 2. Frontend Dashboard (React + Vite + TypeScript)
```powershell
cd apps/dashboard
npm install
npm run dev
```

### 3. Run Tests
```powershell
pytest
```

## Documentation
- [System Overview](docs/architecture/system-overview.md)
- [Data Flow](docs/architecture/data-flow.md)
- [Agent Topology](docs/architecture/agent-topology.md)
- [Third-Party Decisions (ADR)](docs/architecture/third-party-decisions.md)
- [Repository Scorecard](docs/repository-audit/REPOSITORY_SCORECARD.md)
- [MCX API Mapping](docs/integrations/mcx-api-mapping.md)
- [MCX Data Limitations](docs/integrations/mcx-data-limitations.md)
- [News Source Registry](docs/integrations/news-source-registry.md)
- [Threat Model](docs/security/threat-model.md)
- [Risk Policy](docs/risk/risk-policy.md)
- [Backtesting Methodology](docs/research/backtesting-methodology.md)
- [Local Development](docs/operations/local-development.md)
- [VPS Deployment](docs/operations/vps-deployment.md)
- [Incident Runbook](docs/operations/incident-runbook.md)

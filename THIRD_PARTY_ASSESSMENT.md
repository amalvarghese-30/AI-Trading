# Third-Party Assessment

This document records the assessment of third-party libraries, reference repositories, and external services evaluated for **StillWorks AI Trading Intelligence**.

## Core Architectural Decisions
1. **No monolithic external trading engine imported**: We evaluated `QuantConnect/Lean` (C#), `nautechsystems/nautilus_trader` (Rust/Python), and `vnpy/vnpy` (GPL-style/heavy desktop assumptions). Importing a full external engine would introduce severe MCX-specific impedance mismatch and licensing/runtime complexity. Instead, we built a clean, deterministic, Python-native bounded-context architecture tailored to MCX `CRUDEOIL` / `CRUDEOILM` contracts.
2. **Pattern-only reuse from AI trading repos**: `Vibe-Trading` and `TradingAgents` are used strictly for architectural patterns (session replay, lead/specialist separation, evidence citations, read-only research isolation). Neither repository's order-execution or US-equity assumptions are imported.
3. **Minimal, permissive Python core**: FastAPI (MIT), Pydantic v2 (MIT), SQLAlchemy 2.0 (MIT), Alembic (MIT), httpx (BSD-3), websockets (BSD-3), NumPy (BSD-3), PyYAML (MIT), pytest (MIT).
4. **In-house Black-76 & Backtester**: Implemented directly with NumPy/math and validated against textbook/limiting-case fixtures rather than pulling heavy C++ bindings (`QuantLib`) for initial research.
5. **Frontend stack**: React 19 (MIT), TypeScript (Apache-2.0), Vite (MIT), Tailwind CSS (MIT), Lucide React (ISC), Lightweight Charts / SVG custom terminal charts.

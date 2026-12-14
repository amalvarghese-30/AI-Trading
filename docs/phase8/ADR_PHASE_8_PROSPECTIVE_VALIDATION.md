# ADR: Phase 8 Prospective Multi-Expiry Validation Architecture

**Status:** Accepted  
**Date:** 2026-12-14  

## 1. Context
Phase 7 established causal market-regime classification (`causal-regime-v1`), chronological walk-forward validation, moving-block bootstrap ML uncertainty (`NO_DEMONSTRATED_EDGE`), and a shadow ledger (`shadow_decisions`). However, all stored `CRUDEOIL 15m` history (`3,625` bars) comes from a single active contract (`CRUDEOIL@2026-12-18:576264`), and futures OI is `null` upstream.

## 2. Decisions
1. **Honest Multi-Expiry Capability Gate:** Probe `mcx.stillworks.in` for expired contract IDs. Where expired contracts are unavailable from the upstream gateway, classify historical cross-expiry generalisation explicitly as `BLOCKED_BY_DATA_AVAILABILITY` / `BLOCKED_BY_PROVIDER` and build deterministic multi-expiry manifests, continuous-series roll policies (calendar-based fallback, never OI-based when OI is `null`), and readiness tiers for prospective accumulation.
2. **Pre-Registered Hypothesis Registry (`HypothesisRegistryRow`):** Require every confirmatory/exploratory strategy evaluation to register its hypothesis, primary metric, cost schedule, and family before execution, with Holm / Benjamini–Hochberg multiple-testing adjustment.
3. **Idempotent Prospective Shadow Engine:** Extend `shadow_decisions` with deterministic bar-level idempotency (`decision_key`), overlap-group tracking (raw vs non-overlapping effective outcome counts), and delayed outcome reconciliation (`outcome_at > feature_cutoff_at`) without ever invoking `PaperBroker` or live broker adapters.
4. **Protected Deployment Policy:** All Phase 8 development, migrations, and tests run on `phase-8/prospective-multiexpiry-validation` with a draft PR; `main` and production remain untouched until explicit owner approval.

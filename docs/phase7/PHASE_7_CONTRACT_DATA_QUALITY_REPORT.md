# PHASE 7 CONTRACT DATA QUALITY REPORT

**Endpoint:** `GET /api/research/datasets/CRUDEOIL/15m/manifest` (`eced158`)

## 1. Observed Production Dataset Manifest (`CRUDEOIL 15m`)
- **Dataset Version:** `dsm_CRUDEOIL_15m_d880a136b27150f9` (`manifest_hash: d880a136b27150f9`)
- **Canonical Contract Spec (`mcx-contract-spec-v1`):** `CRUDEOIL` = `100` barrels/lot (`tick_size_inr: 1.0`), `CRUDEOILM` = `10` barrels/lot (`tick_size_inr: 1.0`).
- **Bar Count & Span:** `3,625` closed bars across `65` `Asia/Kolkata` trading sessions (`2026-09-15T15:00:00+05:30` → `2026-12-14T14:30:00+05:30`).
- **Contract Observed:** `CRUDEOIL@2026-12-18:576264` (`3,625` bars).
- **Continuous Series Status:** `SINGLE_ACTIVE_SECURITY_ID_NO_ROLL_HISTORY` (no multi-expiry roll history is fabricated).
- **Data Quality Checks:** `oi_null_count: 3,625` (missing futures OI preserved as `null`, never zero-filled), `outside_standard_session_bars: 5` (flagged, not altered).
- **Calendar Limitation (`mcx-cal-2026-v1`):** Standard Mon–Fri `09:00–23:55 IST` + known 2026 major holidays; special MCX Muhurat/evening sessions require explicit exchange circular confirmation.

# PHASE 8.4.1 CI EVIDENCE

## Local Verification (Windows Host)
- `.\.venv\Scripts\pytest.exe -v` → **90 passed, 5 skipped** in `43.16s` (`tests/integration/postgres` skipped locally because `TEST_POSTGRES_URL` is unset on the Windows host).
- `cd apps\dashboard; npm run build` → **Exited with code 0** (`tsc -b && vite build`, `38 modules transformed`, `built in 6.57s`).
- `.\.venv\Scripts\alembic.exe heads` → `5d9e2c4a1f03 (head)` (single head, linear chain from `1e0eef8b37e8`).

## GitHub Actions CI Configuration (`.github/workflows/ci.yml`)
Every `push` and `pull_request` runs three independent jobs:
1. `backend-tests`: `pytest -v` (full 90-test suite).
2. `frontend-build`: `cd apps/dashboard && npm ci && npm run build`.
3. `postgres16-validation`: `postgres:16-alpine` service + `postgresql-client-16` + `REQUIRE_POSTGRES_TESTS=1` running `pytest -v tests/integration/postgres` (5 mandatory PostgreSQL 16 tests covering Scenarios A–D and env target verification).

*Exact GitHub Actions run IDs and job conclusions for the pushed Phase 8.4.1 commit are reported upon workflow completion.*

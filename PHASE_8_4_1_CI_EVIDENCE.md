# PHASE 8.4.1 CI EVIDENCE

## Local Verification (Windows Host)
- `.\.venv\Scripts\pytest.exe -v` → **90 passed, 5 skipped** in `43.16s` (`tests/integration/postgres` skipped locally because `TEST_POSTGRES_URL` is unset on the Windows host).
- `cd apps\dashboard; npm run build` → **Exited with code 0** (`tsc -b && vite build`, `38 modules transformed`, `built in 6.57s`).
- `.\.venv\Scripts\alembic.exe heads` → `5d9e2c4a1f03 (head)` (single head, linear chain from `1e0eef8b37e8`).

## GitHub Actions CI Results (Commit `5c9020fa8c0baea55651b320e57be5f20356f534`)
- **Push Workflow (`49623419236`):** https://github.com/amalvarghese-30/AI-Trading/actions/runs/49623419236
  - `backend-tests`: **completed / success** (90 passed, 5 PG tests skipped when `TEST_POSTGRES_URL` unset)
  - `frontend-build`: **completed / success** (`npm ci && npm run build`)
  - `postgres16-validation`: **completed / success** (5/5 PostgreSQL 16 tests passed against `postgres:16-alpine` + `postgresql-client-16` with `REQUIRE_POSTGRES_TESTS=1`)
- **Pull Request Workflow (`49623432456`):** https://github.com/amalvarghese-30/AI-Trading/actions/runs/49623432456
  - `backend-tests`: **completed / success**
  - `frontend-build`: **completed / success**
  - `postgres16-validation`: **completed / success** (5/5 PostgreSQL 16 tests passed)

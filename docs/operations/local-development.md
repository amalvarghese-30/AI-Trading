# Local Development Guide

## Prerequisites
- Python 3.12+
- Node.js 20+ (for `apps/dashboard`)
- Optional: Docker & Docker Compose

## Backend Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
alembic upgrade head
uvicorn apps.api.main:app --reload --port 8000
```

## Frontend Setup
```powershell
cd apps/dashboard
npm install
npm run dev
```

## Running Tests
```powershell
pytest
```

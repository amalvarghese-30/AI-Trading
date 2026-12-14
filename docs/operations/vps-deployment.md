# VPS Deployment Guide (Non-Disruptive)

## Safety Rules for Existing VPS Hosts
- Never stop, reset, or reconfigure unrelated PM2 processes, Docker containers, reverse proxies, or databases.
- Use an isolated Docker Compose project (`stillworks-ai-trading`), dedicated network, dedicated named volumes, and non-conflicting localhost-bound ports (`127.0.0.1:8010` API, `127.0.0.1:5173` / `127.0.0.1:3010` Dashboard).
- Keep `TRADING_MODE=PAPER` and `LIVE_TRADING_ENABLED=false` in staging/production unless explicitly authorized after broker & MCX/SEBI verification.

## Deployment Steps
1. Check existing ports (`ss -tulpn` or `netstat -tuln`) to confirm `8010`, `3010`, `5433`, `6380` are free.
2. Copy `.env.example` to `.env` and set `DATABASE_URL`, `MCX_INTERNAL_API_KEY`, `SESSION_SECRET`, and role passwords.
3. Run `docker compose -p stillworks-trading up -d --build`.
4. Run migrations: `docker compose -p stillworks-trading exec api alembic upgrade head`.
5. Configure your existing reverse proxy (Nginx/Caddy/Cloudflare Tunnel) manually to proxy a private subdomain to `127.0.0.1:3010` and `127.0.0.1:8010`.

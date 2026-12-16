# NEUAURA Deployment Guide

## Local Development (SQLite, No Docker)

- Backend: `uvicorn app.main:app --host 0.0.0.0 --port 8000`
- Frontend: `npm --prefix frontend run build` served via Vite or Nginx/Caddy

## Production Migration to PostgreSQL & Connected Providers

1. Provision PostgreSQL 15+ and set `DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/neuaura` and `DATABASE_SYNC_URL=postgresql://user:pass@host:5432/neuaura` in `.env`.
2. Run Alembic migrations:
   ```bash
   npm run db:migrate
   ```
3. Set `NEUAURA_MODE=connected` and `ALLOW_DEMO_AUTH=false`.
4. Generate strong 64-char secrets for `JWT_SECRET_KEY` and `DEVICE_TOKEN_SECRET`.
5. Configure live provider keys (`SARVAM_API_KEY`, `GEMINI_API_KEY` or `OPENAI_API_KEY`, `POS_PROVIDER`, `PAYMENT_PROVIDER`).
6. Terminate TLS (`https://` and `wss://`) at a reverse proxy (Nginx, Caddy, or Cloud Load Balancer).

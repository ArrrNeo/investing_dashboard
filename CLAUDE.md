# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Multi-broker portfolio tracker: FastAPI backend + Next.js frontend, with broker data from
SnapTrade and market/fundamentals data from yfinance, Polygon.io, SimFin, and FMP.
`REQUIREMENTS.md` is the product spec, `API_CALLS.md` documents every external API call
(trigger, cache TTL, derived formulas) — update `API_CALLS.md` when you add or change a
call or a derived metric. `TODO.md` tracks known bugs/backlog.

## Commands

```bash
./setup.sh                 # first run: venv, npm install, alembic upgrade, systemd user services
./setup.sh --restart-only  # after a git pull: restart services without reinstall/rebuild
./start.sh                 # foreground alternative: kills ports, starts backend/worker/frontend into logs/

# Backend (from backend/, with ../.venv active)
../.venv/bin/uvicorn main:app --reload --port 8000
../.venv/bin/python worker.py            # background worker — must run separately from the API
../.venv/bin/ruff check .                # the only backend lint in CI
../.venv/bin/alembic upgrade head
../.venv/bin/alembic revision -m "msg"
../.venv/bin/python test_day_change.py   # ad-hoc script, not pytest; hits live yfinance + local DB

# Frontend (from frontend/)
npm run dev
npm run build
npx tsc --noEmit                         # the only frontend check in CI

docker compose build && docker compose up   # postgres + redis + backend + frontend
```

There is no test suite. CI (`.github/workflows/ci.yml`, on `main`) runs exactly: `ruff check`,
`tsc --noEmit`, and a `docker compose build`.

Logs: `journalctl --user -u portfolio-{backend,worker,frontend} -f` under systemd, or
`logs/*.log` when started via `start.sh`.

## Architecture

**Three processes.** `main.py` (uvicorn, port 8000), `worker.py` (APScheduler `BlockingScheduler`),
and the Next.js server (port 3001 under systemd/`start.sh`, 3000 under Docker). The worker is a
separate process sharing the same DB — API handlers must not do slow external fetches; they read
cache tables the worker fills.

**Request path is cache-first, never blocking.** The browser calls `/api/*` on the frontend origin;
`next.config.ts` rewrites it to the backend, so only the frontend port needs to be exposed.
`routers/portfolio.py` reads `positions_cache` + `ticker_*` tables and returns immediately;
anything missing is enqueued (`worker_jobs`, `priority=1`) and picked up by the worker's 30 s
priority poll, appearing on the next refresh. `_cold_start_fetch` is the only inline SnapTrade
path, for a user with no cached rows yet.

**Worker jobs** (`worker.py: main()`): positions every 5 min (handler itself skips when market
closed), quotes every 5 min, market data 16:30 ET, fundamentals 17:00 ET, valuation history
17:30 ET, activities every 60 min, priority poll every 30 s. `main.py` additionally runs one
in-API APScheduler job: the 16:30 ET `historical_snapshots` write.

**Two cache layers, deliberately.** DB tables (`positions_cache`, `ticker_market_data`,
`ticker_details`, `ticker_fundamentals`, `valuation_history`) are the worker-maintained
source of truth for the API. `cache/cache_manager.py` is a separate TTL cache (Redis when
`REDIS_URL` is set, else JSON files) used by the service layer for raw provider responses;
TTLs are market-hours aware via `market_aware_ttl`. Both backends check age at read time so
misses behave identically.

**Data-source rules.** Day change and live price come *only* from `yfinance_service.get_quotes`
— one self-consistent `(price, prev_close)` pair per ticker, so the value is identical across
accounts. Mixing broker prices with Polygon previous closes caused split-base blowups; don't
reintroduce it (see `test_day_change.py` and the recent commits). Polygon (free tier, 5 req/min,
enforced ~12.5 s gap in `polygon_service.py`) supplies OHLCV bars, RSI, and ticker details.
Fundamentals provider is chosen in `enrichment_service._fund_provider()`: SimFin > FMP > none.

**Config and secrets.** `config.py` loads `secrets.json` from the repo root into env vars, then
Pydantic `Settings`. JWT and Fernet keys auto-generate into `backend/.jwt_secret` and
`backend/.fernet.key` if absent; the seeded admin password lands in `backend/.admin_creds`.
SnapTrade per-user secrets are Fernet-encrypted in `app_users` (`auth_service.encrypt_secret`).
`startup.py` seeds the admin user from `USER_ID`/`USER_SECRET` on an empty DB.

**Database.** SQLAlchemy 2 declarative (`models/orm_models.py`), Alembic migrations. Default is
SQLite with WAL + `synchronous=NORMAL` so the worker's writes don't block API reads; Docker
points `DATABASE_URL` at Postgres. `database.py` branches on the URL for `check_same_thread`.

**Frontend.** Next.js 16 App Router + React 19, TanStack Query, Tailwind 4, Recharts. Read
`frontend/AGENTS.md`: this Next.js version has breaking changes from training data — consult
`node_modules/next/dist/docs/` before writing App Router code. `lib/api.ts` is the single fetch
wrapper (bearer token from `localStorage`, 401 → redirect to `/login`); `lib/types.ts` mirrors
`models/schemas.py` and both must be updated together. Builds use `output: "standalone"`, and
`public/` + `.next/static/` must be copied into `.next/standalone/` after every build — both
`setup.sh` and `start.sh` do this.

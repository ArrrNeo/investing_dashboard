# Portfolio Tracker & Central Trading Desk

A self-hosted, multi-broker portfolio analytics dashboard and central trading desk built with **Next.js 16**, **FastAPI**, and a cache-first background worker architecture.

> ### 🚀 Live Demo & Sample Dashboard Sheet
> - **[Explore the Live Web Demo →](https://arrrneo.github.io/investing_dashboard/)** — Zero login, zero API keys, and zero setup required. Runs on a read-only, synthetic **$100,000** multi-broker portfolio (Robinhood + Charles Schwab) so you can click through every screen, chart, signal, and order preview right in your browser.
> - **[View the Sample Google Sheet Dashboard →](https://docs.google.com/spreadsheets/d/14DlrsHpEqXcQvEy3NdHWU7Oxhq5jJk_FxICAcGvCN-c/edit?usp=sharing)** — Live-synced companion spreadsheet managed jointly by the app and Gemini LLM commentary (details below).

---

## What It Does

- **Unified Multi-Broker Portfolio (`/`)** — Aggregates equities, ETFs, options (with strike, expiry, and DTE), and cash across **Robinhood** (direct API), **Charles Schwab** (OAuth 2.0 Trader & Market Data API), and optional **SnapTrade** connections. Includes sortable/customizable columns, color-coded position groups, inline notes, per-ticker recent buy/sell averages, daily net-worth history, and a one-click **Hide Amounts** privacy toggle.
- **Opportunities & Signals Engine (`/signals`)** — Computes portfolio-wide **Valuation Dislocation**, **Accumulate**, **Trim**, and **Hold** signals from historical P/E & P/S percentiles, 52-week drawdowns, Wilder's RSI-14, revenue/earnings growth, and recent buy cost anchors — all evaluated locally from cached DB tables.
- **Deep Ticker Analysis & Charts (`/analysis/[ticker]`)** — Interactive Recharts views for daily OHLCV price + rolling RSI-14, multi-year P/E and P/S valuation history, quarterly TTM revenue & net income growth (YoY % and absolute), daily position value/P&L snapshots, and an editable investment thesis card.
- **Central Trading Desk (`/trade`)** — Multi-broker equity order ticket (`Market`, `Limit`, `Stop`, `Stop-Limit`; `DAY` / `GTC`), live quotes, pre-trade validation previews, working order management (Replace / Cancel), **Robinhood Recurring Buys** management, and an immutable **Order Audit Log**. Built with **Dry-Run Mode enabled by default**, configurable max notional caps, and extended-hours guardrails.
- **Full Order & Activity History (`/orders`)** — Filterable buy/sell execution history across accounts backed by local incremental activity syncing.
- **Hybrid Google Sheets Sync + Gemini LLM Commentary** — Scheduled export to a companion Google Sheet ([sample sheet](https://docs.google.com/spreadsheets/d/14DlrsHpEqXcQvEy3NdHWU7Oxhq5jJk_FxICAcGvCN-c/edit?usp=sharing)) managed partially by the app and partially by **Gemini LLM**:
  - **App-managed tabs** (`Overview`, `Portfolio`, `Signals`, `Orders`, `Recurring`, and `Signals Guide`) are automatically updated and formatted by the background worker.
  - **Gemini LLM commentary** lives in **1 preserved sheet** (`AI Review`, storing per-ticker qualitative commentary & review timestamps) and surfaces inline via **1 dedicated column** on the `Signals` tab (`AI Context`, dynamically linked via `XLOOKUP`), preserved across every automated app sync.

---

## Architecture

The self-hosted stack runs as **three cache-first processes** so API requests never block on slow third-party broker or market-data calls:

1. **Frontend (`frontend/`)** — Next.js 16 (App Router) + React 19, TanStack Query, Tailwind CSS v4, Recharts. Proxies `/api/*` to the backend via Next.js rewrites (only the frontend port needs to be exposed).
2. **API Server (`backend/main.py`)** — FastAPI + SQLAlchemy 2 + Alembic (SQLite WAL by default; PostgreSQL in Docker), JWT auth, Fernet-encrypted credentials, and nightly 16:30 ET position snapshots.
3. **Background Worker (`backend/worker.py`)** — APScheduler jobs that proactively refresh broker positions, live quotes (`yfinance`), OHLCV/RSI/details (`Polygon.io`), fundamentals & forward consensus (`SimFin` / `FMP` / `yfinance`), valuation history, and account activities.

---

## Quick Start

### 1. Run the Demo Locally (No API Keys or Backend)

```bash
cd frontend
npm install
npm run dev:demo
```

Open `http://localhost:3002` — auto-enters the read-only demo showcase with synthetic data. See [DEMO.md](DEMO.md) for static export and Vercel / GitHub Pages deployment instructions.

### 2. Run the Full Self-Hosted Stack

**Prerequisites:** Python 3.11+, Node.js 18+ (or Docker Compose).

1. Copy `.env.example` to `.env` and set your security keys.
2. Create `secrets.json` in the repo root with your provider API keys (`POLYGON_API_KEY`, `SIMFIN_API_KEY` or `FMP_API_KEY`, and `CLIENT_ID` / `CONSUMER_KEY` if using SnapTrade) and configure broker credentials in **Settings**.
3. Start the stack:

```bash
# Option A: Local foreground (backend + worker + frontend)
./start.sh

# Option B: Systemd user services (install, build, migrate, start)
./setup.sh

# Option C: Docker Compose (PostgreSQL + Redis + backend + frontend)
docker compose up --build
```

---

## Documentation

- [DEMO.md](DEMO.md) — Local demo preview & static deployment guide (Vercel / GitHub Pages)
- [API_CALLS.md](API_CALLS.md) — External API inventory, rate limits, cache TTLs, and metric formulas
- [REQUIREMENTS.md](REQUIREMENTS.md) — Full product specification

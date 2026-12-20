# Pluggable Broker Provider Plan (`fresh_start`)

**Date:** 2026-12-19  
**Goal:** Decouple `fresh_start` from direct SnapTrade coupling by introducing a clean, swappable `BrokerProvider` interface + `BrokerManager`, allowing fallback/testing with **direct Charles Schwab Trader API v1** and **`robin_stocks` (Robinhood)** while keeping **SnapTrade** as an optional provider.

---

## 1. Current Coupling Audit

The frontend, DB cache tables (`positions_cache`, `account_activities`, `dry_run_orders`, `order_audit_log`, `historical_snapshots`), and market-data enrichment pipeline (Polygon, SimFin, yfinance) are already **broker-agnostic**.

Only **7 backend modules** currently import `snaptrade` directly:

| Module | Current SnapTrade Calls |
|---|---|
| `backend/worker.py` | `get_accounts`, `get_positions`, `get_cash_balance` |
| `backend/main.py` (`_daily_snapshot`) | `get_accounts`, `get_positions` |
| `backend/routers/accounts.py` | `get_accounts` |
| `backend/routers/portfolio.py` (`_cold_start_fetch`) | `get_accounts`, `get_positions`, `get_cash_balance` |
| `backend/services/activity_service.py` | `get_accounts`, `get_account_activities` |
| `backend/services/trading_service.py` | `get_quote`, `get_orders`, `place_equity_order`, `cancel_order`, `replace_equity_order` |
| `backend/routers/brokers.py` (+ `auth.py`, `startup.py`) | `list_authorizations`, `get_broker_auth_url`, `delete_authorization`, `register_user` |

The core coupling to remove is raw SnapTrade dict parsing (`instrument.kind`, `units`, `cost_basis`, etc.) inside `worker.py` and `portfolio.py` — normalization should move inside each provider.

---

## 2. Target Architecture

Create `backend/services/brokers/`:

```
backend/services/brokers/
├── __init__.py             # BrokerManager (routes calls by account_id / provider config)
├── base.py                 # Abstract BrokerProvider + normalized dataclasses/TypedDicts
├── snaptrade_provider.py   # Wraps existing services/snaptrade_service.py
├── schwab_provider.py      # Official Schwab Trader API v1 & Market Data API v1 (OAuth 2.0)
└── robinhood_provider.py   # robin_stocks adapter (multi-account + TOTP 2FA)
```

### Normalized `BrokerProvider` Interface (`base.py`)

Every provider implements the same small contract and returns normalized dicts/models:

1. `get_auth_status(user) -> ProviderAuthStatus`
2. `get_accounts(user) -> list[NormalizedAccount]`  
   (`id`, `name`, `number`, `broker_name`, `institution_name`, `total_value`, `cash_value`, `authorization_id`, `connection_type`, `tradable`, `disabled`)
3. `get_positions(user, account_id) -> list[NormalizedPosition]`  
   (`ticker`, `description`, `asset_type`, `units`, `price`, `cost_basis`, `market_value`, `unrealized_pnl`, `unrealized_pnl_pct`, plus option fields `option_type`, `strike_price`, `expiry_date`, `days_to_expiry`)
4. `get_cash_balance(user, account_id) -> float`
5. `get_activities(user, account_id, start_date=None) -> list[NormalizedActivity]`
6. `get_quote(user, account_id, symbol) -> QuoteResponse | None`
7. `get_open_orders(user, account_id) -> list[WorkingOrder]`
8. `place_equity_order(user, account_id, order_req) -> WorkingOrder`
9. `cancel_order(user, account_id, order_id) -> dict`
10. `replace_equity_order(user, account_id, order_id, replace_req) -> WorkingOrder`

### Provider Selection Config (`config.py` / `secrets.json`)

Add an environment / `secrets.json` flag:

```json
{
  "BROKER_PROVIDERS": "schwab,robinhood"
}
```

Supported values:
- `"snaptrade"` — existing SnapTrade-only mode
- `"schwab,robinhood"` — direct Charles Schwab API + direct `robin_stocks`
- `"schwab"` — direct Schwab API only (for isolated testing)
- `"snaptrade,schwab"` — hybrid (e.g., SnapTrade for read-only accounts + direct Schwab for trading)

---

## 3. Reusable Adapters Already Built in `robinhood_app`

Both direct adapters already exist and were verified in `/home/neo/workspace/robinhood/apps/robinhood_app`:

- **Schwab Direct:** `robinhood_app/backend/brokers/schwab_adapter.py`
  - Official `/v1/oauth/authorize` + `/v1/oauth/token` with 30-min access token auto-refresh & 7-day refresh token expiration tracking.
  - Accepts either raw auth `code` or full pasted browser callback URL.
  - Account discovery via `/trader/v1/accounts/accountNumbers` + `/trader/v1/accounts`.
  - Positions (equities + options via OCC parser), real-time bid/ask/last quotes (`/marketdata/v1/quotes`), and native `POST` place / `DELETE` cancel / atomic `PUT` replace.
  - **Upgrade for `fresh_start`:** Store Schwab OAuth tokens & credentials Fernet-encrypted in DB (or `secrets.json` + encrypted token table) instead of plaintext JSON files.

- **Robinhood Direct:** `robinhood_app/backend/brokers/robinhood_adapter.py`
  - Uses `robin_stocks` + `pyotp` for Base32 TOTP 2FA resolution, 0-byte corrupted pickle cleanup, and strict `access_token` login verification.
  - Supports multi-account positions (Individual, Roth IRA, Traditional IRA, Joint, Crypto), quotes, open orders, equity execution (`market`, `limit`, `stop`, `stop_limit`), cancel, and cancel-then-verify-then-place replace.
  - **Requirement:** Add `robin_stocks` and `pyotp` to `fresh_start/backend/requirements.txt`, and supply valid Robinhood email, password, and 2FA TOTP secret.

---

## 4. Implementation Steps (When Ready)

1. **Create `backend/services/brokers/`** with `base.py`, `snaptrade_provider.py`, `schwab_provider.py`, `robinhood_provider.py`, and `BrokerManager`.
2. **Refactor the 7 backend callers** (`worker.py`, `main.py`, `accounts.py`, `portfolio.py`, `activity_service.py`, `trading_service.py`, `brokers.py`) to call `broker_manager` instead of `snaptrade` directly, removing raw SnapTrade field parsing from `worker.py` and `portfolio.py`.
3. **Add direct broker auth endpoints** in `routers/brokers.py`:
   - `GET /api/brokers/direct/status`
   - `POST /api/brokers/schwab/config`, `GET /api/brokers/schwab/auth-url`, `POST /api/brokers/schwab/exchange`, `POST /api/brokers/schwab/refresh`
   - `POST /api/brokers/robinhood/login` (with optional `mfa_code` override)
4. **Update Settings UI (`/settings`)** to show direct Schwab OAuth setup/token countdown and Robinhood login controls alongside SnapTrade connections.
5. **Verify & deploy:**
   - Run `ruff check .` (backend), `npx tsc --noEmit` & `npm run build` (frontend).
   - Test with **Dry-Run Mode enabled** first, then test live Schwab quotes & orders, then restart systemd services (`./setup.sh --restart-only`).

---

## 5. Known Caveats & Migration Notes

- **Account IDs:** Switching from SnapTrade to direct providers changes `account_id` values (e.g., SnapTrade UUIDs → `SCHWAB_INDIVIDUAL_463`, `RH_ROTH_IRA`). Clear stale `positions_cache` rows for replaced accounts (or let the worker rebuild them). Tickers-keyed data (`groups`, global `notes`, `historical_snapshots`, `valuation_history`, and existing `account_activities`) stays intact.
- **Schwab OAuth Consent:** Requires an approved Charles Schwab Developer Portal app (`APP_KEY`, `APP_SECRET`, `CALLBACK_URL`) and browser re-consent every 7 days when the refresh token expires.
- **Robinhood Unofficial API:** `robin_stocks` is unofficial and sensitive to credential/2FA changes; ensure updated credentials and TOTP secret are tested before relying on it for live orders.
- **Activity History Window:** Schwab's official `/orders` & `/transactions` endpoints query in bounded date windows (e.g., 60 days per call); keep existing `account_activities` rows in SQLite and incrementally append new executions.

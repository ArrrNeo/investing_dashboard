# API Calls & Data Pipeline Reference

All external API calls made per user session, their trigger conditions, cache lifetime, and any derived calculations.

---

## 1. SnapTrade API

**Auth:** `(user_id, user_secret)` from DB, `(CLIENT_ID, CONSUMER_KEY)` from `secrets.json`  
**Rate limit:** None enforced (broker-side limits apply)  
**SDK:** `snaptrade_client`

| Call | SDK Method | Trigger | Frequency | Cache | Notes |
|---|---|---|---|---|---|
| List authorizations | `connections.list_brokerage_authorizations` | Every accounts/positions/activities request | Per request (no cache) | None | Gateway to all other calls; returns `authorization_id` list |
| List accounts | `connections.list_brokerage_authorization_accounts` | Per authorization, on every accounts/positions request | Per request | 5 min (market open) / 60 min (closed) — via positions cache | One call per authorization |
| Get positions | `account_information.get_all_account_positions` | `GET /api/portfolio/{account_id}` | 5 min (open) / 60 min (closed) | File cache: `cache/positions/` | Returns `{results: [{instrument, units, price, cost_basis}]}` |
| Get cash balance | `account_information.get_user_account_balance` | Same as get positions | Same as positions | Stored alongside positions cache | Finds `currency.code == "USD"`, returns `cash` field |
| Get account activities | `account_information.get_account_activities` | `GET /api/orders/trade-stats` (foreground on first call; background incremental after) | Foreground: once ever per account. Background: at most once per 60 min per account | SQLite `account_activities` table (permanent) | Auto-paginated with `offset`; fetches from `2020-01-01` on first sync, from `MAX(trade_date) − 1 day` on incremental |
| Get orders | `account_information.get_user_account_orders` | `GET /api/trading/orders/open` (active accounts only) | On demand (Trading Desk) | None | Fetches open working orders; skipped for disabled connections |
| Live equity quote | `trading.get_user_account_quotes` | `GET /api/trading/quote/{symbol}` & order preview | On demand (Order Ticket) | None | Prioritized SnapTrade → yfinance → DB cache fallback |
| Symbol search | `reference_data.symbol_search_user_account` | Live `POST /api/trading/orders` | Per live order | None | Resolves ticker to `universal_symbol_id` before live placement |
| Place equity order | `trading.place_force_order` | Live `POST /api/trading/orders` (only when `dry_run_mode=False`) | User confirmed | None | Market / Limit / Stop / StopLimit; DAY / GTC; REGULAR / EXTENDED |
| Cancel / Replace order | `trading.cancel_order`, `trading.replace_order` | `DELETE`/`PUT /api/trading/orders/{account_id}/{order_id}` | User triggered | None | Live brokerage orders only (`DRY-*` handled locally in DB) |

### Derived calculations (SnapTrade data)

| Metric | Formula | Where |
|---|---|---|
| `market_value` | `units × price` | `portfolio.py: _parse_position` |
| `unrealized_pnl` | `(price − cost_basis) × units` | `portfolio.py: _parse_position` |
| `unrealized_pnl_pct` | `(price − cost_basis) / cost_basis × 100` | `portfolio.py: _parse_position` |
| `days_to_expiry` | `expiration_date − today` | `portfolio.py: _parse_position` (options only) |
| `total_market_value` | `sum(position.market_value)` incl. cash | `portfolio.py: _build_response` |
| `total_unrealized_pnl` | `sum(position.unrealized_pnl)` | `portfolio.py: _build_response` |
| `last_N_buys avg_price` | weighted avg of last N BUY prices: `Σ(price×units) / Σ(units)` | `activity_service.py: query_trade_stats` |
| `last_N_sells avg_price` | weighted avg of last N SELL prices | `activity_service.py: query_trade_stats` |

---

## 2. Polygon.io API

**Auth:** `POLYGON_API_KEY` from `secrets.json`  
**Rate limit:** Free tier = 5 req/min → enforced 12.5 s minimum gap between calls  
**Client:** `httpx` in `polygon_service.py`  
**Cache layer:** File (`cache/polygon/`) + in-memory hot cache (same TTL)

| Call | Endpoint | Trigger | Frequency | Cache TTL | Data returned |
|---|---|---|---|---|---|
| Daily OHLCV bars | `GET /v2/aggs/ticker/{ticker}/range/1/day/{from}/{to}` | Portfolio enrichment on cache miss | Once per ticker per day | **24 hours** | 30 days of daily OHLCV bars |
| Ticker details | `GET /v3/reference/tickers/{ticker}` | Portfolio enrichment on cache miss | Once per ticker per day | **24 hours** | Name, sector, market cap, exchange, description |

### Derived calculations (Polygon data)

| Metric | Formula | Where |
|---|---|---|
| `rsi` | Wilder's 14-period RSI from daily closes | `polygon_service.py: _rsi` |
| `week_52_high` | `max(bar.high for bar in last_30_bars)` — approximation from 30d window | `enrichment_service.py` |
| `week_52_low` | `min(bar.low for bar in last_30_bars)` | `enrichment_service.py` |

> **Note:** True 52-week high/low would require 365 days of bars. Current implementation uses the 30-day window returned by the aggs call — an approximation. Polygon free tier does support longer ranges; extending the date window is a future improvement.

---

## 3. SimFin API

**Auth:** `SIMFIN_API_KEY` from `secrets.json`  
**Rate limit:** ~1 req/sec enforced (1.1 s minimum gap)  
**Client:** `httpx` in `simfin_service.py`  
**Cache layer:** File (`cache/simfin/`)  
**Coverage:** ~5,000 US-listed stocks. ETFs, foreign ADRs, and recent IPOs are not covered (return empty).

| Call | Endpoint | Trigger | Frequency | Cache TTL | Data returned |
|---|---|---|---|---|---|
| Quarterly income statements | `GET /companies/statements/compact?statements=pl&period=q1,q2,q3,q4` | Portfolio enrichment on cache miss | Once per ticker per day | **24 hours** | 8 quarters of revenue + net income rows |
| Share price + shares outstanding | `GET /companies/prices/compact?start={last_report_date}` | Same request as above (2nd call per ticker) | Once per ticker per day (same miss) | **24 hours** (stored together with above) | Last closing price, common shares outstanding |

### Derived calculations (SimFin data)

| Metric | Formula | Where |
|---|---|---|
| `ttm_revenue` | `sum(revenue for last 4 quarters)` | `simfin_service.py: get_fundamentals` |
| `ttm_net_income` | `sum(net_income for last 4 quarters)` | `simfin_service.py: get_fundamentals` |
| `revenue_growth` | `(ttm_revenue / prior_ttm_revenue − 1) × 100` | `simfin_service.py: get_fundamentals` |
| `market_cap` | `last_price × shares_outstanding` | `simfin_service.py: get_fundamentals` |
| `pe_ratio` | `market_cap / ttm_net_income` (only if net income > 0) | `simfin_service.py: get_fundamentals` |
| `ps_ratio` | `market_cap / ttm_revenue` | `simfin_service.py: get_fundamentals` |

**Ticker aliases applied before querying SimFin:**

| SnapTrade ticker | SimFin ticker |
|---|---|
| GOOGL | GOOG |
| BRK.B | BRK-B |
| BRK.A | BRK-A |

---

## 4. Frontend polling (React Query)

These are calls from the browser to the local backend, not external APIs.

| Query | Endpoint | Refetch interval | staleTime | gcTime |
|---|---|---|---|---|
| Accounts list | `GET /api/accounts` | 5 min (market open) / 60 min (closed) | — | — |
| Portfolio positions | `GET /api/portfolio/{id}` | 5 min / 60 min | 4 min | — |
| Groups | `GET /api/groups` | Manual only | 5 min | 10 min |
| Trade stats | `GET /api/orders/trade-stats?n={N}` | Manual only | 1 hour | 2 hours |
| Enrichment poll | `GET /api/portfolio/{id}` | Every 15 s while enrichment pending | — | — |

---

## 5. Per-user call budget (steady state, market open)

First load after cache expiry (worst case, 60 tickers):

| Source | Calls | Rate limit | Wall time |
|---|---|---|---|
| SnapTrade (positions + cash) | ~10 (2 per account × 5 accounts) | None | ~3–5 s |
| Polygon (OHLCV + details) | 2 per ticker × 60 = 120 | 5/min | ~25 min (background) |
| SimFin (statements + prices) | 2 per ticker × 60 = 120 | ~1/s | ~4 min (background) |

Subsequent loads (within cache TTL, same day):

| Source | Calls | Wall time |
|---|---|---|
| SnapTrade | ~10 (positions always re-fetched within TTL window) | ~3–5 s |
| Polygon | 0 (24h cache) | 0 |
| SimFin | 0 (24h cache) | 0 |
| Trade stats | 0 (SQLite, <200 ms) | <200 ms |

---

## 6. Local SQLite (no external calls)

| Table | Written by | Read by | Retention |
|---|---|---|---|
| `account_activities` | `activity_service.sync_account` | `activity_service.query_trade_stats` | Permanent; upsert by SnapTrade activity ID |
| `groups` / `position_groups` | Groups CRUD endpoints | Portfolio enrichment | Permanent until user deletes |
| `notes` | Notes CRUD endpoints | Portfolio enrichment | Permanent until user deletes |
| `historical_snapshots` | APScheduler daily job (16:30 ET) | Historical chart endpoint | Permanent |
| `trading_settings` | `PUT /api/trading/settings` | `trading_service` guardrails & UI | Per-user; `dry_run_mode=True` by default |
| `dry_run_orders` | `trading_service` (place/replace/cancel in dry-run) | `GET /api/trading/orders/open` | Permanent; enables full simulated order testing |
| `order_audit_log` | `trading_service` (all place/replace/cancel/rejected events) | `GET /api/trading/audit` | Immutable audit history |
| Signals engine (`GET /api/signals`) | Local read-only computation across `positions_cache`, `valuation_history`, `ticker_market_data`, `ticker_fundamentals`, `account_activities` | `/signals` page | Zero external API calls; computes 1Y/2Y/All valuation percentiles, Buy/Trim scores, and Value Dislocation flags |

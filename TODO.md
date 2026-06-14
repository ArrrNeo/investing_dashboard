# TODO

## Historical Portfolio Snapshots

**Use case:** Track net worth and portfolio value over time.

Once per day after market close, snapshot each held position (price, market value,
unrealized P&L, RSI) into the `historical_snapshots` table. This builds a personal
time series enabling:

- Portfolio net worth chart (1W / 1M / 3M / 1Y)
- Per-ticker P&L history
- RSI history at time of purchase

SnapTrade + Polygon don't provide historical *portfolio* value — they only know
current positions and market prices. The only way to reconstruct "what was my
portfolio worth on date X" is to snapshot it daily yourself.

**What exists already:**
- `historical_snapshots` table in `orm_models.py` (schema ready, unpopulated)
- Fields: `user_id`, `ticker`, `date`, `open`, `high`, `low`, `close`, `volume`, `pe_ratio`, `market_value`, `unrealized_pnl`

**What needs building:**
- APScheduler job: runs daily after 4 PM ET, writes one row per held position
- `GET /api/historical/{ticker}` endpoint: reads snapshots for charts
- Frontend chart component (Recharts): total portfolio value over time + per-ticker drill-down

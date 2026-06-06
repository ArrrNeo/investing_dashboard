"""
Enrichment service — merges SnapTrade positions with Polygon.io market data.

Pattern: cache-first + background fill.
  1. Return enriched positions immediately using whatever is already cached.
  2. Tickers with no cached data are queued for background fetching.
  3. On the next portfolio refresh (5 min during market hours) those tickers
     will be cached and appear enriched.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi import BackgroundTasks

from models.schemas import Position
from services.polygon_service import polygon

ENRICHABLE = {"stock", "etf", "adr"}


def enrich_positions(
    positions: list[Position],
    background_tasks: BackgroundTasks | None = None,
) -> list[Position]:
    enrichable_idx = [(i, p) for i, p in enumerate(positions) if p.asset_type in ENRICHABLE]
    if not enrichable_idx:
        return positions

    # Map ticker → current price (use SnapTrade price — real-time from broker)
    ticker_price: dict[str, float] = {p.ticker: p.price for _, p in enrichable_idx}
    unique_tickers = list(ticker_price.keys())

    # Split into cache-ready vs needs-fetch
    ready, missing = [], []
    for t in unique_tickers:
        (ready if polygon.is_cached(t) else missing).append(t)

    # Schedule background fetch for missing tickers
    if missing:
        if background_tasks:
            background_tasks.add_task(_fill_cache, missing, ticker_price)
        else:
            _fill_cache(missing, ticker_price)  # blocking (e.g. force=True)

    # Derive enrichment from cache (instant — no API calls)
    enrichment: dict[str, dict] = {}
    for t in ready:
        aggs    = polygon.get_aggs(t)      # from cache
        details = polygon.get_details(t)   # from cache
        if aggs or details:
            enrichment[t] = polygon.derive_enrichment(t, ticker_price[t], aggs or [], details or {})

    # Apply to positions
    result = list(positions)
    for i, pos in enrichable_idx:
        data = enrichment.get(pos.ticker)
        if data:
            result[i] = pos.model_copy(update={k: v for k, v in data.items() if v is not None})
    return result


def _fill_cache(tickers: list[str], ticker_price: dict[str, float]) -> None:
    """Fetch aggs + details for each ticker sequentially (rate-limited inside polygon service)."""
    for ticker in tickers:
        price = ticker_price.get(ticker, 0.0)
        try:
            polygon.get_aggs(ticker)
        except Exception as e:
            print(f"[enrich] aggs failed {ticker}: {e}")
        try:
            polygon.get_details(ticker)
        except Exception as e:
            print(f"[enrich] details failed {ticker}: {e}")

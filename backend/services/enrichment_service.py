"""
Enrichment service — merges SnapTrade positions with Polygon.io + fundamentals data.

Pattern: cache-first + background fill.
  1. Return enriched positions immediately using whatever is already cached.
  2. Tickers with no cached data are queued for background fetching.
  3. On the next portfolio refresh those tickers will be cached and enriched.

Fundamentals priority: SimFin (free, current) > FMP (paid) > none.
"""

from fastapi import BackgroundTasks

from models.schemas import Position
from services.polygon_service import polygon
from services.simfin_service import simfin
from services.fmp_service import fmp
from config import settings

ENRICHABLE = {"stock", "etf", "adr"}

# Which fundamentals provider is active
def _fund_provider():
    if settings.SIMFIN_API_KEY:
        return simfin
    if settings.FMP_API_KEY:
        return fmp
    return None


def enrich_positions(
    positions: list[Position],
    background_tasks: BackgroundTasks | None = None,
) -> list[Position]:
    enrichable_idx = [(i, p) for i, p in enumerate(positions) if p.asset_type in ENRICHABLE]
    if not enrichable_idx:
        return positions

    ticker_price: dict[str, float] = {p.ticker: p.price for _, p in enrichable_idx}
    unique_tickers = list(ticker_price.keys())

    provider = _fund_provider()

    # Polygon: split into cached vs missing
    poly_ready, poly_missing = [], []
    for t in unique_tickers:
        (poly_ready if polygon.is_cached(t) else poly_missing).append(t)

    # Fundamentals: split into cached vs missing
    fund_ready, fund_missing = [], []
    if provider:
        for t in unique_tickers:
            (fund_ready if provider.is_cached(t) else fund_missing).append(t)

    missing = list(set(poly_missing + fund_missing))
    if missing:
        if background_tasks:
            background_tasks.add_task(_fill_cache, missing, ticker_price, provider)
        else:
            _fill_cache(missing, ticker_price, provider)

    # Derive enrichment from cache (no API calls)
    enrichment: dict[str, dict] = {}
    for t in poly_ready:
        aggs    = polygon.get_aggs(t)
        details = polygon.get_details(t)
        if aggs or details:
            enrichment[t] = polygon.derive_enrichment(t, ticker_price[t], aggs or [], details or {})

    if provider:
        for t in fund_ready:
            fundamentals = provider.get_fundamentals(t)
            if fundamentals:
                enrichment.setdefault(t, {}).update(fundamentals)

    # Apply to positions
    result = list(positions)
    for i, pos in enrichable_idx:
        data = enrichment.get(pos.ticker)
        if data:
            result[i] = pos.model_copy(update={k: v for k, v in data.items() if v is not None})
    return result


def _fill_cache(tickers: list[str], ticker_price: dict[str, float], provider) -> None:
    """Fetch Polygon aggs/details + fundamentals for uncached tickers.

    Polygon and fundamentals are fetched in separate threads so that
    rate-limit sleeps in the fundamentals provider don't block the
    Polygon fetches or the FastAPI sync thread pool.
    """
    import threading

    def fetch_polygon():
        for ticker in tickers:
            if not polygon.is_cached(ticker):
                try:
                    polygon.get_aggs(ticker)
                except Exception as e:
                    print(f"[enrich] polygon aggs failed {ticker}: {e}")
                try:
                    polygon.get_details(ticker)
                except Exception as e:
                    print(f"[enrich] polygon details failed {ticker}: {e}")

    def fetch_fundamentals():
        if not provider:
            return
        for ticker in tickers:
            if not provider.is_cached(ticker):
                try:
                    provider.get_fundamentals(ticker)
                except Exception as e:
                    print(f"[enrich] fundamentals failed {ticker}: {e}")

    t1 = threading.Thread(target=fetch_polygon, daemon=True)
    t2 = threading.Thread(target=fetch_fundamentals, daemon=True)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

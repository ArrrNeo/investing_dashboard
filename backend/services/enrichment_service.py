"""
Enrichment service — merges SnapTrade positions with Polygon.io + FMP data.

Pattern: cache-first + background fill.
  1. Return enriched positions immediately using whatever is already cached.
  2. Tickers with no cached data are queued for background fetching.
  3. On the next portfolio refresh those tickers will be cached and enriched.
"""

from fastapi import BackgroundTasks

from models.schemas import Position
from services.polygon_service import polygon
from services.fmp_service import fmp
from config import settings

ENRICHABLE = {"stock", "etf", "adr"}


def enrich_positions(
    positions: list[Position],
    background_tasks: BackgroundTasks | None = None,
) -> list[Position]:
    enrichable_idx = [(i, p) for i, p in enumerate(positions) if p.asset_type in ENRICHABLE]
    if not enrichable_idx:
        return positions

    ticker_price: dict[str, float] = {p.ticker: p.price for _, p in enrichable_idx}
    unique_tickers = list(ticker_price.keys())

    # Polygon: split into cached vs missing
    poly_ready, poly_missing = [], []
    for t in unique_tickers:
        (poly_ready if polygon.is_cached(t) else poly_missing).append(t)

    # FMP: only matters when FMP_API_KEY is configured
    fmp_ready, fmp_missing = [], []
    if settings.FMP_API_KEY:
        for t in unique_tickers:
            (fmp_ready if fmp.is_cached(t) else fmp_missing).append(t)

    missing = list(set(poly_missing + fmp_missing))
    if missing:
        if background_tasks:
            background_tasks.add_task(_fill_cache, missing, ticker_price)
        else:
            _fill_cache(missing, ticker_price)

    # Derive enrichment from cache (no API calls)
    enrichment: dict[str, dict] = {}
    for t in poly_ready:
        aggs    = polygon.get_aggs(t)
        details = polygon.get_details(t)
        if aggs or details:
            enrichment[t] = polygon.derive_enrichment(t, ticker_price[t], aggs or [], details or {})

    if settings.FMP_API_KEY:
        for t in fmp_ready:
            fundamentals = fmp.get_fundamentals(t)
            if fundamentals:
                enrichment.setdefault(t, {}).update(fundamentals)

    # Apply to positions
    result = list(positions)
    for i, pos in enrichable_idx:
        data = enrichment.get(pos.ticker)
        if data:
            result[i] = pos.model_copy(update={k: v for k, v in data.items() if v is not None})
    return result


def _fill_cache(tickers: list[str], ticker_price: dict[str, float]) -> None:
    """Fetch Polygon aggs/details + FMP fundamentals for uncached tickers."""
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

        if settings.FMP_API_KEY and not fmp.is_cached(ticker):
            try:
                fmp.get_fundamentals(ticker)
            except Exception as e:
                print(f"[enrich] fmp fundamentals failed {ticker}: {e}")

"""
Financial Modeling Prep (FMP) service — fundamentals data.

Free tier: 250 req/day.
Endpoints used (stable API):
  GET /stable/ratios?symbol={ticker}&period=ttm   → P/E, P/S
  GET /stable/financial-growth?symbol={ticker}&limit=1 → revenue growth (YoY)

Cache: 24h (fundamentals change quarterly, not daily).
No rate-limit lock needed at 250/day; sequential per-ticker is fine.
"""

from pathlib import Path

import httpx

from config import settings
from cache.cache_manager import CacheManager

_CACHE_DIR = Path(__file__).parent.parent / "cache" / "fmp"
_TTL = 24 * 3600  # 24 hours
_BASE = "https://financialmodelingprep.com"


class FMPService:
    def __init__(self):
        self._cache = CacheManager(_CACHE_DIR)
        self._http = httpx.Client(timeout=15)

    def _get(self, path: str, params: dict | None = None) -> list | dict | None:
        resp = self._http.get(
            f"{_BASE}{path}",
            params={"apikey": settings.FMP_API_KEY, **(params or {})},
        )
        resp.raise_for_status()
        return resp.json()

    def get_fundamentals(self, ticker: str) -> dict:
        """
        Returns dict with pe_ratio, ps_ratio, revenue_growth (all may be None).
        Cached 24h.  Two API calls on cache miss, zero on hit.
        """
        key = f"fundamentals_{ticker}"
        cached = self._cache.get(key, _TTL)
        if cached is not None:
            return cached

        result: dict = {"pe_ratio": None, "ps_ratio": None, "revenue_growth": None}

        any_success = False

        # ── P/E and P/S from ratios (TTM) ────────────────────────────────────
        try:
            data = self._get("/stable/ratios", {"symbol": ticker, "period": "ttm"})
            if isinstance(data, list) and data:
                row = data[0]
                pe = row.get("priceToEarningsRatio")
                ps = row.get("priceToSalesRatio")
                result["pe_ratio"] = round(float(pe), 2) if pe is not None else None
                result["ps_ratio"] = round(float(ps), 2) if ps is not None else None
            any_success = True
        except Exception as e:
            print(f"[fmp] ratios fetch failed {ticker}: {e}")

        # ── Revenue growth (most recent annual) ──────────────────────────────
        try:
            data = self._get("/stable/financial-growth", {"symbol": ticker, "limit": 1})
            if isinstance(data, list) and data:
                rg = data[0].get("revenueGrowth")
                result["revenue_growth"] = round(float(rg) * 100, 2) if rg is not None else None
            any_success = True
        except Exception as e:
            print(f"[fmp] financial-growth fetch failed {ticker}: {e}")

        # Only cache if at least one call succeeded — don't persist 402/error nulls
        if any_success:
            self._cache.set(key, result)
        return result

    def is_cached(self, ticker: str) -> bool:
        return self._cache.get(f"fundamentals_{ticker}", _TTL) is not None


fmp = FMPService()

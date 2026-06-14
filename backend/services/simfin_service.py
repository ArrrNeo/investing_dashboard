"""
SimFin service — fundamentals via free tier API.

Computes P/E, P/S, and revenue growth from raw quarterly financials + share prices.
Two API calls per ticker on cache miss; 24h cache.

Free tier covers ~5,000 US stocks with current data (no delay observed).
"""

import time
from pathlib import Path

import httpx

from config import settings
from cache.cache_manager import CacheManager

_CACHE_DIR = Path(__file__).parent.parent / "cache" / "simfin"
_TTL = 24 * 3600
_BASE = "https://backend.simfin.com/api/v3"


_MIN_INTERVAL = 1.1  # seconds between API calls to avoid 429

# SimFin uses the "root" ticker for share classes (e.g. GOOG covers GOOGL)
_TICKER_ALIAS: dict[str, str] = {
    "GOOGL": "GOOG",
    "BRK.B": "BRK-B",
    "BRK.A": "BRK-A",
}


class SimFinService:
    def __init__(self):
        self._cache = CacheManager(_CACHE_DIR)
        self._http = httpx.Client(timeout=15)
        self._last_call: float = 0.0

    def _headers(self) -> dict:
        return {"Authorization": f"api-key {settings.SIMFIN_API_KEY}"}

    def _get(self, path: str, params: dict) -> httpx.Response:
        """Rate-limited GET — enforces minimum interval between calls."""
        gap = time.monotonic() - self._last_call
        if gap < _MIN_INTERVAL:
            time.sleep(_MIN_INTERVAL - gap)
        self._last_call = time.monotonic()
        return self._http.get(f"{_BASE}{path}", headers=self._headers(), params=params)

    def get_fundamentals(self, ticker: str) -> dict:
        """
        Returns {pe_ratio, ps_ratio, revenue_growth} — all may be None.
        Cached 24h. Two API calls on miss, zero on hit.
        """
        key = f"fundamentals_{ticker}"
        cached = self._cache.get(key, _TTL)
        if cached is not None:
            return cached

        # Use alias if SimFin tracks a different ticker symbol for this security
        query_ticker = _TICKER_ALIAS.get(ticker, ticker)

        result: dict = {"pe_ratio": None, "ps_ratio": None, "revenue_growth": None}
        any_success = False

        try:
            # Quarterly income statements (last 8 quarters = TTM + prior TTM)
            r = self._get(
                "/companies/statements/compact",
                {"ticker": query_ticker, "statements": "pl", "period": "q1,q2,q3,q4"},
            )
            r.raise_for_status()
            data = r.json()

            stmts = data[0]["statements"] if data else []
            pl = next((s for s in stmts if s["statement"] == "PL"), None)
            if pl and pl.get("data"):
                cols = pl["columns"]
                rows = sorted(pl["data"], key=lambda x: x[2])  # sort by report date
                rev_idx = cols.index("Revenue")
                ni_idx  = cols.index("Net Income")

                last4 = rows[-4:]
                prev4 = rows[-8:-4]

                if len(last4) == 4:
                    ttm_rev = sum(r[rev_idx] for r in last4)
                    ttm_ni  = sum(r[ni_idx]  for r in last4)
                    if len(prev4) == 4:
                        prev_rev = sum(r[rev_idx] for r in prev4)
                        if prev_rev:
                            result["revenue_growth"] = round((ttm_rev / prev_rev - 1) * 100, 2)

                    # Share price + shares outstanding for market cap
                    r2 = self._get(
                        "/companies/prices/compact",
                        {"ticker": query_ticker, "start": rows[-1][2]},
                    )
                    r2.raise_for_status()
                    price_data = r2.json()
                    if price_data and price_data[0].get("data"):
                        pcols   = price_data[0]["columns"]
                        latest  = price_data[0]["data"][-1]
                        price   = latest[pcols.index("Last Closing Price")]
                        shares  = latest[pcols.index("Common Shares Outstanding")]
                        if price and shares:
                            mktcap = price * shares
                            if ttm_ni and ttm_ni > 0:
                                result["pe_ratio"] = round(mktcap / ttm_ni, 2)
                            if ttm_rev:
                                result["ps_ratio"] = round(mktcap / ttm_rev, 2)

            any_success = True
        except Exception as e:
            print(f"[simfin] fundamentals failed {ticker}: {e}")

        if any_success:
            self._cache.set(key, result)
        return result

    def is_cached(self, ticker: str) -> bool:
        return self._cache.get(f"fundamentals_{ticker}", _TTL) is not None


simfin = SimFinService()

"""
yfinance fallback for fundamentals — used only when SimFin and FMP return no data.

Covers ADRs and foreign-listed stocks that SimFin (US-only) misses:
ASML, TSEM, SONY, NIO, HIMX, MNDY, PAAS, etc.

# -------------------------------------------------------------------------
# COMMERCIAL ROLLOUT NOTE
# -------------------------------------------------------------------------
# yfinance is a scraper of Yahoo Finance's private API — it is NOT licensed
# for commercial use and has no SLA or rate guarantees. Yahoo actively
# throttles/breaks it without notice.
#
# Before launching commercially, replace this module with a paid API:
#   - Recommended: Financial Modeling Prep (FMP) International plan
#       https://site.financialmodelingprep.com/developer/docs
#       Covers 70k+ global tickers including ADRs, with P/E, P/S, revenue growth.
#   - Alternative: Intrinio (institutional-grade, per-ticker pricing)
#   - Alternative: Alpha Vantage premium (covers major ADRs)
#
# The interface contract this module exposes (get_fundamentals → dict with
# pe_ratio, ps_ratio, revenue_growth keys) must be preserved so the caller
# in worker.py can drop in the replacement without further changes.
# -------------------------------------------------------------------------
"""

import time
from pathlib import Path

from cache.cache_manager import CacheManager

_CACHE_DIR = Path(__file__).parent.parent / "cache" / "yfinance"
_TTL = 24 * 3600  # 24h — same as SimFin


class YFinanceService:
    def __init__(self):
        self._cache = CacheManager(_CACHE_DIR)

    def get_fundamentals(self, ticker: str) -> dict:
        """
        Returns {pe_ratio, ps_ratio, revenue_growth} from Yahoo Finance.

        P/S is only populated when the stock's price currency matches its
        financial reporting currency — otherwise the raw ratio is meaningless
        (e.g. SONY reports in JPY but trades in USD).

        Cached 24h. Falls back to all-None on any error.
        """
        key = f"fundamentals_{ticker}"
        cached = self._cache.get(key, _TTL)
        if cached is not None:
            return cached

        result: dict = {"pe_ratio": None, "ps_ratio": None, "revenue_growth": None}

        try:
            import yfinance as yf  # lazy import — not installed on commercial builds
            info = yf.Ticker(ticker).info

            pe = info.get("trailingPE") or info.get("forwardPE")
            if pe and pe > 0:
                result["pe_ratio"] = round(float(pe), 2)

            # Only trust P/S when financial statements are in the same currency
            # as the share price — avoids silent FX errors for JPY/CNY reporters.
            price_currency = info.get("currency", "")
            fin_currency   = info.get("financialCurrency", "")
            if price_currency and fin_currency and price_currency == fin_currency:
                ps = info.get("priceToSalesTrailing12Months")
                if ps and ps > 0:
                    result["ps_ratio"] = round(float(ps), 2)

            rev_growth = info.get("revenueGrowth")  # decimal e.g. 0.174 = 17.4%
            if rev_growth is not None:
                result["revenue_growth"] = round(float(rev_growth) * 100, 2)

        except Exception as e:
            print(f"[yfinance] {ticker} failed: {e}")
            return result  # don't cache failures — retry next time

        self._cache.set(key, result)
        return result

    def is_cached(self, ticker: str) -> bool:
        return self._cache.get(f"fundamentals_{ticker}", _TTL) is not None


yfinance_svc = YFinanceService()

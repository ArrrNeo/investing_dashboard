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

    # ------------------------------------------------------------------ #
    # Live quotes — single source of truth for price + day change        #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _to_yf(ticker: str) -> str:
        """Broker/Polygon symbology → yfinance (class shares use a dash: BRK.B → BRK-B)."""
        return ticker.replace(".", "-").upper()

    def get_quotes(self, tickers: list[str]) -> dict[str, dict]:
        """Batch-fetch {ticker: {price, prev_close, day_change_pct}} from Yahoo.

        A single self-consistent (price, previous_close) pair per ticker — this is what
        makes day change correct. Using one source (rather than the broker feed) removes
        two bug classes: per-account price divergence, and split-base mismatch between the
        broker (unadjusted) and Polygon (adjusted) that produced nonsense like CRWD +238%.

        Keyed by the ORIGINAL ticker (as stored in positions_cache). Failed tickers are
        omitted. Not cached — callers run this on the 5-min positions cadence so day change
        stays fresh through the session. ~15 min delayed data, acceptable for a day figure.
        """
        if not tickers:
            return {}
        try:
            import yfinance as yf
        except Exception as e:
            print(f"[yfinance] import failed: {e}")
            return {}

        yf_map = {self._to_yf(t): t for t in tickers}
        try:
            batch = yf.Tickers(" ".join(yf_map.keys()))
        except Exception as e:
            print(f"[yfinance] batch init failed: {e}")
            return {}

        out: dict[str, dict] = {}
        for yf_sym, orig in yf_map.items():
            try:
                fi = batch.tickers[yf_sym].fast_info
                price = fi.last_price
                prev = fi.previous_close
                if not price or not prev or price <= 0 or prev <= 0:
                    continue
                out[orig] = {
                    "price": float(price),
                    "prev_close": round(float(prev), 4),
                    "day_change_pct": round((price - prev) / prev * 100, 2),
                }
            except Exception as e:
                print(f"[yfinance] quote failed {yf_sym}: {e}")
                continue
        return out


yfinance_svc = YFinanceService()

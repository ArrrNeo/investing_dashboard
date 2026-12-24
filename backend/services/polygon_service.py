"""
Polygon.io data service — free tier compatible.

Free tier provides:
  /v2/aggs/ticker/{ticker}/range/1/day/{from}/{to}  → daily OHLCV bars
  /v3/reference/tickers/{ticker}                    → company details
  /v1/indicators/rsi/{ticker}                       → RSI (unused: calculated from bars)

Rate limit: 5 calls/min → enforce 12-second minimum gap between calls.
Cache strategy: aggregates 24h, details 24h (all data is end-of-day).
"""

import time
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx

from config import settings
from cache.cache_manager import CacheManager

_CACHE_DIR = Path(__file__).parent.parent / "cache" / "polygon"
_AGG_TTL = 24 * 3600   # 24 hours — RSI/52wk are end-of-day metrics
_DETAIL_TTL = 24 * 3600  # 24 hours
_PREV_TTL = 6 * 3600    # 6 hours — previous-day close, refresh intraday
_RATE_INTERVAL = 12.5   # seconds between calls (≤ 5/min)


class PolygonService:
    def __init__(self):
        self._cache = CacheManager(_CACHE_DIR)
        self._http = httpx.Client(timeout=20)
        self._last_call: float = 0.0
        self._lock = threading.Lock()
        # In-memory hot cache: avoids disk I/O on repeated reads within TTL
        self._mem: dict[str, tuple[float, object]] = {}  # key → (expires_at, data)

    def _mem_get(self, key: str) -> object | None:
        entry = self._mem.get(key)
        if entry and time.monotonic() < entry[0]:
            return entry[1]
        return None

    def _mem_set(self, key: str, data: object, ttl: int) -> None:
        self._mem[key] = (time.monotonic() + ttl, data)

    # ------------------------------------------------------------------ #
    # Internal HTTP                                                        #
    # ------------------------------------------------------------------ #

    def _get(self, path: str, params: dict | None = None) -> dict:
        with self._lock:
            elapsed = time.monotonic() - self._last_call
            if elapsed < _RATE_INTERVAL:
                time.sleep(_RATE_INTERVAL - elapsed)
            resp = self._http.get(
                f"https://api.polygon.io{path}",
                params={"apiKey": settings.POLYGON_API_KEY, **(params or {})},
            )
            self._last_call = time.monotonic()
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    # Cached fetchers                                                      #
    # ------------------------------------------------------------------ #

    def get_aggs(self, ticker: str, days: int = 400) -> list[dict] | None:
        """Fetch adjusted daily OHLCV bars. Cached 24h on disk and in memory (keyed by ticker + days)."""
        key = f"aggs_{ticker}_{days}"
        hit = self._mem_get(key)
        if hit is not None:
            return hit
        cached = self._cache.get(key, _AGG_TTL)
        if cached is not None:
            self._mem_set(key, cached, _AGG_TTL)
            return cached

        from_date = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        to_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            data = self._get(
                f"/v2/aggs/ticker/{ticker}/range/1/day/{from_date}/{to_date}",
                {"adjusted": "true", "sort": "asc", "limit": 500},
            )
        except Exception as e:
            print(f"[polygon] aggs fetch failed {ticker}: {e}")
            return None

        bars = data.get("results")
        if not bars:
            return None
        self._cache.set(key, bars)
        self._mem_set(key, bars, _AGG_TTL)
        return bars

    def get_details(self, ticker: str) -> dict | None:
        """Fetch company reference data. Cached 24h on disk, ~24h in memory."""
        key = f"details_{ticker}"
        hit = self._mem_get(key)
        if hit is not None:
            return hit
        cached = self._cache.get(key, _DETAIL_TTL)
        if cached is not None:
            self._mem_set(key, cached, _DETAIL_TTL)
            return cached

        try:
            data = self._get(f"/v3/reference/tickers/{ticker}")
        except Exception as e:
            print(f"[polygon] details fetch failed {ticker}: {e}")
            return None

        result = data.get("results")
        if not result:
            return None
        self._cache.set(key, result)
        self._mem_set(key, result, _DETAIL_TTL)
        return result

    def get_recent_split(self, ticker: str) -> float | None:
        """Return the split ratio (split_to / split_from) if a split executed within
        the last 14 days, else None. Cached 24h — splits don't change once executed."""
        key = f"split_{ticker}"
        hit = self._mem_get(key)
        if hit is not None:
            return hit if hit != 0 else None
        cached = self._cache.get(key, 24 * 3600)
        if cached is not None:
            self._mem_set(key, cached, 24 * 3600)
            return cached if cached != 0 else None
        try:
            from datetime import date, timedelta
            cutoff = (date.today() - timedelta(days=14)).isoformat()
            data = self._get("/v3/reference/splits", {
                "ticker": ticker,
                "execution_date.gte": cutoff,
                "limit": 5,
            })
            results = data.get("results") or []
            ratio: float = 0
            if results:
                r = results[-1]  # most recent split
                split_from = r.get("split_from", 1)
                split_to   = r.get("split_to",   1)
                if split_from and split_from > 0:
                    ratio = split_to / split_from
            self._cache.set(key, ratio)
            self._mem_set(key, ratio, 24 * 3600)
            return ratio if ratio and ratio != 1 else None
        except Exception as e:
            print(f"[polygon] splits fetch failed {ticker}: {e}")
            return None

    def get_prev_close(self, ticker: str) -> float | None:
        """Fetch previous completed trading day's closing price via /prev endpoint.
        More reliable than closes[-1] from aggs which can be misaligned with cache TTL."""
        key = f"prev_{ticker}"
        hit = self._mem_get(key)
        if hit is not None:
            return hit
        cached = self._cache.get(key, _PREV_TTL)
        if cached is not None:
            self._mem_set(key, cached, _PREV_TTL)
            return cached
        try:
            data = self._get(f"/v2/aggs/ticker/{ticker}/prev", {"adjusted": "true"})
            results = data.get("results")
            if results and len(results) > 0:
                close = results[0].get("c")
                if close:
                    self._cache.set(key, close)
                    self._mem_set(key, close, _PREV_TTL)
                    return float(close)
        except Exception as e:
            print(f"[polygon] prev_close fetch failed {ticker}: {e}")
        return None

    def is_cached(self, ticker: str, days: int = 400) -> bool:
        """True if both aggs (for `days`) and details are cached (memory or disk)."""
        aggs_key = f"aggs_{ticker}_{days}"
        return (
            (self._mem_get(aggs_key) is not None or self._cache.get(aggs_key, _AGG_TTL) is not None)
            and (self._mem_get(f"details_{ticker}") is not None or self._cache.get(f"details_{ticker}", _DETAIL_TTL) is not None)
        )

    # ------------------------------------------------------------------ #
    # Pure derivation (no I/O)                                            #
    # ------------------------------------------------------------------ #

    @staticmethod
    def derive_enrichment(ticker: str, current_price: float, aggs: list[dict], details: dict, prev_close: float | None = None, split_ratio: float | None = None) -> dict:
        """Compute all enrichment fields from raw cached data. No API calls.
        prev_close should come from the /prev endpoint (explicitly previous trading day),
        not closes[-1] which can be misaligned when the aggs cache spans today's open bar."""
        out: dict = {}

        if aggs:
            closes = [b["c"] for b in aggs if b.get("c") is not None]
            highs  = [b["h"] for b in aggs if b.get("h") is not None]
            lows   = [b["l"] for b in aggs if b.get("l") is not None]

            if closes:
                # Previous close = the most recent OFFICIAL daily close from Polygon.
                # On the free tier, aggs never include a bar for the current (in-progress)
                # session, so closes[-1] is always the last completed trading day — which
                # is exactly the "previous close" we want to measure day change against.
                # The /prev endpoint was found to be unreliable (returns values that don't
                # even appear in the daily bars, e.g. NBIS), so aggs is the source of truth.
                # `prev_close` (from /prev) is now only a last-resort fallback.
                pc = closes[-1] if closes[-1] and closes[-1] > 0 else (prev_close or 0)

                # Safety net for a split that executed within the aggs window but hasn't
                # been reflected yet: scale by the authoritative ratio from the splits API.
                if split_ratio and split_ratio > 0 and pc > 0:
                    pc = pc * split_ratio

                out["prev_close"] = round(pc, 4)
                # NOTE: day_change_pct is intentionally NOT computed here. It is derived at
                # read time in routers/portfolio.py from the live broker price so it stays
                # fresh and is consistent across accounts. Computing it here (once/day
                # against a stale snapshot price) was the long-standing day-change bug.

            out["week_52_high"] = round(max(highs), 4) if highs else None
            out["week_52_low"]  = round(min(lows),  4) if lows  else None

            out["rsi"] = PolygonService._rsi(closes)

            def _pct(n: int) -> float | None:
                if len(closes) < n + 1:
                    return None
                old = closes[-(n + 1)]
                return round((current_price - old) / old * 100, 2) if old > 0 else None

            out["one_week_change"]  = _pct(5)
            out["one_month_change"] = _pct(21)
            out["one_year_change"]  = _pct(252)

        if details:
            sic = (details.get("sic_description") or "").title().strip() or None
            out["sector"]   = sic
            out["industry"] = sic

        return out

    @staticmethod
    def _rsi(closes: list[float], period: int = 14) -> float | None:
        if len(closes) < period + 1:
            return None
        deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
        gains  = [max(d, 0.0) for d in deltas]
        losses = [abs(min(d, 0.0)) for d in deltas]

        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period
        for i in range(period, len(deltas)):
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period

        if avg_loss == 0:
            return 100.0
        return round(100 - 100 / (1 + avg_gain / avg_loss), 2)


polygon = PolygonService()

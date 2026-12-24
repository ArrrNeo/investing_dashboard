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

import math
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

    def is_forward_cached(self, ticker: str) -> bool:
        return self._cache.get(f"forward_{ticker}", _TTL) is not None

    @staticmethod
    def _safe_float(val) -> float | None:
        if val is None:
            return None
        try:
            f = float(val)
            return f if math.isfinite(f) else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_int(val) -> int | None:
        f = YFinanceService._safe_float(val)
        return int(round(f)) if f is not None else None

    @staticmethod
    def _df_val(df, row_key: str, col_key: str):
        if df is None or getattr(df, "empty", True):
            return None
        if row_key not in df.index or col_key not in df.columns:
            return None
        return df.loc[row_key, col_key]

    @staticmethod
    def _compute_forward_pe(
        market_price: float | None,
        eps_1y_avg: float | None,
        quote_currency: str,
        financial_currency: str,
        estimate_currency: str,
    ) -> float | None:
        """Compute forward P/E = market_price / (+1y EPS avg) only when currencies match
        and both price and +1y EPS avg are strictly positive."""
        price = YFinanceService._safe_float(market_price)
        eps = YFinanceService._safe_float(eps_1y_avg)
        if price is None or price <= 0 or eps is None or eps <= 0:
            return None

        q_cur = (quote_currency or "").strip().upper()
        f_cur = (financial_currency or "").strip().upper()
        e_cur = (estimate_currency or "").strip().upper()
        if not q_cur:
            return None
        # Require at least one reporting/estimate currency and strict match on any present currency
        # to avoid FX mismatches on ADRs (e.g. TSM reporting in TWD or ASML in EUR).
        if not f_cur and not e_cur:
            return None
        if f_cur and f_cur != q_cur:
            return None
        if e_cur and e_cur != q_cur:
            return None
        return round(price / eps, 2)

    def get_forward_consensus(self, ticker: str, market_price: float | None = None) -> dict:
        """
        Fetch point-in-time forward consensus from Yahoo Finance (24h disk cache).

        Returns {forward_pe, forward_rev_growth, eps_rev_30d} — all nullable.
          - forward_pe: market_price / (+1y EPS avg) when +1y EPS avg > 0 and currencies match.
          - forward_rev_growth: +1y revenue estimate growth stored as % (e.g. 25.4 for +25.4%),
            matching TickerFundamentals.revenue_growth convention.
          - eps_rev_30d: net 30-day EPS revisions (upLast30days - downLast30days) on 0y (or +1y fallback).
        """
        key = f"forward_{ticker}"
        raw = self._cache.get(key, _TTL)

        if raw is None:
            try:
                import yfinance as yf
                tk = yf.Ticker(self._to_yf(ticker))
                info = tk.info or {}

                # Skip ETFs / funds cleanly if Yahoo reports them as non-equity
                quote_type = str(info.get("quoteType") or "").upper()
                if quote_type in ("ETF", "MUTUALFUND", "INDEX"):
                    raw = {
                        "eps_1y_avg": None,
                        "quote_currency": info.get("currency") or "",
                        "financial_currency": info.get("financialCurrency") or "",
                        "estimate_currency": "",
                        "forward_rev_growth": None,
                        "eps_rev_30d": None,
                        "info_price": self._safe_float(info.get("currentPrice") or info.get("regularMarketPrice")),
                    }
                    self._cache.set(key, raw)
                else:
                    ee = None
                    re_df = None
                    er = None
                    try:
                        ee = tk.get_earnings_estimate()
                    except Exception:
                        ee = None
                    try:
                        re_df = tk.get_revenue_estimate()
                    except Exception:
                        re_df = None
                    try:
                        er = tk.get_eps_revisions()
                    except Exception:
                        er = None

                    eps_1y_avg = self._safe_float(self._df_val(ee, "+1y", "avg"))
                    est_cur_val = self._df_val(ee, "+1y", "currency")
                    est_currency = str(est_cur_val).strip() if est_cur_val is not None and str(est_cur_val).lower() != "nan" else ""

                    rev_g_raw = self._safe_float(self._df_val(re_df, "+1y", "growth"))
                    forward_rev_growth = round(rev_g_raw * 100.0, 2) if rev_g_raw is not None else None

                    eps_rev_30d = None
                    for period_key in ("0y", "+1y"):
                        up30 = self._safe_int(self._df_val(er, period_key, "upLast30days"))
                        dn30 = self._safe_int(self._df_val(er, period_key, "downLast30days"))
                        if up30 is not None or dn30 is not None:
                            eps_rev_30d = (up30 or 0) - (dn30 or 0)
                            break

                    raw = {
                        "eps_1y_avg": eps_1y_avg,
                        "quote_currency": str(info.get("currency") or ""),
                        "financial_currency": str(info.get("financialCurrency") or ""),
                        "estimate_currency": est_currency,
                        "forward_rev_growth": forward_rev_growth,
                        "eps_rev_30d": eps_rev_30d,
                        "info_price": self._safe_float(info.get("currentPrice") or info.get("regularMarketPrice")),
                    }
                    self._cache.set(key, raw)
            except Exception as e:
                print(f"[yfinance] forward consensus failed {ticker}: {e}")
                return {"forward_pe": None, "forward_rev_growth": None, "eps_rev_30d": None}

        eff_price = market_price if (market_price is not None and market_price > 0) else raw.get("info_price")
        fwd_pe = self._compute_forward_pe(
            market_price=eff_price,
            eps_1y_avg=raw.get("eps_1y_avg"),
            quote_currency=raw.get("quote_currency") or "",
            financial_currency=raw.get("financial_currency") or "",
            estimate_currency=raw.get("estimate_currency") or "",
        )
        return {
            "forward_pe": fwd_pe,
            "forward_rev_growth": raw.get("forward_rev_growth"),
            "eps_rev_30d": raw.get("eps_rev_30d"),
        }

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

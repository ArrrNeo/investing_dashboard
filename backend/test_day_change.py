"""Test day-change computation — single source (yfinance) across the real portfolio.

Day change is sourced entirely from yfinance (services/yfinance_service.get_quotes):
one self-consistent (price, previous_close) pair per ticker, identical for every account.
This removes the two long-standing bug classes: per-account broker-price divergence, and
broker/Polygon split-base mismatch (e.g. CRWD +238%).

Run:  python test_day_change.py
"""
from models.database import SessionLocal
from models.orm_models import PositionCache, TickerMarketData
from services.yfinance_service import yfinance_svc


def _unit_tests():
    assert yfinance_svc._to_yf("BRK.B") == "BRK-B"
    assert yfinance_svc._to_yf("mu") == "MU"
    q = yfinance_svc.get_quotes(["MU", "CRWD", "BRK.B"])
    for tk in ("MU", "CRWD", "BRK.B"):
        assert tk in q, f"no quote for {tk}"
        r = q[tk]
        assert r["price"] > 0 and r["prev_close"] > 0
        # day change is internally consistent with price/prev
        expect = round((r["price"] - r["prev_close"]) / r["prev_close"] * 100, 2)
        assert abs(r["day_change_pct"] - expect) < 0.01
        # sane magnitude — no split-base blowups
        assert abs(r["day_change_pct"]) < 60, f"{tk} implausible {r['day_change_pct']}%"
    print("[unit] yfinance quote assertions passed:",
          {k: v["day_change_pct"] for k, v in q.items()})


def _portfolio_report():
    db = SessionLocal()
    tickers = sorted({
        r.ticker for r in db.query(PositionCache).all()
        if r.asset_type not in ("cash", "option", "crypto")
    })
    quotes = yfinance_svc.get_quotes(tickers)
    md = {m.ticker: m for m in db.query(TickerMarketData).all()}

    print(f"\n{'TK':8}{'yf_price':11}{'yf_prev':11}{'yf_day%':10}{'stored_day%':12}notes")
    missing = []
    for tk in tickers:
        q = quotes.get(tk)
        m = md.get(tk)
        stored = m.day_change_pct if m else None
        if not q:
            missing.append(tk)
            print(f"{tk:8}{'--':11}{'--':11}{'--':10}{str(stored):12}NO-YF-QUOTE")
            continue
        note = ""
        if stored is not None and abs(stored - q["day_change_pct"]) > 0.5:
            note = "STORED-STALE (rerun job_quotes)"
        print(f"{tk:8}{q['price']:<11.2f}{q['prev_close']:<11.2f}"
              f"{q['day_change_pct']:<10}{str(stored):12}{note}")
    print(f"\n[report] {len(quotes)}/{len(tickers)} tickers quoted; missing: {missing}")


if __name__ == "__main__":
    _unit_tests()
    _portfolio_report()

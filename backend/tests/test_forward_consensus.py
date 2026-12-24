"""Unit tests for forward consensus fetching, Polygon cache key isolation, and valuation_history preservation."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from cache.cache_manager import CacheManager  # noqa: E402
from models.database import Base  # noqa: E402
from models.orm_models import (  # noqa: E402
    PositionCache,
    TickerFundamentals,
    TickerMarketData,
    ValuationHistory,
)
from services.polygon_service import PolygonService  # noqa: E402
from services.yfinance_service import YFinanceService  # noqa: E402
import worker  # noqa: E402


def _make_yf_service(tmp_dir: str) -> YFinanceService:
    svc = YFinanceService()
    svc._cache = CacheManager(Path(tmp_dir))
    return svc


def test_forward_consensus_us_equity_and_fx_guards():
    with tempfile.TemporaryDirectory() as tmp:
        svc = _make_yf_service(tmp)

        # 1. US equity (USD/USD) -> computes forward_pe, forward_rev_growth (%), eps_rev_30d
        ee_us = pd.DataFrame({"avg": [5.0], "currency": ["USD"]}, index=["+1y"])
        re_us = pd.DataFrame({"growth": [0.425], "currency": ["USD"]}, index=["+1y"])
        er_us = pd.DataFrame({"upLast30days": [18, 10], "downLast30days": [4, 2]}, index=["0y", "+1y"])

        fake_tk = MagicMock()
        fake_tk.info = {"quoteType": "EQUITY", "currency": "USD", "financialCurrency": "USD"}
        fake_tk.get_earnings_estimate.return_value = ee_us
        fake_tk.get_revenue_estimate.return_value = re_us
        fake_tk.get_eps_revisions.return_value = er_us

        with patch("yfinance.Ticker", return_value=fake_tk):
            out = svc.get_forward_consensus("NVDA", market_price=150.0)

        assert out == {"forward_pe": 30.0, "forward_rev_growth": 42.5, "eps_rev_30d": 14}

        # 2. ADR with FX mismatch (USD quote vs TWD financialCurrency, e.g. TSM) -> forward_pe None
        fake_adr = MagicMock()
        fake_adr.info = {"quoteType": "EQUITY", "currency": "USD", "financialCurrency": "TWD"}
        fake_adr.get_earnings_estimate.return_value = pd.DataFrame({"avg": [20.0], "currency": ["USD"]}, index=["+1y"])
        fake_adr.get_revenue_estimate.return_value = pd.DataFrame({"growth": [0.3812], "currency": ["TWD"]}, index=["+1y"])
        fake_adr.get_eps_revisions.return_value = pd.DataFrame({"upLast30days": [9], "downLast30days": [2]}, index=["0y"])

        with patch("yfinance.Ticker", return_value=fake_adr):
            out_adr = svc.get_forward_consensus("TSM", market_price=200.0)

        assert out_adr["forward_pe"] is None
        assert out_adr["forward_rev_growth"] == 38.12
        assert out_adr["eps_rev_30d"] == 7

        # 3. Negative +1y EPS -> forward_pe None; fallback to +1y eps_revisions if 0y missing
        fake_loss = MagicMock()
        fake_loss.info = {"quoteType": "EQUITY", "currency": "USD", "financialCurrency": "USD"}
        fake_loss.get_earnings_estimate.return_value = pd.DataFrame({"avg": [-1.25], "currency": ["USD"]}, index=["+1y"])
        fake_loss.get_revenue_estimate.return_value = pd.DataFrame({"growth": [0.22], "currency": ["USD"]}, index=["+1y"])
        fake_loss.get_eps_revisions.return_value = pd.DataFrame({"upLast30days": [3], "downLast30days": [5]}, index=["+1y"])

        with patch("yfinance.Ticker", return_value=fake_loss):
            out_loss = svc.get_forward_consensus("RKLB", market_price=25.0)

        assert out_loss == {"forward_pe": None, "forward_rev_growth": 22.0, "eps_rev_30d": -2}


def test_polygon_get_aggs_cache_key_includes_days():
    with tempfile.TemporaryDirectory() as tmp:
        poly = PolygonService()
        poly._cache = CacheManager(Path(tmp))

        bars_400 = [{"t": 1, "c": 100.0}]
        bars_730 = [{"t": 1, "c": 100.0}, {"t": 2, "c": 105.0}]
        calls: list[tuple[str, dict | None]] = []

        def _fake_get(path: str, params: dict | None = None):
            calls.append((path, params))
            return {"results": bars_400 if len(calls) == 1 else bars_730}

        with patch.object(poly, "_get", side_effect=_fake_get):
            res_400 = poly.get_aggs("NVDA", days=400)
            res_730 = poly.get_aggs("NVDA", days=730)
            # Second call with days=730 must NOT return cached 400-day bars
            res_730_cached = poly.get_aggs("NVDA", days=730)

        assert res_400 == bars_400
        assert res_730 == bars_730
        assert res_730_cached == bars_730
        assert len(calls) == 2
        assert poly._cache.get("aggs_NVDA_400", 3600) == bars_400
        assert poly._cache.get("aggs_NVDA_730", 3600) == bars_730


def test_worker_forward_snapshot_and_simfin_preservation():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        db.add(TickerMarketData(ticker="NBIS", market_price=50.0))
        db.add(TickerFundamentals(ticker="NBIS", pe_ratio=None, ps_ratio=12.0, revenue_growth=40.0))
        db.add(
            PositionCache(
                user_id="u1",
                account_id="a1",
                account_name="Joint",
                ticker="NBIS",
                asset_type="stock",
                units=10.0,
                price=50.0,
                cost_basis=40.0,
                market_value=500.0,
                unrealized_pnl=100.0,
                unrealized_pnl_pct=25.0,
            )
        )
        db.commit()

        # 1. Forward consensus upserts TickerFundamentals + creates ValuationHistory row even without SimFin
        with patch.object(
            worker.yfinance_svc,
            "get_forward_consensus",
            return_value={"forward_pe": 25.0, "forward_rev_growth": 55.0, "eps_rev_30d": 6},
        ):
            worker._refresh_forward_consensus("NBIS", db, snapshot_date="2026-12-23")

        tf = db.get(TickerFundamentals, "NBIS")
        assert tf.ps_ratio == 12.0  # existing fields preserved
        assert tf.forward_pe == 25.0
        assert tf.forward_rev_growth == 55.0
        assert tf.eps_rev_30d == 6

        vh = db.query(ValuationHistory).filter_by(ticker="NBIS", date="2026-12-23").one()
        assert vh.forward_pe == 25.0
        assert vh.price == 50.0

        # 2. _refresh_valuation_history must preserve existing forward_pe when updating a row
        ts_2026_12_23 = int(pd.Timestamp("2026-12-23T00:00:00Z").timestamp() * 1000)
        with (
            patch.object(
                worker.simfin,
                "get_quarterly_history",
                return_value={"quarters": [{"end_date": "2026-09-30", "ttm_revenue": 1_000_000_000, "ttm_ni": 100_000_000}]},
            ),
            patch.object(worker.polygon, "get_details", return_value={"weighted_shares_outstanding": 100_000_000}),
            patch.object(worker.polygon, "get_aggs", return_value=[{"t": ts_2026_12_23, "c": 50.0}]),
        ):
            worker._refresh_valuation_history("NBIS", db)

        vh_after = db.query(ValuationHistory).filter_by(ticker="NBIS", date="2026-12-23").one()
        assert vh_after.pe == 50.0
        assert vh_after.ps == 5.0
        assert vh_after.forward_pe == 25.0  # preserved!
    finally:
        db.close()


if __name__ == "__main__":
    test_forward_consensus_us_equity_and_fx_guards()
    test_polygon_get_aggs_cache_key_includes_days()
    test_worker_forward_snapshot_and_simfin_preservation()
    print("ALL FORWARD CONSENSUS TESTS PASSED")

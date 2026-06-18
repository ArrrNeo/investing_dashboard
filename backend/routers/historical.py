from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser, HistoricalSnapshot, ValuationHistory
from models.schemas import HistoricalBar, PositionSnapshot, ValuationBar, GrowthBar
from services.auth_service import get_current_user
from services.polygon_service import polygon, PolygonService

router = APIRouter(prefix="/api/historical", tags=["historical"])


def _bars_to_response(bars: list[dict], days: int) -> list[HistoricalBar]:
    """Convert Polygon OHLCV bars to response schema with rolling RSI."""
    if not bars:
        return []

    # Filter to requested days
    cutoff_ms = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp() * 1000
    filtered = [b for b in bars if b.get("t", 0) >= cutoff_ms]
    if not filtered:
        filtered = bars  # if all data is older, return everything

    # Compute rolling RSI-14 over the full bar array, then trim
    all_closes = [b["c"] for b in bars if b.get("c") is not None]
    rsi_map: dict[int, float | None] = {}
    for i, b in enumerate(bars):
        rsi_map[i] = PolygonService._rsi(all_closes[: i + 1])

    # Build response from filtered bars (indices aligned to original array)
    offset = bars.index(filtered[0]) if filtered[0] in bars else 0
    result = []
    for idx, b in enumerate(filtered):
        ts = b.get("t", 0)
        date = datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        result.append(HistoricalBar(
            date=date,
            open=round(b.get("o", 0), 4),
            high=round(b.get("h", 0), 4),
            low=round(b.get("l", 0), 4),
            close=round(b.get("c", 0), 4),
            volume=b.get("v", 0),
            rsi=rsi_map.get(offset + idx),
        ))
    return result


@router.get("/{ticker}/price", response_model=list[HistoricalBar])
def get_price_history(
    ticker: str,
    days: int = 365,
    current_user: AppUser = Depends(get_current_user),
):
    """Return OHLCV + rolling RSI-14 bars for a ticker.

    Data comes from the Polygon aggregates cache (populated by Phase 2 enrichment).
    If not yet cached, fetches from Polygon API in the background and returns
    an empty list — the client retries on the next request.
    """
    t = ticker.upper()
    fetch_days = max(days + 60, 400)  # extra days for RSI warmup

    bars = polygon._cache.get(f"aggs_{t}", 4 * 3600)  # read cache directly

    if bars is None:
        bars = polygon.get_aggs(t, days=fetch_days) or []

    return _bars_to_response(bars, days)


@router.get("/{ticker}/position", response_model=list[PositionSnapshot])
def get_position_history(
    ticker: str,
    days: int = 365,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return daily position value snapshots (populated by nightly scheduler)."""
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = (
        db.query(HistoricalSnapshot)
        .filter(
            HistoricalSnapshot.user_id == current_user.id,
            HistoricalSnapshot.ticker == ticker.upper(),
            HistoricalSnapshot.date >= cutoff,
            HistoricalSnapshot.market_value.isnot(None),
        )
        .order_by(HistoricalSnapshot.date)
        .all()
    )
    return [
        PositionSnapshot(
            date=r.date,
            market_value=r.market_value,
            unrealized_pnl=r.unrealized_pnl or 0.0,
            close=r.close,
        )
        for r in rows
    ]


@router.get("/{ticker}/valuation", response_model=list[ValuationBar])
def get_valuation_history(
    ticker: str,
    days: int = 730,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return daily P/E and P/S history for the requested period."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = (
        db.query(ValuationHistory)
        .filter(ValuationHistory.ticker == ticker.upper(), ValuationHistory.date >= cutoff)
        .order_by(ValuationHistory.date)
        .all()
    )
    return [
        ValuationBar(date=r.date, price=r.price, pe=r.pe, ps=r.ps,
                     ttm_revenue=r.ttm_revenue, ttm_ni=r.ttm_ni)
        for r in rows
    ]


@router.get("/{ticker}/growth", response_model=list[GrowthBar])
def get_growth_history(
    ticker: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return quarterly revenue and earnings growth (YoY %) derived from valuation_history."""
    rows = (
        db.query(ValuationHistory)
        .filter(
            ValuationHistory.ticker == ticker.upper(),
            ValuationHistory.ttm_revenue.isnot(None),
        )
        .order_by(ValuationHistory.date)
        .all()
    )
    if not rows:
        return []

    # Deduplicate to one row per distinct (ttm_revenue, ttm_ni) pair — each unique
    # combination marks a new quarter's data landing. Keep the first date of each step.
    quarters: list[ValuationHistory] = []
    last_rev = None
    for r in rows:
        if r.ttm_revenue != last_rev:
            quarters.append(r)
            last_rev = r.ttm_revenue

    result = []
    for i, q in enumerate(quarters):
        d = datetime.strptime(q.date, "%Y-%m-%d")
        quarter_label = f"Q{(d.month - 1) // 3 + 1} {d.year}"

        # YoY: compare to the quarter 4 steps back (same quarter prior year)
        prior = quarters[i - 4] if i >= 4 else None
        rev_growth: float | None = None
        ni_growth: float | None = None
        if prior and prior.ttm_revenue and prior.ttm_revenue != 0:
            rev_growth = round((q.ttm_revenue / prior.ttm_revenue - 1) * 100, 1)
        if prior and prior.ttm_ni and prior.ttm_ni > 0 and q.ttm_ni is not None:
            ni_growth = round((q.ttm_ni / prior.ttm_ni - 1) * 100, 1)

        result.append(GrowthBar(
            quarter=quarter_label,
            end_date=q.date,
            revenue=round(q.ttm_revenue, 0),
            ni=round(q.ttm_ni, 0) if q.ttm_ni is not None else 0.0,
            revenue_growth=rev_growth,
            ni_growth=ni_growth,
        ))

    return result


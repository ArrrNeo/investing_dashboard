from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser, HistoricalSnapshot
from models.schemas import HistoricalBar, PositionSnapshot
from services.auth_service import get_current_user, decrypt_secret
from services.polygon_service import polygon, PolygonService
from services.snaptrade_service import snaptrade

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
    background_tasks: BackgroundTasks = None,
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
        # Not cached yet — trigger background fetch, return empty
        if background_tasks:
            background_tasks.add_task(_fetch_aggs_bg, t, fetch_days)
        return []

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


def _fetch_aggs_bg(ticker: str, days: int) -> None:
    """Background task: fetch and cache aggregates for a ticker."""
    try:
        polygon.get_aggs(ticker, days=days)
    except Exception as e:
        print(f"[historical] bg agg fetch failed {ticker}: {e}")

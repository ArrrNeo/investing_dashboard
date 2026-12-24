"""
Orders router — all data served from local account_activities table.

The SnapTrade orders endpoint (get_user_account_orders) is no longer used.
Activities provide full history (11k+ records) vs the broker-capped ~92
from the orders API.
"""
import threading
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from models.database import get_db
from models.orm_models import AppUser, AccountActivity
from models.schemas import Order, TradeSide, TickerTradeStats, TradeStatsResponse
from services.account_prefs_service import (
    get_hidden_account_ids,
    get_preferences_map,
    resolve_display_name,
)
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _activity_to_order(row: AccountActivity, prefs: dict | None = None) -> Order | None:
    if not row.ticker:
        return None
    action = row.type or ""
    if action not in ("BUY", "SELL"):
        return None
    raw_acct_name = row.account_name or row.account_id
    return Order(
        id=row.id,
        ticker=row.ticker,
        description=row.description or row.ticker,
        asset_type="stock",
        action=action,
        order_type="Market",
        status="Filled",
        total_quantity=abs(row.units) if row.units else 0.0,
        filled_quantity=abs(row.units) if row.units else 0.0,
        execution_price=row.price,
        limit_price=None,
        total_value=round(abs(row.units) * row.price, 2) if row.units and row.price else None,
        time_placed=row.trade_date,
        time_executed=row.trade_date,
        account_id=row.account_id,
        account_name=resolve_display_name(row.account_id, raw_acct_name, prefs or {}),
    )


def _bg_sync(user_id: str) -> None:
    from models.database import SessionLocal
    from services.activity_service import sync_all_accounts
    db = SessionLocal()
    try:
        user = db.get(AppUser, user_id)
        if user:
            sync_all_accounts(user, db)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Trade stats — from activities DB
# ---------------------------------------------------------------------------

@router.get("/trade-stats", response_model=TradeStatsResponse)
def get_trade_stats(
    n: int = 5,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from services.activity_service import sync_all_accounts, query_trade_stats

    has_data = db.query(func.count(AccountActivity.id)).filter(
        AccountActivity.user_id == current_user.id
    ).scalar() or 0

    if not has_data:
        sync_all_accounts(current_user, db, force=True)
    else:
        t = threading.Thread(
            target=_bg_sync,
            args=(current_user.id,),
            daemon=True,
        )
        t.start()

    raw = query_trade_stats(current_user.id, n, db)
    stats = {
        ticker: TickerTradeStats(
            buys=TradeSide(**v["buys"]) if v.get("buys") else None,
            sells=TradeSide(**v["sells"]) if v.get("sells") else None,
        )
        for ticker, v in raw.items()
    }
    return TradeStatsResponse(n=n, stats=stats)


# ---------------------------------------------------------------------------
# Orders page — BUY/SELL activities for an account, newest first
# ---------------------------------------------------------------------------

@router.get("/ALL/accounts", response_model=list[Order])
def get_all_orders(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prefs = get_preferences_map(current_user.id, db)
    hidden_ids = get_hidden_account_ids(current_user.id, db, prefs=prefs)
    q = db.query(AccountActivity).filter(
        AccountActivity.user_id == current_user.id,
        AccountActivity.type.in_(["BUY", "SELL"]),
    )
    if hidden_ids:
        q = q.filter(AccountActivity.account_id.notin_(hidden_ids))
    rows = q.order_by(AccountActivity.trade_date.desc()).limit(500).all()
    return [o for row in rows if (o := _activity_to_order(row, prefs))]


@router.get("/{account_id}", response_model=list[Order])
def get_orders(
    account_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prefs = get_preferences_map(current_user.id, db)
    rows = (
        db.query(AccountActivity)
        .filter(
            AccountActivity.user_id == current_user.id,
            AccountActivity.account_id == account_id,
            AccountActivity.type.in_(["BUY", "SELL"]),
        )
        .order_by(AccountActivity.trade_date.desc())
        .limit(500)
        .all()
    )
    return [o for row in rows if (o := _activity_to_order(row, prefs))]


# ---------------------------------------------------------------------------
# Manual sync trigger
# ---------------------------------------------------------------------------

@router.post("/sync", status_code=202)
def trigger_sync(current_user: AppUser = Depends(get_current_user)):
    t = threading.Thread(
        target=_bg_sync,
        args=(current_user.id,),
        daemon=True,
    )
    t.start()
    return {"status": "sync started"}

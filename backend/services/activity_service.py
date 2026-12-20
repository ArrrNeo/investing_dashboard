"""
Account activity sync service.

Syncs account activities (BUY/SELL/DIVIDEND/...) from active BrokerProviders
into the local account_activities table. Incremental: each sync only fetches
records newer than the last stored trade_date for that account.
"""
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session

from models.orm_models import AccountActivity, AppUser
from services.brokers import broker_manager

# Don't re-sync an account if its most recent activity was fetched within this window
_SYNC_COOLDOWN_MINUTES = 60


def needs_sync(user_id: str, account_id: str, db: Session) -> bool:
    """Return True if the account has no activities or last sync was > cooldown ago."""
    latest_synced = db.query(func.max(AccountActivity.synced_at)).filter(
        AccountActivity.user_id == user_id,
        AccountActivity.account_id == account_id,
    ).scalar()
    if latest_synced is None:
        return True
    if latest_synced.tzinfo is None:
        latest_synced = latest_synced.replace(tzinfo=timezone.utc)
    age = datetime.now(timezone.utc) - latest_synced
    return age > timedelta(minutes=_SYNC_COOLDOWN_MINUTES)


def sync_account(
    user: AppUser,
    account_id: str,
    account_name: str,
    db: Session,
) -> int:
    """
    Sync one account's activities into the DB via broker_manager.
    Returns count of new rows inserted.
    """
    last_date = db.query(func.max(AccountActivity.trade_date)).filter(
        AccountActivity.user_id == user.id,
        AccountActivity.account_id == account_id,
    ).scalar()

    if last_date:
        if last_date.tzinfo is None:
            last_date = last_date.replace(tzinfo=timezone.utc)
        start = (last_date - timedelta(days=1)).date()
    else:
        start = date(2020, 1, 1)

    try:
        norm_acts = broker_manager.get_activities(user, account_id, start_date=start)
    except Exception as e:
        print(f"[activity_sync] fetch failed {account_id}: {e}")
        return 0

    now = datetime.now(timezone.utc)
    inserted = 0
    for act in norm_acts:
        act_id = act.get("id")
        if not act_id:
            continue
        if db.get(AccountActivity, act_id):
            continue
        db.add(AccountActivity(
            id=str(act_id),
            user_id=user.id,
            account_id=account_id,
            account_name=account_name,
            ticker=act.get("ticker"),
            type=act.get("type"),
            units=float(act["units"]) if act.get("units") is not None else None,
            price=float(act["price"]) if act.get("price") is not None else None,
            amount=float(act["amount"]) if act.get("amount") is not None else None,
            fee=float(act["fee"]) if act.get("fee") is not None else None,
            trade_date=act.get("trade_date"),
            description=act.get("description"),
            synced_at=now,
        ))
        inserted += 1

    if inserted:
        db.commit()
    elif last_date:
        db.query(AccountActivity).filter(
            AccountActivity.user_id == user.id,
            AccountActivity.account_id == account_id,
        ).update({"synced_at": now}, synchronize_session=False)
        db.commit()

    print(f"[activity_sync] {account_name} ({account_id[:12]}…): +{inserted} new activities")
    return inserted


def sync_all_accounts(user: AppUser, db: Session, force: bool = False) -> int:
    """Sync all accounts for a user across active broker providers."""
    try:
        accounts = broker_manager.get_accounts(user)
    except Exception as e:
        print(f"[activity_sync] get_accounts failed: {e}")
        return 0

    total = 0
    for acct in accounts:
        acct_id = acct["id"]
        acct_name = acct.get("name", acct_id)
        if not force and not needs_sync(user.id, acct_id, db):
            print(f"[activity_sync] {acct_name}: skipped (within cooldown)")
            continue
        total += sync_account(user, acct_id, acct_name, db)
    return total


def query_trade_stats(user_id: str, n: int, db: Session) -> dict:
    """
    Return per-ticker last-N buy/sell stats from the local DB.
    Result: {ticker: {"buys": [...], "sells": [...]}}
    """
    from collections import defaultdict

    rows = (
        db.query(AccountActivity)
        .filter(
            AccountActivity.user_id == user_id,
            AccountActivity.type.in_(["BUY", "SELL"]),
            AccountActivity.units.isnot(None),
            AccountActivity.price.isnot(None),
            AccountActivity.price > 0,
        )
        .order_by(AccountActivity.trade_date.desc())
        .all()
    )

    buys: dict[str, list] = defaultdict(list)
    sells: dict[str, list] = defaultdict(list)
    for row in rows:
        if not row.ticker:
            continue
        entry = {"units": abs(row.units), "price": row.price}
        if row.type == "BUY":
            buys[row.ticker].append(entry)
        else:
            sells[row.ticker].append(entry)

    def _side(entries: list) -> dict | None:
        taken = entries[:n]
        if not taken:
            return None
        total_qty = sum(e["units"] for e in taken)
        avg_price = sum(e["price"] * e["units"] for e in taken) / total_qty if total_qty else 0
        return {"count": len(taken), "avg_price": round(avg_price, 4), "total_qty": round(total_qty, 6)}

    all_tickers = set(buys) | set(sells)
    return {
        ticker: {"buys": _side(buys[ticker]), "sells": _side(sells[ticker])}
        for ticker in all_tickers
    }

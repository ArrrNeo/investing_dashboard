import threading
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.orm_models import AppUser, BrokerConnection
from models.schemas import AccountSummary
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade
from cache.cache_manager import CacheManager, market_aware_ttl

router = APIRouter(prefix="/api/accounts", tags=["accounts"])
_acct_cache = CacheManager(Path(__file__).parent.parent / "cache" / "accounts")
_refresh_lock: dict[str, bool] = {}


def _parse_amount(val) -> float:
    if val is None:
        return 0.0
    if isinstance(val, dict):
        return float(val.get("amount", 0) or 0)
    return float(val or 0)


def _do_refresh(cache_key: str, user_id: str, user_secret: str) -> None:
    try:
        raw_accounts = snaptrade.get_accounts(user_id=user_id, user_secret=user_secret)
        result = []
        for acct in raw_accounts:
            balance = acct.get("balance") or {}
            total = _parse_amount(balance.get("total"))
            cash = _parse_amount(balance.get("cash"))
            result.append(AccountSummary(
                id=acct["id"],
                name=acct.get("name", "Account"),
                number=acct.get("number", ""),
                institution_name=acct.get("institutionName") or acct.get("institution_name", ""),
                broker_name=acct.get("broker_name", ""),
                total_value=total,
                cash_value=cash,
                authorization_id=acct.get("authorization_id", ""),
                connection_type=acct.get("connection_type", "read"),
                tradable=bool(acct.get("tradable", False)),
                disabled=bool(acct.get("disabled", False)),
            ))
        _acct_cache.set(cache_key, [a.model_dump() for a in result])
    except Exception:
        pass
    finally:
        _refresh_lock.pop(cache_key, None)


def _enrich_with_connections(accounts: list[AccountSummary], user_id: str, db: Session) -> list[AccountSummary]:
    conns = {
        c.authorization_id: c
        for c in db.query(BrokerConnection).filter(BrokerConnection.user_id == user_id).all()
    }
    enriched: list[AccountSummary] = []
    for a in accounts:
        conn = conns.get(a.authorization_id)
        if conn:
            conn_type = (conn.connection_type or "read").lower()
            disabled = conn.status == "disabled"
            a.connection_type = conn_type
            a.disabled = disabled
            a.tradable = conn_type == "trade" and not disabled
            if not a.broker_name:
                a.broker_name = conn.broker_name
        enriched.append(a)
    return enriched


@router.get("", response_model=list[AccountSummary])
def get_accounts(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cache_key = f"accounts_{current_user.id}"
    ttl = market_aware_ttl(5 * 60, 60 * 60)
    cached = _acct_cache.get(cache_key, ttl)
    if cached:
        return _enrich_with_connections([AccountSummary(**a) for a in cached], current_user.id, db)

    # Cache miss — return stale data instantly and refresh in background
    stale = _acct_cache.get(cache_key, ttl_seconds=86400 * 365)
    if stale:
        if cache_key not in _refresh_lock:
            _refresh_lock[cache_key] = True
            user_secret = decrypt_secret(current_user.snaptrade_user_secret)
            t = threading.Thread(
                target=_do_refresh,
                args=(cache_key, current_user.snaptrade_user_id, user_secret),
                daemon=True,
            )
            t.start()
        return _enrich_with_connections([AccountSummary(**a) for a in stale], current_user.id, db)

    # No stale data at all — must fetch synchronously (first ever load)
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    try:
        raw_accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    result = []
    for acct in raw_accounts:
        balance = acct.get("balance") or {}
        total = _parse_amount(balance.get("total"))
        cash = _parse_amount(balance.get("cash"))
        result.append(AccountSummary(
            id=acct["id"],
            name=acct.get("name", "Account"),
            number=acct.get("number", ""),
            institution_name=acct.get("institutionName") or acct.get("institution_name", ""),
            broker_name=acct.get("broker_name", ""),
            total_value=total,
            cash_value=cash,
            authorization_id=acct.get("authorization_id", ""),
            connection_type=acct.get("connection_type", "read"),
            tradable=bool(acct.get("tradable", False)),
            disabled=bool(acct.get("disabled", False)),
        ))

    _acct_cache.set(cache_key, [a.model_dump() for a in result])
    return _enrich_with_connections(result, current_user.id, db)

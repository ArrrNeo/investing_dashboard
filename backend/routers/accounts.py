import threading
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from cache.cache_manager import CacheManager, market_aware_ttl
from models.database import SessionLocal, get_db
from models.orm_models import AppUser, BrokerConnection, WorkerJob
from models.schemas import (
    AccountPreferenceOut,
    AccountPreferenceUpdate,
    AccountSummary,
)
from services.account_prefs_service import (
    _UNSET,
    get_preferences_map,
    is_account_hidden,
    resolve_display_name,
    upsert_preference,
)
from services.auth_service import get_current_user
from services.brokers import broker_manager
from services.sheets_export_service import is_sheets_export_configured

router = APIRouter(prefix="/api/accounts", tags=["accounts"])
_acct_cache = CacheManager(Path(__file__).parent.parent / "cache" / "accounts")
_refresh_lock: dict[str, bool] = {}


def clear_accounts_cache(user_id: str) -> None:
    cache_key = f"accounts_{user_id}"
    _acct_cache.delete(cache_key) if hasattr(_acct_cache, "delete") else None
    path = Path(__file__).parent.parent / "cache" / "accounts" / f"{cache_key}.json"
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass


def _to_summary(acct: dict) -> AccountSummary:
    return AccountSummary(
        id=acct["id"],
        name=acct.get("name", "Account"),
        number=acct.get("number", ""),
        institution_name=acct.get("institution_name", ""),
        broker_name=acct.get("broker_name", ""),
        total_value=float(acct.get("total_value") or 0.0),
        cash_value=float(acct.get("cash_value") or 0.0),
        authorization_id=acct.get("authorization_id", ""),
        connection_type=acct.get("connection_type", "read"),
        tradable=bool(acct.get("tradable", False)),
        disabled=bool(acct.get("disabled", False)),
    )


def _do_refresh(cache_key: str, user_id: str) -> None:
    db = SessionLocal()
    try:
        user = db.get(AppUser, user_id)
        if not user:
            return
        raw_accounts = broker_manager.get_accounts(user)
        result = [_to_summary(acct) for acct in raw_accounts]
        if result:
            _acct_cache.set(cache_key, [a.model_dump() for a in result])
    except Exception:
        pass
    finally:
        db.close()
        _refresh_lock.pop(cache_key, None)


def _enrich_with_connections(
    accounts: list[AccountSummary],
    user_id: str,
    db: Session,
    *,
    include_hidden: bool = False,
) -> list[AccountSummary]:
    conns = {
        c.authorization_id: c
        for c in db.query(BrokerConnection).filter(BrokerConnection.user_id == user_id).all()
    }
    prefs = get_preferences_map(user_id, db)
    enriched: list[AccountSummary] = []
    for a in accounts:
        # Only override SnapTrade accounts from BrokerConnection DB table; direct providers manage own status
        if not a.authorization_id.startswith("direct_"):
            conn = conns.get(a.authorization_id)
            if conn:
                conn_type = (conn.connection_type or "read").lower()
                disabled = conn.status == "disabled"
                a.connection_type = conn_type
                a.disabled = disabled
                a.tradable = conn_type == "trade" and not disabled
                if not a.broker_name:
                    a.broker_name = conn.broker_name

        raw_name = a.raw_name or a.name
        pref = prefs.get(a.id)
        hidden = is_account_hidden(a.id, prefs)
        a.raw_name = raw_name
        a.display_name = pref.display_name if (pref and pref.display_name) else None
        a.is_hidden = hidden
        a.name = resolve_display_name(a.id, raw_name, prefs)

        if not include_hidden and hidden:
            continue
        enriched.append(a)
    return enriched


@router.get("", response_model=list[AccountSummary])
def get_accounts(
    include_hidden: bool = Query(default=False),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cache_key = f"accounts_{current_user.id}"
    ttl = market_aware_ttl(5 * 60, 60 * 60)
    cached = _acct_cache.get(cache_key, ttl)
    if cached:
        return _enrich_with_connections(
            [AccountSummary(**a) for a in cached],
            current_user.id,
            db,
            include_hidden=include_hidden,
        )

    # Cache miss — return stale data instantly and refresh in background
    stale = _acct_cache.get(cache_key, ttl_seconds=86400 * 365)
    if stale:
        if cache_key not in _refresh_lock:
            _refresh_lock[cache_key] = True
            t = threading.Thread(
                target=_do_refresh,
                args=(cache_key, current_user.id),
                daemon=True,
            )
            t.start()
        return _enrich_with_connections(
            [AccountSummary(**a) for a in stale],
            current_user.id,
            db,
            include_hidden=include_hidden,
        )

    # No stale data at all — fetch synchronously
    try:
        raw_accounts = broker_manager.get_accounts(current_user)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Broker error: {e}")

    result = [_to_summary(acct) for acct in raw_accounts]
    if result:
        _acct_cache.set(cache_key, [a.model_dump() for a in result])
    return _enrich_with_connections(
        result,
        current_user.id,
        db,
        include_hidden=include_hidden,
    )


@router.put("/{account_id}/preferences", response_model=AccountPreferenceOut)
def update_account_preferences(
    account_id: str,
    body: AccountPreferenceUpdate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    fields = body.model_fields_set
    display_name = body.display_name if "display_name" in fields else _UNSET
    is_hidden = body.is_hidden if "is_hidden" in fields else _UNSET

    try:
        row = upsert_preference(
            current_user.id,
            account_id,
            db,
            display_name=display_name,
            is_hidden=is_hidden,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Queue an immediate Google Sheets refresh if configured and none pending
    if is_sheets_export_configured():
        pending = (
            db.query(WorkerJob)
            .filter(
                WorkerJob.user_id == current_user.id,
                WorkerJob.job_type == "sheets_export",
                WorkerJob.started_at.is_(None),
            )
            .first()
        )
        if not pending:
            db.add(WorkerJob(user_id=current_user.id, job_type="sheets_export", priority=1))
            db.commit()

    return AccountPreferenceOut(
        account_id=row.account_id,
        display_name=row.display_name,
        is_hidden=bool(row.is_hidden),
        updated_at=row.updated_at,
    )

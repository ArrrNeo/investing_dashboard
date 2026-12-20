from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser, BrokerConnection, WorkerJob
from models.schemas import BrokerConnectionOut, BrokerConnectRequest, BrokerConnectResponse
from routers.accounts import clear_accounts_cache
from services.auth_service import decrypt_secret, get_current_user
from services.brokers import broker_manager
from services.snaptrade_service import snaptrade

router = APIRouter(prefix="/api/brokers", tags=["brokers"])


class RobinhoodLoginRequest(BaseModel):
    mfa_code: str | None = None
    force: bool = False


class SchwabConfigRequest(BaseModel):
    app_key: str | None = None
    app_secret: str | None = None
    callback_url: str | None = None


class SchwabExchangeRequest(BaseModel):
    code_or_url: str


def _enqueue_positions_sync(user_id: str, db: Session) -> None:
    db.add(WorkerJob(user_id=user_id, job_type="positions", priority=1))
    db.commit()


# ---------------------------------------------------------------------------
# Direct Broker Providers (Robinhood + Charles Schwab + active provider status)
# ---------------------------------------------------------------------------

@router.get("/direct/status")
def direct_broker_status(current_user: AppUser = Depends(get_current_user)):
    return broker_manager.get_status(current_user)


@router.post("/robinhood/login")
def robinhood_login(
    body: RobinhoodLoginRequest,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = broker_manager.robinhood.login(
        mfa_code_override=body.mfa_code,
        force=body.force,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Robinhood login failed")
    clear_accounts_cache(current_user.id)
    _enqueue_positions_sync(current_user.id, db)
    return res


@router.post("/schwab/config")
def schwab_save_config(
    body: SchwabConfigRequest,
    current_user: AppUser = Depends(get_current_user),
):
    return broker_manager.schwab.save_config(
        app_key=body.app_key,
        app_secret=body.app_secret,
        callback_url=body.callback_url,
    )


@router.get("/schwab/auth-url")
def schwab_auth_url(current_user: AppUser = Depends(get_current_user)):
    try:
        return {"authorize_url": broker_manager.schwab.get_authorize_url()}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/schwab/exchange")
def schwab_exchange(
    body: SchwabExchangeRequest,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        status = broker_manager.schwab.exchange_authorization_code(body.code_or_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))
    clear_accounts_cache(current_user.id)
    _enqueue_positions_sync(current_user.id, db)
    return status


@router.get("/schwab/callback", response_class=HTMLResponse)
def schwab_callback(code: str | None = Query(default=None)):
    if not code:
        return "<h3>Missing Schwab OAuth code parameter.</h3>"
    try:
        broker_manager.schwab.exchange_authorization_code(code)
        return (
            "<h2>Charles Schwab connected!</h2>"
            "<p>Tokens saved. You can close this tab and refresh Portfolio Tracker.</p>"
        )
    except Exception as e:
        return f"<h3>Schwab OAuth exchange failed:</h3><pre>{e}</pre>"


@router.post("/schwab/refresh")
def schwab_refresh(current_user: AppUser = Depends(get_current_user)):
    try:
        return broker_manager.schwab.refresh_access_token()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/sync-positions")
def sync_positions_now(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clear_accounts_cache(current_user.id)
    _enqueue_positions_sync(current_user.id, db)
    return {"status": "queued"}


# ---------------------------------------------------------------------------
# SnapTrade Broker Connections (optional fallback provider)
# ---------------------------------------------------------------------------

@router.get("/connections", response_model=list[BrokerConnectionOut])
def list_connections(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(BrokerConnection).filter(
        BrokerConnection.user_id == current_user.id
    ).all()


@router.post("/connect", response_model=BrokerConnectResponse)
def connect_broker(
    body: BrokerConnectRequest,
    current_user: AppUser = Depends(get_current_user),
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    try:
        result = snaptrade.get_broker_auth_url(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
            broker=body.broker,
            connection_type=body.connection_type,
            reconnect=body.reconnect,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    return BrokerConnectResponse(
        redirect_uri=result.get("redirectURI", ""),
        session_id=result.get("sessionId", ""),
    )


@router.post("/sync")
def sync_connections(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Pull current authorizations from SnapTrade and update the DB."""
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    try:
        authorizations = snaptrade.list_authorizations(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    existing = {
        c.authorization_id: c
        for c in db.query(BrokerConnection).filter(
            BrokerConnection.user_id == current_user.id
        ).all()
    }

    for auth in authorizations:
        auth_id = auth["id"]
        brokerage = auth.get("brokerage") or {}
        broker_name = brokerage.get("name") or auth.get("brokerageName", "Unknown")
        broker_slug = brokerage.get("slug") or auth.get("brokerageSlug", broker_name.upper())
        conn_type = (auth.get("type") or "read").lower()
        allows_trading = bool(brokerage.get("allows_trading", False))
        status = "disabled" if auth.get("disabled") else "active"

        if auth_id in existing:
            existing[auth_id].status = status
            existing[auth_id].broker_name = broker_name
            existing[auth_id].broker_slug = broker_slug
            existing[auth_id].connection_type = conn_type
            existing[auth_id].allows_trading = allows_trading
        else:
            db.add(BrokerConnection(
                user_id=current_user.id,
                authorization_id=auth_id,
                broker_slug=broker_slug,
                broker_name=broker_name,
                status=status,
                connection_type=conn_type,
                allows_trading=allows_trading,
            ))

    db.commit()
    return {"synced": len(authorizations)}


@router.delete("/connections/{auth_id}")
def disconnect_broker(
    auth_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = db.query(BrokerConnection).filter(
        BrokerConnection.user_id == current_user.id,
        BrokerConnection.authorization_id == auth_id,
    ).first()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")

    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    try:
        snaptrade.delete_authorization(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
            authorization_id=auth_id,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    conn.status = "disconnected"
    db.commit()
    return {"status": "disconnected"}

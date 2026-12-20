from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser, BrokerConnection
from models.schemas import BrokerConnectionOut, BrokerConnectRequest, BrokerConnectResponse
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade

router = APIRouter(prefix="/api/brokers", tags=["brokers"])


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

"""Central Trading Desk router — settings, quotes, preview, place, open, cancel, replace, audit."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser
from models.schemas import (
    AuditLogEntry,
    EquityOrderRequest,
    OrderPreviewResponse,
    QuoteResponse,
    ReplaceOrderRequest,
    TradingSettingsOut,
    TradingSettingsUpdate,
    WorkingOrder,
)
from services import trading_service
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/trading", tags=["trading"])


@router.get("/settings", response_model=TradingSettingsOut)
def get_trading_settings(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = trading_service.get_or_create_settings(current_user.id, db)
    return trading_service.settings_to_schema(row)


@router.put("/settings", response_model=TradingSettingsOut)
def update_trading_settings(
    body: TradingSettingsUpdate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return trading_service.update_settings(current_user.id, body, db)


@router.get("/quote/{symbol}", response_model=QuoteResponse)
def get_quote(
    symbol: str,
    account_id: str | None = Query(default=None),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    quote = trading_service.get_live_quote(current_user, symbol, db, account_id=account_id)
    if not quote:
        raise HTTPException(status_code=404, detail=f"Quote unavailable for {symbol.upper()}")
    return quote


@router.post("/orders/preview", response_model=OrderPreviewResponse)
def preview_order(
    body: EquityOrderRequest,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return trading_service.preview_order(current_user, body, db)


@router.post("/orders", response_model=WorkingOrder)
def place_order(
    body: EquityOrderRequest,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return trading_service.place_order(current_user, body, db)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/orders/open", response_model=list[WorkingOrder])
def list_open_orders(
    account_id: str | None = Query(default=None),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return trading_service.get_open_orders(current_user, db, account_id=account_id)


@router.delete("/orders/{account_id}/{order_id}")
def cancel_order(
    account_id: str,
    order_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return trading_service.cancel_order(current_user, account_id, order_id, db)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.put("/orders/{account_id}/{order_id}", response_model=WorkingOrder)
def replace_order(
    account_id: str,
    order_id: str,
    body: ReplaceOrderRequest,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return trading_service.replace_order(current_user, account_id, order_id, body, db)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/audit", response_model=list[AuditLogEntry])
def get_audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    account_id: str | None = Query(default=None),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return trading_service.get_audit_log(current_user.id, db, limit=limit, account_id=account_id)

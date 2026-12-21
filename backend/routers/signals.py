"""Opportunities & Signals router — Valuation Dislocation, Accumulate, and Trim signals."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser
from models.schemas import SignalsResponse
from services.auth_service import get_current_user
from services.signals_service import compute_signals

router = APIRouter(prefix="/api/signals", tags=["signals"])


@router.get("", response_model=SignalsResponse)
def get_signals(
    account_id: str | None = Query(default=None),
    lookback_days: int = Query(default=730, ge=90, le=3650),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_signals(
        user=current_user,
        db=db,
        account_id=account_id,
        lookback_days=lookback_days,
    )

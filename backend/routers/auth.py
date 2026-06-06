from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import AppUser, BrokerConnection
from models.schemas import Token, UserStatus
from services.auth_service import verify_password, create_access_token, get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user = db.query(AppUser).filter(
        AppUser.username == form_data.username,
        AppUser.is_active == True,
    ).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user.id))


@router.get("/status", response_model=UserStatus)
def auth_status(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    broker_count = db.query(BrokerConnection).filter(
        BrokerConnection.user_id == current_user.id,
        BrokerConnection.status == "active",
    ).count()
    return UserStatus(
        id=current_user.id,
        username=current_user.username,
        snaptrade_user_id=current_user.snaptrade_user_id,
        broker_count=broker_count,
    )

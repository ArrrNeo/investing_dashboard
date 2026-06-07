import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy.orm import Session

from config import settings
from models.database import get_db
from models.orm_models import AppUser, BrokerConnection
from models.schemas import Token, UserStatus
from services.auth_service import (
    verify_password, hash_password, create_access_token,
    get_current_user, encrypt_secret,
)
from services.snaptrade_service import snaptrade

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    username: str
    password: str


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
def register(
    body: RegisterRequest,
    db: Session = Depends(get_db),
):
    """
    Create a new app user + register a SnapTrade user for them.
    Only available when REGISTRATION_OPEN=true in settings.
    """
    if not settings.REGISTRATION_OPEN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is currently closed. Set REGISTRATION_OPEN=true to enable.",
        )

    if db.query(AppUser).filter(AppUser.username == body.username).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already taken",
        )

    # Register a new SnapTrade user ID
    snaptrade_user_id = str(uuid.uuid4())
    try:
        snaptrade_user_secret = snaptrade.register_user(snaptrade_user_id)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"SnapTrade registration failed: {e}",
        )

    user = AppUser(
        username=body.username,
        hashed_password=hash_password(body.password),
        snaptrade_user_id=snaptrade_user_id,
        snaptrade_user_secret=encrypt_secret(snaptrade_user_secret),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return Token(access_token=create_access_token(user.id))


@router.post("/login", response_model=Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user = db.query(AppUser).filter(
        AppUser.username == form_data.username,
        AppUser.is_active,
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

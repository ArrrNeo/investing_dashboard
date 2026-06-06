from pydantic import BaseModel, ConfigDict
from typing import Optional
from datetime import datetime


# --- Auth ---

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserStatus(BaseModel):
    id: str
    username: str
    snaptrade_user_id: str
    broker_count: int


# --- Broker ---

class BrokerConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    authorization_id: str
    broker_slug: str
    broker_name: str
    status: str
    connected_at: datetime


class BrokerConnectRequest(BaseModel):
    broker: str  # e.g. "ROBINHOOD"


class BrokerConnectResponse(BaseModel):
    redirect_uri: str
    session_id: str


# --- Account ---

class AccountSummary(BaseModel):
    id: str
    name: str
    number: str
    institution_name: str
    broker_name: str
    total_value: float
    cash_value: float
    authorization_id: str


# --- Position ---

class Position(BaseModel):
    ticker: str
    description: str
    asset_type: str          # "stock" | "option" | "crypto" | "etf" | "other"
    units: float
    price: float             # current price per unit (from SnapTrade)
    market_value: float      # units * price
    average_purchase_price: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    account_id: str
    account_name: str

    # Option-specific (None for stocks)
    option_type: Optional[str] = None    # "CALL" | "PUT"
    strike_price: Optional[float] = None
    expiry_date: Optional[str] = None
    days_to_expiry: Optional[int] = None

    # Phase 2: Polygon.io enrichment (null until Phase 2)
    pe_ratio: Optional[float] = None
    ps_ratio: Optional[float] = None
    week_52_high: Optional[float] = None
    week_52_low: Optional[float] = None
    rsi: Optional[float] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    prev_close: Optional[float] = None
    day_change_pct: Optional[float] = None
    one_week_change: Optional[float] = None
    one_month_change: Optional[float] = None
    one_year_change: Optional[float] = None

    # Phase 3: User data (null until Phase 3)
    group_id: Optional[str] = None
    group_name: Optional[str] = None
    group_color: Optional[str] = None
    note: Optional[str] = None
    comment: Optional[str] = None
    earned_premium: Optional[float] = None


class PortfolioResponse(BaseModel):
    account_id: str
    account_name: str
    positions: list[Position]
    total_market_value: float
    total_unrealized_pnl: float
    position_count: int
    last_updated: datetime

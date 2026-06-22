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

    # Phase 2: Polygon.io + FMP enrichment
    pe_ratio: Optional[float] = None
    ps_ratio: Optional[float] = None
    revenue_growth: Optional[float] = None  # YoY %, e.g. 6.4 means +6.4%
    week_52_high: Optional[float] = None
    week_52_low: Optional[float] = None
    rsi: Optional[float] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    market_cap: Optional[float] = None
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


# --- Orders ---

class Order(BaseModel):
    id: str
    ticker: str
    description: str
    asset_type: str           # stock | etf | option | crypto
    action: str               # BUY | SELL
    order_type: str           # Market | Limit | Stop | StopLimit
    status: str               # EXECUTED | CANCELED | PENDING | PARTIAL | etc.
    total_quantity: float
    filled_quantity: float
    execution_price: Optional[float] = None
    limit_price: Optional[float] = None
    total_value: Optional[float] = None   # execution_price * filled_quantity
    time_placed: Optional[datetime] = None
    time_executed: Optional[datetime] = None
    account_id: str
    account_name: str
    # Option fields
    option_type: Optional[str] = None
    strike_price: Optional[float] = None
    expiry_date: Optional[str] = None


# --- Notes ---

class NoteUpsert(BaseModel):
    ticker: str
    account_id: Optional[str] = None   # None = global (applies to all accounts)
    note_text: Optional[str] = None
    comment: Optional[str] = None


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ticker: str
    account_id: Optional[str]
    note_text: Optional[str]
    comment: Optional[str]
    updated_at: datetime


# --- Groups ---

class GroupCreate(BaseModel):
    name: str
    color: str = "#6366f1"
    description: Optional[str] = None


class GroupUpdate(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None


class GroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    color: str
    description: Optional[str]
    created_at: datetime
    tickers: list[str] = []


class GroupAssign(BaseModel):
    ticker: str
    group_id: Optional[str] = None   # None = remove from any group


# --- Historical / Charts ---

class HistoricalBar(BaseModel):
    date: str          # "2025-01-15"
    open: float
    high: float
    low: float
    close: float
    volume: float
    rsi: Optional[float] = None

class PositionSnapshot(BaseModel):
    date: str
    market_value: float
    unrealized_pnl: float
    close: Optional[float] = None

class NetWorthBar(BaseModel):
    date: str
    total_value: float
    total_pnl: float

class ValuationBar(BaseModel):
    date: str
    price: Optional[float] = None
    pe: Optional[float] = None
    ps: Optional[float] = None
    ttm_revenue: Optional[float] = None
    ttm_ni: Optional[float] = None


class GrowthBar(BaseModel):
    quarter: str          # e.g. "Q2 2025"
    end_date: str         # ISO date of quarter end
    revenue: float        # TTM revenue in dollars
    ni: float             # TTM net income in dollars
    revenue_growth: Optional[float] = None   # YoY %
    ni_growth: Optional[float] = None        # YoY %

# --- Trade Stats ---

class TradeSide(BaseModel):
    count: int
    avg_price: float
    total_qty: float

class TickerTradeStats(BaseModel):
    buys: Optional[TradeSide] = None
    sells: Optional[TradeSide] = None

class TradeStatsResponse(BaseModel):
    n: int
    stats: dict[str, TickerTradeStats]   # ticker → stats

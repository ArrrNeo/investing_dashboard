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
    connection_type: str = "read"
    allows_trading: bool = False
    connected_at: datetime


class BrokerConnectRequest(BaseModel):
    broker: str  # e.g. "ROBINHOOD", "SCHWAB"
    connection_type: str = "read"  # "read" | "trade"
    reconnect: Optional[str] = None  # existing authorization_id to reconnect/upgrade


class BrokerConnectResponse(BaseModel):
    redirect_uri: str
    session_id: str


# --- Account ---

class AccountSummary(BaseModel):
    id: str
    name: str
    raw_name: Optional[str] = None
    display_name: Optional[str] = None
    is_hidden: bool = False
    number: str
    institution_name: str
    broker_name: str
    total_value: float
    cash_value: float
    authorization_id: str
    connection_type: str = "read"
    tradable: bool = False
    disabled: bool = False


class AccountPreferenceUpdate(BaseModel):
    display_name: Optional[str] = None
    is_hidden: Optional[bool] = None


class AccountPreferenceOut(BaseModel):
    account_id: str
    display_name: Optional[str] = None
    is_hidden: bool = False
    updated_at: Optional[datetime] = None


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
    broker_name: Optional[str] = None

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
    broker_name: Optional[str] = None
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
    broker_name: Optional[str] = None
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


# --- Central Trading Desk ---

class TradingSettingsOut(BaseModel):
    dry_run_mode: bool = True
    max_order_notional: float = 10000.0
    require_confirmation: bool = True
    allow_extended_hours: bool = False
    updated_at: Optional[datetime] = None


class TradingSettingsUpdate(BaseModel):
    dry_run_mode: Optional[bool] = None
    max_order_notional: Optional[float] = None
    require_confirmation: Optional[bool] = None
    allow_extended_hours: Optional[bool] = None


class QuoteResponse(BaseModel):
    symbol: str
    last_price: float
    bid: Optional[float] = None
    ask: Optional[float] = None
    previous_close: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    source: str
    timestamp: str


class EquityOrderRequest(BaseModel):
    account_id: str
    symbol: str
    side: str                       # BUY | SELL
    order_type: str = "limit"       # market | limit | stop | stop_limit
    quantity: float
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: str = "day"      # day | gtc
    extended_hours: bool = False


class ReplaceOrderRequest(BaseModel):
    symbol: str
    side: str
    order_type: str = "limit"
    quantity: float
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: str = "day"
    extended_hours: bool = False


class OrderPreviewResponse(BaseModel):
    valid: bool
    dry_run: bool
    account_id: str
    account_name: str
    broker_name: str
    account_tradable: bool
    symbol: str
    side: str
    order_type: str
    quantity: float
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: str
    extended_hours: bool
    reference_price: Optional[float] = None
    estimated_notional: Optional[float] = None
    max_order_notional: float
    quote: Optional[QuoteResponse] = None
    warnings: list[str] = []
    blocking_errors: list[str] = []


class WorkingOrder(BaseModel):
    id: str
    order_id: str
    broker_name: str
    account_id: str
    account_name: str
    ticker: str
    asset_type: str = "stock"
    side: str
    order_type: str
    quantity: float
    filled_quantity: float = 0.0
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    average_price: Optional[float] = None
    net_amount: Optional[float] = None
    time_in_force: str = "day"
    extended_hours: bool = False
    state: str
    raw_state: Optional[str] = None
    dry_run: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    cancelable: bool = False
    replaceable: bool = False


class AuditLogEntry(BaseModel):
    id: str
    timestamp: Optional[datetime] = None
    action: str
    broker_name: str
    account_id: str
    account_name: str
    symbol: Optional[str] = None
    side: Optional[str] = None
    order_type: Optional[str] = None
    quantity: Optional[float] = None
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: Optional[str] = None
    estimated_notional: Optional[float] = None
    dry_run: bool
    broker_order_id: Optional[str] = None
    status: str
    message: Optional[str] = None


# --- Recurring Buys (Robinhood native + Schwab software-scheduled) ---

class RecurringSchedule(BaseModel):
    id: str
    broker_name: str = "Robinhood"
    account_id: str
    account_name: str
    ticker: str
    instrument_id: Optional[str] = None
    state: str                         # active | paused | canceled
    frequency: str                     # daily | weekly | biweekly | monthly
    amount: float
    source_of_funds: str = "buying_power"
    start_date: Optional[str] = None
    next_investment_date: Optional[str] = None
    total_invested: float = 0.0
    total_purchased_quantity: Optional[float] = None
    paused_reason: Optional[str] = None
    updated_at: Optional[str] = None
    dry_run: bool = False
    execution_mode: str = "broker"     # broker (Robinhood API) | software (Schwab scheduler)
    carryover_amount: float = 0.0
    last_executed_date: Optional[str] = None
    last_error: Optional[str] = None


class RecurringCreateRequest(BaseModel):
    account_id: str
    symbol: str
    amount: float
    frequency: str = "daily"           # daily | weekly | biweekly | monthly
    start_date: Optional[str] = None   # YYYY-MM-DD
    source_of_funds: str = "buying_power"


class RecurringUpdateRequest(BaseModel):
    state: Optional[str] = None        # active | paused
    amount: Optional[float] = None
    frequency: Optional[str] = None    # daily | weekly | biweekly | monthly
    account_id: Optional[str] = None
    symbol: Optional[str] = None


# --- Opportunities / Signals ---

class OpportunityItem(BaseModel):
    ticker: str
    description: str
    asset_type: str
    primary_account_id: str
    accounts: list[str] = []
    units: float
    price: float
    market_value: float
    portfolio_weight_pct: float
    average_cost: float
    unrealized_pnl: float
    unrealized_pnl_pct: float

    # Technicals & Drawdown
    rsi: Optional[float] = None
    week_52_low: Optional[float] = None
    week_52_high: Optional[float] = None
    drawdown_pct: Optional[float] = None         # % below 52-wk high (negative)
    range_52w_pct: Optional[float] = None        # 0-100 position inside 52-wk range
    one_month_change: Optional[float] = None
    one_year_change: Optional[float] = None

    # Historic Valuation (vs own lookback history)
    pe_current: Optional[float] = None
    pe_median: Optional[float] = None
    pe_min: Optional[float] = None
    pe_max: Optional[float] = None
    pe_percentile: Optional[float] = None        # 0 (cheapest) .. 100 (richest)

    ps_current: Optional[float] = None
    ps_median: Optional[float] = None
    ps_min: Optional[float] = None
    ps_max: Optional[float] = None
    ps_percentile: Optional[float] = None        # 0 (cheapest) .. 100 (richest)

    val_percentile: Optional[float] = None       # blended historic valuation %ile
    valuation_days: int = 0

    # Fundamental trajectory
    revenue_growth_pct: Optional[float] = None   # YoY %
    ni_growth_pct: Optional[float] = None        # TTM Net Income YoY %
    financials_improving: bool = False

    # Forward consensus (display-only, from yfinance)
    forward_pe: Optional[float] = None
    forward_rev_growth: Optional[float] = None   # +1y consensus revenue growth %
    eps_rev_30d: Optional[int] = None            # net 30d EPS revisions (up - down)

    # Trade anchor
    avg_recent_buy: Optional[float] = None
    vs_recent_buy_pct: Optional[float] = None

    # Scores & classification
    signal: str                                  # dislocation | accumulate | trim | hold
    dislocation_flag: bool = False
    accumulate_score: int = 0                    # 0..100
    trim_score: int = 0                          # 0..100
    reasons: list[str] = []


class SignalsResponse(BaseModel):
    lookback_days: int
    total_portfolio_value: float
    analyzed_count: int
    dislocation_count: int
    accumulate_count: int
    trim_count: int
    hold_count: int
    items: list[OpportunityItem]

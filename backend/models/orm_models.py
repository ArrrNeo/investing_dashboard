import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Float, Boolean, DateTime, ForeignKey, Text, UniqueConstraint, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship
from models.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class AppUser(Base):
    __tablename__ = "app_users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String, nullable=False)
    snaptrade_user_id: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    snaptrade_user_secret: Mapped[str] = mapped_column(String, nullable=False)  # Fernet-encrypted
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    broker_connections: Mapped[list["BrokerConnection"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    notes: Mapped[list["Note"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    groups: Mapped[list["Group"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    account_preferences: Mapped[list["AccountPreference"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class AccountPreference(Base):
    """Per-user per-account display settings: custom display name and visibility."""
    __tablename__ = "account_preferences"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    user: Mapped["AppUser"] = relationship(back_populates="account_preferences")

    __table_args__ = (UniqueConstraint("user_id", "account_id"),)


class BrokerConnection(Base):
    __tablename__ = "broker_connections"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False)
    authorization_id: Mapped[str] = mapped_column(String, nullable=False)  # SnapTrade auth UUID
    broker_slug: Mapped[str] = mapped_column(String, nullable=False)  # e.g. "ROBINHOOD"
    broker_name: Mapped[str] = mapped_column(String, nullable=False)   # e.g. "Robinhood"
    status: Mapped[str] = mapped_column(String, default="active")      # active | disabled | error | disconnected
    connection_type: Mapped[str] = mapped_column(String, default="read")  # read | trade
    allows_trading: Mapped[bool] = mapped_column(Boolean, default=False)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    user: Mapped["AppUser"] = relationship(back_populates="broker_connections")

    __table_args__ = (UniqueConstraint("user_id", "authorization_id"),)


class Note(Base):
    __tablename__ = "notes"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False)
    ticker: Mapped[str] = mapped_column(String, nullable=False)
    account_id: Mapped[str | None] = mapped_column(String, nullable=True)  # None = global
    note_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    user: Mapped["AppUser"] = relationship(back_populates="notes")

    __table_args__ = (UniqueConstraint("user_id", "ticker", "account_id"),)


class Group(Base):
    __tablename__ = "groups"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    color: Mapped[str] = mapped_column(String, default="#6366f1")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    user: Mapped["AppUser"] = relationship(back_populates="groups")
    position_assignments: Mapped[list["PositionGroup"]] = relationship(back_populates="group", cascade="all, delete-orphan")


class PositionGroup(Base):
    __tablename__ = "position_groups"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    group_id: Mapped[str] = mapped_column(String, ForeignKey("groups.id"), nullable=False)
    ticker: Mapped[str] = mapped_column(String, nullable=False)

    group: Mapped["Group"] = relationship(back_populates="position_assignments")

    __table_args__ = (UniqueConstraint("group_id", "ticker"),)


class HistoricalSnapshot(Base):
    __tablename__ = "historical_snapshots"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False)
    ticker: Mapped[str] = mapped_column(String, nullable=False)
    date: Mapped[str] = mapped_column(String, nullable=False)  # ISO date "2025-01-15"
    open: Mapped[float | None] = mapped_column(Float, nullable=True)
    high: Mapped[float | None] = mapped_column(Float, nullable=True)
    low: Mapped[float | None] = mapped_column(Float, nullable=True)
    close: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    pe_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_value: Mapped[float | None] = mapped_column(Float, nullable=True)  # position value that day
    unrealized_pnl: Mapped[float | None] = mapped_column(Float, nullable=True)

    __table_args__ = (UniqueConstraint("user_id", "ticker", "date"),)


class AccountActivity(Base):
    __tablename__ = "account_activities"

    id: Mapped[str] = mapped_column(String, primary_key=True)   # SnapTrade activity ID
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    account_name: Mapped[str | None] = mapped_column(String, nullable=True)
    ticker: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    type: Mapped[str | None] = mapped_column(String, nullable=True)   # BUY, SELL, DIVIDEND, …
    units: Mapped[float | None] = mapped_column(Float, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    trade_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# ---------------------------------------------------------------------------
# Proactive cache tables — written by worker.py, read by API routers
# ---------------------------------------------------------------------------

class PositionCache(Base):
    """Live positions per user per account — refreshed by worker every 5/60 min."""
    __tablename__ = "positions_cache"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String, nullable=False)
    account_name: Mapped[str] = mapped_column(String, nullable=False)
    ticker: Mapped[str] = mapped_column(String, nullable=False)
    asset_type: Mapped[str] = mapped_column(String, nullable=False)  # stock/etf/option/crypto/cash
    units: Mapped[float] = mapped_column(Float, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)
    cost_basis: Mapped[float] = mapped_column(Float, nullable=False)
    market_value: Mapped[float] = mapped_column(Float, nullable=False)
    unrealized_pnl: Mapped[float] = mapped_column(Float, nullable=False)
    unrealized_pnl_pct: Mapped[float] = mapped_column(Float, nullable=False)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    # Option fields
    option_type: Mapped[str | None] = mapped_column(String, nullable=True)
    strike_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    expiry_date: Mapped[str | None] = mapped_column(String, nullable=True)
    days_to_expiry: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (UniqueConstraint("user_id", "account_id", "ticker", "asset_type", "strike_price", "expiry_date"),)


class TickerMarketData(Base):
    """Polygon OHLCV-derived metrics — shared across all users, refreshed daily."""
    __tablename__ = "ticker_market_data"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    rsi: Mapped[float | None] = mapped_column(Float, nullable=True)
    week_52_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    week_52_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    prev_close: Mapped[float | None] = mapped_column(Float, nullable=True)
    day_change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Live price from yfinance (single source) — authoritative for display & market value,
    # overriding the per-account broker price which can be stale for a given account.
    market_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    one_week_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    one_month_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    one_year_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TickerDetails(Base):
    """Polygon reference data — shared across all users, refreshed daily."""
    __tablename__ = "ticker_details"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    sector: Mapped[str | None] = mapped_column(String, nullable=True)
    industry: Mapped[str | None] = mapped_column(String, nullable=True)
    market_cap: Mapped[float | None] = mapped_column(Float, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TickerFundamentals(Base):
    """SimFin/FMP/yfinance fundamentals + forward consensus — shared across all users, refreshed daily."""
    __tablename__ = "ticker_fundamentals"

    ticker: Mapped[str] = mapped_column(String, primary_key=True)
    pe_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    ps_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    revenue_growth: Mapped[float | None] = mapped_column(Float, nullable=True)
    forward_pe: Mapped[float | None] = mapped_column(Float, nullable=True)
    forward_rev_growth: Mapped[float | None] = mapped_column(Float, nullable=True)
    eps_rev_30d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ValuationHistory(Base):
    """Daily P/E, P/S, and forward P/E time series."""
    __tablename__ = "valuation_history"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    ticker: Mapped[str] = mapped_column(String, nullable=False, index=True)
    date: Mapped[str] = mapped_column(String, nullable=False)   # "2025-01-15"
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    pe: Mapped[float | None] = mapped_column(Float, nullable=True)
    ps: Mapped[float | None] = mapped_column(Float, nullable=True)
    forward_pe: Mapped[float | None] = mapped_column(Float, nullable=True)
    ttm_revenue: Mapped[float | None] = mapped_column(Float, nullable=True)
    ttm_ni: Mapped[float | None] = mapped_column(Float, nullable=True)

    __table_args__ = (UniqueConstraint("ticker", "date"),)


class WorkerJob(Base):
    """
    Job queue for the background worker.
    Priority 1 = urgent (user-triggered), 2 = normal, 3 = low.
    """
    __tablename__ = "worker_jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str | None] = mapped_column(String, ForeignKey("app_users.id"), nullable=True, index=True)
    job_type: Mapped[str] = mapped_column(String, nullable=False)  # positions|market_data|fundamentals|activities
    target: Mapped[str | None] = mapped_column(String, nullable=True)  # account_id or ticker
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=2, index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


# ---------------------------------------------------------------------------
# Central Trading Desk tables — safety settings, dry-run orders, audit log
# ---------------------------------------------------------------------------

class TradingSettings(Base):
    """Per-user trading guardrails — Dry-Run Mode enabled by default."""
    __tablename__ = "trading_settings"

    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), primary_key=True)
    dry_run_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_order_notional: Mapped[float] = mapped_column(Float, nullable=False, default=10000.0)
    require_confirmation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allow_extended_hours: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class DryRunOrder(Base):
    """Simulated equity orders for testing Place -> Replace -> Cancel safely."""
    __tablename__ = "dry_run_orders"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False, index=True)
    account_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    account_name: Mapped[str] = mapped_column(String, nullable=False)
    broker_name: Mapped[str] = mapped_column(String, nullable=False)
    ticker: Mapped[str] = mapped_column(String, nullable=False)
    side: Mapped[str] = mapped_column(String, nullable=False)        # BUY | SELL
    order_type: Mapped[str] = mapped_column(String, nullable=False)  # market | limit | stop | stop_limit
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    time_in_force: Mapped[str] = mapped_column(String, nullable=False, default="day")  # day | gtc
    extended_hours: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    state: Mapped[str] = mapped_column(String, nullable=False, default="working")  # working | filled | canceled
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class OrderAuditLog(Base):
    """Immutable audit log of all dry-run and live order events."""
    __tablename__ = "order_audit_log"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    action: Mapped[str] = mapped_column(String, nullable=False)      # PLACE | REPLACE | CANCEL | REJECTED
    broker_name: Mapped[str] = mapped_column(String, nullable=False)
    account_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    account_name: Mapped[str] = mapped_column(String, nullable=False)
    symbol: Mapped[str | None] = mapped_column(String, nullable=True)
    side: Mapped[str | None] = mapped_column(String, nullable=True)
    order_type: Mapped[str | None] = mapped_column(String, nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    limit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    time_in_force: Mapped[str | None] = mapped_column(String, nullable=True)
    estimated_notional: Mapped[float | None] = mapped_column(Float, nullable=True)
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    broker_order_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)


class SoftwareRecurringSchedule(Base):
    """Software-managed recurring buy schedules (used for Schwab accounts)."""
    __tablename__ = "recurring_schedules"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("app_users.id"), nullable=False, index=True)
    broker_name: Mapped[str] = mapped_column(String, nullable=False, default="Schwab")
    account_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    account_name: Mapped[str] = mapped_column(String, nullable=False)
    ticker: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False, default="active")  # active | paused | canceled
    frequency: Mapped[str] = mapped_column(String, nullable=False, default="daily")  # daily | weekly | biweekly | monthly
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    source_of_funds: Mapped[str] = mapped_column(String, nullable=False, default="buying_power")
    start_date: Mapped[str] = mapped_column(String, nullable=False)                # YYYY-MM-DD
    next_investment_date: Mapped[str | None] = mapped_column(String, nullable=True, index=True)  # YYYY-MM-DD
    last_executed_date: Mapped[str | None] = mapped_column(String, nullable=True)  # YYYY-MM-DD (ET)
    last_order_id: Mapped[str | None] = mapped_column(String, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    carryover_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_invested: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_purchased_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    paused_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

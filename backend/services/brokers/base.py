"""
Abstract BrokerProvider interface and shared normalization helpers.

Every broker provider (Robinhood direct, Schwab direct, SnapTrade) implements
this contract so worker.py, routers, and trading_service remain broker-agnostic.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Any

from models.orm_models import AppUser
from models.schemas import WorkingOrder


def parse_occ_symbol(occ: str) -> tuple[str | None, str | None, float | None]:
    """
    Parse an OCC option symbol like 'AAPL  250117C00200000' or 'AAPL250117C00200000'
    into (expiry_iso 'YYYY-MM-DD', option_type 'CALL'|'PUT', strike_float).
    """
    if not occ:
        return None, None, None
    cleaned = occ.strip()
    m = re.search(r"(\d{6})([CPcp])(\d{8})$", cleaned)
    if not m:
        return None, None, None
    yymmdd, cp, strike_raw = m.groups()
    try:
        expiry = datetime.strptime(yymmdd, "%y%m%d").strftime("%Y-%m-%d")
        option_type = "CALL" if cp.upper() == "C" else "PUT"
        strike = int(strike_raw) / 1000.0
        return expiry, option_type, strike
    except ValueError:
        return None, None, None


class BrokerProvider(ABC):
    provider_id: str = "base"
    display_name: str = "Broker"

    @abstractmethod
    def get_auth_status(self, user: AppUser | None = None) -> dict[str, Any]:
        """Return connection & authentication metadata for Settings / Trading Desk."""

    @abstractmethod
    def get_accounts(self, user: AppUser) -> list[dict[str, Any]]:
        """
        Return normalized accounts:
        [{id, name, number, institution_name, broker_name, total_value,
          cash_value, authorization_id, connection_type, tradable, disabled, provider}]
        """

    @abstractmethod
    def owns_account(self, user: AppUser, account_id: str) -> bool:
        """Return True if this provider manages the given account_id."""

    @abstractmethod
    def get_positions(self, user: AppUser, account_id: str) -> list[dict[str, Any]]:
        """
        Return normalized position dicts (excluding CASH row):
        [{ticker, description, asset_type, units, price, cost_basis, market_value,
          unrealized_pnl, unrealized_pnl_pct, account_id, account_name,
          option_type, strike_price, expiry_date, days_to_expiry}]
        """

    @abstractmethod
    def get_cash_balance(self, user: AppUser, account_id: str) -> float:
        """Return USD cash balance for account_id."""

    @abstractmethod
    def get_activities(
        self,
        user: AppUser,
        account_id: str,
        start_date: date | None = None,
    ) -> list[dict[str, Any]]:
        """
        Return normalized activity rows:
        [{id, ticker, type, units, price, amount, fee, trade_date, description}]
        """

    @abstractmethod
    def get_quote(
        self, user: AppUser, symbol: str, account_id: str | None = None
    ) -> dict[str, Any] | None:
        """Return {symbol, last_price, bid, ask, previous_close, change, change_pct, source} or None."""

    @abstractmethod
    def get_open_orders(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
    ) -> list[WorkingOrder]:
        """Return currently working/open orders for account_id."""

    @abstractmethod
    def place_equity_order(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        time_in_force: str = "day",
        limit_price: float | None = None,
        stop_price: float | None = None,
        extended_hours: bool = False,
        estimated_notional: float | None = None,
    ) -> tuple[WorkingOrder, Any]:
        """Execute a live equity order. Returns (WorkingOrder, raw_response)."""

    @abstractmethod
    def cancel_order(self, user: AppUser, account_id: str, order_id: str) -> Any:
        """Cancel an open order. Returns raw response."""

    @abstractmethod
    def replace_equity_order(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
        order_id: str,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        time_in_force: str = "day",
        limit_price: float | None = None,
        stop_price: float | None = None,
        extended_hours: bool = False,
        estimated_notional: float | None = None,
    ) -> tuple[WorkingOrder, Any]:
        """Replace an open equity order. Returns (WorkingOrder, raw_response)."""

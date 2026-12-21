"""
BrokerManager — coordinates pluggable BrokerProvider instances
(RobinhoodDirectProvider, SchwabDirectProvider, SnapTradeProvider).

Configured via settings.BROKER_PROVIDERS (comma-separated, e.g.
"robinhood,schwab", "snaptrade", "schwab", or "snaptrade,schwab").
"""
from __future__ import annotations

from datetime import date
from typing import Any

from config import settings
from models.orm_models import AppUser
from models.schemas import WorkingOrder
from services.brokers.base import BrokerProvider
from services.brokers.robinhood_provider import RobinhoodDirectProvider
from services.brokers.schwab_provider import SchwabDirectProvider
from services.brokers.snaptrade_provider import SnapTradeProvider


class BrokerManager:
    def __init__(self) -> None:
        self.robinhood = RobinhoodDirectProvider(cred_path=settings.BROKER_CREDENTIALS_PATH)
        self.schwab = SchwabDirectProvider(
            secrets_path=settings.BROKER_CREDENTIALS_PATH,
            tokens_path=settings.SCHWAB_TOKENS_PATH,
        )
        self.snaptrade = SnapTradeProvider()
        self._all_providers: dict[str, BrokerProvider] = {
            "robinhood": self.robinhood,
            "schwab": self.schwab,
            "snaptrade": self.snaptrade,
        }

    def active_provider_ids(self) -> list[str]:
        raw = settings.BROKER_PROVIDERS or "robinhood,schwab"
        ids = [p.strip().lower() for p in raw.split(",") if p.strip()]
        valid = [p for p in ids if p in self._all_providers]
        return valid or ["robinhood", "schwab"]

    def active_providers(self) -> list[BrokerProvider]:
        return [self._all_providers[pid] for pid in self.active_provider_ids()]

    def get_provider_for_account(self, user: AppUser, account_id: str) -> BrokerProvider:
        # Check explicit prefix / ownership across active providers first
        for provider in self.active_providers():
            if provider.owns_account(user, account_id):
                return provider
        # Fallback across all providers (e.g. if viewing an older cached account)
        for provider in self._all_providers.values():
            if provider.owns_account(user, account_id):
                return provider
        raise ValueError(f"No broker provider owns account '{account_id}'.")

    def get_status(self, user: AppUser | None = None) -> dict[str, Any]:
        active_ids = self.active_provider_ids()
        providers_status = {}
        for pid, provider in self._all_providers.items():
            st = provider.get_auth_status(user)
            st["enabled"] = pid in active_ids
            providers_status[pid] = st
        return {
            "active_providers": active_ids,
            "providers": providers_status,
        }

    def get_accounts(self, user: AppUser) -> list[dict[str, Any]]:
        """Aggregate accounts from all active providers, isolating individual provider failures."""
        accounts: list[dict[str, Any]] = []
        for provider in self.active_providers():
            try:
                accounts.extend(provider.get_accounts(user))
            except Exception as e:
                print(f"[brokers] {provider.provider_id} get_accounts error: {e}")
        return accounts

    def get_positions(self, user: AppUser, account_id: str) -> list[dict[str, Any]]:
        provider = self.get_provider_for_account(user, account_id)
        return provider.get_positions(user, account_id)

    def get_cash_balance(self, user: AppUser, account_id: str) -> float:
        provider = self.get_provider_for_account(user, account_id)
        return provider.get_cash_balance(user, account_id)

    def get_activities(
        self,
        user: AppUser,
        account_id: str,
        start_date: date | None = None,
    ) -> list[dict[str, Any]]:
        provider = self.get_provider_for_account(user, account_id)
        return provider.get_activities(user, account_id, start_date=start_date)

    def get_quote(
        self, user: AppUser, symbol: str, account_id: str | None = None
    ) -> dict[str, Any] | None:
        """Prioritized quote: Schwab real-time -> Robinhood -> SnapTrade."""
        order = ["schwab", "robinhood", "snaptrade"]
        active = set(self.active_provider_ids())
        for pid in order:
            if pid not in active:
                continue
            provider = self._all_providers[pid]
            try:
                q = provider.get_quote(user, symbol, account_id=account_id)
                if q and q.get("last_price", 0) > 0:
                    return q
            except Exception:
                continue
        return None

    def get_open_orders(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
    ) -> list[WorkingOrder]:
        provider = self.get_provider_for_account(user, account_id)
        return provider.get_open_orders(user, account_id, account_name, broker_name)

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
        provider = self.get_provider_for_account(user, account_id)
        return provider.place_equity_order(
            user=user,
            account_id=account_id,
            account_name=account_name,
            broker_name=broker_name,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            time_in_force=time_in_force,
            limit_price=limit_price,
            stop_price=stop_price,
            extended_hours=extended_hours,
            estimated_notional=estimated_notional,
        )

    def cancel_order(self, user: AppUser, account_id: str, order_id: str) -> Any:
        provider = self.get_provider_for_account(user, account_id)
        return provider.cancel_order(user, account_id, order_id)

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
        provider = self.get_provider_for_account(user, account_id)
        return provider.replace_equity_order(
            user=user,
            account_id=account_id,
            account_name=account_name,
            broker_name=broker_name,
            order_id=order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            time_in_force=time_in_force,
            limit_price=limit_price,
            stop_price=stop_price,
            extended_hours=extended_hours,
            estimated_notional=estimated_notional,
        )

    # --- Recurring Investment Schedules (Robinhood direct) ---

    def get_recurring_schedules(self, account_id: str | None = None) -> list[dict[str, Any]]:
        if "robinhood" not in self.active_provider_ids():
            return []
        if not self.robinhood._ensure_authenticated():
            return []
        return self.robinhood.get_recurring_schedules(account_id=account_id)

    def create_recurring_schedule(
        self,
        account_id: str,
        symbol: str,
        amount: float,
        frequency: str,
        start_date: str | None = None,
        source_of_funds: str = "buying_power",
    ) -> tuple[dict[str, Any], Any]:
        return self.robinhood.create_recurring_schedule(
            account_id=account_id,
            symbol=symbol,
            amount=amount,
            frequency=frequency,
            start_date=start_date,
            source_of_funds=source_of_funds,
        )

    def update_recurring_schedule(
        self,
        schedule_id: str,
        state: str | None = None,
        amount: float | None = None,
        frequency: str | None = None,
    ) -> tuple[dict[str, Any], Any]:
        return self.robinhood.update_recurring_schedule(
            schedule_id=schedule_id,
            state=state,
            amount=amount,
            frequency=frequency,
        )

    def delete_recurring_schedule(self, schedule_id: str) -> Any:
        return self.robinhood.delete_recurring_schedule(schedule_id=schedule_id)


broker_manager = BrokerManager()

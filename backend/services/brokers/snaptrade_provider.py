"""
SnapTrade BrokerProvider — wraps services/snaptrade_service.py so SnapTrade
can be enabled or swapped alongside direct Robinhood / Schwab providers.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from models.orm_models import AppUser
from models.schemas import WorkingOrder
from services.auth_service import decrypt_secret
from services.brokers.base import BrokerProvider
from services.snaptrade_service import snaptrade


def _parse_amount(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, dict):
        return float(val.get("amount", 0) or 0)
    return float(val or 0)


def _normalize_snaptrade_state(raw_status: str | None) -> str:
    status = (raw_status or "").upper()
    if status in (
        "OPEN",
        "PENDING",
        "ACCEPTED",
        "QUEUED",
        "WORKING",
        "NEW",
        "PARTIALLY_EXECUTED",
        "PARTIAL",
        "PENDING_ACTIVATION",
        "PENDING_REPLACE",
    ):
        return "working"
    if status in ("EXECUTED", "FILLED"):
        return "filled"
    if status in ("CANCELED", "CANCELLED", "EXPIRED", "REPLACED", "CANCEL_PENDING"):
        return "canceled"
    if status in ("REJECTED", "FAILED"):
        return "rejected"
    return status.lower() or "unknown"


class SnapTradeProvider(BrokerProvider):
    provider_id = "snaptrade"
    display_name = "SnapTrade"

    def _secret(self, user: AppUser) -> str:
        return decrypt_secret(user.snaptrade_user_secret)

    def get_auth_status(self, user: AppUser | None = None) -> dict[str, Any]:
        if not user:
            return {
                "provider": self.provider_id,
                "display_name": self.display_name,
                "configured": True,
                "authenticated": False,
                "tradable": False,
                "account_count": 0,
                "accounts": [],
                "api_type": "SnapTrade Aggregator API",
            }
        try:
            auths = snaptrade.list_authorizations(user.snaptrade_user_id, self._secret(user))
            active = [a for a in auths if not a.get("disabled")]
            tradable = any(
                (a.get("type") or "").lower() == "trade" and not a.get("disabled")
                for a in auths
            )
            return {
                "provider": self.provider_id,
                "display_name": self.display_name,
                "configured": True,
                "authenticated": len(active) > 0,
                "tradable": tradable,
                "account_count": len(active),
                "accounts": [
                    f"{(a.get('brokerage') or {}).get('name', 'Broker')} ({a.get('type', 'read')})"
                    for a in auths
                ],
                "last_error": None if active else "All SnapTrade authorizations are disabled/expired",
                "api_type": "SnapTrade Aggregator API",
            }
        except Exception as e:
            return {
                "provider": self.provider_id,
                "display_name": self.display_name,
                "configured": True,
                "authenticated": False,
                "tradable": False,
                "account_count": 0,
                "accounts": [],
                "last_error": str(e),
                "api_type": "SnapTrade Aggregator API",
            }

    def get_accounts(self, user: AppUser) -> list[dict[str, Any]]:
        raw_accounts = snaptrade.get_accounts(user.snaptrade_user_id, self._secret(user))
        result: list[dict[str, Any]] = []
        for acct in raw_accounts:
            balance = acct.get("balance") or {}
            result.append(
                {
                    "id": acct["id"],
                    "name": acct.get("name", "Account"),
                    "number": acct.get("number", ""),
                    "institution_name": acct.get("institutionName") or acct.get("institution_name", ""),
                    "broker_name": acct.get("broker_name", "Broker"),
                    "total_value": _parse_amount(balance.get("total")),
                    "cash_value": _parse_amount(balance.get("cash")),
                    "authorization_id": acct.get("authorization_id", ""),
                    "connection_type": acct.get("connection_type", "read"),
                    "tradable": bool(acct.get("tradable", False)),
                    "disabled": bool(acct.get("disabled", False)),
                    "provider": self.provider_id,
                }
            )
        return result

    def owns_account(self, user: AppUser, account_id: str) -> bool:
        # SnapTrade uses UUID account IDs (not prefixed RH_ or SCHWAB_)
        if account_id.startswith(("RH_", "SCHWAB_")):
            return False
        return True

    def get_positions(self, user: AppUser, account_id: str) -> list[dict[str, Any]]:
        raw_positions = snaptrade.get_positions(user.snaptrade_user_id, self._secret(user), account_id)
        positions: list[dict[str, Any]] = []
        for raw in raw_positions:
            inst = raw.get("instrument") or {}
            kind = inst.get("kind", "stock")
            if kind == "option":
                underlying = inst.get("underlying") or {}
                ticker = underlying.get("symbol") or underlying.get("raw_symbol") or inst.get("symbol", "")
            else:
                ticker = inst.get("symbol") or inst.get("raw_symbol", "")
            if not ticker:
                continue

            units = float(raw.get("units") or 0)
            price = float(raw.get("price") or 0)
            cost_basis = float(raw.get("cost_basis") or 0)
            market_value = units * price

            if cost_basis and kind != "option":
                unrealized_pnl = (price - cost_basis) * units
                unrealized_pnl_pct = round((price - cost_basis) / cost_basis * 100, 2)
            else:
                unrealized_pnl = 0.0
                unrealized_pnl_pct = 0.0

            option_type = strike = expiry = dte = None
            if kind == "option":
                option_type = inst.get("option_type")
                s = inst.get("strike_price")
                strike = float(s) if s else None
                expiry = inst.get("expiration_date")
                if expiry:
                    try:
                        dte = (datetime.fromisoformat(expiry.split("T")[0]) - datetime.now()).days
                    except Exception:
                        pass

            positions.append(
                {
                    "ticker": ticker.upper(),
                    "description": inst.get("description") or ticker.upper(),
                    "asset_type": kind,
                    "units": units,
                    "price": price,
                    "cost_basis": cost_basis,
                    "market_value": round(market_value, 4),
                    "unrealized_pnl": round(unrealized_pnl, 2),
                    "unrealized_pnl_pct": unrealized_pnl_pct,
                    "account_id": account_id,
                    "account_name": account_id,
                    "option_type": option_type,
                    "strike_price": strike,
                    "expiry_date": expiry,
                    "days_to_expiry": dte,
                }
            )
        return positions

    def get_cash_balance(self, user: AppUser, account_id: str) -> float:
        return snaptrade.get_cash_balance(user.snaptrade_user_id, self._secret(user), account_id)

    def get_activities(
        self,
        user: AppUser,
        account_id: str,
        start_date: date | None = None,
    ) -> list[dict[str, Any]]:
        raw_acts = snaptrade.get_account_activities(
            user.snaptrade_user_id, self._secret(user), account_id, start_date=start_date
        )
        normalized: list[dict[str, Any]] = []
        for raw in raw_acts:
            act_id = raw.get("id")
            if not act_id:
                continue
            sym = raw.get("symbol") or {}
            ticker = None
            if isinstance(sym, dict):
                ticker = (sym.get("symbol") or sym.get("raw_symbol") or "").upper() or None
            trade_date = None
            if raw.get("trade_date"):
                try:
                    trade_date = datetime.fromisoformat(str(raw["trade_date"]).replace("Z", "+00:00"))
                except Exception:
                    pass
            normalized.append(
                {
                    "id": str(act_id),
                    "ticker": ticker,
                    "type": raw.get("type"),
                    "units": float(raw["units"]) if raw.get("units") is not None else None,
                    "price": float(raw["price"]) if raw.get("price") is not None else None,
                    "amount": float(raw["amount"]) if raw.get("amount") is not None else None,
                    "fee": float(raw["fee"]) if raw.get("fee") is not None else None,
                    "trade_date": trade_date,
                    "description": raw.get("description"),
                }
            )
        return normalized

    def get_quote(
        self, user: AppUser, symbol: str, account_id: str | None = None
    ) -> dict[str, Any] | None:
        if not account_id:
            return None
        return snaptrade.get_quote(user.snaptrade_user_id, self._secret(user), account_id, symbol)

    def get_open_orders(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
    ) -> list[WorkingOrder]:
        raw_orders = snaptrade.get_orders(user.snaptrade_user_id, self._secret(user), account_id, state="open")
        out: list[WorkingOrder] = []
        for raw in raw_orders:
            if not isinstance(raw, dict):
                continue
            order_id = str(raw.get("brokerage_order_id") or raw.get("id") or "")
            univ = raw.get("universal_symbol") or {}
            ticker = (univ.get("raw_symbol") or univ.get("symbol") or raw.get("symbol") or "N/A").upper()
            action = (raw.get("action") or "BUY").upper()
            raw_type = (raw.get("order_type") or "Market").lower().replace(" ", "")
            type_map = {"market": "market", "limit": "limit", "stop": "stop", "stoplimit": "stop_limit"}
            order_type = type_map.get(raw_type, raw_type)
            qty = float(raw.get("total_quantity") or raw.get("open_quantity") or 0.0)
            filled_qty = float(raw.get("filled_quantity") or 0.0)
            limit_price = float(raw["limit_price"]) if raw.get("limit_price") is not None else None
            stop_price = float(raw["stop_price"]) if raw.get("stop_price") is not None else None
            avg_price = float(raw.get("execution_price") or 0.0)
            raw_status = str(raw.get("status") or "")
            state = _normalize_snaptrade_state(raw_status)
            if state != "working":
                continue
            tif = (raw.get("time_in_force") or "Day").lower()
            ref_price = avg_price or limit_price or stop_price or 0.0
            out.append(
                WorkingOrder(
                    id=order_id,
                    order_id=order_id,
                    broker_name=broker_name,
                    account_id=account_id,
                    account_name=account_name,
                    ticker=ticker,
                    asset_type="option" if raw.get("option_symbol") else "stock",
                    side=action,
                    order_type=order_type,
                    quantity=qty,
                    filled_quantity=filled_qty,
                    limit_price=limit_price,
                    stop_price=stop_price,
                    average_price=avg_price,
                    net_amount=round(ref_price * (filled_qty if filled_qty > 0 else qty), 2),
                    time_in_force="gtc" if "gtc" in tif else "day",
                    extended_hours=False,
                    state=state,
                    raw_state=raw_status,
                    dry_run=False,
                    created_at=raw.get("time_placed"),
                    updated_at=raw.get("time_updated") or raw.get("time_placed"),
                    cancelable=True,
                    replaceable=not raw.get("option_symbol"),
                )
            )
        return out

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
        raw = snaptrade.place_equity_order(
            user_id=user.snaptrade_user_id,
            user_secret=self._secret(user),
            account_id=account_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            time_in_force=time_in_force,
            limit_price=limit_price,
            stop_price=stop_price,
            extended_hours=extended_hours,
        )
        broker_order_id = str(raw.get("brokerage_order_id") or raw.get("id") or "")
        now_iso = datetime.now(timezone.utc).isoformat()
        order_out = WorkingOrder(
            id=broker_order_id or f"LIVE-{uuid.uuid4().hex[:8]}",
            order_id=broker_order_id,
            broker_name=broker_name,
            account_id=account_id,
            account_name=account_name,
            ticker=symbol.upper(),
            asset_type="stock",
            side=side.upper(),
            order_type=order_type.lower(),
            quantity=quantity,
            filled_quantity=float(raw.get("filled_quantity") or 0.0),
            limit_price=limit_price,
            stop_price=stop_price,
            average_price=float(raw.get("execution_price") or 0.0),
            net_amount=estimated_notional,
            time_in_force=time_in_force.lower(),
            extended_hours=extended_hours,
            state=_normalize_snaptrade_state(raw.get("status") or "PENDING"),
            raw_state=str(raw.get("status") or "SUBMITTED"),
            dry_run=False,
            created_at=raw.get("time_placed") or now_iso,
            updated_at=now_iso,
            cancelable=True,
            replaceable=True,
        )
        return order_out, raw

    def cancel_order(self, user: AppUser, account_id: str, order_id: str) -> Any:
        return snaptrade.cancel_order(
            user_id=user.snaptrade_user_id,
            user_secret=self._secret(user),
            account_id=account_id,
            brokerage_order_id=order_id,
        )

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
        raw = snaptrade.replace_equity_order(
            user_id=user.snaptrade_user_id,
            user_secret=self._secret(user),
            account_id=account_id,
            brokerage_order_id=order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            time_in_force=time_in_force,
            limit_price=limit_price,
            stop_price=stop_price,
        )
        new_id = str(raw.get("brokerage_order_id") or raw.get("id") or order_id)
        now_iso = datetime.now(timezone.utc).isoformat()
        order_out = WorkingOrder(
            id=new_id,
            order_id=new_id,
            broker_name=broker_name,
            account_id=account_id,
            account_name=account_name,
            ticker=symbol.upper(),
            asset_type="stock",
            side=side.upper(),
            order_type=order_type.lower(),
            quantity=quantity,
            limit_price=limit_price,
            stop_price=stop_price,
            net_amount=estimated_notional,
            time_in_force=time_in_force.lower(),
            extended_hours=extended_hours,
            state=_normalize_snaptrade_state(raw.get("status") or "PENDING"),
            raw_state=str(raw.get("status") or "REPLACED"),
            dry_run=False,
            created_at=now_iso,
            updated_at=now_iso,
            cancelable=True,
            replaceable=True,
        )
        return order_out, raw

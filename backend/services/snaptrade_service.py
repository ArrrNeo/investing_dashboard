import urllib3
from snaptrade_client import SnapTrade
from config import settings


class SnapTradeService:
    def __init__(self):
        self.client = SnapTrade(
            client_id=settings.CLIENT_ID,
            consumer_key=settings.CONSUMER_KEY,
        )
        # Patch the rest client so requests never hang indefinitely.
        # The SDK passes timeout=None by default, which urllib3 treats as "no timeout".
        # We intercept the request method and substitute a real timeout when None is given.
        _default_timeout = urllib3.Timeout(connect=8, read=12)
        _no_retry = urllib3.Retry(total=0, raise_on_status=False)
        rc = self.client.account_information.api_client.rest_client
        # Disable retries so a single timeout fails fast instead of retrying 3x
        rc.pool_manager.connection_pool_kw["retries"] = _no_retry
        _orig_request = rc.request

        def _request_with_timeout(method, url, *args, timeout=None, **kwargs):
            return _orig_request(method, url, *args, timeout=timeout or _default_timeout, **kwargs)

        rc.request = _request_with_timeout

    # --- User management ---

    def register_user(self, user_id: str) -> str:
        """Register a new SnapTrade user. Returns user_secret."""
        resp = self.client.authentication.register_snap_trade_user(user_id=user_id)
        return resp.body.get("userSecret", "")

    def delete_user(self, user_id: str) -> None:
        self.client.authentication.delete_snap_trade_user(user_id=user_id)

    # --- Broker connections ---

    def get_broker_auth_url(
        self,
        user_id: str,
        user_secret: str,
        broker: str,
        connection_type: str = "read",
        reconnect: str | None = None,
    ) -> dict:
        """Returns {'redirectURI': ..., 'sessionId': ...}."""
        kwargs = {
            "user_id": user_id,
            "user_secret": user_secret,
            "broker": broker,
            "connection_type": connection_type if connection_type in ("read", "trade") else "read",
        }
        if reconnect:
            kwargs["reconnect"] = reconnect
        resp = self.client.authentication.login_snap_trade_user(**kwargs)
        return resp.body

    def list_authorizations(self, user_id: str, user_secret: str) -> list[dict]:
        resp = self.client.connections.list_brokerage_authorizations(
            user_id=user_id, user_secret=user_secret
        )
        return resp.body or []

    def delete_authorization(self, user_id: str, user_secret: str, authorization_id: str) -> None:
        self.client.connections.remove_brokerage_authorization(
            user_id=user_id,
            user_secret=user_secret,
            authorization_id=authorization_id,
        )

    # --- Accounts ---

    def get_accounts(self, user_id: str, user_secret: str) -> list[dict]:
        """Returns all accounts across all broker authorizations, each augmented
        with broker_name, authorization_id, connection_type, disabled, and tradable."""
        authorizations = self.list_authorizations(user_id, user_secret)
        accounts = []
        for auth in authorizations:
            auth_id = auth["id"]
            brokerage = auth.get("brokerage") or {}
            broker_name = (
                brokerage.get("name")
                or auth.get("brokerageName", "Unknown")
            )
            conn_type = (auth.get("type") or "read").lower()
            disabled = bool(auth.get("disabled", False))
            allows_trading = bool(brokerage.get("allows_trading", False))
            tradable = conn_type == "trade" and not disabled
            try:
                resp = self.client.connections.list_brokerage_authorization_accounts(
                    user_id=user_id,
                    user_secret=user_secret,
                    authorization_id=auth_id,
                )
            except Exception:
                continue
            for acct in (resp.body or []):
                acct["broker_name"] = broker_name
                acct["authorization_id"] = auth_id
                acct["connection_type"] = conn_type
                acct["disabled"] = disabled
                acct["allows_trading"] = allows_trading
                acct["tradable"] = tradable
                accounts.append(acct)
        return accounts

    # --- Positions ---

    def get_positions(self, user_id: str, user_secret: str, account_id: str) -> list[dict]:
        resp = self.client.account_information.get_all_account_positions(
            user_id=user_id,
            user_secret=user_secret,
            account_id=account_id,
        )
        body = resp.body or {}
        if isinstance(body, dict):
            return body.get("results", [])
        return body

    # --- Orders ---

    def get_account_activities(self, user_id: str, user_secret: str, account_id: str,
                               start_date=None, limit: int = 1000) -> list[dict]:
        """Fetch full account activity history with pagination (BUY/SELL/DIVIDEND etc.)."""
        from datetime import date as _date
        if start_date is None:
            start_date = _date(2020, 1, 1)
        all_acts = []
        offset = 0
        while True:
            resp = self.client.account_information.get_account_activities(
                user_id=user_id, user_secret=user_secret,
                account_id=account_id,
                start_date=start_date,
                limit=limit,
                offset=offset,
            )
            body = resp.body or {}
            page = body.get("data", []) if isinstance(body, dict) else body
            all_acts.extend(page)
            pagination = body.get("pagination", {}) if isinstance(body, dict) else {}
            total = pagination.get("total", len(all_acts))
            if len(all_acts) >= total or len(page) < limit:
                break
            offset += limit
        return all_acts

    def get_cash_balance(self, user_id: str, user_secret: str, account_id: str) -> float:
        """Return USD cash balance for an account. Returns 0.0 on error."""
        try:
            resp = self.client.account_information.get_user_account_balance(
                user_id=user_id, user_secret=user_secret, account_id=account_id
            )
            for entry in (resp.body or []):
                if entry.get("currency", {}).get("code") == "USD":
                    return float(entry.get("cash") or 0.0)
        except Exception:
            pass
        return 0.0

    def get_orders(self, user_id: str, user_secret: str, account_id: str, state: str = "all") -> list[dict]:
        resp = self.client.account_information.get_user_account_orders(
            user_id=user_id,
            user_secret=user_secret,
            account_id=account_id,
            state=state,
        )
        body = resp.body or []
        return body if isinstance(body, list) else body.get("results", [])

    # --- Trading & Real-Time Quotes ---

    def get_quote(self, user_id: str, user_secret: str, account_id: str, symbol: str) -> dict | None:
        """Fetch live bid/ask/last quote via SnapTrade for a ticker symbol."""
        try:
            resp = self.client.trading.get_user_account_quotes(
                user_id=user_id,
                user_secret=user_secret,
                account_id=account_id,
                symbols=symbol.upper(),
                use_ticker=True,
            )
            body = resp.body or []
            entries = body if isinstance(body, list) else [body]
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                last = entry.get("last_trade_price") or entry.get("price")
                bid = entry.get("bid_price")
                ask = entry.get("ask_price")
                if last is not None or bid is not None or ask is not None:
                    return {
                        "symbol": symbol.upper(),
                        "last_price": float(last if last is not None else (bid or ask or 0.0)),
                        "bid": float(bid) if bid is not None else None,
                        "ask": float(ask) if ask is not None else None,
                        "source": "snaptrade",
                    }
        except Exception:
            return None
        return None

    def _resolve_universal_symbol_id(
        self, user_id: str, user_secret: str, account_id: str, symbol: str
    ) -> str | None:
        """Resolve a ticker symbol to SnapTrade's universal_symbol_id for an account."""
        try:
            resp = self.client.reference_data.symbol_search_user_account(
                user_id=user_id,
                user_secret=user_secret,
                account_id=account_id,
                substring=symbol.upper(),
            )
            matches = resp.body or []
            sym_upper = symbol.upper()
            for item in matches:
                if not isinstance(item, dict):
                    continue
                raw_sym = (item.get("raw_symbol") or item.get("symbol") or "").upper()
                if raw_sym == sym_upper and item.get("id"):
                    return str(item["id"])
            if matches and isinstance(matches[0], dict) and matches[0].get("id"):
                return str(matches[0]["id"])
        except Exception:
            pass
        return None

    def place_equity_order(
        self,
        user_id: str,
        user_secret: str,
        account_id: str,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        time_in_force: str = "day",
        limit_price: float | None = None,
        stop_price: float | None = None,
        extended_hours: bool = False,
    ) -> dict:
        """Place a live equity order via SnapTrade Trading API."""
        order_type_map = {
            "market": "Market",
            "limit": "Limit",
            "stop": "Stop",
            "stop_limit": "StopLimit",
        }
        tif_map = {
            "day": "Day",
            "gtc": "GTC",
        }
        kwargs: dict = {
            "user_id": user_id,
            "user_secret": user_secret,
            "account_id": account_id,
            "action": side.upper(),
            "order_type": order_type_map[order_type.lower()],
            "time_in_force": tif_map.get(time_in_force.lower(), "Day"),
            "units": quantity,
            "trading_session": "EXTENDED" if extended_hours else "REGULAR",
        }
        universal_id = self._resolve_universal_symbol_id(user_id, user_secret, account_id, symbol)
        if universal_id:
            kwargs["universal_symbol_id"] = universal_id
        else:
            kwargs["symbol"] = symbol.upper()

        if order_type.lower() in ("limit", "stop_limit") and limit_price is not None:
            kwargs["price"] = round(float(limit_price), 4)
        if order_type.lower() in ("stop", "stop_limit") and stop_price is not None:
            kwargs["stop"] = round(float(stop_price), 4)

        resp = self.client.trading.place_force_order(**kwargs)
        return resp.body if isinstance(resp.body, dict) else {"raw": resp.body}

    def cancel_order(
        self, user_id: str, user_secret: str, account_id: str, brokerage_order_id: str
    ) -> dict:
        resp = self.client.trading.cancel_order(
            user_id=user_id,
            user_secret=user_secret,
            account_id=account_id,
            brokerage_order_id=brokerage_order_id,
        )
        return resp.body if isinstance(resp.body, dict) else {"raw": resp.body}

    def replace_equity_order(
        self,
        user_id: str,
        user_secret: str,
        account_id: str,
        brokerage_order_id: str,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        time_in_force: str = "day",
        limit_price: float | None = None,
        stop_price: float | None = None,
    ) -> dict:
        order_type_map = {
            "market": "Market",
            "limit": "Limit",
            "stop": "Stop",
            "stop_limit": "StopLimit",
        }
        tif_map = {
            "day": "Day",
            "gtc": "GTC",
        }
        kwargs: dict = {
            "user_id": user_id,
            "user_secret": user_secret,
            "account_id": account_id,
            "brokerage_order_id": brokerage_order_id,
            "symbol": symbol.upper(),
            "action": side.upper(),
            "order_type": order_type_map[order_type.lower()],
            "time_in_force": tif_map.get(time_in_force.lower(), "Day"),
            "units": quantity,
        }
        if order_type.lower() in ("limit", "stop_limit") and limit_price is not None:
            kwargs["price"] = round(float(limit_price), 4)
        if order_type.lower() in ("stop", "stop_limit") and stop_price is not None:
            kwargs["stop"] = round(float(stop_price), 4)

        resp = self.client.trading.replace_order(**kwargs)
        return resp.body if isinstance(resp.body, dict) else {"raw": resp.body}


snaptrade = SnapTradeService()

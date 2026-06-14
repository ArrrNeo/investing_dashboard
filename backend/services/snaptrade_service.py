from snaptrade_client import SnapTrade
from config import settings


class SnapTradeService:
    def __init__(self):
        self.client = SnapTrade(
            client_id=settings.CLIENT_ID,
            consumer_key=settings.CONSUMER_KEY,
        )

    # --- User management ---

    def register_user(self, user_id: str) -> str:
        """Register a new SnapTrade user. Returns user_secret."""
        resp = self.client.authentication.register_snap_trade_user(user_id=user_id)
        return resp.body.get("userSecret", "")

    def delete_user(self, user_id: str) -> None:
        self.client.authentication.delete_snap_trade_user(user_id=user_id)

    # --- Broker connections ---

    def get_broker_auth_url(self, user_id: str, user_secret: str, broker: str) -> dict:
        """Returns {'redirectURI': ..., 'sessionId': ...}."""
        resp = self.client.authentication.login_snap_trade_user(
            user_id=user_id,
            user_secret=user_secret,
            broker=broker,
            connection_type="read",
        )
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
        with broker_name and authorization_id."""
        authorizations = self.list_authorizations(user_id, user_secret)
        accounts = []
        for auth in authorizations:
            auth_id = auth["id"]
            broker_name = (
                auth.get("brokerage", {}).get("name")
                or auth.get("brokerageName", "Unknown")
            )
            resp = self.client.connections.list_brokerage_authorization_accounts(
                user_id=user_id,
                user_secret=user_secret,
                authorization_id=auth_id,
            )
            for acct in (resp.body or []):
                acct["broker_name"] = broker_name
                acct["authorization_id"] = auth_id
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
        # SDK returns {"results": [...], "data_freshness": ...}
        if isinstance(body, dict):
            return body.get("results", [])
        return body  # fallback for any future SDK changes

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


snaptrade = SnapTradeService()

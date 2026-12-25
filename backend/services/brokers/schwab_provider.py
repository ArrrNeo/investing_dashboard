"""
Direct Charles Schwab BrokerProvider — Official Trader API v1 & Market Data API v1.

Implements 3-legged OAuth 2.0 (30-min access token auto-refresh + 7-day refresh
token tracking), dynamic account discovery, equities + options positions,
real-time quotes, recent order activities, and native equity place/cancel/replace.
"""
from __future__ import annotations

import base64
import json
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse

import requests

from models.orm_models import AppUser
from models.schemas import WorkingOrder
from services.brokers.base import BrokerProvider, parse_occ_symbol

SCHWAB_OAUTH_AUTHORIZE_URL = "https://api.schwabapi.com/v1/oauth/authorize"
SCHWAB_OAUTH_TOKEN_URL = "https://api.schwabapi.com/v1/oauth/token"
SCHWAB_TRADER_BASE = "https://api.schwabapi.com/trader/v1"
SCHWAB_MARKETDATA_BASE = "https://api.schwabapi.com/marketdata/v1"

DEFAULT_CALLBACK_URL = "https://127.0.0.1:8000/api/brokers/schwab/callback"
REFRESH_TOKEN_LIFETIME_DAYS = 7


def _normalize_schwab_state(raw_status: str | None) -> str:
    status = (raw_status or "").upper()
    if status in (
        "AWAITING_PARENT_ORDER",
        "AWAITING_CONDITION",
        "AWAITING_STOP_CONDITION",
        "AWAITING_MANUAL_REVIEW",
        "ACCEPTED",
        "PENDING_ACTIVATION",
        "QUEUED",
        "WORKING",
        "PENDING_REPLACE",
        "NEW",
    ):
        return "working"
    if status == "FILLED":
        return "filled"
    if status in ("CANCELED", "CANCELLED", "PENDING_CANCEL", "EXPIRED", "REPLACED"):
        return "canceled"
    if status == "REJECTED":
        return "rejected"
    return status.lower() or "unknown"


class SchwabDirectProvider(BrokerProvider):
    provider_id = "schwab"
    display_name = "Charles Schwab"

    def __init__(self, secrets_path: str, tokens_path: str):
        self.secrets_path = os.path.expanduser(secrets_path)
        self.tokens_path = os.path.expanduser(tokens_path)
        self._last_error: str | None = None
        self._account_directory: dict[str, dict[str, Any]] = {}
        self._account_dir_ts: float = 0.0
        self._lock = threading.RLock()

    # --- Config & Token Storage ---

    def _load_root_file(self) -> dict[str, Any]:
        if not os.path.exists(self.secrets_path):
            return {}
        try:
            with open(self.secrets_path, "r") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _load_secrets(self) -> dict[str, Any]:
        root = self._load_root_file()
        if isinstance(root.get("schwab"), dict):
            return root["schwab"]
        return root

    def save_config(
        self,
        app_key: str | None = None,
        app_secret: str | None = None,
        callback_url: str | None = None,
    ) -> dict[str, Any]:
        root = self._load_root_file()
        existing = root.get("schwab") if isinstance(root.get("schwab"), dict) else root
        updated_schwab = {
            "APP_KEY": app_key.strip() if app_key else existing.get("APP_KEY", ""),
            "APP_SECRET": app_secret.strip() if app_secret else existing.get("APP_SECRET", ""),
            "CALLBACK_URL": (callback_url or existing.get("CALLBACK_URL") or DEFAULT_CALLBACK_URL).strip(),
        }
        # Preserve other broker sections (e.g. "robinhood") in unified ~/.broker_credentials.json
        if "robinhood" in root or "schwab" in root or not root:
            root["schwab"] = updated_schwab
            to_write = root
        else:
            to_write = updated_schwab
        os.makedirs(os.path.dirname(os.path.abspath(self.secrets_path)), exist_ok=True)
        with open(self.secrets_path, "w") as f:
            json.dump(to_write, f, indent=2)
        try:
            os.chmod(self.secrets_path, 0o600)
        except OSError:
            pass
        return self.get_auth_status()

    def _load_tokens(self) -> dict[str, Any]:
        if not os.path.exists(self.tokens_path):
            return {}
        try:
            with open(self.tokens_path, "r") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_tokens(self, token_payload: dict[str, Any], is_new_refresh: bool = False) -> dict[str, Any]:
        existing = self._load_tokens()
        now = datetime.now(timezone.utc)
        expires_in = int(token_payload.get("expires_in", 1800))
        access_expires_at = (now + timedelta(seconds=expires_in)).isoformat()

        if is_new_refresh or not existing.get("refresh_expires_at"):
            refresh_expires_at = (now + timedelta(days=REFRESH_TOKEN_LIFETIME_DAYS)).isoformat()
        else:
            refresh_expires_at = existing["refresh_expires_at"]

        stored = {
            "access_token": token_payload.get("access_token"),
            "refresh_token": token_payload.get("refresh_token") or existing.get("refresh_token"),
            "token_type": token_payload.get("token_type", "Bearer"),
            "scope": token_payload.get("scope", "api"),
            "obtained_at": now.isoformat(),
            "access_expires_at": access_expires_at,
            "refresh_expires_at": refresh_expires_at,
        }
        os.makedirs(os.path.dirname(os.path.abspath(self.tokens_path)), exist_ok=True)
        with open(self.tokens_path, "w") as f:
            json.dump(stored, f, indent=2)
        try:
            os.chmod(self.tokens_path, 0o600)
        except OSError:
            pass
        return stored

    def _basic_auth_header(self) -> str:
        secrets = self._load_secrets()
        app_key = secrets.get("APP_KEY", "")
        app_secret = secrets.get("APP_SECRET", "")
        if not app_key or not app_secret:
            raise RuntimeError("Charles Schwab APP_KEY and APP_SECRET are not configured.")
        raw = f"{app_key}:{app_secret}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("utf-8")

    # --- OAuth 2.0 Flow ---

    def get_authorize_url(self) -> str:
        secrets = self._load_secrets()
        app_key = secrets.get("APP_KEY")
        callback_url = secrets.get("CALLBACK_URL") or DEFAULT_CALLBACK_URL
        if not app_key:
            raise RuntimeError("Configure Charles Schwab APP_KEY before starting OAuth login.")
        query = urlencode({"client_id": app_key, "redirect_uri": callback_url})
        return f"{SCHWAB_OAUTH_AUTHORIZE_URL}?{query}"

    def exchange_authorization_code(self, code_or_redirect_url: str) -> dict[str, Any]:
        raw_input = (code_or_redirect_url or "").strip()
        if not raw_input:
            raise ValueError("Authorization code or callback URL is required.")

        if raw_input.startswith(("http://", "https://")):
            parsed = urlparse(raw_input)
            qs = parse_qs(parsed.query)
            code_list = qs.get("code")
            if not code_list:
                raise ValueError("No 'code' query parameter found in callback URL.")
            code = unquote(code_list[0])
        else:
            code = unquote(raw_input)

        secrets = self._load_secrets()
        callback_url = secrets.get("CALLBACK_URL") or DEFAULT_CALLBACK_URL

        resp = requests.post(
            SCHWAB_OAUTH_TOKEN_URL,
            headers={
                "Authorization": self._basic_auth_header(),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": callback_url,
            },
            timeout=20,
        )
        if not resp.ok:
            self._last_error = f"Schwab token exchange failed ({resp.status_code}): {resp.text}"
            raise RuntimeError(self._last_error)

        self._save_tokens(resp.json(), is_new_refresh=True)
        self._last_error = None
        self._account_directory = {}
        self._account_dir_ts = 0.0
        return self.get_auth_status()

    def refresh_access_token(self) -> dict[str, Any]:
        tokens = self._load_tokens()
        refresh_token = tokens.get("refresh_token")
        if not refresh_token:
            raise RuntimeError("No Schwab refresh token available. Complete OAuth login first.")

        resp = requests.post(
            SCHWAB_OAUTH_TOKEN_URL,
            headers={
                "Authorization": self._basic_auth_header(),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            timeout=20,
        )
        if not resp.ok:
            self._last_error = f"Schwab token refresh failed ({resp.status_code}): {resp.text}"
            raise RuntimeError(self._last_error)

        self._save_tokens(resp.json(), is_new_refresh=False)
        self._last_error = None
        return self.get_auth_status()

    def _get_valid_access_token(self) -> str:
        with self._lock:
            tokens = self._load_tokens()
            if not tokens.get("access_token"):
                raise RuntimeError("Charles Schwab is not authenticated. Connect via OAuth first.")
            access_exp = tokens.get("access_expires_at")
            if access_exp:
                try:
                    exp_dt = datetime.fromisoformat(access_exp)
                    if datetime.now(timezone.utc) >= (exp_dt - timedelta(seconds=90)):
                        self.refresh_access_token()
                        tokens = self._load_tokens()
                except ValueError:
                    pass
            return tokens["access_token"]

    def _request(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        retry_on_401: bool = True,
    ) -> requests.Response:
        token = self._get_valid_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        resp = requests.request(method, url, headers=headers, params=params, json=json_body, timeout=20)
        if resp.status_code == 401 and retry_on_401:
            self.refresh_access_token()
            return self._request(method, url, params=params, json_body=json_body, retry_on_401=False)
        return resp

    # --- Account Discovery ---

    def _refresh_account_directory(self, force: bool = False) -> dict[str, dict[str, Any]]:
        now = time.time()
        if not force and self._account_directory and (now - self._account_dir_ts) < 120:
            return self._account_directory

        secrets = self._load_secrets()
        tokens = self._load_tokens()
        if not (secrets.get("APP_KEY") and secrets.get("APP_SECRET") and tokens.get("access_token")):
            return {}

        with self._lock:
            try:
                num_resp = self._request("GET", f"{SCHWAB_TRADER_BASE}/accounts/accountNumbers")
                if not num_resp.ok:
                    self._last_error = f"Failed to fetch Schwab account numbers ({num_resp.status_code})"
                    return self._account_directory
                hash_by_number = {
                    str(item["accountNumber"]): item["hashValue"]
                    for item in (num_resp.json() or [])
                    if item.get("accountNumber") and item.get("hashValue")
                }

                acct_resp = self._request("GET", f"{SCHWAB_TRADER_BASE}/accounts")
                accounts_list = acct_resp.json() if acct_resp.ok else []
            except Exception as e:
                self._last_error = str(e)
                return self._account_directory

            directory: dict[str, dict[str, Any]] = {}
            for entry in accounts_list:
                sec = entry.get("securitiesAccount", {}) or {}
                acc_num = str(sec.get("accountNumber", ""))
                if not acc_num or acc_num not in hash_by_number:
                    continue

                acc_type = (sec.get("type") or "INDIVIDUAL").upper()
                balances = sec.get("currentBalances", {}) or sec.get("initialBalances", {}) or {}
                equity = float(balances.get("liquidationValue") or balances.get("equity") or 0.0)
                cash = float(
                    balances.get("cashBalance") or balances.get("cashAvailableForTrading") or 0.0
                )
                last4 = acc_num[-4:]
                acct_id = f"SCHWAB_{acc_type}_{last4}"
                display = f"Schwab {acc_type.replace('_', ' ').title()} ...{last4}"

                directory[acct_id] = {
                    "id": acct_id,
                    "name": display,
                    "number": f"****{last4}",
                    "institution_name": "Charles Schwab",
                    "broker_name": "Schwab",
                    "total_value": round(equity, 2),
                    "cash_value": round(cash, 2),
                    "authorization_id": "direct_schwab",
                    "connection_type": "trade",
                    "tradable": True,
                    "disabled": False,
                    "provider": self.provider_id,
                    "hash_value": hash_by_number[acc_num],
                }

            self._account_directory = directory
            self._account_dir_ts = now
            self._last_error = None
            return directory

    def _get_account_hash(self, account_id: str) -> str:
        directory = self._refresh_account_directory()
        info = directory.get(account_id)
        if not info:
            directory = self._refresh_account_directory(force=True)
            info = directory.get(account_id)
        if not info:
            raise ValueError(f"Schwab account '{account_id}' not found.")
        return info["hash_value"]

    # --- BrokerProvider Interface ---

    def get_auth_status(self, user: AppUser | None = None) -> dict[str, Any]:
        secrets = self._load_secrets()
        tokens = self._load_tokens()
        configured = bool(secrets.get("APP_KEY") and secrets.get("APP_SECRET"))
        has_tokens = bool(tokens.get("access_token") and tokens.get("refresh_token"))

        refresh_expires_in_hours = None
        needs_reauth = False
        if has_tokens and tokens.get("refresh_expires_at"):
            try:
                exp = datetime.fromisoformat(tokens["refresh_expires_at"])
                remaining = (exp - datetime.now(timezone.utc)).total_seconds() / 3600.0
                refresh_expires_in_hours = round(max(0.0, remaining), 1)
                needs_reauth = remaining <= 24.0
                if remaining <= 0:
                    has_tokens = False
            except ValueError:
                pass

        accounts: list[str] = []
        if configured and has_tokens:
            directory = self._refresh_account_directory()
            accounts = [info["name"] for info in directory.values()]

        app_key = secrets.get("APP_KEY", "")
        masked_key = f"{app_key[:4]}...{app_key[-4:]}" if len(app_key) >= 8 else ("configured" if app_key else "")

        return {
            "provider": self.provider_id,
            "display_name": self.display_name,
            "configured": configured,
            "authenticated": configured and has_tokens,
            "tradable": configured and has_tokens,
            "needs_reauth": needs_reauth,
            "refresh_expires_in_hours": refresh_expires_in_hours,
            "refresh_expires_at": tokens.get("refresh_expires_at"),
            "callback_url": secrets.get("CALLBACK_URL") or DEFAULT_CALLBACK_URL,
            "app_key_masked": masked_key,
            "account_count": len(accounts),
            "accounts": accounts,
            "last_error": self._last_error,
            "api_type": "Official Schwab Trader API v1 (OAuth2)",
        }

    def get_accounts(self, user: AppUser) -> list[dict[str, Any]]:
        directory = self._refresh_account_directory()
        return [
            {k: v for k, v in info.items() if k != "hash_value"}
            for info in directory.values()
        ]

    def owns_account(self, user: AppUser, account_id: str) -> bool:
        return account_id.startswith("SCHWAB_") or account_id in self._account_directory

    def get_cash_balance(self, user: AppUser, account_id: str) -> float:
        try:
            acc_hash = self._get_account_hash(account_id)
            resp = self._request("GET", f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}")
            if resp.ok:
                sec = resp.json().get("securitiesAccount", {}) or {}
                bal = sec.get("currentBalances", {}) or {}
                return float(bal.get("cashBalance") or bal.get("cashAvailableForTrading") or 0.0)
        except Exception:
            pass
        info = self._account_directory.get(account_id)
        return float(info["cash_value"]) if info else 0.0

    def get_positions(self, user: AppUser, account_id: str) -> list[dict[str, Any]]:
        acc_hash = self._get_account_hash(account_id)
        acct_name = (self._account_directory.get(account_id) or {}).get("name", account_id)
        resp = self._request(
            "GET",
            f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}",
            params={"fields": "positions"},
        )
        if not resp.ok:
            raise RuntimeError(f"Schwab positions fetch failed ({resp.status_code}): {resp.text}")

        sec = resp.json().get("securitiesAccount", {}) or {}
        positions: list[dict[str, Any]] = []

        for pos in sec.get("positions", []) or []:
            inst = pos.get("instrument", {}) or {}
            raw_asset = (inst.get("assetType") or "").upper()
            long_qty = float(pos.get("longQuantity") or 0.0)
            short_qty = float(pos.get("shortQuantity") or 0.0)
            net_qty = long_qty - short_qty
            if net_qty == 0:
                continue

            mv = float(pos.get("marketValue") or 0.0)
            avg_price = float(pos.get("averagePrice") or 0.0)

            if raw_asset in ("EQUITY", "ETF", "COLLECTIVE_INVESTMENT", "MUTUAL_FUND"):
                symbol = (inst.get("symbol") or "").upper()
                if not symbol:
                    continue
                price = abs(mv / net_qty) if mv else avg_price
                upnl = round((price - avg_price) * net_qty, 2) if avg_price else 0.0
                upnl_pct = round((price - avg_price) / avg_price * 100, 2) if avg_price else 0.0
                asset_type = "etf" if raw_asset == "ETF" else "stock"
                positions.append(
                    {
                        "ticker": symbol,
                        "description": inst.get("description") or symbol,
                        "asset_type": asset_type,
                        "units": net_qty,
                        "price": round(price, 4),
                        "cost_basis": round(avg_price, 4),
                        "market_value": round(mv, 4),
                        "unrealized_pnl": upnl,
                        "unrealized_pnl_pct": upnl_pct,
                        "account_id": account_id,
                        "account_name": acct_name,
                        "option_type": None,
                        "strike_price": None,
                        "expiry_date": None,
                        "days_to_expiry": None,
                    }
                )
            elif raw_asset == "OPTION":
                occ = inst.get("symbol") or ""
                expiry, opt_type_parsed, strike = parse_occ_symbol(occ)
                underlying = (inst.get("underlyingSymbol") or (occ.split()[0] if occ else "")).upper()
                if not underlying:
                    continue
                opt_type = (inst.get("putCall") or opt_type_parsed or "").upper() or None
                dte = None
                if expiry:
                    try:
                        dte = (datetime.fromisoformat(expiry) - datetime.now()).days
                    except Exception:
                        pass
                qty_abs = abs(net_qty)
                mark_per_contract = abs(mv) / qty_abs if qty_abs else 0.0
                cost_per_contract = abs(avg_price) * 100.0
                if cost_per_contract and mark_per_contract:
                    if net_qty < 0:
                        upnl = round((cost_per_contract - mark_per_contract) * qty_abs, 2)
                    else:
                        upnl = round((mark_per_contract - cost_per_contract) * qty_abs, 2)
                    upnl_pct = round(upnl / (cost_per_contract * qty_abs) * 100, 2)
                else:
                    upnl = 0.0
                    upnl_pct = 0.0

                positions.append(
                    {
                        "ticker": underlying,
                        "description": inst.get("description") or f"{underlying} {opt_type or ''} ${strike or ''}",
                        "asset_type": "option",
                        "units": net_qty,
                        "price": round(mark_per_contract, 4),
                        "cost_basis": round(cost_per_contract, 4),
                        "market_value": round(mv, 4),
                        "unrealized_pnl": upnl,
                        "unrealized_pnl_pct": upnl_pct,
                        "account_id": account_id,
                        "account_name": acct_name,
                        "option_type": opt_type,
                        "strike_price": strike,
                        "expiry_date": expiry,
                        "days_to_expiry": dte,
                    }
                )

        return positions

    def get_activities(
        self,
        user: AppUser,
        account_id: str,
        start_date: date | None = None,
    ) -> list[dict[str, Any]]:
        try:
            acc_hash = self._get_account_hash(account_id)
        except Exception:
            return []
        now = datetime.now(timezone.utc)
        from_dt = (
            datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc)
            if start_date
            else now - timedelta(days=60)
        )
        # Schwab caps orders lookback window to ~60-365 days; clamp safely to 365 days
        if (now - from_dt).days > 365:
            from_dt = now - timedelta(days=365)
        params = {
            "fromEnteredTime": from_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "toEnteredTime": (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "status": "FILLED",
        }
        try:
            resp = self._request("GET", f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}/orders", params=params)
            if not resp.ok:
                return []
            raw_orders = resp.json() or []
        except Exception:
            return []

        activities: list[dict[str, Any]] = []
        for raw in raw_orders:
            if not isinstance(raw, dict):
                continue
            oid = raw.get("orderId")
            legs = raw.get("orderLegCollection") or []
            if not oid or not legs:
                continue
            leg = legs[0]
            inst = leg.get("instrument") or {}
            if (inst.get("assetType") or "").upper() == "OPTION":
                continue
            ticker = (inst.get("symbol") or "").upper() or None
            instruction = (leg.get("instruction") or "").upper()
            side = "SELL" if "SELL" in instruction else "BUY"
            qty = float(raw.get("filledQuantity") or raw.get("quantity") or 0.0)
            avg_px = 0.0
            for act in raw.get("orderActivityCollection") or []:
                for el in act.get("executionLegs") or []:
                    if el.get("price"):
                        avg_px = float(el["price"])
                        break
            if not avg_px and raw.get("price"):
                avg_px = float(raw["price"])
            ts = raw.get("closeTime") or raw.get("enteredTime")
            trade_dt = None
            if ts:
                try:
                    trade_dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                except Exception:
                    pass
            activities.append(
                {
                    "id": f"schwab_{oid}",
                    "ticker": ticker,
                    "type": side,
                    "units": qty,
                    "price": avg_px,
                    "amount": round(qty * avg_px, 2),
                    "fee": 0.0,
                    "trade_date": trade_dt,
                    "description": f"Schwab {side} {ticker or ''}".strip(),
                }
            )
        return activities

    def get_quote(
        self, user: AppUser, symbol: str, account_id: str | None = None
    ) -> dict[str, Any] | None:
        tokens = self._load_tokens()
        if not tokens.get("access_token"):
            return None
        try:
            sym = symbol.upper()
            resp = self._request(
                "GET",
                f"{SCHWAB_MARKETDATA_BASE}/quotes",
                params={"symbols": sym, "fields": "quote"},
            )
            if not resp.ok:
                return None
            entry = (resp.json() or {}).get(sym) or {}
            quote = entry.get("quote") or {}
            if not quote:
                return None
            last = float(quote.get("lastPrice") or quote.get("mark") or quote.get("closePrice") or 0.0)
            if last <= 0:
                return None
            prev = float(quote.get("closePrice") or 0.0) or None
            bid = float(quote["bidPrice"]) if quote.get("bidPrice") else None
            ask = float(quote["askPrice"]) if quote.get("askPrice") else None
            change = float(quote.get("netChange") or (last - prev if prev else 0.0))
            change_pct = float(
                quote.get("netPercentChange") or ((change / prev) * 100.0 if prev else 0.0)
            )
            return {
                "symbol": sym,
                "last_price": round(last, 4),
                "bid": bid,
                "ask": ask,
                "previous_close": prev,
                "change": round(change, 4),
                "change_pct": round(change_pct, 2),
                "source": "schwab",
            }
        except Exception:
            return None

    # --- Orders & Equity Execution ---

    def _build_equity_payload(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        time_in_force: str,
        limit_price: float | None,
        stop_price: float | None,
        extended_hours: bool,
    ) -> dict[str, Any]:
        order_type_map = {
            "market": "MARKET",
            "limit": "LIMIT",
            "stop": "STOP",
            "stop_limit": "STOP_LIMIT",
        }
        duration_map = {"day": "DAY", "gtc": "GOOD_TILL_CANCEL"}
        payload: dict[str, Any] = {
            "session": "SEAMLESS" if extended_hours else "NORMAL",
            "duration": duration_map.get(time_in_force.lower(), "DAY"),
            "orderType": order_type_map[order_type.lower()],
            "complexOrderStrategyType": "NONE",
            "orderStrategyType": "SINGLE",
            "orderLegCollection": [
                {
                    "instruction": "BUY" if side.upper() == "BUY" else "SELL",
                    "quantity": quantity,
                    "orderLegType": "EQUITY",
                    "instrument": {"assetType": "EQUITY", "symbol": symbol.upper()},
                }
            ],
        }
        if order_type.lower() in ("limit", "stop_limit") and limit_price is not None:
            payload["price"] = round(float(limit_price), 2)
        if order_type.lower() in ("stop", "stop_limit") and stop_price is not None:
            payload["stopPrice"] = round(float(stop_price), 2)
        return payload

    def get_open_orders(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
    ) -> list[WorkingOrder]:
        try:
            acc_hash = self._get_account_hash(account_id)
        except Exception:
            return []
        now = datetime.now(timezone.utc)
        params = {
            "fromEnteredTime": (now - timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "toEnteredTime": (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        }
        try:
            resp = self._request("GET", f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}/orders", params=params)
            if not resp.ok:
                return []
            raw_list = resp.json() or []
        except Exception:
            return []

        out: list[WorkingOrder] = []
        type_map = {"MARKET": "market", "LIMIT": "limit", "STOP": "stop", "STOP_LIMIT": "stop_limit"}
        for raw in raw_list:
            if not isinstance(raw, dict):
                continue
            state = _normalize_schwab_state(raw.get("status"))
            if state != "working":
                continue
            legs = raw.get("orderLegCollection") or []
            first_leg = legs[0] if legs else {}
            inst = first_leg.get("instrument") or {}
            is_opt = (inst.get("assetType") or "").upper() == "OPTION"
            ticker = (inst.get("underlyingSymbol") if is_opt else inst.get("symbol")) or "N/A"
            instruction = (first_leg.get("instruction") or "BUY").upper()
            side = "SELL" if "SELL" in instruction else "BUY"
            ot = type_map.get((raw.get("orderType") or "MARKET").upper(), "market")
            qty = float(raw.get("quantity") or first_leg.get("quantity") or 0.0)
            filled = float(raw.get("filledQuantity") or 0.0)
            limit_px = float(raw["price"]) if raw.get("price") is not None else None
            stop_px = float(raw["stopPrice"]) if raw.get("stopPrice") is not None else None
            ref_px = limit_px or stop_px or 0.0
            oid = str(raw.get("orderId") or "")
            dur = (raw.get("duration") or "DAY").upper()
            out.append(
                WorkingOrder(
                    id=oid,
                    order_id=oid,
                    broker_name=broker_name,
                    account_id=account_id,
                    account_name=account_name,
                    ticker=ticker.upper(),
                    asset_type="option" if is_opt else "stock",
                    side=side,
                    order_type=ot,
                    quantity=qty,
                    filled_quantity=filled,
                    limit_price=limit_px,
                    stop_price=stop_px,
                    average_price=0.0,
                    net_amount=round(ref_px * qty, 2),
                    time_in_force="gtc" if "GOOD_TILL_CANCEL" in dur else "day",
                    extended_hours=(raw.get("session") or "NORMAL").upper() != "NORMAL",
                    state=state,
                    raw_state=str(raw.get("status") or ""),
                    dry_run=False,
                    created_at=raw.get("enteredTime"),
                    updated_at=raw.get("closeTime") or raw.get("enteredTime"),
                    cancelable=bool(raw.get("cancelable", True)),
                    replaceable=bool(raw.get("editable", True)) and not is_opt,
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
        acc_hash = self._get_account_hash(account_id)
        payload = self._build_equity_payload(
            symbol, side, order_type, quantity, time_in_force, limit_price, stop_price, extended_hours
        )
        resp = self._request("POST", f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}/orders", json_body=payload)
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Schwab order rejected ({resp.status_code}): {resp.text}")
        location = resp.headers.get("Location", "")
        oid = location.rstrip("/").split("/")[-1] if location else ""
        now_iso = datetime.now(timezone.utc).isoformat()
        order_out = WorkingOrder(
            id=oid,
            order_id=oid,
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
            state="working",
            raw_state="ACCEPTED",
            dry_run=False,
            created_at=now_iso,
            updated_at=now_iso,
            cancelable=True,
            replaceable=True,
        )
        return order_out, {"status_code": resp.status_code, "location": location}

    @staticmethod
    def _is_non_quantity_rejection(error_text: str) -> bool:
        """True when a 400 error is due to funds/auth/symbol/market rather than fractional/dollar qty."""
        lower = (error_text or "").lower()
        non_qty_markers = (
            "insufficient",
            "buying power",
            "funds",
            "cash",
            "not found",
            "invalid symbol",
            "unknown symbol",
            "unauthorized",
            "forbidden",
            "market closed",
            "restricted",
            "halted",
            "margin",
            "account",
        )
        return any(m in lower for m in non_qty_markers)

    def place_dollar_equity_order(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
        symbol: str,
        amount: float,
        reference_price: float,
        carryover_amount: float = 0.0,
    ) -> dict[str, Any]:
        """
        Execute a dollar-denominated MARKET BUY on Schwab for software recurring schedules.

        Execution strategy:
          1. Try Schwab Trader API notional order (`quantityType: "DOLLARS"`).
          2. On explicit 400 quantity-format rejection, try fractional share quantity.
          3. On explicit 400 whole-share-only rejection, buy `floor(budget / price)` whole
             shares and return any leftover dollars as `new_carryover` (or bank the entire
             budget into `new_carryover` when `budget < price`).
        Never retries ambiguous 5xx/network/funds errors to prevent duplicate orders.
        """
        acc_hash = self._get_account_hash(account_id)
        sym = symbol.upper()
        total_budget = round(float(amount) + float(carryover_amount or 0.0), 2)
        if total_budget < 1.0:
            raise ValueError("Order budget must be at least $1.00.")

        url = f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}/orders"

        # Attempt 1: Notional dollar order (quantityType = DOLLARS)
        dollars_payload: dict[str, Any] = {
            "session": "NORMAL",
            "duration": "DAY",
            "orderType": "MARKET",
            "complexOrderStrategyType": "NONE",
            "orderStrategyType": "SINGLE",
            "orderLegCollection": [
                {
                    "instruction": "BUY",
                    "quantity": total_budget,
                    "quantityType": "DOLLARS",
                    "orderLegType": "EQUITY",
                    "instrument": {"assetType": "EQUITY", "symbol": sym},
                }
            ],
        }
        resp = self._request("POST", url, json_body=dollars_payload)
        if resp.status_code in (200, 201):
            location = resp.headers.get("Location", "")
            oid = location.rstrip("/").split("/")[-1] if location else ""
            est_qty = round(total_budget / reference_price, 6) if reference_price > 0 else 0.0
            return {
                "status": "placed",
                "mode": "dollars",
                "order_id": oid,
                "executed_amount": total_budget,
                "executed_quantity": est_qty,
                "new_carryover": 0.0,
                "raw": {"status_code": resp.status_code, "location": location, "mode": "dollars"},
            }

        last_err_text = resp.text[:400] if resp.text else ""
        if resp.status_code != 400 or self._is_non_quantity_rejection(last_err_text):
            raise RuntimeError(f"Schwab dollar order rejected ({resp.status_code}): {last_err_text}")

        if reference_price <= 0:
            raise RuntimeError(
                f"Schwab rejected DOLLARS order ({resp.status_code}) and no valid quote is available for share calculation."
            )

        # Attempt 2: Fractional share quantity (if non-integer)
        frac_qty = round(total_budget / reference_price, 4)
        if frac_qty > 0 and frac_qty != float(int(frac_qty)):
            frac_payload = self._build_equity_payload(
                symbol=sym,
                side="BUY",
                order_type="market",
                quantity=frac_qty,
                time_in_force="day",
                limit_price=None,
                stop_price=None,
                extended_hours=False,
            )
            resp2 = self._request("POST", url, json_body=frac_payload)
            if resp2.status_code in (200, 201):
                location = resp2.headers.get("Location", "")
                oid = location.rstrip("/").split("/")[-1] if location else ""
                spent = round(frac_qty * reference_price, 2)
                return {
                    "status": "placed",
                    "mode": "fractional_shares",
                    "order_id": oid,
                    "executed_amount": spent,
                    "executed_quantity": frac_qty,
                    "new_carryover": 0.0,
                    "raw": {
                        "status_code": resp2.status_code,
                        "location": location,
                        "mode": "fractional_shares",
                    },
                }
            last_err_text = resp2.text[:400] if resp2.text else last_err_text
            if resp2.status_code != 400 or self._is_non_quantity_rejection(last_err_text):
                raise RuntimeError(
                    f"Schwab fractional order rejected ({resp2.status_code}): {last_err_text}"
                )

        # Attempt 3: Whole-share fallback + dollar carryover
        whole_shares = int(total_budget // reference_price)
        if whole_shares >= 1:
            whole_payload = self._build_equity_payload(
                symbol=sym,
                side="BUY",
                order_type="market",
                quantity=whole_shares,
                time_in_force="day",
                limit_price=None,
                stop_price=None,
                extended_hours=False,
            )
            resp3 = self._request("POST", url, json_body=whole_payload)
            if resp3.status_code in (200, 201):
                location = resp3.headers.get("Location", "")
                oid = location.rstrip("/").split("/")[-1] if location else ""
                spent = round(whole_shares * reference_price, 2)
                new_carryover = round(max(0.0, total_budget - spent), 2)
                return {
                    "status": "placed",
                    "mode": "whole_shares",
                    "order_id": oid,
                    "executed_amount": spent,
                    "executed_quantity": float(whole_shares),
                    "new_carryover": new_carryover,
                    "raw": {
                        "status_code": resp3.status_code,
                        "location": location,
                        "mode": "whole_shares",
                    },
                }
            raise RuntimeError(
                f"Schwab whole-share order rejected ({resp3.status_code}): {resp3.text[:400]}"
            )

        # Budget is below 1 whole share and Schwab API rejected fractional orders -> bank as carryover
        return {
            "status": "carryover",
            "mode": "carryover",
            "order_id": None,
            "executed_amount": 0.0,
            "executed_quantity": 0.0,
            "new_carryover": total_budget,
            "raw": {"mode": "carryover", "schwab_400": last_err_text},
        }

    def cancel_order(self, user: AppUser, account_id: str, order_id: str) -> Any:
        acc_hash = self._get_account_hash(account_id)
        resp = self._request("DELETE", f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}/orders/{order_id}")
        if resp.status_code not in (200, 201, 204):
            raise RuntimeError(f"Schwab cancel failed ({resp.status_code}): {resp.text}")
        return {"status_code": resp.status_code}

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
        acc_hash = self._get_account_hash(account_id)
        payload = self._build_equity_payload(
            symbol, side, order_type, quantity, time_in_force, limit_price, stop_price, extended_hours
        )
        resp = self._request(
            "PUT",
            f"{SCHWAB_TRADER_BASE}/accounts/{acc_hash}/orders/{order_id}",
            json_body=payload,
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Schwab replace failed ({resp.status_code}): {resp.text}")
        location = resp.headers.get("Location", "")
        new_id = location.rstrip("/").split("/")[-1] if location else order_id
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
            state="working",
            raw_state="REPLACED",
            dry_run=False,
            created_at=now_iso,
            updated_at=now_iso,
            cancelable=True,
            replaceable=True,
        )
        return order_out, {"status_code": resp.status_code, "location": location}

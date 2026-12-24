"""
Direct Robinhood BrokerProvider (wraps robin_stocks 3.4+).

Features:
- Dynamic account discovery via /accounts/?default_to_all_accounts=true
  (Individual, Roth IRA, Traditional IRA, Joint JTWROS — no ACCOUNTS map required
  in ~/.robinhood_cred.json).
- Reuses cached ~/.tokens/robinhood.pickle when valid so Device Approval is not
  re-triggered on restarts.
- Supports stock + option positions, cash, live quotes, historical stock orders
  (activities), open orders, and full equity order placement / cancel / replace.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pyotp
import requests
import robin_stocks.robinhood as r

from models.orm_models import AppUser
from models.schemas import WorkingOrder
from services.brokers.base import BrokerProvider

_ACCOUNT_TYPE_LABELS = {
    "individual": "Robinhood Individual",
    "ira_roth": "Robinhood Roth IRA",
    "ira_traditional": "Robinhood Traditional IRA",
    "joint_tenancy_with_ros": "Robinhood Joint",
    "custodial_ugma": "Robinhood Custodial UGMA",
    "custodial_utma": "Robinhood Custodial UTMA",
}


def _normalize_rh_state(raw_status: str | None) -> str:
    status = (raw_status or "").lower()
    if status in ("queued", "unconfirmed", "confirmed", "partially_filled", "pending"):
        return "working"
    if status == "filled":
        return "filled"
    if status in ("cancelled", "canceled", "expired"):
        return "canceled"
    if status in ("rejected", "failed"):
        return "rejected"
    return status or "unknown"


class RobinhoodDirectProvider(BrokerProvider):
    provider_id = "robinhood"
    display_name = "Robinhood"

    def __init__(self, cred_path: str, cache_dir: Path | None = None):
        self.cred_path = os.path.expanduser(cred_path)
        self.cache_dir = cache_dir or (Path(__file__).resolve().parent.parent.parent / "cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._instrument_cache_path = self.cache_dir / "robinhood_instruments.json"
        self._instrument_cache: dict[str, dict[str, Any]] = self._load_instrument_cache()
        self._account_directory: dict[str, dict[str, Any]] = {}
        self._account_dir_ts: float = 0.0
        self._authenticated: bool = False
        self._last_error: str | None = None
        self._lock = threading.RLock()
        # Attempt silent session restore from existing pickle on init (never blocks on MFA prompt)
        self._try_restore_pickle()

    # --- Credentials & Session ---

    def _load_creds(self) -> dict[str, Any]:
        if not os.path.exists(self.cred_path):
            return {}
        try:
            with open(self.cred_path, "r") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("robinhood"), dict):
                return data["robinhood"]
            return data if isinstance(data, dict) else {}
        except Exception as e:
            self._last_error = f"Failed to read {self.cred_path}: {e}"
            return {}

    def _resolve_mfa(self, raw_mfa: str | None) -> str | None:
        if not raw_mfa:
            return None
        cleaned = str(raw_mfa).strip().replace(" ", "")
        if cleaned.isdigit() and len(cleaned) == 6:
            return cleaned
        try:
            return pyotp.TOTP(cleaned).now()
        except Exception:
            return cleaned

    def _pickle_path(self) -> str:
        return os.path.join(os.path.expanduser("~"), ".tokens", "robinhood.pickle")

    def _cleanup_corrupted_pickle(self) -> None:
        p = self._pickle_path()
        try:
            if os.path.isfile(p) and os.path.getsize(p) == 0:
                os.remove(p)
        except OSError:
            pass

    def _try_restore_pickle(self) -> bool:
        """Restore session silently if a valid ~/.tokens/robinhood.pickle already exists."""
        p = self._pickle_path()
        self._cleanup_corrupted_pickle()
        if not os.path.isfile(p):
            return False
        creds = self._load_creds()
        if not creds.get("USER") or not creds.get("PASSWORD"):
            return False
        with self._lock:
            try:
                import pickle
                from robin_stocks.robinhood.helper import set_login_state, update_session, request_get
                from robin_stocks.robinhood.urls import positions_url

                with open(p, "rb") as f:
                    pdata = pickle.load(f)
                token_type = pdata.get("token_type")
                access_token = pdata.get("access_token")
                if not token_type or not access_token:
                    return False
                set_login_state(True)
                update_session("Authorization", f"{token_type} {access_token}")
                res = request_get(positions_url(), "pagination", {"nonzero": "true"}, jsonify_data=False)
                res.raise_for_status()
                self._authenticated = True
                self._last_error = None
                return True
            except Exception:
                self._authenticated = False
                return False

    def login(self, mfa_code_override: str | None = None, force: bool = False) -> dict[str, Any]:
        """Authenticate with Robinhood using ~/.robinhood_cred.json + optional MFA override."""
        creds = self._load_creds()
        if not creds.get("USER") or not creds.get("PASSWORD"):
            self._authenticated = False
            self._last_error = f"Credentials file missing or incomplete: {self.cred_path}"
            return {"success": False, "error": self._last_error}

        with self._lock:
            if not force and self._authenticated:
                return {"success": True, "status": self.get_auth_status()}
            if not force and self._try_restore_pickle():
                self._account_dir_ts = 0.0
                return {"success": True, "status": self.get_auth_status()}

            self._cleanup_corrupted_pickle()
            if force:
                p = self._pickle_path()
                if os.path.isfile(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass

            mfa = self._resolve_mfa(mfa_code_override or creds.get("MY_2FA_APP_HERE"))
            try:
                resp = r.login(
                    username=creds["USER"],
                    password=creds["PASSWORD"],
                    store_session=True,
                    mfa_code=mfa,
                )
                if isinstance(resp, dict) and resp.get("access_token"):
                    self._authenticated = True
                    self._last_error = None
                    self._account_dir_ts = 0.0
                    return {"success": True, "status": self.get_auth_status()}
                self._cleanup_corrupted_pickle()
                self._authenticated = False
                self._last_error = "Robinhood login failed (check credentials or approve device prompt)."
                return {"success": False, "error": self._last_error}
            except Exception as e:
                self._cleanup_corrupted_pickle()
                self._authenticated = False
                self._last_error = str(e)
                return {"success": False, "error": str(e)}

    def _ensure_authenticated(self) -> bool:
        if self._authenticated:
            return True
        if self._try_restore_pickle():
            return True
        return False

    # --- Instrument Cache ---

    def _load_instrument_cache(self) -> dict[str, dict[str, Any]]:
        if self._instrument_cache_path.exists():
            try:
                return json.loads(self._instrument_cache_path.read_text())
            except Exception:
                pass
        return {}

    def _save_instrument_cache(self) -> None:
        try:
            self._instrument_cache_path.write_text(json.dumps(self._instrument_cache, indent=2))
        except Exception:
            pass

    def _resolve_instrument(self, inst_url: str) -> dict[str, Any]:
        if inst_url in self._instrument_cache:
            return self._instrument_cache[inst_url]
        try:
            data = r.stocks.get_instrument_by_url(inst_url) or {}
            sym = (data.get("symbol") or "").upper()
            if sym:
                raw_type = (data.get("type") or "stock").lower()
                asset_type = "etf" if raw_type in ("etp", "etf") else ("adr" if raw_type == "adr" else "stock")
                entry = {
                    "symbol": sym,
                    "name": data.get("simple_name") or data.get("name") or sym,
                    "asset_type": asset_type,
                }
                self._instrument_cache[inst_url] = entry
                self._save_instrument_cache()
                return entry
        except Exception:
            pass
        return {"symbol": "", "name": "", "asset_type": "stock"}

    # --- Dynamic Account Discovery ---

    def _refresh_account_directory(self, force: bool = False) -> dict[str, dict[str, Any]]:
        now = time.time()
        if not force and self._account_directory and (now - self._account_dir_ts) < 120:
            return self._account_directory

        if not self._ensure_authenticated():
            return self._account_directory

        with self._lock:
            try:
                raw_accounts = (
                    r.request_get(
                        "https://api.robinhood.com/accounts/?default_to_all_accounts=true",
                        "pagination",
                    )
                    or []
                )
            except Exception as e:
                self._last_error = f"Account discovery failed: {e}"
                return self._account_directory

            # Filter to active accounts (skip closed/inactive accounts)
            active = [
                a for a in raw_accounts
                if isinstance(a, dict) and (a.get("state") or "").lower() == "active" and a.get("account_number")
            ]

            # Count duplicates per brokerage_account_type so labels stay unique
            type_counts: dict[str, int] = {}
            for a in active:
                t = (a.get("brokerage_account_type") or a.get("type") or "individual").lower()
                type_counts[t] = type_counts.get(t, 0) + 1

            directory: dict[str, dict[str, Any]] = {}
            for a in active:
                acc_num = str(a["account_number"])
                acc_type = (a.get("brokerage_account_type") or a.get("type") or "individual").lower()
                base_label = _ACCOUNT_TYPE_LABELS.get(
                    acc_type,
                    f"Robinhood {acc_type.replace('_', ' ').title()}",
                )
                label = f"{base_label} ...{acc_num[-4:]}" if type_counts.get(acc_type, 0) > 1 else base_label
                acct_id = f"RH_{acc_num}"

                cash = float(a.get("portfolio_cash") or a.get("cash") or 0.0)
                total_val = cash
                try:
                    prof = r.profiles.load_portfolio_profile(account_number=acc_num) or {}
                    if isinstance(prof, dict):
                        eq = prof.get("extended_hours_equity") or prof.get("equity")
                        if eq is not None:
                            total_val = float(eq)
                except Exception:
                    pass

                directory[acct_id] = {
                    "id": acct_id,
                    "name": label,
                    "number": f"****{acc_num[-4:]}",
                    "account_number": acc_num,
                    "account_type": acc_type,
                    "institution_name": "Robinhood",
                    "broker_name": "Robinhood",
                    "total_value": round(total_val, 2),
                    "cash_value": round(cash, 2),
                    "authorization_id": "direct_robinhood",
                    "connection_type": "trade",
                    "tradable": True,
                    "disabled": False,
                    "provider": self.provider_id,
                }

            self._account_directory = directory
            self._account_dir_ts = now
            self._last_error = None
            return directory

    def _extract_account_number(self, account_id: str) -> str:
        if account_id in self._account_directory:
            return self._account_directory[account_id]["account_number"]
        if account_id.startswith("RH_"):
            return account_id[3:]
        directory = self._refresh_account_directory(force=True)
        if account_id in directory:
            return directory[account_id]["account_number"]
        raise ValueError(f"Robinhood account '{account_id}' not found.")

    # --- BrokerProvider Interface ---

    def get_auth_status(self, user: AppUser | None = None) -> dict[str, Any]:
        creds = self._load_creds()
        configured = bool(creds.get("USER") and creds.get("PASSWORD"))
        if configured and not self._authenticated:
            self._try_restore_pickle()
        accounts: list[str] = []
        if self._authenticated:
            directory = self._refresh_account_directory()
            accounts = [info["name"] for info in directory.values()]
        return {
            "provider": self.provider_id,
            "display_name": self.display_name,
            "configured": configured,
            "authenticated": self._authenticated,
            "tradable": self._authenticated,
            "account_count": len(accounts),
            "accounts": accounts,
            "cred_path": self.cred_path,
            "last_error": self._last_error,
            "api_type": "Direct robin_stocks (Dynamic Account Discovery)",
        }

    def get_accounts(self, user: AppUser) -> list[dict[str, Any]]:
        directory = self._refresh_account_directory()
        return [
            {k: v for k, v in info.items() if k != "account_number"}
            for info in directory.values()
        ]

    def owns_account(self, user: AppUser, account_id: str) -> bool:
        return account_id.startswith("RH_") or account_id in self._account_directory

    def get_cash_balance(self, user: AppUser, account_id: str) -> float:
        if not self._ensure_authenticated():
            return 0.0
        acc_num = self._extract_account_number(account_id)
        try:
            prof = r.profiles.load_account_profile(account_number=acc_num) or {}
            if isinstance(prof, dict):
                return float(prof.get("portfolio_cash") or prof.get("cash") or 0.0)
        except Exception:
            pass
        info = self._account_directory.get(account_id)
        return float(info["cash_value"]) if info else 0.0

    def get_positions(self, user: AppUser, account_id: str) -> list[dict[str, Any]]:
        if not self._ensure_authenticated():
            raise RuntimeError("Robinhood is not authenticated.")

        acc_num = self._extract_account_number(account_id)
        acct_name = (self._account_directory.get(account_id) or {}).get("name", account_id)
        positions: list[dict[str, Any]] = []

        # 1. Stock / ETF positions
        raw_stocks = r.account.get_open_stock_positions(account_number=acc_num) or []
        tickers_to_quote: list[str] = []
        parsed_stocks: list[dict[str, Any]] = []
        for pos in raw_stocks:
            if not isinstance(pos, dict):
                continue
            qty = float(pos.get("quantity") or 0.0)
            if qty == 0:
                continue
            inst_url = pos.get("instrument", "")
            inst = self._resolve_instrument(inst_url)
            ticker = inst.get("symbol", "")
            if not ticker:
                continue
            avg_cost = float(pos.get("average_buy_price") or 0.0)
            tickers_to_quote.append(ticker)
            parsed_stocks.append(
                {
                    "ticker": ticker,
                    "description": inst.get("name") or ticker,
                    "asset_type": inst.get("asset_type", "stock"),
                    "units": qty,
                    "cost_basis": avg_cost,
                }
            )

        # Batch fetch latest prices from Robinhood for all held tickers
        price_map: dict[str, float] = {}
        if tickers_to_quote:
            try:
                quotes = r.stocks.get_quotes(tickers_to_quote) or []
                for q in quotes:
                    if not isinstance(q, dict):
                        continue
                    sym = (q.get("symbol") or "").upper()
                    px = (
                        q.get("last_extended_hours_trade_price")
                        or q.get("last_trade_price")
                        or q.get("adjusted_previous_close")
                    )
                    if sym and px:
                        price_map[sym] = float(px)
            except Exception:
                pass

        for item in parsed_stocks:
            ticker = item["ticker"]
            price = price_map.get(ticker, item["cost_basis"])
            units = item["units"]
            cost_basis = item["cost_basis"]
            mv = round(units * price, 4)
            upnl = round((price - cost_basis) * units, 2) if cost_basis else 0.0
            upnl_pct = round((price - cost_basis) / cost_basis * 100, 2) if cost_basis else 0.0
            positions.append(
                {
                    "ticker": ticker,
                    "description": item["description"],
                    "asset_type": item["asset_type"],
                    "units": units,
                    "price": price,
                    "cost_basis": cost_basis,
                    "market_value": mv,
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

        # 2. Option positions
        try:
            raw_options = r.options.get_open_option_positions(account_number=acc_num) or []
            for opt in raw_options:
                if not isinstance(opt, dict):
                    continue
                qty = float(opt.get("quantity") or 0.0)
                if qty == 0:
                    continue
                is_short = (opt.get("type") or "").lower() == "short"
                signed_units = -qty if is_short else qty
                ticker = (opt.get("chain_symbol") or "").upper()
                if not ticker:
                    continue

                avg_cost = abs(float(opt.get("average_price") or 0.0))  # Robinhood returns per-contract ($x100)
                option_id = opt.get("option_id") or ""
                if not option_id and opt.get("option"):
                    option_id = str(opt["option"]).rstrip("/").split("/")[-1]

                mark_per_contract = 0.0
                strike = None
                expiry = None
                opt_type = None
                if option_id:
                    try:
                        md_list = r.options.get_option_market_data_by_id(option_id) or []
                        md = md_list[0] if isinstance(md_list, list) and md_list else (md_list if isinstance(md_list, dict) else {})
                        if md and md.get("adjusted_mark_price"):
                            mark_per_contract = float(md["adjusted_mark_price"]) * 100.0
                    except Exception:
                        pass
                    try:
                        inst = r.options.get_option_instrument_data_by_id(option_id) or {}
                        if isinstance(inst, dict):
                            strike = float(inst["strike_price"]) if inst.get("strike_price") else None
                            expiry = inst.get("expiration_date")
                            opt_type = (inst.get("type") or "").upper() or None
                    except Exception:
                        pass

                dte = None
                if expiry:
                    try:
                        dte = (datetime.fromisoformat(expiry.split("T")[0]) - datetime.now()).days
                    except Exception:
                        pass

                mv = round(mark_per_contract * signed_units, 4)
                if avg_cost and mark_per_contract:
                    if is_short:
                        upnl = round((avg_cost - mark_per_contract) * qty, 2)
                    else:
                        upnl = round((mark_per_contract - avg_cost) * qty, 2)
                    upnl_pct = round(upnl / (avg_cost * qty) * 100, 2) if avg_cost else 0.0
                else:
                    upnl = 0.0
                    upnl_pct = 0.0

                positions.append(
                    {
                        "ticker": ticker,
                        "description": f"{ticker} {opt_type or ''} ${strike or ''} {expiry or ''}".strip(),
                        "asset_type": "option",
                        "units": signed_units,
                        "price": round(mark_per_contract, 4),
                        "cost_basis": round(avg_cost, 4),
                        "market_value": mv,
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
        except Exception:
            pass

        return positions

    def get_activities(
        self,
        user: AppUser,
        account_id: str,
        start_date: date | None = None,
    ) -> list[dict[str, Any]]:
        if not self._ensure_authenticated():
            return []
        acc_num = self._extract_account_number(account_id)
        start_str = start_date.isoformat() if start_date else None
        try:
            raw_orders = r.orders.get_all_stock_orders(account_number=acc_num, start_date=start_str) or []
        except Exception:
            return []

        activities: list[dict[str, Any]] = []
        for o in raw_orders:
            if not isinstance(o, dict) or (o.get("state") or "").lower() != "filled":
                continue
            oid = o.get("id")
            if not oid:
                continue
            inst = self._resolve_instrument(o.get("instrument", ""))
            ticker = inst.get("symbol") or None
            side = (o.get("side") or "").upper()
            if side not in ("BUY", "SELL"):
                continue
            qty = float(o.get("cumulative_quantity") or o.get("quantity") or 0.0)
            px = float(o.get("average_price") or o.get("price") or 0.0)
            fees = float(o.get("fees") or 0.0)
            ts = o.get("last_transaction_at") or o.get("updated_at") or o.get("created_at")
            trade_dt = None
            if ts:
                try:
                    trade_dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                except Exception:
                    pass
            activities.append(
                {
                    "id": f"rh_{oid}",
                    "ticker": ticker,
                    "type": side,
                    "units": qty,
                    "price": px,
                    "amount": round(qty * px, 2),
                    "fee": fees,
                    "trade_date": trade_dt,
                    "description": f"Robinhood {side} {ticker or ''}".strip(),
                }
            )
        return activities

    def get_quote(
        self, user: AppUser, symbol: str, account_id: str | None = None
    ) -> dict[str, Any] | None:
        if not self._ensure_authenticated():
            return None
        try:
            sym = symbol.upper()
            quotes = r.stocks.get_quotes(sym) or []
            q = quotes[0] if isinstance(quotes, list) and quotes else None
            if not isinstance(q, dict):
                return None
            last = float(
                q.get("last_extended_hours_trade_price")
                or q.get("last_trade_price")
                or q.get("adjusted_previous_close")
                or 0.0
            )
            if last <= 0:
                return None
            prev = float(q.get("adjusted_previous_close") or q.get("previous_close") or 0.0) or None
            bid = float(q["bid_price"]) if q.get("bid_price") else None
            ask = float(q["ask_price"]) if q.get("ask_price") else None
            change = round(last - prev, 4) if prev else None
            change_pct = round((change / prev) * 100.0, 2) if (change is not None and prev) else None
            return {
                "symbol": sym,
                "last_price": round(last, 4),
                "bid": bid,
                "ask": ask,
                "previous_close": prev,
                "change": change,
                "change_pct": change_pct,
                "source": "robinhood",
            }
        except Exception:
            return None

    def get_open_orders(
        self,
        user: AppUser,
        account_id: str,
        account_name: str,
        broker_name: str,
    ) -> list[WorkingOrder]:
        if not self._ensure_authenticated():
            return []
        acc_num = self._extract_account_number(account_id)
        try:
            raw_orders = r.orders.get_all_open_stock_orders(account_number=acc_num) or []
        except Exception:
            return []

        out: list[WorkingOrder] = []
        for o in raw_orders:
            if not isinstance(o, dict):
                continue
            oid = str(o.get("id") or "")
            inst = self._resolve_instrument(o.get("instrument", ""))
            ticker = inst.get("symbol") or "N/A"
            side = (o.get("side") or "buy").upper()
            raw_type = (o.get("type") or "market").lower()
            trigger = (o.get("trigger") or "immediate").lower()
            if trigger == "stop":
                order_type = "stop_limit" if raw_type == "limit" else "stop"
            else:
                order_type = "limit" if raw_type == "limit" else "market"

            qty = float(o.get("quantity") or 0.0)
            filled = float(o.get("cumulative_quantity") or 0.0)
            limit_price = float(o["price"]) if o.get("price") is not None else None
            stop_price = float(o["stop_price"]) if o.get("stop_price") is not None else None
            avg_price = float(o.get("average_price") or 0.0)
            state = _normalize_rh_state(o.get("state"))
            if state != "working":
                continue
            tif = "gtc" if (o.get("time_in_force") or "").lower() == "gtc" else "day"
            ref_px = avg_price or limit_price or stop_price or 0.0
            out.append(
                WorkingOrder(
                    id=oid,
                    order_id=oid,
                    broker_name=broker_name,
                    account_id=account_id,
                    account_name=account_name,
                    ticker=ticker,
                    asset_type="stock",
                    side=side,
                    order_type=order_type,
                    quantity=qty,
                    filled_quantity=filled,
                    limit_price=limit_price,
                    stop_price=stop_price,
                    average_price=avg_price,
                    net_amount=round(ref_px * qty, 2),
                    time_in_force=tif,
                    extended_hours=bool(o.get("extended_hours", False)),
                    state=state,
                    raw_state=str(o.get("state") or ""),
                    dry_run=False,
                    created_at=o.get("created_at"),
                    updated_at=o.get("updated_at") or o.get("created_at"),
                    cancelable=bool(o.get("cancel")),
                    replaceable=bool(o.get("cancel")),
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
        if not self._ensure_authenticated():
            raise RuntimeError("Robinhood is not authenticated.")

        acc_num = self._extract_account_number(account_id)
        sym = symbol.upper()
        tif = "gtc" if time_in_force.lower() == "gtc" else "gfd"
        s = side.upper()
        ot = order_type.lower()

        if s == "BUY":
            if ot == "market":
                raw = r.orders.order_buy_market(sym, quantity, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            elif ot == "limit":
                raw = r.orders.order_buy_limit(sym, quantity, limit_price, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            elif ot == "stop":
                raw = r.orders.order_buy_stop_loss(sym, quantity, stop_price, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            elif ot == "stop_limit":
                raw = r.orders.order_buy_stop_limit(sym, quantity, limit_price, stop_price, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            else:
                raise ValueError(f"Unsupported order type: {ot}")
        else:
            if ot == "market":
                raw = r.orders.order_sell_market(sym, quantity, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            elif ot == "limit":
                raw = r.orders.order_sell_limit(sym, quantity, limit_price, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            elif ot == "stop":
                raw = r.orders.order_sell_stop_loss(sym, quantity, stop_price, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            elif ot == "stop_limit":
                raw = r.orders.order_sell_stop_limit(sym, quantity, limit_price, stop_price, account_number=acc_num, timeInForce=tif, extendedHours=extended_hours)
            else:
                raise ValueError(f"Unsupported order type: {ot}")

        if not isinstance(raw, dict) or raw.get("detail") or not raw.get("id"):
            raise RuntimeError(f"Robinhood order rejected: {raw}")

        oid = str(raw["id"])
        now_iso = datetime.now(timezone.utc).isoformat()
        order_out = WorkingOrder(
            id=oid,
            order_id=oid,
            broker_name=broker_name,
            account_id=account_id,
            account_name=account_name,
            ticker=sym,
            asset_type="stock",
            side=s,
            order_type=ot,
            quantity=quantity,
            filled_quantity=float(raw.get("cumulative_quantity") or 0.0),
            limit_price=limit_price,
            stop_price=stop_price,
            average_price=float(raw.get("average_price") or 0.0),
            net_amount=estimated_notional,
            time_in_force=time_in_force.lower(),
            extended_hours=extended_hours,
            state=_normalize_rh_state(raw.get("state") or "confirmed"),
            raw_state=str(raw.get("state") or "submitted"),
            dry_run=False,
            created_at=raw.get("created_at") or now_iso,
            updated_at=now_iso,
            cancelable=True,
            replaceable=True,
        )
        return order_out, raw

    def cancel_order(self, user: AppUser, account_id: str, order_id: str) -> Any:
        if not self._ensure_authenticated():
            raise RuntimeError("Robinhood is not authenticated.")
        raw = r.orders.cancel_stock_order(order_id)
        if isinstance(raw, dict) and raw.get("detail"):
            raise RuntimeError(f"Robinhood cancel failed: {raw['detail']}")
        return raw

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
        # Robinhood does not support atomic replace — cancel, verify canceled, then place new
        self.cancel_order(user, account_id, order_id)
        for _ in range(10):
            info = r.orders.get_stock_order_info(order_id) or {}
            st = (info.get("state") or "").lower()
            if st in ("cancelled", "canceled"):
                break
            if st == "filled":
                raise RuntimeError("Original order already filled before replacement could proceed.")
            time.sleep(0.5)
        return self.place_equity_order(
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

    # --- Recurring Investment Schedules (bonfire.robinhood.com) ---

    def _bonfire_headers(self) -> dict[str, str]:
        if not self._ensure_authenticated():
            raise RuntimeError("Robinhood is not authenticated.")
        from robin_stocks.robinhood.helper import SESSION

        auth_header = SESSION.headers.get("Authorization")
        if not auth_header:
            raise RuntimeError("Missing Robinhood Authorization session token.")
        headers = {
            "Authorization": auth_header,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        api_version = SESSION.headers.get("X-Robinhood-API-Version")
        if api_version:
            headers["X-Robinhood-API-Version"] = api_version
        return headers

    @staticmethod
    def _parse_money(val: Any) -> float:
        if val is None:
            return 0.0
        if isinstance(val, dict):
            return float(val.get("amount") or 0.0)
        return float(val or 0.0)

    def _normalize_recurring(self, raw: dict[str, Any], directory: dict[str, dict[str, Any]]) -> dict[str, Any]:
        acc_num = str(raw.get("account_number") or raw.get("rhs_account_number") or "")
        acct_id = f"RH_{acc_num}" if acc_num else "RH_UNKNOWN"
        acct_info = directory.get(acct_id)
        if acct_info:
            acct_name = acct_info["name"]
        else:
            raw_type = (raw.get("account_type") or "brokerage").lower()
            acct_name = _ACCOUNT_TYPE_LABELS.get(raw_type, f"Robinhood ...{acc_num[-4:]}" if acc_num else "Robinhood")

        target = raw.get("investment_target") or {}
        asset = raw.get("investment_asset") or {}
        ticker = (target.get("instrument_symbol") or asset.get("asset_symbol") or "").upper()
        inst_id = target.get("instrument_id") or asset.get("asset_id")

        qty_raw = raw.get("total_purchased_quantity")
        return {
            "id": str(raw.get("id") or ""),
            "broker_name": "Robinhood",
            "account_id": acct_id,
            "account_name": acct_name,
            "ticker": ticker,
            "instrument_id": inst_id,
            "state": (raw.get("state") or "unknown").lower(),
            "frequency": (raw.get("frequency") or "daily").lower(),
            "amount": round(self._parse_money(raw.get("amount")), 2),
            "source_of_funds": (raw.get("source_of_funds") or "buying_power").lower(),
            "start_date": raw.get("start_date") or raw.get("first_investment_date"),
            "next_investment_date": raw.get("next_investment_date"),
            "total_invested": round(self._parse_money(raw.get("total_invested")), 2),
            "total_purchased_quantity": float(qty_raw) if qty_raw is not None else None,
            "paused_reason": raw.get("paused_reason"),
            "updated_at": raw.get("updated_at") or raw.get("created_at"),
            "dry_run": False,
        }

    def get_recurring_schedules(self, account_id: str | None = None) -> list[dict[str, Any]]:
        headers = self._bonfire_headers()
        directory = self._refresh_account_directory()
        url: str | None = "https://bonfire.robinhood.com/recurring_schedules/"
        all_rows: list[dict[str, Any]] = []
        pages = 0
        while url and pages < 20:
            resp = requests.get(url, headers=headers, timeout=15)
            if not resp.ok:
                raise RuntimeError(f"Robinhood recurring fetch failed ({resp.status_code}): {resp.text[:300]}")
            data = resp.json() or {}
            items = data.get("results", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            for item in items:
                if isinstance(item, dict):
                    norm = self._normalize_recurring(item, directory)
                    if norm["state"] in ("deleted", "canceled", "cancelled"):
                        continue
                    if account_id and account_id.upper() != "ALL" and norm["account_id"] != account_id:
                        continue
                    all_rows.append(norm)
            url = data.get("next") if isinstance(data, dict) else None
            pages += 1
        # Sort active first, then by ticker
        all_rows.sort(key=lambda x: (0 if x["state"] == "active" else 1, x["ticker"]))
        return all_rows

    def _resolve_instrument_id_by_symbol(self, symbol: str) -> str:
        sym = symbol.upper()
        instruments = r.stocks.get_instruments_by_symbols(sym) or []
        for inst in instruments:
            if isinstance(inst, dict) and inst.get("id"):
                return str(inst["id"])
        raise ValueError(f"Could not find Robinhood instrument ID for ticker '{sym}'.")

    def _resolve_next_investment_date(self, frequency: str, start_date: str | None, headers: dict[str, str]) -> str:
        if start_date:
            return start_date
        today_str = date.today().isoformat()
        try:
            resp = requests.get(
                "https://bonfire.robinhood.com/recurring_schedules/equity/next_investment_date/",
                params={"frequency": frequency.lower(), "start_date": today_str},
                headers=headers,
                timeout=10,
            )
            if resp.ok:
                nxt = (resp.json() or {}).get("next_investment_date")
                if nxt:
                    return str(nxt)
        except Exception:
            pass
        return today_str

    def create_recurring_schedule(
        self,
        account_id: str,
        symbol: str,
        amount: float,
        frequency: str,
        start_date: str | None = None,
        source_of_funds: str = "buying_power",
    ) -> tuple[dict[str, Any], Any]:
        headers = self._bonfire_headers()
        acc_num = self._extract_account_number(account_id)
        sym = symbol.upper()
        freq = frequency.lower()
        inst_id = self._resolve_instrument_id_by_symbol(sym)
        resolved_start_date = self._resolve_next_investment_date(freq, start_date, headers)
        payload: dict[str, Any] = {
            "account_number": acc_num,
            "ach_relationship_id": None,
            "amount": {"amount": f"{float(amount):.2f}", "currency_code": "USD"},
            "direct_deposit_relationship_id": None,
            "frequency": freq,
            "investment_asset": {
                "asset_id": inst_id,
                "asset_symbol": sym,
                "asset_type": "equity",
            },
            "is_backup_ach_enabled": False,
            "percentage_of_direct_deposit": None,
            "ref_id": str(uuid.uuid4()),
            "source_of_funds": source_of_funds.lower(),
            "start_date": resolved_start_date,
        }
        url = f"https://bonfire.robinhood.com/recurring_schedules/?account_number={acc_num}"
        resp = requests.post(url, headers=headers, json=payload, timeout=15)
        if not resp.ok:
            raise RuntimeError(f"Robinhood create recurring buy failed ({resp.status_code}): {resp.text[:400]}")
        raw = resp.json()
        directory = self._refresh_account_directory()
        return self._normalize_recurring(raw, directory), raw

    def update_recurring_schedule(
        self,
        schedule_id: str,
        state: str | None = None,
        amount: float | None = None,
        frequency: str | None = None,
    ) -> tuple[dict[str, Any], Any]:
        headers = self._bonfire_headers()
        payload: dict[str, Any] = {}
        if state is not None:
            payload["state"] = state.lower()
        if amount is not None:
            payload["amount"] = {"amount": f"{float(amount):.2f}", "currency_code": "USD"}
        if frequency is not None:
            payload["frequency"] = frequency.lower()
        if not payload:
            raise ValueError("Provide at least one field to update (state, amount, or frequency).")

        url = f"https://bonfire.robinhood.com/recurring_schedules/{schedule_id}/"
        resp = requests.patch(url, headers=headers, json=payload, timeout=15)
        if not resp.ok:
            raise RuntimeError(f"Robinhood update recurring buy failed ({resp.status_code}): {resp.text[:400]}")
        raw = resp.json() if resp.text else {"id": schedule_id, **payload}
        directory = self._refresh_account_directory()
        return self._normalize_recurring(raw, directory), raw

    def delete_recurring_schedule(self, schedule_id: str) -> Any:
        headers = self._bonfire_headers()
        url = f"https://bonfire.robinhood.com/recurring_schedules/{schedule_id}/"
        # Robinhood Bonfire cancels/deletes recurring schedules via PATCH with state="deleted"
        # (sending HTTP DELETE to this endpoint returns 500 Internal Server Error).
        resp = requests.patch(url, headers=headers, json={"state": "deleted"}, timeout=15)
        if not resp.ok:
            raise RuntimeError(f"Robinhood delete recurring buy failed ({resp.status_code}): {resp.text[:400]}")
        return resp.json() if resp.text else {"deleted": True, "id": schedule_id}

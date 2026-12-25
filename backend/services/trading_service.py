"""
Central Trading Desk service — order validation, live quote lookup,
safety guardrails (Dry-Run Mode, max notional cap, extended hours),
simulated dry-run execution, SnapTrade live execution, and audit logging.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from cache.cache_manager import CacheManager
from models.orm_models import (
    AppUser,
    BrokerConnection,
    DryRunOrder,
    OrderAuditLog,
    PositionCache,
    TickerMarketData,
    TradingSettings,
)
from models.schemas import (
    AuditLogEntry,
    EquityOrderRequest,
    OrderPreviewResponse,
    QuoteResponse,
    RecurringCreateRequest,
    RecurringSchedule,
    RecurringUpdateRequest,
    ReplaceOrderRequest,
    TradingSettingsOut,
    TradingSettingsUpdate,
    WorkingOrder,
)
from services.account_prefs_service import (
    get_hidden_account_ids,
    get_preferences_map,
    is_account_hidden,
    resolve_display_name,
)
from services.brokers import broker_manager
from services.recurring_scheduler_service import (
    compute_initial_dates,
    create_software_schedule,
    delete_software_schedule,
    get_software_schedule,
    is_software_schedule_id,
    list_software_schedules,
    schedule_row_to_dict,
    update_software_schedule,
)
from services.yfinance_service import yfinance_svc

_ACCT_CACHE = CacheManager(Path(__file__).parent.parent / "cache" / "accounts")

VALID_SIDES = {"BUY", "SELL"}
VALID_ORDER_TYPES = {"market", "limit", "stop", "stop_limit"}
VALID_TIF = {"day", "gtc"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _infer_broker_from_name(account_name: str) -> str:
    lower = (account_name or "").lower()
    if "robinhood" in lower:
        return "Robinhood"
    if "schwab" in lower or "contributory" in lower or "..." in lower:
        return "Schwab"
    if "fidelity" in lower:
        return "Fidelity"
    if "webull" in lower:
        return "Webull"
    return "Broker"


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


# ---------------------------------------------------------------------------
# Settings (per-user guardrails)
# ---------------------------------------------------------------------------

def get_or_create_settings(user_id: str, db: Session) -> TradingSettings:
    row = db.query(TradingSettings).filter(TradingSettings.user_id == user_id).first()
    if not row:
        row = TradingSettings(
            user_id=user_id,
            dry_run_mode=True,
            max_order_notional=10000.0,
            require_confirmation=True,
            allow_extended_hours=False,
            updated_at=_now(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def settings_to_schema(row: TradingSettings) -> TradingSettingsOut:
    return TradingSettingsOut(
        dry_run_mode=bool(row.dry_run_mode),
        max_order_notional=float(row.max_order_notional),
        require_confirmation=bool(row.require_confirmation),
        allow_extended_hours=bool(row.allow_extended_hours),
        updated_at=row.updated_at,
    )


def update_settings(user_id: str, updates: TradingSettingsUpdate, db: Session) -> TradingSettingsOut:
    row = get_or_create_settings(user_id, db)
    if updates.dry_run_mode is not None:
        row.dry_run_mode = bool(updates.dry_run_mode)
    if updates.max_order_notional is not None:
        row.max_order_notional = max(0.0, float(updates.max_order_notional))
    if updates.require_confirmation is not None:
        row.require_confirmation = bool(updates.require_confirmation)
    if updates.allow_extended_hours is not None:
        row.allow_extended_hours = bool(updates.allow_extended_hours)
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return settings_to_schema(row)


# ---------------------------------------------------------------------------
# Account metadata helper (cache-first, non-blocking)
# ---------------------------------------------------------------------------

def get_user_accounts_map(user: AppUser, db: Session) -> dict[str, dict[str, Any]]:
    """Build {account_id: meta} from cached accounts + BrokerConnection + PositionCache + AccountPreference."""
    conns_by_auth = {
        c.authorization_id: c
        for c in db.query(BrokerConnection).filter(BrokerConnection.user_id == user.id).all()
    }
    prefs = get_preferences_map(user.id, db)
    accounts_map: dict[str, dict[str, Any]] = {}

    cached = _ACCT_CACHE.get(f"accounts_{user.id}", ttl_seconds=86400 * 365) or []
    for acct in cached:
        aid = acct.get("id")
        if not aid:
            continue
        raw_name = acct.get("name") or aid
        auth_id = acct.get("authorization_id", "")
        if auth_id.startswith("direct_"):
            conn_type = (acct.get("connection_type") or "trade").lower()
            disabled = bool(acct.get("disabled", False))
            tradable = bool(acct.get("tradable", True)) and not disabled
            broker_name = acct.get("broker_name") or _infer_broker_from_name(raw_name)
        else:
            conn = conns_by_auth.get(auth_id)
            conn_type = (conn.connection_type if conn else acct.get("connection_type") or "read").lower()
            disabled = (conn.status == "disabled") if conn else bool(acct.get("disabled", False))
            tradable = conn_type == "trade" and not disabled
            broker_name = (conn.broker_name if conn else acct.get("broker_name")) or _infer_broker_from_name(raw_name)
        accounts_map[aid] = {
            "account_id": aid,
            "account_name": resolve_display_name(aid, raw_name, prefs),
            "raw_account_name": raw_name,
            "is_hidden": is_account_hidden(aid, prefs),
            "broker_name": broker_name,
            "authorization_id": auth_id,
            "connection_type": conn_type,
            "disabled": disabled,
            "tradable": tradable,
            "cash_value": float(acct.get("cash_value") or 0.0),
            "total_value": float(acct.get("total_value") or 0.0),
        }

    # Supplement any account present in positions_cache even if accounts cache missed it
    pos_accts = (
        db.query(PositionCache.account_id, PositionCache.account_name)
        .filter(PositionCache.user_id == user.id)
        .distinct()
        .all()
    )
    for aid, aname in pos_accts:
        if aid not in accounts_map:
            accounts_map[aid] = {
                "account_id": aid,
                "account_name": resolve_display_name(aid, aname, prefs),
                "raw_account_name": aname,
                "is_hidden": is_account_hidden(aid, prefs),
                "broker_name": _infer_broker_from_name(aname),
                "authorization_id": "",
                "connection_type": "read",
                "disabled": False,
                "tradable": False,
                "cash_value": 0.0,
                "total_value": 0.0,
            }
    return accounts_map


def resolve_account_meta(user: AppUser, account_id: str, db: Session) -> dict[str, Any]:
    accounts_map = get_user_accounts_map(user, db)
    if account_id in accounts_map:
        return accounts_map[account_id]
    return {
        "account_id": account_id,
        "account_name": account_id,
        "broker_name": "Broker",
        "authorization_id": "",
        "connection_type": "read",
        "disabled": False,
        "tradable": False,
        "cash_value": 0.0,
        "total_value": 0.0,
    }


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate_equity_order(
    symbol: str,
    side: str,
    order_type: str,
    quantity: float,
    limit_price: float | None,
    stop_price: float | None,
    time_in_force: str,
) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    sym = (symbol or "").strip().upper()
    if not sym or len(sym) > 12:
        errors.append("Valid equity ticker symbol is required.")

    s = (side or "").strip().upper()
    if s not in VALID_SIDES:
        errors.append("Side must be BUY or SELL.")

    ot = (order_type or "").strip().lower()
    if ot not in VALID_ORDER_TYPES:
        errors.append("Order type must be market, limit, stop, or stop_limit.")

    try:
        qty = float(quantity)
    except (TypeError, ValueError):
        qty = 0.0
    if qty <= 0:
        errors.append("Quantity must be greater than 0.")

    tif = (time_in_force or "day").strip().lower()
    if tif not in VALID_TIF:
        errors.append("Time in force must be day or gtc.")

    lp = float(limit_price) if limit_price is not None else None
    sp = float(stop_price) if stop_price is not None else None

    if ot in ("limit", "stop_limit"):
        if lp is None or lp <= 0:
            errors.append(f"Limit price (> 0) is required for {ot} orders.")
    else:
        lp = None

    if ot in ("stop", "stop_limit"):
        if sp is None or sp <= 0:
            errors.append(f"Stop price (> 0) is required for {ot} orders.")
    else:
        sp = None

    normalized = {
        "symbol": sym,
        "side": s,
        "order_type": ot,
        "quantity": qty,
        "limit_price": round(lp, 4) if lp is not None else None,
        "stop_price": round(sp, 4) if sp is not None else None,
        "time_in_force": tif,
    }
    return normalized, errors


# ---------------------------------------------------------------------------
# Live Quote Lookup (SnapTrade → yfinance → DB fallback)
# ---------------------------------------------------------------------------

def get_live_quote(
    user: AppUser,
    symbol: str,
    db: Session,
    account_id: str | None = None,
) -> QuoteResponse | None:
    sym = (symbol or "").strip().upper()
    if not sym:
        return None

    now_iso = _now().isoformat()
    accounts_map = get_user_accounts_map(user, db)
    candidate_account = None
    if account_id and account_id in accounts_map and not accounts_map[account_id].get("disabled"):
        candidate_account = account_id
    else:
        for aid, meta in accounts_map.items():
            if not meta.get("disabled"):
                candidate_account = aid
                break

    # 1. Try broker provider real-time quote (Schwab -> Robinhood -> SnapTrade)
    broker_quote = None
    try:
        broker_quote = broker_manager.get_quote(user, sym, account_id=candidate_account)
    except Exception:
        broker_quote = None

    # 2. Fetch yfinance quote (also supplies prev_close / change_pct cleanly)
    yf_quotes = yfinance_svc.get_quotes([sym])
    yf_q = yf_quotes.get(sym)

    if broker_quote and broker_quote.get("last_price", 0) > 0:
        last_price = float(broker_quote["last_price"])
        prev_close = broker_quote.get("previous_close") or (float(yf_q["prev_close"]) if yf_q else None)
        change = broker_quote.get("change")
        if change is None and prev_close:
            change = round(last_price - prev_close, 4)
        change_pct = broker_quote.get("change_pct")
        if change_pct is None and change is not None and prev_close:
            change_pct = round((change / prev_close) * 100.0, 2)
        return QuoteResponse(
            symbol=sym,
            last_price=round(last_price, 4),
            bid=broker_quote.get("bid"),
            ask=broker_quote.get("ask"),
            previous_close=prev_close,
            change=change,
            change_pct=change_pct,
            source=broker_quote.get("source", "broker"),
            timestamp=now_iso,
        )

    if yf_q and yf_q.get("price", 0) > 0:
        price = float(yf_q["price"])
        prev = float(yf_q["prev_close"])
        return QuoteResponse(
            symbol=sym,
            last_price=round(price, 4),
            bid=None,
            ask=None,
            previous_close=round(prev, 4),
            change=round(price - prev, 4),
            change_pct=float(yf_q["day_change_pct"]),
            source="yfinance",
            timestamp=now_iso,
        )

    # 3. Fallback to DB cache (TickerMarketData or PositionCache)
    md = db.query(TickerMarketData).filter(TickerMarketData.ticker == sym).first()
    if md and md.market_price and md.market_price > 0:
        price = float(md.market_price)
        prev = float(md.prev_close) if md.prev_close else None
        return QuoteResponse(
            symbol=sym,
            last_price=round(price, 4),
            previous_close=round(prev, 4) if prev else None,
            change=round(price - prev, 4) if prev else None,
            change_pct=md.day_change_pct,
            source="cache",
            timestamp=now_iso,
        )

    pos = (
        db.query(PositionCache)
        .filter(PositionCache.user_id == user.id, PositionCache.ticker == sym, PositionCache.asset_type != "option")
        .first()
    )
    if pos and pos.price and pos.price > 0:
        return QuoteResponse(
            symbol=sym,
            last_price=round(float(pos.price), 4),
            source="position_cache",
            timestamp=now_iso,
        )

    return None


# ---------------------------------------------------------------------------
# Audit Log Helper
# ---------------------------------------------------------------------------

def _log_audit(
    db: Session,
    *,
    user_id: str,
    action: str,
    broker_name: str,
    account_id: str,
    account_name: str,
    status: str,
    dry_run: bool,
    symbol: str | None = None,
    side: str | None = None,
    order_type: str | None = None,
    quantity: float | None = None,
    limit_price: float | None = None,
    stop_price: float | None = None,
    time_in_force: str | None = None,
    estimated_notional: float | None = None,
    broker_order_id: str | None = None,
    message: str | None = None,
    raw_response: Any = None,
) -> OrderAuditLog:
    raw_str = None
    if raw_response is not None:
        try:
            raw_str = json.dumps(raw_response, default=str)[:8000]
        except Exception:
            raw_str = str(raw_response)[:8000]

    entry = OrderAuditLog(
        user_id=user_id,
        timestamp=_now(),
        action=action,
        broker_name=broker_name,
        account_id=account_id,
        account_name=account_name,
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        limit_price=limit_price,
        stop_price=stop_price,
        time_in_force=time_in_force,
        estimated_notional=estimated_notional,
        dry_run=dry_run,
        broker_order_id=broker_order_id,
        status=status,
        message=message,
        raw_response=raw_str,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_audit_log(
    user_id: str, db: Session, limit: int = 100, account_id: str | None = None
) -> list[AuditLogEntry]:
    prefs = get_preferences_map(user_id, db)
    q = db.query(OrderAuditLog).filter(OrderAuditLog.user_id == user_id)
    if account_id and account_id.upper() != "ALL":
        q = q.filter(OrderAuditLog.account_id == account_id)
    rows = q.order_by(OrderAuditLog.timestamp.desc()).limit(max(1, min(limit, 500))).all()
    return [
        AuditLogEntry(
            id=r.id,
            timestamp=r.timestamp,
            action=r.action,
            broker_name=r.broker_name,
            account_id=r.account_id,
            account_name=resolve_display_name(r.account_id, r.account_name, prefs),
            symbol=r.symbol,
            side=r.side,
            order_type=r.order_type,
            quantity=r.quantity,
            limit_price=r.limit_price,
            stop_price=r.stop_price,
            time_in_force=r.time_in_force,
            estimated_notional=r.estimated_notional,
            dry_run=bool(r.dry_run),
            broker_order_id=r.broker_order_id,
            status=r.status,
            message=r.message,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Dry-run order formatter
# ---------------------------------------------------------------------------

def _dry_run_to_working_order(row: DryRunOrder) -> WorkingOrder:
    ref_price = row.average_price or row.limit_price or row.stop_price or 0.0
    is_open = row.state in ("working", "open")
    return WorkingOrder(
        id=row.id,
        order_id=row.id,
        broker_name=row.broker_name,
        account_id=row.account_id,
        account_name=row.account_name,
        ticker=row.ticker,
        asset_type="stock",
        side=row.side,
        order_type=row.order_type,
        quantity=row.quantity,
        filled_quantity=row.quantity if row.state == "filled" else 0.0,
        limit_price=row.limit_price,
        stop_price=row.stop_price,
        average_price=row.average_price or 0.0,
        net_amount=round(ref_price * row.quantity, 2),
        time_in_force=row.time_in_force,
        extended_hours=bool(row.extended_hours),
        state=row.state,
        raw_state=f"DRY_RUN_{row.state.upper()}",
        dry_run=True,
        created_at=row.created_at.isoformat() if row.created_at else None,
        updated_at=row.updated_at.isoformat() if row.updated_at else None,
        cancelable=is_open,
        replaceable=is_open,
    )


def _normalize_live_snaptrade_order(
    raw: dict[str, Any], account_id: str, account_name: str, broker_name: str
) -> WorkingOrder:
    order_id = str(raw.get("brokerage_order_id") or raw.get("id") or "")
    univ = raw.get("universal_symbol") or {}
    ticker = (
        univ.get("raw_symbol")
        or univ.get("symbol")
        or raw.get("symbol")
        or "N/A"
    ).upper()
    action = (raw.get("action") or "BUY").upper()
    raw_type = (raw.get("order_type") or "Market").lower()
    type_map = {
        "market": "market",
        "limit": "limit",
        "stop": "stop",
        "stoplimit": "stop_limit",
        "stop_limit": "stop_limit",
    }
    order_type = type_map.get(raw_type.replace(" ", ""), raw_type)
    qty = float(raw.get("total_quantity") or raw.get("open_quantity") or 0.0)
    filled_qty = float(raw.get("filled_quantity") or 0.0)
    limit_price = float(raw["limit_price"]) if raw.get("limit_price") is not None else None
    stop_price = float(raw["stop_price"]) if raw.get("stop_price") is not None else None
    avg_price = float(raw.get("execution_price") or 0.0)
    raw_status = str(raw.get("status") or "")
    state = _normalize_snaptrade_state(raw_status)
    tif = (raw.get("time_in_force") or "Day").lower()
    is_open = state == "working"
    ref_price = avg_price or limit_price or stop_price or 0.0

    return WorkingOrder(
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
        cancelable=is_open,
        replaceable=is_open and not raw.get("option_symbol"),
    )


# ---------------------------------------------------------------------------
# Order Preview, Place, Open, Cancel, Replace
# ---------------------------------------------------------------------------

def preview_order(user: AppUser, req: EquityOrderRequest, db: Session) -> OrderPreviewResponse:
    cfg = get_or_create_settings(user.id, db)
    meta = resolve_account_meta(user, req.account_id, db)
    norm, blocking = validate_equity_order(
        symbol=req.symbol,
        side=req.side,
        order_type=req.order_type,
        quantity=req.quantity,
        limit_price=req.limit_price,
        stop_price=req.stop_price,
        time_in_force=req.time_in_force,
    )
    warnings: list[str] = []

    if req.extended_hours and not cfg.allow_extended_hours:
        blocking.append("Extended-hours trading is disabled in Trading Safety Settings.")

    quote = get_live_quote(user, norm["symbol"], db, account_id=req.account_id) if norm["symbol"] else None

    ref_price: float | None = None
    if norm["order_type"] == "limit" and norm["limit_price"]:
        ref_price = norm["limit_price"]
    elif norm["order_type"] == "stop_limit" and norm["limit_price"]:
        ref_price = norm["limit_price"]
    elif norm["order_type"] == "stop" and norm["stop_price"]:
        ref_price = norm["stop_price"]
    elif quote and quote.last_price > 0:
        ref_price = quote.last_price

    est_notional = round(ref_price * norm["quantity"], 2) if ref_price and norm["quantity"] > 0 else None

    if est_notional is not None and cfg.max_order_notional > 0 and est_notional > cfg.max_order_notional:
        blocking.append(
            f"Estimated notional (${est_notional:,.2f}) exceeds Max Order Cap (${cfg.max_order_notional:,.2f})."
        )

    if cfg.dry_run_mode:
        warnings.append("DRY RUN MODE is enabled — this order will be simulated locally and NOT sent to the broker.")
    else:
        if meta["disabled"]:
            blocking.append(
                f"{meta['broker_name']} connection is currently disabled/expired. Reconnect it in Settings first."
            )
        elif not meta["tradable"]:
            blocking.append(
                f"{meta['broker_name']} ({meta['account_name']}) is connected as read-only. "
                "Upgrade the broker connection to Trade in Settings (or switch back to Dry Run Mode)."
            )

    if norm["side"] == "BUY" and est_notional and meta["cash_value"] > 0 and est_notional > meta["cash_value"]:
        warnings.append(
            f"Estimated cost (${est_notional:,.2f}) exceeds cached account cash (${meta['cash_value']:,.2f})."
        )

    if norm["side"] == "SELL" and norm["symbol"]:
        held = (
            db.query(PositionCache)
            .filter(
                PositionCache.user_id == user.id,
                PositionCache.account_id == req.account_id,
                PositionCache.ticker == norm["symbol"],
                PositionCache.asset_type != "option",
            )
            .first()
        )
        if not held:
            warnings.append(f"No cached long position for {norm['symbol']} in {meta['account_name']}.")
        elif norm["quantity"] > held.units:
            warnings.append(
                f"Sell quantity ({norm['quantity']}) exceeds cached holdings ({held.units}) in {meta['account_name']}."
            )

    if ref_price is None:
        warnings.append("Live quote unavailable; estimated notional could not be computed.")

    return OrderPreviewResponse(
        valid=len(blocking) == 0,
        dry_run=bool(cfg.dry_run_mode),
        account_id=meta["account_id"],
        account_name=meta["account_name"],
        broker_name=meta["broker_name"],
        account_tradable=bool(meta["tradable"]),
        symbol=norm["symbol"],
        side=norm["side"],
        order_type=norm["order_type"],
        quantity=norm["quantity"],
        limit_price=norm["limit_price"],
        stop_price=norm["stop_price"],
        time_in_force=norm["time_in_force"],
        extended_hours=bool(req.extended_hours),
        reference_price=ref_price,
        estimated_notional=est_notional,
        max_order_notional=float(cfg.max_order_notional),
        quote=quote,
        warnings=warnings,
        blocking_errors=blocking,
    )


def place_order(user: AppUser, req: EquityOrderRequest, db: Session) -> WorkingOrder:
    preview = preview_order(user, req, db)
    if not preview.valid:
        reason = "; ".join(preview.blocking_errors)
        _log_audit(
            db,
            user_id=user.id,
            action="REJECTED",
            broker_name=preview.broker_name,
            account_id=preview.account_id,
            account_name=preview.account_name,
            symbol=preview.symbol,
            side=preview.side,
            order_type=preview.order_type,
            quantity=preview.quantity,
            limit_price=preview.limit_price,
            stop_price=preview.stop_price,
            time_in_force=preview.time_in_force,
            estimated_notional=preview.estimated_notional,
            dry_run=preview.dry_run,
            status="rejected",
            message=reason,
        )
        raise ValueError(reason)

    # Dry-run execution
    if preview.dry_run:
        order_id = f"DRY-{uuid.uuid4().hex[:10].upper()}"
        is_market = preview.order_type == "market"
        state = "filled" if is_market else "working"
        avg_price = preview.reference_price if is_market else None
        now = _now()
        row = DryRunOrder(
            id=order_id,
            user_id=user.id,
            account_id=preview.account_id,
            account_name=preview.account_name,
            broker_name=preview.broker_name,
            ticker=preview.symbol,
            side=preview.side,
            order_type=preview.order_type,
            quantity=preview.quantity,
            limit_price=preview.limit_price,
            stop_price=preview.stop_price,
            average_price=avg_price,
            time_in_force=preview.time_in_force,
            extended_hours=preview.extended_hours,
            state=state,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        order_out = _dry_run_to_working_order(row)
        _log_audit(
            db,
            user_id=user.id,
            action="PLACE",
            broker_name=preview.broker_name,
            account_id=preview.account_id,
            account_name=preview.account_name,
            symbol=preview.symbol,
            side=preview.side,
            order_type=preview.order_type,
            quantity=preview.quantity,
            limit_price=preview.limit_price,
            stop_price=preview.stop_price,
            time_in_force=preview.time_in_force,
            estimated_notional=preview.estimated_notional,
            dry_run=True,
            broker_order_id=order_id,
            status=state,
            message="Simulated order created in Dry-Run Mode.",
            raw_response=order_out.model_dump(),
        )
        return order_out

    # Live execution via BrokerManager (Schwab direct / Robinhood direct / SnapTrade)
    try:
        order_out, raw = broker_manager.place_equity_order(
            user=user,
            account_id=preview.account_id,
            account_name=preview.account_name,
            broker_name=preview.broker_name,
            symbol=preview.symbol,
            side=preview.side,
            order_type=preview.order_type,
            quantity=preview.quantity,
            time_in_force=preview.time_in_force,
            limit_price=preview.limit_price,
            stop_price=preview.stop_price,
            extended_hours=preview.extended_hours,
            estimated_notional=preview.estimated_notional,
        )
    except Exception as e:
        _log_audit(
            db,
            user_id=user.id,
            action="PLACE",
            broker_name=preview.broker_name,
            account_id=preview.account_id,
            account_name=preview.account_name,
            symbol=preview.symbol,
            side=preview.side,
            order_type=preview.order_type,
            quantity=preview.quantity,
            limit_price=preview.limit_price,
            stop_price=preview.stop_price,
            time_in_force=preview.time_in_force,
            estimated_notional=preview.estimated_notional,
            dry_run=False,
            status="error",
            message=str(e),
        )
        raise RuntimeError(f"Broker order placement failed: {e}") from e

    _log_audit(
        db,
        user_id=user.id,
        action="PLACE",
        broker_name=preview.broker_name,
        account_id=preview.account_id,
        account_name=preview.account_name,
        symbol=preview.symbol,
        side=preview.side,
        order_type=preview.order_type,
        quantity=preview.quantity,
        limit_price=preview.limit_price,
        stop_price=preview.stop_price,
        time_in_force=preview.time_in_force,
        estimated_notional=preview.estimated_notional,
        dry_run=False,
        broker_order_id=order_out.order_id,
        status=order_out.state,
        message=f"Live order submitted via {preview.broker_name}.",
        raw_response=raw,
    )
    return order_out


def get_open_orders(
    user: AppUser, db: Session, account_id: str | None = None
) -> list[WorkingOrder]:
    results: list[WorkingOrder] = []
    prefs = get_preferences_map(user.id, db)
    hidden_ids = get_hidden_account_ids(user.id, db, prefs=prefs)
    filter_all = not account_id or account_id.upper() == "ALL"

    # 1. Dry-run open orders from local DB
    dq = db.query(DryRunOrder).filter(
        DryRunOrder.user_id == user.id,
        DryRunOrder.state.in_(["working", "open"]),
    )
    if not filter_all:
        dq = dq.filter(DryRunOrder.account_id == account_id)
    elif hidden_ids:
        dq = dq.filter(DryRunOrder.account_id.notin_(hidden_ids))
    for row in dq.order_by(DryRunOrder.updated_at.desc()).all():
        wo = _dry_run_to_working_order(row)
        wo.account_name = resolve_display_name(row.account_id, row.account_name, prefs)
        results.append(wo)

    # 2. Live open orders from active broker accounts
    accounts_map = get_user_accounts_map(user, db)
    active_accounts = [
        (aid, meta)
        for aid, meta in accounts_map.items()
        if not meta.get("disabled")
        and (
            (not filter_all and aid == account_id)
            or (filter_all and not meta.get("is_hidden"))
        )
    ]
    for aid, meta in active_accounts:
        try:
            live_orders = broker_manager.get_open_orders(
                user, aid, meta["account_name"], meta["broker_name"]
            )
            results.extend(live_orders)
        except Exception:
            continue

    results.sort(key=lambda o: o.updated_at or "", reverse=True)
    return results


def cancel_order(user: AppUser, account_id: str, order_id: str, db: Session) -> dict[str, Any]:
    # Dry-run cancel
    if order_id.startswith("DRY-"):
        row = (
            db.query(DryRunOrder)
            .filter(DryRunOrder.user_id == user.id, DryRunOrder.id == order_id)
            .first()
        )
        if not row:
            raise LookupError(f"Dry-run order '{order_id}' not found.")
        row.state = "canceled"
        row.updated_at = _now()
        db.commit()
        _log_audit(
            db,
            user_id=user.id,
            action="CANCEL",
            broker_name=row.broker_name,
            account_id=row.account_id,
            account_name=row.account_name,
            symbol=row.ticker,
            side=row.side,
            order_type=row.order_type,
            quantity=row.quantity,
            limit_price=row.limit_price,
            stop_price=row.stop_price,
            time_in_force=row.time_in_force,
            dry_run=True,
            broker_order_id=order_id,
            status="canceled",
            message="Simulated order canceled.",
        )
        return {"success": True, "order_id": order_id, "state": "canceled", "dry_run": True}

    meta = resolve_account_meta(user, account_id, db)
    try:
        raw = broker_manager.cancel_order(user, account_id, order_id)
    except Exception as e:
        _log_audit(
            db,
            user_id=user.id,
            action="CANCEL",
            broker_name=meta["broker_name"],
            account_id=account_id,
            account_name=meta["account_name"],
            dry_run=False,
            broker_order_id=order_id,
            status="error",
            message=str(e),
        )
        raise RuntimeError(f"Broker cancel failed: {e}") from e

    _log_audit(
        db,
        user_id=user.id,
        action="CANCEL",
        broker_name=meta["broker_name"],
        account_id=account_id,
        account_name=meta["account_name"],
        dry_run=False,
        broker_order_id=order_id,
        status="canceled",
        message=f"Live order canceled via {meta['broker_name']}.",
        raw_response=raw,
    )
    return {"success": True, "order_id": order_id, "state": "canceled", "dry_run": False}


def replace_order(
    user: AppUser,
    account_id: str,
    order_id: str,
    req: ReplaceOrderRequest,
    db: Session,
) -> WorkingOrder:
    cfg = get_or_create_settings(user.id, db)
    norm, errors = validate_equity_order(
        symbol=req.symbol,
        side=req.side,
        order_type=req.order_type,
        quantity=req.quantity,
        limit_price=req.limit_price,
        stop_price=req.stop_price,
        time_in_force=req.time_in_force,
    )
    if req.extended_hours and not cfg.allow_extended_hours:
        errors.append("Extended-hours trading is disabled in Trading Safety Settings.")
    if errors:
        raise ValueError("; ".join(errors))

    ref_price = norm["limit_price"] or norm["stop_price"]
    if ref_price is None:
        quote = get_live_quote(user, norm["symbol"], db, account_id=account_id)
        ref_price = quote.last_price if quote else None
    est_notional = round(ref_price * norm["quantity"], 2) if ref_price else None

    if est_notional is not None and cfg.max_order_notional > 0 and est_notional > cfg.max_order_notional:
        raise ValueError(
            f"Replaced notional (${est_notional:,.2f}) exceeds Max Order Cap (${cfg.max_order_notional:,.2f})."
        )

    # Dry-run replace
    if order_id.startswith("DRY-"):
        row = (
            db.query(DryRunOrder)
            .filter(DryRunOrder.user_id == user.id, DryRunOrder.id == order_id)
            .first()
        )
        if not row:
            raise LookupError(f"Dry-run order '{order_id}' not found.")
        is_market = norm["order_type"] == "market"
        row.order_type = norm["order_type"]
        row.quantity = norm["quantity"]
        row.limit_price = norm["limit_price"]
        row.stop_price = norm["stop_price"]
        row.time_in_force = norm["time_in_force"]
        row.extended_hours = bool(req.extended_hours)
        row.state = "filled" if is_market else "working"
        row.average_price = ref_price if is_market else None
        row.updated_at = _now()
        db.commit()
        db.refresh(row)

        order_out = _dry_run_to_working_order(row)
        _log_audit(
            db,
            user_id=user.id,
            action="REPLACE",
            broker_name=row.broker_name,
            account_id=row.account_id,
            account_name=row.account_name,
            symbol=row.ticker,
            side=row.side,
            order_type=row.order_type,
            quantity=row.quantity,
            limit_price=row.limit_price,
            stop_price=row.stop_price,
            time_in_force=row.time_in_force,
            estimated_notional=est_notional,
            dry_run=True,
            broker_order_id=order_id,
            status=row.state,
            message="Simulated order replaced.",
            raw_response=order_out.model_dump(),
        )
        return order_out

    # Live replace via BrokerManager
    meta = resolve_account_meta(user, account_id, db)
    try:
        order_out, raw = broker_manager.replace_equity_order(
            user=user,
            account_id=account_id,
            account_name=meta["account_name"],
            broker_name=meta["broker_name"],
            order_id=order_id,
            symbol=norm["symbol"],
            side=norm["side"],
            order_type=norm["order_type"],
            quantity=norm["quantity"],
            time_in_force=norm["time_in_force"],
            limit_price=norm["limit_price"],
            stop_price=norm["stop_price"],
            extended_hours=bool(req.extended_hours),
            estimated_notional=est_notional,
        )
    except Exception as e:
        _log_audit(
            db,
            user_id=user.id,
            action="REPLACE",
            broker_name=meta["broker_name"],
            account_id=account_id,
            account_name=meta["account_name"],
            symbol=norm["symbol"],
            side=norm["side"],
            order_type=norm["order_type"],
            quantity=norm["quantity"],
            limit_price=norm["limit_price"],
            stop_price=norm["stop_price"],
            time_in_force=norm["time_in_force"],
            estimated_notional=est_notional,
            dry_run=False,
            broker_order_id=order_id,
            status="error",
            message=str(e),
        )
        raise RuntimeError(f"Broker replace failed: {e}") from e

    _log_audit(
        db,
        user_id=user.id,
        action="REPLACE",
        broker_name=meta["broker_name"],
        account_id=account_id,
        account_name=meta["account_name"],
        symbol=norm["symbol"],
        side=norm["side"],
        order_type=norm["order_type"],
        quantity=norm["quantity"],
        limit_price=norm["limit_price"],
        stop_price=norm["stop_price"],
        time_in_force=norm["time_in_force"],
        estimated_notional=est_notional,
        dry_run=False,
        broker_order_id=order_out.order_id,
        status=order_out.state,
        message=f"Live order {order_id} replaced via {meta['broker_name']}.",
        raw_response=raw,
    )
    return order_out


# ---------------------------------------------------------------------------
# Recurring Buys (Robinhood direct + Schwab software-scheduled + Guardrails)
# ---------------------------------------------------------------------------

VALID_RECURRING_FREQUENCIES = {"daily", "weekly", "biweekly", "monthly"}
VALID_RECURRING_STATES = {"active", "paused"}


def get_recurring_schedules(
    user: AppUser,
    db: Session,
    account_id: str | None = None,
) -> list[RecurringSchedule]:
    prefs = get_preferences_map(user.id, db)
    hidden_ids = get_hidden_account_ids(user.id, db, prefs=prefs)
    filter_all = not account_id or account_id.upper() == "ALL"

    out: list[RecurringSchedule] = []

    # 1. Robinhood direct schedules (unless explicitly filtered to a non-RH account)
    if filter_all or (account_id and account_id.startswith("RH_")):
        try:
            rh_rows = broker_manager.get_recurring_schedules(account_id=account_id)
        except Exception:
            if not filter_all:
                raise
            rh_rows = []
        for r in rh_rows:
            aid = r.get("account_id") or ""
            if filter_all and aid in hidden_ids:
                continue
            item = dict(r)
            item["account_name"] = resolve_display_name(aid, item.get("account_name") or aid, prefs)
            item.setdefault("execution_mode", "broker")
            out.append(RecurringSchedule(**item))

    # 2. Schwab software-managed schedules (unless explicitly filtered to a non-Schwab account)
    if filter_all or (account_id and account_id.startswith("SCHWAB_")):
        sw_rows = list_software_schedules(
            user.id,
            db,
            account_id=None if filter_all else account_id,
        )
        for sw in sw_rows:
            if filter_all and sw.account_id in hidden_ids:
                continue
            display_name = resolve_display_name(sw.account_id, sw.account_name, prefs)
            out.append(RecurringSchedule(**schedule_row_to_dict(sw, account_name_override=display_name)))

    out.sort(key=lambda s: (0 if s.state == "active" else 1, s.ticker, s.account_name))
    return out


def create_recurring_schedule(
    user: AppUser,
    req: RecurringCreateRequest,
    db: Session,
) -> RecurringSchedule:
    cfg = get_or_create_settings(user.id, db)
    meta = resolve_account_meta(user, req.account_id, db)
    sym = (req.symbol or "").strip().upper()
    freq = (req.frequency or "daily").strip().lower()
    amt = round(float(req.amount or 0.0), 2)

    is_rh = req.account_id.startswith("RH_")
    is_schwab = req.account_id.startswith("SCHWAB_")
    broker_label = "Schwab" if is_schwab else ("Robinhood" if is_rh else meta["broker_name"])
    exec_mode = "software" if is_schwab else "broker"

    errors: list[str] = []
    if not sym or len(sym) > 12:
        errors.append("Valid equity ticker symbol is required.")
    if amt < 1.0:
        errors.append("Recurring buy amount must be at least $1.00.")
    if freq not in VALID_RECURRING_FREQUENCIES:
        errors.append(f"Frequency must be one of: {', '.join(sorted(VALID_RECURRING_FREQUENCIES))}.")
    if cfg.max_order_notional > 0 and amt > cfg.max_order_notional:
        errors.append(
            f"Recurring buy amount (${amt:,.2f}) exceeds Max Order Cap (${cfg.max_order_notional:,.2f})."
        )
    if not (is_rh or is_schwab):
        errors.append("Recurring buys are supported on direct Robinhood and Charles Schwab accounts only.")

    start_iso: str | None = req.start_date
    next_iso: str | None = req.start_date
    if is_schwab and not errors:
        try:
            start_iso, next_iso = compute_initial_dates(req.start_date)
        except ValueError as e:
            errors.append(str(e))

    if errors:
        reason = "; ".join(errors)
        _log_audit(
            db,
            user_id=user.id,
            action="REJECTED",
            broker_name=broker_label,
            account_id=req.account_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type=f"recurring_{freq}",
            estimated_notional=amt,
            dry_run=bool(cfg.dry_run_mode),
            status="rejected",
            message=reason,
        )
        raise ValueError(reason)

    if cfg.dry_run_mode:
        sim_id = f"DRY-REC-{uuid.uuid4().hex[:8].upper()}"
        now_iso = _now().isoformat()
        sched = RecurringSchedule(
            id=sim_id,
            broker_name=broker_label,
            account_id=req.account_id,
            account_name=meta["account_name"],
            ticker=sym,
            state="active",
            frequency=freq,
            amount=amt,
            source_of_funds=(req.source_of_funds or "buying_power").lower(),
            start_date=start_iso or _now().date().isoformat(),
            next_investment_date=next_iso or _now().date().isoformat(),
            total_invested=0.0,
            updated_at=now_iso,
            dry_run=True,
            execution_mode=exec_mode,
        )
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_CREATE",
            broker_name=broker_label,
            account_id=req.account_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type=f"recurring_{freq}",
            estimated_notional=amt,
            dry_run=True,
            broker_order_id=sim_id,
            status="simulated",
            message=f"Dry-Run: would create ${amt:.2f} {freq} recurring buy for {sym} on {broker_label}.",
            raw_response=sched.model_dump(),
        )
        return sched

    if is_schwab:
        raw_acct_name = meta.get("raw_account_name") or meta["account_name"]
        row = create_software_schedule(
            user_id=user.id,
            account_id=req.account_id,
            account_name=raw_acct_name,
            broker_name="Schwab",
            symbol=sym,
            amount=amt,
            frequency=freq,
            start_date=req.start_date,
            source_of_funds=req.source_of_funds or "buying_power",
            db=db,
        )
        sched = RecurringSchedule(**schedule_row_to_dict(row, account_name_override=meta["account_name"]))
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_CREATE",
            broker_name="Schwab",
            account_id=sched.account_id,
            account_name=sched.account_name,
            symbol=sched.ticker,
            side="BUY",
            order_type=f"recurring_{sched.frequency}",
            estimated_notional=sched.amount,
            dry_run=False,
            broker_order_id=sched.id,
            status=sched.state,
            message=(
                f"Created software-scheduled ${sched.amount:.2f} {sched.frequency} recurring buy "
                f"for {sched.ticker} on Schwab (next buy: {sched.next_investment_date})."
            ),
            raw_response=sched.model_dump(),
        )
        return sched

    try:
        norm, raw = broker_manager.create_recurring_schedule(
            account_id=req.account_id,
            symbol=sym,
            amount=amt,
            frequency=freq,
            start_date=req.start_date,
            source_of_funds=req.source_of_funds or "buying_power",
        )
    except Exception as e:
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_CREATE",
            broker_name="Robinhood",
            account_id=req.account_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type=f"recurring_{freq}",
            estimated_notional=amt,
            dry_run=False,
            status="error",
            message=str(e),
        )
        raise RuntimeError(f"Failed to create recurring buy: {e}") from e

    sched = RecurringSchedule(**norm)
    _log_audit(
        db,
        user_id=user.id,
        action="RECURRING_CREATE",
        broker_name="Robinhood",
        account_id=sched.account_id,
        account_name=sched.account_name,
        symbol=sched.ticker,
        side="BUY",
        order_type=f"recurring_{sched.frequency}",
        estimated_notional=sched.amount,
        dry_run=False,
        broker_order_id=sched.id,
        status=sched.state,
        message=f"Created live ${sched.amount:.2f} {sched.frequency} recurring buy for {sched.ticker}.",
        raw_response=raw,
    )
    return sched


def update_recurring_schedule(
    user: AppUser,
    schedule_id: str,
    req: RecurringUpdateRequest,
    db: Session,
) -> RecurringSchedule:
    cfg = get_or_create_settings(user.id, db)
    state = req.state.strip().lower() if req.state is not None else None
    freq = req.frequency.strip().lower() if req.frequency is not None else None
    amt = round(float(req.amount), 2) if req.amount is not None else None

    if state is not None and state not in VALID_RECURRING_STATES:
        raise ValueError("State must be 'active' or 'paused'.")
    if freq is not None and freq not in VALID_RECURRING_FREQUENCIES:
        raise ValueError(f"Frequency must be one of: {', '.join(sorted(VALID_RECURRING_FREQUENCIES))}.")
    if amt is not None:
        if amt < 1.0:
            raise ValueError("Recurring buy amount must be at least $1.00.")
        if cfg.max_order_notional > 0 and amt > cfg.max_order_notional:
            raise ValueError(
                f"Recurring buy amount (${amt:,.2f}) exceeds Max Order Cap (${cfg.max_order_notional:,.2f})."
            )
    if state is None and freq is None and amt is None:
        raise ValueError("Provide at least one field to update (state, amount, or frequency).")

    sw_row = get_software_schedule(user.id, schedule_id, db)
    is_schwab = bool(
        sw_row is not None
        or is_software_schedule_id(schedule_id)
        or (req.account_id or "").startswith("SCHWAB_")
    )
    broker_label = "Schwab" if is_schwab else "Robinhood"
    acct_id = (sw_row.account_id if sw_row else None) or req.account_id or ("SCHWAB" if is_schwab else "RH")
    meta = resolve_account_meta(user, acct_id, db)
    sym = (req.symbol or (sw_row.ticker if sw_row else "") or "").upper() or None

    if cfg.dry_run_mode:
        changes = ", ".join(
            part
            for part in [
                f"state={state}" if state else "",
                f"amount=${amt:.2f}" if amt is not None else "",
                f"frequency={freq}" if freq else "",
            ]
            if part
        )
        sched = RecurringSchedule(
            id=schedule_id,
            broker_name=broker_label,
            account_id=acct_id,
            account_name=meta["account_name"],
            ticker=sym or "N/A",
            state=state or (sw_row.state if sw_row else "active"),
            frequency=freq or (sw_row.frequency if sw_row else "daily"),
            amount=amt if amt is not None else (float(sw_row.amount) if sw_row else 0.0),
            next_investment_date=sw_row.next_investment_date if sw_row else None,
            updated_at=_now().isoformat(),
            dry_run=True,
            execution_mode="software" if is_schwab else "broker",
        )
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_UPDATE",
            broker_name=broker_label,
            account_id=acct_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type=f"recurring_{freq}" if freq else "recurring",
            estimated_notional=amt,
            dry_run=True,
            broker_order_id=schedule_id,
            status="simulated",
            message=f"Dry-Run: would update {broker_label} recurring schedule ({changes}).",
        )
        return sched

    if is_schwab:
        if sw_row is None:
            raise LookupError(f"Schwab recurring schedule '{schedule_id}' not found.")
        updated = update_software_schedule(
            sw_row,
            db,
            state=state,
            amount=amt,
            frequency=freq,
        )
        prefs = get_preferences_map(user.id, db)
        display_name = resolve_display_name(updated.account_id, updated.account_name, prefs)
        sched = RecurringSchedule(**schedule_row_to_dict(updated, account_name_override=display_name))
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_UPDATE",
            broker_name="Schwab",
            account_id=sched.account_id,
            account_name=sched.account_name,
            symbol=sched.ticker,
            side="BUY",
            order_type=f"recurring_{sched.frequency}",
            estimated_notional=sched.amount,
            dry_run=False,
            broker_order_id=sched.id,
            status=sched.state,
            message=(
                f"Updated Schwab software recurring buy {sched.ticker} -> {sched.state} "
                f"(${sched.amount:.2f} {sched.frequency})."
            ),
            raw_response=sched.model_dump(),
        )
        return sched

    try:
        norm, raw = broker_manager.update_recurring_schedule(
            schedule_id=schedule_id,
            state=state,
            amount=amt,
            frequency=freq,
        )
    except Exception as e:
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_UPDATE",
            broker_name="Robinhood",
            account_id=acct_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type=f"recurring_{freq}" if freq else "recurring",
            estimated_notional=amt,
            dry_run=False,
            broker_order_id=schedule_id,
            status="error",
            message=str(e),
        )
        raise RuntimeError(f"Failed to update recurring buy: {e}") from e

    sched = RecurringSchedule(**norm)
    _log_audit(
        db,
        user_id=user.id,
        action="RECURRING_UPDATE",
        broker_name="Robinhood",
        account_id=sched.account_id,
        account_name=sched.account_name,
        symbol=sched.ticker or sym,
        side="BUY",
        order_type=f"recurring_{sched.frequency}",
        estimated_notional=sched.amount,
        dry_run=False,
        broker_order_id=sched.id,
        status=sched.state,
        message=f"Updated live recurring buy {sched.ticker} -> {sched.state} (${sched.amount:.2f} {sched.frequency}).",
        raw_response=raw,
    )
    return sched


def delete_recurring_schedule(
    user: AppUser,
    schedule_id: str,
    db: Session,
    account_id: str | None = None,
    symbol: str | None = None,
) -> dict[str, Any]:
    cfg = get_or_create_settings(user.id, db)
    sw_row = get_software_schedule(user.id, schedule_id, db)
    is_schwab = bool(
        sw_row is not None
        or is_software_schedule_id(schedule_id)
        or (account_id or "").startswith("SCHWAB_")
    )
    broker_label = "Schwab" if is_schwab else "Robinhood"
    acct_id = (sw_row.account_id if sw_row else None) or account_id or ("SCHWAB" if is_schwab else "RH")
    meta = resolve_account_meta(user, acct_id, db)
    sym = (symbol or (sw_row.ticker if sw_row else "") or "").upper() or None

    if cfg.dry_run_mode:
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_DELETE",
            broker_name=broker_label,
            account_id=acct_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type="recurring",
            dry_run=True,
            broker_order_id=schedule_id,
            status="simulated",
            message=f"Dry-Run: would delete {broker_label} recurring schedule {schedule_id}.",
        )
        return {"success": True, "id": schedule_id, "dry_run": True}

    if is_schwab:
        if sw_row is None or sw_row.state == "canceled":
            raise LookupError(f"Schwab recurring schedule '{schedule_id}' not found.")
        delete_software_schedule(sw_row, db)
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_DELETE",
            broker_name="Schwab",
            account_id=sw_row.account_id,
            account_name=meta["account_name"],
            symbol=sw_row.ticker,
            side="BUY",
            order_type=f"recurring_{sw_row.frequency}",
            estimated_notional=sw_row.amount,
            dry_run=False,
            broker_order_id=schedule_id,
            status="deleted",
            message=f"Deleted Schwab software recurring schedule {schedule_id} ({sw_row.ticker}).",
        )
        return {"success": True, "id": schedule_id, "dry_run": False}

    try:
        raw = broker_manager.delete_recurring_schedule(schedule_id=schedule_id)
    except Exception as e:
        _log_audit(
            db,
            user_id=user.id,
            action="RECURRING_DELETE",
            broker_name="Robinhood",
            account_id=acct_id,
            account_name=meta["account_name"],
            symbol=sym,
            side="BUY",
            order_type="recurring",
            dry_run=False,
            broker_order_id=schedule_id,
            status="error",
            message=str(e),
        )
        raise RuntimeError(f"Failed to delete recurring buy: {e}") from e

    _log_audit(
        db,
        user_id=user.id,
        action="RECURRING_DELETE",
        broker_name="Robinhood",
        account_id=acct_id,
        account_name=meta["account_name"],
        symbol=sym,
        side="BUY",
        order_type="recurring",
        dry_run=False,
        broker_order_id=schedule_id,
        status="deleted",
        message=f"Deleted live recurring schedule {schedule_id}.",
        raw_response=raw,
    )
    return {"success": True, "id": schedule_id, "dry_run": False}

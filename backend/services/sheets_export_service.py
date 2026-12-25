"""
Google Sheets Dashboard Export Service.

Exports the fresh_start dashboard (Overview, Portfolio, Signals, Orders, Recurring)
to a private Google Sheet using gspread + Google Sheets API v4 formatting.

Run directly via CLI:
    cd backend && ../.venv/bin/python -m services.sheets_export_service --dry-run
    cd backend && ../.venv/bin/python -m services.sheets_export_service
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from config import settings
from models.database import SessionLocal
from models.orm_models import (
    AccountActivity,
    AppUser,
    Group,
    HistoricalSnapshot,
    Note,
    PositionCache,
    PositionGroup,
    TickerDetails,
    TickerFundamentals,
    TickerMarketData,
)
from services.account_prefs_service import (
    get_hidden_account_ids,
    get_preferences_map,
    resolve_display_name,
)
from services.activity_service import query_trade_stats
from services.brokers import broker_manager
from services.signals_service import compute_signals
from services.trading_service import _infer_broker_from_name

log = logging.getLogger("sheets_export")

TAB_ORDER = ["Overview", "Portfolio", "Signals", "Orders", "Recurring", "Signals Guide"]
AI_REVIEW_TAB = "AI Review"
AI_REVIEW_HEADERS = ["Ticker", "AI Context", "Last Reviewed"]

_SIGNAL_LABELS = {
    "dislocation": "Value Dislocation",
    "accumulate": "Accumulate",
    "trim": "Trim Candidate",
    "hold": "Hold / Neutral",
}

_FREQ_LABELS = {
    "daily": "Daily",
    "weekly": "Weekly",
    "biweekly": "Bi-weekly",
    "monthly": "Monthly",
}

_STATE_LABELS = {
    "active": "Active",
    "paused": "Paused",
    "canceled": "Canceled",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_market_open_now() -> bool:
    et = datetime.now(timezone.utc).astimezone(ZoneInfo("America/New_York"))
    if et.weekday() >= 5:
        return False
    mins = et.hour * 60 + et.minute
    return 9 * 60 + 30 <= mins < 16 * 60


def _local_now_str() -> str:
    try:
        tz = ZoneInfo(settings.GOOGLE_SHEETS_TIMEZONE)
    except Exception:
        tz = ZoneInfo("America/Los_Angeles")
    dt = datetime.now(timezone.utc).astimezone(tz)
    return dt.strftime("%Y-%m-%d %H:%M %Z")


def _normalize_broker(raw: str | None, account_name: str = "") -> str:
    label = (raw or "").strip() or _infer_broker_from_name(account_name)
    low = label.lower()
    if "robinhood" in low:
        return "Robinhood"
    if "schwab" in low:
        return "Charles Schwab"
    if "vanguard" in low:
        return "Vanguard"
    if "fidelity" in low:
        return "Fidelity"
    return label or "Other"


def _num(val: Any, digits: int = 2) -> float | str:
    if val is None:
        return ""
    try:
        f = float(val)
        return round(f, digits)
    except (TypeError, ValueError):
        return ""


def _pct_decimal(pct_val: Any, digits: int = 6) -> float | str:
    """Convert a percentage number (e.g. 12.34 meaning 12.34%) to a decimal (0.1234)
    so Google Sheets native percentage number formats and sorting work properly."""
    if pct_val is None:
        return ""
    try:
        return round(float(pct_val) / 100.0, digits)
    except (TypeError, ValueError):
        return ""


def _fmt_dt(dt: datetime | str | None, tz_name: str | None = None) -> str:
    if not dt:
        return ""
    if isinstance(dt, str):
        return dt[:16].replace("T", " ")
    try:
        tz = ZoneInfo(tz_name or settings.GOOGLE_SHEETS_TIMEZONE)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return dt.strftime("%Y-%m-%d %H:%M")


def _rgb(r: int, g: int, b: int) -> dict[str, float]:
    return {"red": round(r / 255.0, 4), "green": round(g / 255.0, 4), "blue": round(b / 255.0, 4)}


def is_sheets_export_configured() -> bool:
    sheet_id = (settings.GOOGLE_SHEETS_DASHBOARD_ID or "").strip()
    creds_path = os.path.expanduser(settings.GOOGLE_CREDS_PATH)
    return bool(sheet_id) and os.path.isfile(creds_path)


# ---------------------------------------------------------------------------
# 1. Snapshot Assembly (DB cache + broker metadata)
# ---------------------------------------------------------------------------

def build_dashboard_snapshot(db: Session, user: AppUser) -> dict[str, Any]:
    """Build complete dashboard snapshot from local DB cache + active providers."""
    updated_at = _local_now_str()
    market_status = "Open" if _is_market_open_now() else "Closed"

    # --- Account Preferences (visibility & custom display names) ---
    acct_prefs = get_preferences_map(user.id, db)
    hidden_account_ids = get_hidden_account_ids(user.id, db, prefs=acct_prefs)

    # --- Load Positions & Enrichment ---
    pos_q = db.query(PositionCache).filter(PositionCache.user_id == user.id)
    if hidden_account_ids:
        pos_q = pos_q.filter(PositionCache.account_id.notin_(hidden_account_ids))
    cache_rows = pos_q.all()
    tickers = {r.ticker for r in cache_rows if r.asset_type != "cash"}

    market_map = (
        {r.ticker: r for r in db.query(TickerMarketData).filter(TickerMarketData.ticker.in_(tickers)).all()}
        if tickers
        else {}
    )
    details_map = (
        {r.ticker: r for r in db.query(TickerDetails).filter(TickerDetails.ticker.in_(tickers)).all()}
        if tickers
        else {}
    )
    fund_map = (
        {r.ticker: r for r in db.query(TickerFundamentals).filter(TickerFundamentals.ticker.in_(tickers)).all()}
        if tickers
        else {}
    )
    notes_map = {
        (n.ticker, n.account_id): n
        for n in db.query(Note).filter(Note.user_id == user.id).all()
    }
    group_by_ticker: dict[str, str] = {}
    for pg in db.query(PositionGroup).join(Group).filter(Group.user_id == user.id).all():
        group_by_ticker[pg.ticker.upper()] = pg.group.name

    trade_stats = query_trade_stats(user.id, 5, db)

    # Active account IDs from positions_cache (plus broker_manager if available), excluding hidden
    active_account_ids: set[str] = {r.account_id for r in cache_rows}
    broker_by_account: dict[str, str] = {}
    try:
        for acct in broker_manager.get_accounts(user):
            aid = acct["id"]
            broker_by_account[aid] = _normalize_broker(
                acct.get("broker_name") or acct.get("institution_name"),
                acct.get("name", ""),
            )
            if aid not in hidden_account_ids:
                active_account_ids.add(aid)
    except Exception as exc:
        log.warning("sheets_export: broker_manager.get_accounts warning: %s", exc)

    positions: list[dict[str, Any]] = []
    for row in cache_rows:
        t = row.ticker.upper()
        md = market_map.get(t)
        det = details_map.get(t)
        fund = fund_map.get(t)
        note = notes_map.get((t, row.account_id)) or notes_map.get((t, None))
        group_name = group_by_ticker.get(t, "Ungrouped") if row.asset_type != "cash" else "Cash"
        broker_name = broker_by_account.get(row.account_id) or _normalize_broker(None, row.account_name)

        # Match routers/portfolio.py authoritative yfinance pricing for stocks/ETFs/crypto
        price = float(row.price or 0.0)
        units = float(row.units or 0.0)
        avg_cost = float(row.cost_basis or 0.0)
        market_value = float(row.market_value or 0.0)
        unrealized_pnl = float(row.unrealized_pnl or 0.0)
        unrealized_pnl_pct = float(row.unrealized_pnl_pct or 0.0)

        if (
            md
            and md.market_price
            and md.market_price > 0
            and row.asset_type not in ("option", "cash")
        ):
            price = float(md.market_price)
            market_value = round(price * units, 4)
            unrealized_pnl = round((price - avg_cost) * units, 2) if avg_cost else 0.0
            unrealized_pnl_pct = (
                round((price - avg_cost) / avg_cost * 100.0, 2) if avg_cost else 0.0
            )

        if row.asset_type == "cash":
            cost_basis_total = round(market_value, 2)
            day_change_dollar = 0.0
            day_change_pct = 0.0
        else:
            cost_basis_total = round(avg_cost * abs(units), 2) if avg_cost else None
            if md and md.prev_close and md.prev_close > 0 and row.asset_type != "option":
                day_change_dollar = round((price - float(md.prev_close)) * units, 2)
                day_change_pct = float(md.day_change_pct) if md.day_change_pct is not None else None
            else:
                day_change_dollar = None
                day_change_pct = None

        if row.asset_type == "option":
            exp_short = (row.expiry_date or "")[:10]
            dte_part = f" ({row.days_to_expiry}d)" if row.days_to_expiry is not None else ""
            desc = f"{row.option_type or ''} ${row.strike_price or ''} {exp_short}{dte_part}".strip()
        else:
            desc = (det.name if (det and det.name) else None) or row.description or t

        lo_52 = float(md.week_52_low) if (md and md.week_52_low) else None
        hi_52 = float(md.week_52_high) if (md and md.week_52_high) else None
        pos_52w = (
            round(max(0.0, min(1.0, (price - lo_52) / (hi_52 - lo_52))), 4)
            if (lo_52 and hi_52 and hi_52 > lo_52 and price > 0 and row.asset_type != "option")
            else None
        )

        ts = trade_stats.get(t) or {}
        buys_avg = ts.get("buys", {}).get("avg_price") if ts.get("buys") else None
        sells_avg = ts.get("sells", {}).get("avg_price") if ts.get("sells") else None

        positions.append(
            {
                "ticker": t,
                "description": desc,
                "asset_type": (row.asset_type or "stock").upper(),
                "broker": broker_name,
                "account_id": row.account_id,
                "account": resolve_display_name(row.account_id, row.account_name, acct_prefs),
                "group": group_name,
                "units": units,
                "price": price,
                "day_change_dollar": day_change_dollar,
                "day_change_pct": day_change_pct,
                "avg_cost": avg_cost if row.asset_type != "cash" else None,
                "market_value": round(market_value, 2),
                "cost_basis_total": cost_basis_total,
                "unrealized_pnl": round(unrealized_pnl, 2),
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "rsi": float(md.rsi) if (md and md.rsi is not None and row.asset_type != "option") else None,
                "week_52_low": lo_52 if row.asset_type != "option" else None,
                "week_52_high": hi_52 if row.asset_type != "option" else None,
                "range_52w_pos": pos_52w,
                "one_week_change": float(md.one_week_change) if (md and md.one_week_change is not None and row.asset_type != "option") else None,
                "one_month_change": float(md.one_month_change) if (md and md.one_month_change is not None and row.asset_type != "option") else None,
                "one_year_change": float(md.one_year_change) if (md and md.one_year_change is not None and row.asset_type != "option") else None,
                "pe_ratio": float(fund.pe_ratio) if (fund and fund.pe_ratio is not None) else None,
                "ps_ratio": float(fund.ps_ratio) if (fund and fund.ps_ratio is not None) else None,
                "revenue_growth": float(fund.revenue_growth) if (fund and fund.revenue_growth is not None) else None,
                "sector": det.sector if det else "",
                "last_5_buys_avg": buys_avg,
                "last_5_sells_avg": sells_avg,
                "note": (note.note_text or "").strip() if note else "",
            }
        )

    positions.sort(key=lambda p: (p["asset_type"] == "CASH", -float(p["market_value"] or 0.0), p["ticker"]))

    # --- Signals (2Y lookback, identical to /signals default) ---
    signals_resp = compute_signals(user=user, db=db, account_id=None, lookback_days=730)
    signals_rows: list[dict[str, Any]] = []
    for item in signals_resp.items:
        signals_rows.append(
            {
                "ticker": item.ticker,
                "description": item.description,
                "signal": _SIGNAL_LABELS.get(item.signal, item.signal),
                "accumulate_score": item.accumulate_score,
                "trim_score": item.trim_score,
                "val_percentile": item.val_percentile,
                "pe_current": item.pe_current,
                "pe_median": item.pe_median,
                "ps_current": item.ps_current,
                "ps_median": item.ps_median,
                "revenue_growth_pct": item.revenue_growth_pct,
                "ni_growth_pct": item.ni_growth_pct,
                "forward_pe": item.forward_pe,
                "forward_rev_growth": item.forward_rev_growth,
                "eps_rev_30d": item.eps_rev_30d,
                "price": item.price,
                "drawdown_pct": item.drawdown_pct,
                "range_52w_pct": item.range_52w_pct,
                "rsi": item.rsi,
                "vs_recent_buy_pct": item.vs_recent_buy_pct,
                "weight_pct": item.portfolio_weight_pct,
                "market_value": item.market_value,
                "unrealized_pnl_pct": item.unrealized_pnl_pct,
                "accounts": ", ".join(item.accounts),
                "group": group_by_ticker.get(item.ticker.upper(), "Ungrouped"),
                "reasons": " • ".join(item.reasons),
            }
        )

    # --- Orders (Filled BUY/SELL from account_activities, deduplicated to active accounts) ---
    orders_q = (
        db.query(AccountActivity)
        .filter(
            AccountActivity.user_id == user.id,
            AccountActivity.type.in_(["BUY", "SELL"]),
            AccountActivity.ticker.isnot(None),
        )
    )
    if hidden_account_ids:
        orders_q = orders_q.filter(AccountActivity.account_id.notin_(hidden_account_ids))
    if active_account_ids:
        orders_q = orders_q.filter(AccountActivity.account_id.in_(active_account_ids))
    raw_orders = (
        orders_q.order_by(AccountActivity.trade_date.desc())
        .limit(settings.GOOGLE_SHEETS_ORDERS_LIMIT)
        .all()
    )

    orders_rows: list[dict[str, Any]] = []
    for o in raw_orders:
        qty = abs(float(o.units)) if o.units is not None else 0.0
        px = float(o.price) if o.price is not None else None
        total_val = round(qty * px, 2) if (qty and px is not None) else (
            round(abs(float(o.amount)), 2) if o.amount is not None else None
        )
        raw_acct_name = o.account_name or o.account_id
        broker_name = broker_by_account.get(o.account_id) or _normalize_broker(None, raw_acct_name)
        acct_name = resolve_display_name(o.account_id, raw_acct_name, acct_prefs)
        orders_rows.append(
            {
                "date": _fmt_dt(o.trade_date),
                "ticker": (o.ticker or "").upper(),
                "broker": broker_name,
                "account": acct_name,
                "action": (o.type or "").upper(),
                "order_type": "Market",
                "qty": qty,
                "price": px,
                "total_value": total_val,
                "fee": float(o.fee) if o.fee is not None else 0.0,
                "status": "Filled",
                "description": (o.description or o.ticker or "").strip(),
            }
        )

    # --- Recurring Investment Schedules (Active & Paused: Robinhood + Schwab software) ---
    recurring_rows: list[dict[str, Any]] = []
    recurring_status = "OK"
    try:
        from services.recurring_scheduler_service import (
            list_software_schedules,
            schedule_row_to_dict,
        )

        raw_scheds: list[dict[str, Any]] = []
        rh_err: str | None = None
        try:
            raw_scheds.extend(broker_manager.get_recurring_schedules())
        except Exception as exc:
            rh_err = str(exc)
            log.warning("sheets_export: Robinhood recurring schedules fetch failed: %s", exc)

        sw_rows = list_software_schedules(user.id, db)
        for sw in sw_rows:
            raw_scheds.append(schedule_row_to_dict(sw))

        if rh_err and not raw_scheds:
            raise RuntimeError(rh_err)

        for s in raw_scheds:
            state_raw = (s.get("state") or "").lower()
            if state_raw == "canceled":
                continue
            sched_acct_id = s.get("account_id") or ""
            if sched_acct_id in hidden_account_ids:
                continue
            raw_sched_acct_name = s.get("account_name") or sched_acct_id
            ticker = (s.get("ticker") or "").upper()
            recurring_rows.append(
                {
                    "ticker": ticker,
                    "state": _STATE_LABELS.get(state_raw, state_raw.title() or "Unknown"),
                    "broker": _normalize_broker(s.get("broker_name"), raw_sched_acct_name),
                    "account": resolve_display_name(sched_acct_id, raw_sched_acct_name, acct_prefs),
                    "group": group_by_ticker.get(ticker, "Ungrouped"),
                    "frequency": _FREQ_LABELS.get((s.get("frequency") or "").lower(), (s.get("frequency") or "").title()),
                    "amount": float(s.get("amount") or 0.0),
                    "source_of_funds": (s.get("source_of_funds") or "buying_power").replace("_", " ").title(),
                    "start_date": (s.get("start_date") or "")[:10],
                    "next_investment_date": (s.get("next_investment_date") or "")[:10],
                    "total_invested": float(s.get("total_invested") or 0.0),
                    "total_purchased_quantity": s.get("total_purchased_quantity"),
                    "paused_reason": s.get("paused_reason") or "",
                    "updated_at": _fmt_dt(s.get("updated_at")),
                }
            )
        recurring_rows.sort(key=lambda r: (0 if r["state"] == "Active" else 1, r["ticker"], r["account"]))
        recurring_status = f"OK ({len(recurring_rows)} schedules)"
    except Exception as exc:
        recurring_status = f"Unavailable: {str(exc)[:120]}"
        log.warning("sheets_export: recurring schedules fetch failed: %s", exc)

    # --- Provider Status (for Overview) ---
    provider_rows: list[dict[str, Any]] = []
    provider_summary_parts: list[str] = []
    try:
        status_payload = broker_manager.get_status(user)
        for pid, st in (status_payload.get("providers") or {}).items():
            enabled = bool(st.get("enabled"))
            auth = bool(st.get("authenticated"))
            accts_n = int(st.get("account_count") or 0)
            notes: list[str] = []
            if st.get("refresh_expires_in_days") is not None:
                notes.append(f"Refresh token expires in {st['refresh_expires_in_days']}d")
            elif st.get("refresh_expired"):
                notes.append("Refresh token EXPIRED — re-auth needed")
            if st.get("username"):
                notes.append(f"User: {st['username']}")
            err = st.get("last_error") or ""
            provider_rows.append(
                {
                    "provider": st.get("display_name") or pid.title(),
                    "enabled": "Yes" if enabled else "No",
                    "authenticated": "Yes" if auth else "No",
                    "accounts": accts_n,
                    "notes": "; ".join(notes),
                    "error": err[:150],
                }
            )
            if enabled:
                provider_summary_parts.append(f"{st.get('display_name') or pid.title()}: {'OK' if auth else 'Auth Needed'}")
    except Exception as exc:
        log.warning("sheets_export: broker_manager.get_status warning: %s", exc)

    # --- Net Worth History (last 365 days from HistoricalSnapshot) ---
    cutoff_nw = (datetime.now(timezone.utc) - timedelta(days=365)).strftime("%Y-%m-%d")
    nw_query = (
        db.query(
            HistoricalSnapshot.date,
            func.sum(HistoricalSnapshot.market_value).label("total_value"),
            func.sum(HistoricalSnapshot.unrealized_pnl).label("total_pnl"),
        )
        .filter(
            HistoricalSnapshot.user_id == user.id,
            HistoricalSnapshot.date >= cutoff_nw,
            HistoricalSnapshot.market_value.isnot(None),
        )
        .group_by(HistoricalSnapshot.date)
        .order_by(HistoricalSnapshot.date.asc())
        .all()
    )
    net_worth_rows = [
        {
            "date": r.date,
            "total_value": round(float(r.total_value or 0.0), 2),
            "total_pnl": round(float(r.total_pnl or 0.0), 2),
        }
        for r in nw_query
    ]

    # Distinct Broker / Account / Group keys for Overview formula tables
    brokers = sorted({p["broker"] for p in positions})
    accounts_pairs = sorted({(p["broker"], p["account"]) for p in positions})
    groups = sorted({p["group"] for p in positions if p["asset_type"] != "CASH"})

    return {
        "updated_at": updated_at,
        "market_status": market_status,
        "provider_summary": " · ".join(provider_summary_parts) or "Configured",
        "positions": positions,
        "signals": signals_rows,
        "signals_meta": {
            "lookback_days": signals_resp.lookback_days,
            "total_portfolio_value": signals_resp.total_portfolio_value,
            "analyzed_count": signals_resp.analyzed_count,
            "dislocation_count": signals_resp.dislocation_count,
            "accumulate_count": signals_resp.accumulate_count,
            "trim_count": signals_resp.trim_count,
            "hold_count": signals_resp.hold_count,
        },
        "orders": orders_rows,
        "recurring": recurring_rows,
        "recurring_status": recurring_status,
        "providers": provider_rows,
        "net_worth": net_worth_rows,
        "brokers": brokers,
        "accounts_pairs": accounts_pairs,
        "groups": groups,
    }


# ---------------------------------------------------------------------------
# 2. Table Builders (2D matrices with native Sheets formulas & raw numbers)
# ---------------------------------------------------------------------------

def build_portfolio_table(snap: dict[str, Any]) -> tuple[list[list[Any]], int]:
    positions = snap["positions"]
    p_end = max(6 + len(positions), 7)

    rows: list[list[Any]] = [
        [
            "Portfolio Dashboard",
            "",
            "Last Synced",
            snap["updated_at"],
            "",
            "Market",
            snap["market_status"],
            "",
            "Providers",
            snap["provider_summary"],
        ],
        [
            "Filtered Market Value",
            "Cost Basis",
            "Unrealized P&L ($)",
            "Unrealized P&L (%)",
            "Day Change ($)",
            "Day Change (%)",
            "Rows Shown",
            "Filter Tip",
        ],
        [
            f"=SUBTOTAL(109, L7:L{p_end})",
            f"=SUBTOTAL(109, N7:N{p_end})",
            f"=SUBTOTAL(109, O7:O{p_end})",
            "=IFERROR(C3/B3, 0)",
            f"=SUBTOTAL(109, I7:I{p_end})",
            "=IFERROR(E3/(A3-E3), 0)",
            f"=SUBTOTAL(103, A7:A{p_end})",
            "Use Slicers below (or Row 6 filters) on Broker, Account, Group, or Type",
        ],
        [],  # Row 4: Slicer band
        [],  # Row 5: Slicer band
        [
            "Ticker",
            "Description",
            "Type",
            "Broker",
            "Account",
            "Group",
            "Units",
            "Price",
            "Day Chg ($)",
            "Day Chg (%)",
            "Avg Cost",
            "Market Value",
            "Weight %",
            "Cost Basis",
            "Unrealized P&L ($)",
            "Unrealized P&L (%)",
            "RSI (14)",
            "52W Low",
            "52W High",
            "52W Pos %",
            "1W %",
            "1M %",
            "1Y %",
            "P/E",
            "P/S",
            "Rev Growth %",
            "Sector",
            "Last 5 Buys Avg",
            "Last 5 Sells Avg",
            "Note",
        ],
    ]

    for idx, p in enumerate(positions, start=7):
        rows.append(
            [
                p["ticker"],
                p["description"],
                p["asset_type"],
                p["broker"],
                p["account"],
                p["group"],
                _num(p["units"], 4),
                _num(p["price"], 2),
                _num(p["day_change_dollar"], 2),
                _pct_decimal(p["day_change_pct"]),
                _num(p["avg_cost"], 2),
                _num(p["market_value"], 2),
                f"=IFERROR(L{idx}/$A$3, 0)",
                _num(p["cost_basis_total"], 2),
                _num(p["unrealized_pnl"], 2),
                _pct_decimal(p["unrealized_pnl_pct"]),
                _num(p["rsi"], 1),
                _num(p["week_52_low"], 2),
                _num(p["week_52_high"], 2),
                _num(p["range_52w_pos"], 4),
                _pct_decimal(p["one_week_change"]),
                _pct_decimal(p["one_month_change"]),
                _pct_decimal(p["one_year_change"]),
                _num(p["pe_ratio"], 1),
                _num(p["ps_ratio"], 2),
                _pct_decimal(p["revenue_growth"]),
                p["sector"],
                _num(p["last_5_buys_avg"], 2),
                _num(p["last_5_sells_avg"], 2),
                p["note"],
            ]
        )

    return rows, p_end


def build_signals_table(snap: dict[str, Any]) -> tuple[list[list[Any]], int]:
    items = snap["signals"]
    meta = snap["signals_meta"]
    s_end = max(6 + len(items), 7)

    rows: list[list[Any]] = [
        [
            "Opportunities & Signals",
            "",
            "Last Synced",
            snap["updated_at"],
            "",
            "Lookback",
            f"{meta['lookback_days']} days (2Y)",
        ],
        [
            "Value Dislocations",
            "Accumulate / Buy Zones",
            "Trim Candidates",
            "Hold / Neutral",
            "All Analyzed",
            "Portfolio Value",
        ],
        [
            f'=COUNTIF(C7:C{s_end}, "Value Dislocation")',
            f'=COUNTIF(C7:C{s_end}, "Value Dislocation")+COUNTIF(C7:C{s_end}, "Accumulate")',
            f'=COUNTIF(C7:C{s_end}, "Trim Candidate")',
            f'=COUNTIF(C7:C{s_end}, "Hold / Neutral")',
            f"=COUNTA(A7:A{s_end})",
            _num(meta["total_portfolio_value"], 2),
        ],
        [
            "Guide: Value Dislocation = Improving YoY financials + Val %ile <= 30 + >=15% off 52W high | See 'Signals Guide' tab for exact formulas, point weights & verification steps",
        ],
        [],
        [
            "Ticker",
            "Description",
            "Signal",
            "Buy Score",
            "Trim Score",
            "Val %ile",
            "P/E",
            "P/E Med (2Y)",
            "P/S",
            "P/S Med (2Y)",
            "Rev YoY %",
            "NI YoY %",
            "Fwd P/E",
            "Fwd Rev %",
            "EPS Rev (30d)",
            "Price",
            "52W DD %",
            "52W Pos %",
            "RSI (14)",
            "vs Recent Buy %",
            "Weight %",
            "Market Value",
            "Unrealized P&L %",
            "Accounts",
            "Group",
            "Key Drivers",
            "AI Context",
        ],
    ]

    for idx, it in enumerate(items, start=7):
        rows.append(
            [
                it["ticker"],
                it["description"],
                it["signal"],
                it["accumulate_score"],
                it["trim_score"],
                _num(it["val_percentile"], 1),
                _num(it["pe_current"], 1),
                _num(it["pe_median"], 1),
                _num(it["ps_current"], 2),
                _num(it["ps_median"], 2),
                _pct_decimal(it["revenue_growth_pct"]),
                _pct_decimal(it["ni_growth_pct"]),
                _num(it.get("forward_pe"), 1),
                _pct_decimal(it.get("forward_rev_growth")),
                it.get("eps_rev_30d") if it.get("eps_rev_30d") is not None else "",
                _num(it["price"], 2),
                _pct_decimal(it["drawdown_pct"]),
                _pct_decimal(it.get("range_52w_pct")),
                _num(it["rsi"], 1),
                _pct_decimal(it["vs_recent_buy_pct"]),
                _pct_decimal(it["weight_pct"]),
                _num(it["market_value"], 2),
                _pct_decimal(it["unrealized_pnl_pct"]),
                it["accounts"],
                it["group"],
                it["reasons"],
                f'=IFERROR(XLOOKUP(A{idx}, \'AI Review\'!$A:$A, \'AI Review\'!$B:$B, ""), "")',
            ]
        )

    return rows, s_end


def build_orders_table(snap: dict[str, Any]) -> tuple[list[list[Any]], int]:
    orders = snap["orders"]
    o_end = max(6 + len(orders), 7)

    rows: list[list[Any]] = [
        [
            "Order History (Filled)",
            "",
            "Last Synced",
            snap["updated_at"],
            "",
            "Scope",
            f"Active accounts (up to {settings.GOOGLE_SHEETS_ORDERS_LIMIT} newest)",
        ],
        [
            "Orders Shown",
            "Executed Value ($)",
            "Buy Orders (All)",
            "Sell Orders (All)",
            "Buy Value (All)",
            "Sell Value (All)",
        ],
        [
            f"=SUBTOTAL(103, B7:B{o_end})",
            f"=SUBTOTAL(109, I7:I{o_end})",
            f'=COUNTIF(E7:E{o_end}, "BUY")',
            f'=COUNTIF(E7:E{o_end}, "SELL")',
            f'=SUMIF(E7:E{o_end}, "BUY", I7:I{o_end})',
            f'=SUMIF(E7:E{o_end}, "SELL", I7:I{o_end})',
        ],
        [],
        [],
        [
            "Date",
            "Ticker",
            "Broker",
            "Account",
            "Action",
            "Order Type",
            "Qty",
            "Exec Price",
            "Total Value",
            "Fee",
            "Status",
            "Description",
        ],
    ]

    for o in orders:
        rows.append(
            [
                o["date"],
                o["ticker"],
                o["broker"],
                o["account"],
                o["action"],
                o["order_type"],
                _num(o["qty"], 4),
                _num(o["price"], 2),
                _num(o["total_value"], 2),
                _num(o["fee"], 2),
                o["status"],
                o["description"],
            ]
        )

    return rows, o_end


def build_recurring_table(snap: dict[str, Any]) -> tuple[list[list[Any]], int]:
    scheds = snap["recurring"]
    r_end = max(6 + len(scheds), 7)

    rows: list[list[Any]] = [
        [
            "Recurring Investment Schedules",
            "",
            "Last Synced",
            snap["updated_at"],
            "",
            "Sync Status",
            snap["recurring_status"],
        ],
        [
            "Active Schedules",
            "Paused Schedules",
            "Active Daily Buy ($)",
            "Est. Monthly Active ($)",
            "Total Invested ($)",
            "Schedules Shown",
        ],
        [
            f'=COUNTIF(B7:B{r_end}, "Active")',
            f'=COUNTIF(B7:B{r_end}, "Paused")',
            f'=SUMIFS(G7:G{r_end}, B7:B{r_end}, "Active", F7:F{r_end}, "Daily")',
            f'=SUMIF(B7:B{r_end}, "Active", H7:H{r_end})',
            f"=SUBTOTAL(109, L7:L{r_end})",
            f"=SUBTOTAL(103, A7:A{r_end})",
        ],
        [
            "Est. Monthly uses 21 trading days/mo for Daily, 4.33x for Weekly, 2.17x for Bi-weekly, 1x for Monthly.",
        ],
        [],
        [
            "Ticker",
            "State",
            "Broker",
            "Account",
            "Group",
            "Frequency",
            "Amount ($)",
            "Est. Monthly ($)",
            "Source of Funds",
            "Start Date",
            "Next Investment Date",
            "Total Invested ($)",
            "Shares Purchased",
            "Paused Reason",
            "Last Updated",
        ],
    ]

    for idx, s in enumerate(scheds, start=7):
        rows.append(
            [
                s["ticker"],
                s["state"],
                s["broker"],
                s["account"],
                s["group"],
                s["frequency"],
                _num(s["amount"], 2),
                f'=IF(F{idx}="Daily", G{idx}*21, IF(F{idx}="Weekly", G{idx}*4.33, IF(F{idx}="Bi-weekly", G{idx}*2.17, G{idx})))',
                s["source_of_funds"],
                s["start_date"],
                s["next_investment_date"],
                _num(s["total_invested"], 2),
                _num(s["total_purchased_quantity"], 4),
                s["paused_reason"],
                s["updated_at"],
            ]
        )

    return rows, r_end


def build_overview_table(
    snap: dict[str, Any], p_end: int, s_end: int
) -> tuple[list[list[Any]], dict[str, tuple[int, int]]]:
    """Build Overview tab with live SUMIFS/COUNTIFS rollups linked to Portfolio & Signals.
    Returns (rows, section_bounds) where section_bounds maps section names to (header_row_1idx, end_row_1idx).
    """
    sections: dict[str, tuple[int, int]] = {}

    rows: list[list[Any]] = [
        [
            "Investing Dashboard — Overview",
            "",
            "Last Synced",
            snap["updated_at"],
            "",
            "Market",
            snap["market_status"],
            "",
            snap["provider_summary"],
        ],
        [
            "Total Portfolio Value",
            "Total Cash",
            "Total Invested",
            "Day Change ($)",
            "Day Change (%)",
            "Unrealized P&L ($)",
            "Unrealized P&L (%)",
            "Holdings (ex-Cash)",
            "Actionable Signals",
        ],
        [
            f"=SUM(Portfolio!L7:L{p_end})",
            f'=SUMIFS(Portfolio!L7:L{p_end}, Portfolio!C7:C{p_end}, "CASH")',
            "=A3-B3",
            f"=SUM(Portfolio!I7:I{p_end})",
            "=IFERROR(D3/(A3-D3), 0)",
            f"=SUM(Portfolio!O7:O{p_end})",
            f"=IFERROR(F3/SUM(Portfolio!N7:N{p_end}), 0)",
            f'=COUNTIFS(Portfolio!A7:A{p_end}, "<>", Portfolio!C7:C{p_end}, "<>CASH")',
            f'=COUNTIF(Signals!C7:C{s_end}, "Value Dislocation")+COUNTIF(Signals!C7:C{s_end}, "Accumulate")+COUNTIF(Signals!C7:C{s_end}, "Trim Candidate")',
        ],
        [],
    ]

    # --- Section 1: Per-Broker Breakdown ---
    rows.append(["Per-Broker Breakdown"])
    broker_hdr = len(rows) + 1
    rows.append(
        ["Broker", "Accounts", "Market Value", "Cash", "Invested", "Day Chg ($)", "Unrealized P&L ($)", "P&L %", "Weight %"]
    )
    acct_count_by_broker: dict[str, int] = {}
    for b, _acct in snap["accounts_pairs"]:
        acct_count_by_broker[b] = acct_count_by_broker.get(b, 0) + 1

    for b in snap["brokers"]:
        r_idx = len(rows) + 1
        rows.append(
            [
                b,
                acct_count_by_broker.get(b, 0),
                f'=SUMIFS(Portfolio!L$7:L${p_end}, Portfolio!D$7:D${p_end}, A{r_idx})',
                f'=SUMIFS(Portfolio!L$7:L${p_end}, Portfolio!D$7:D${p_end}, A{r_idx}, Portfolio!C$7:C${p_end}, "CASH")',
                f"=C{r_idx}-D{r_idx}",
                f'=SUMIFS(Portfolio!I$7:I${p_end}, Portfolio!D$7:D${p_end}, A{r_idx})',
                f'=SUMIFS(Portfolio!O$7:O${p_end}, Portfolio!D$7:D${p_end}, A{r_idx})',
                f'=IFERROR(G{r_idx}/SUMIFS(Portfolio!N$7:N${p_end}, Portfolio!D$7:D${p_end}, A{r_idx}), 0)',
                f"=IFERROR(C{r_idx}/$A$3, 0)",
            ]
        )
    sections["brokers"] = (broker_hdr, len(rows))
    rows.append([])

    # --- Section 2: Per-Account Breakdown ---
    rows.append(["Per-Account Breakdown"])
    acct_hdr = len(rows) + 1
    rows.append(
        ["Broker", "Account", "Market Value", "Cash", "Invested", "Day Chg ($)", "Unrealized P&L ($)", "P&L %", "Weight %"]
    )
    for b, acct in snap["accounts_pairs"]:
        r_idx = len(rows) + 1
        rows.append(
            [
                b,
                acct,
                f'=SUMIFS(Portfolio!L$7:L${p_end}, Portfolio!E$7:E${p_end}, B{r_idx})',
                f'=SUMIFS(Portfolio!L$7:L${p_end}, Portfolio!E$7:E${p_end}, B{r_idx}, Portfolio!C$7:C${p_end}, "CASH")',
                f"=C{r_idx}-D{r_idx}",
                f'=SUMIFS(Portfolio!I$7:I${p_end}, Portfolio!E$7:E${p_end}, B{r_idx})',
                f'=SUMIFS(Portfolio!O$7:O${p_end}, Portfolio!E$7:E${p_end}, B{r_idx})',
                f'=IFERROR(G{r_idx}/SUMIFS(Portfolio!N$7:N${p_end}, Portfolio!E$7:E${p_end}, B{r_idx}), 0)',
                f"=IFERROR(C{r_idx}/$A$3, 0)",
            ]
        )
    sections["accounts"] = (acct_hdr, len(rows))
    rows.append([])

    # --- Section 3: Per-Group Allocation ---
    rows.append(["Per-Group Allocation (Ex-Cash)"])
    grp_hdr = len(rows) + 1
    rows.append(
        ["Group", "Positions", "Market Value", "Day Chg ($)", "Unrealized P&L ($)", "P&L %", "Weight %"]
    )
    for g in snap["groups"]:
        r_idx = len(rows) + 1
        rows.append(
            [
                g,
                f'=COUNTIFS(Portfolio!F$7:F${p_end}, A{r_idx}, Portfolio!C$7:C${p_end}, "<>CASH")',
                f'=SUMIFS(Portfolio!L$7:L${p_end}, Portfolio!F$7:F${p_end}, A{r_idx}, Portfolio!C$7:C${p_end}, "<>CASH")',
                f'=SUMIFS(Portfolio!I$7:I${p_end}, Portfolio!F$7:F${p_end}, A{r_idx}, Portfolio!C$7:C${p_end}, "<>CASH")',
                f'=SUMIFS(Portfolio!O$7:O${p_end}, Portfolio!F$7:F${p_end}, A{r_idx}, Portfolio!C$7:C${p_end}, "<>CASH")',
                f'=IFERROR(E{r_idx}/SUMIFS(Portfolio!N$7:N${p_end}, Portfolio!F$7:F${p_end}, A{r_idx}, Portfolio!C$7:C${p_end}, "<>CASH"), 0)',
                f"=IFERROR(C{r_idx}/$A$3, 0)",
            ]
        )
    sections["groups"] = (grp_hdr, len(rows))
    rows.append([])

    # --- Section 4: Broker Connection & Auth Status ---
    rows.append(["Broker Connection & Auth Status"])
    prov_hdr = len(rows) + 1
    rows.append(["Provider", "Enabled", "Authenticated", "Accounts", "Token / Status Notes", "Last Error"])
    for pr in snap["providers"]:
        rows.append([pr["provider"], pr["enabled"], pr["authenticated"], pr["accounts"], pr["notes"], pr["error"]])
    sections["providers"] = (prov_hdr, len(rows))
    rows.append([])

    # --- Section 5: Daily Net Worth History ---
    rows.append(["Daily Net Worth History (Last 365 Days)"])
    nw_hdr = len(rows) + 1
    rows.append(["Date", "Total Value ($)", "Unrealized P&L ($)"])
    for nw in snap["net_worth"]:
        rows.append([nw["date"], nw["total_value"], nw["total_pnl"]])
    sections["net_worth"] = (nw_hdr, len(rows))

    return rows, sections


def build_signals_guide_table(
    snap: dict[str, Any],
) -> tuple[list[list[Any]], dict[str, tuple[int, int]]]:
    """Build the 'Signals Guide' reference tab mirroring the web Signals & Metrics Reference Guide.
    Returns (rows, section_bounds) where section_bounds maps section names to (header_row_1idx, end_row_1idx).
    """
    sections: dict[str, tuple[int, int]] = {}
    lookback = snap["signals_meta"].get("lookback_days", 730)

    rows: list[list[Any]] = [
        [
            "Signals & Metrics Reference Guide",
            "",
            "Last Synced",
            snap["updated_at"],
            f"Valuation Window: {lookback} days (2Y default)",
        ],
        [
            "Exact classification priority, scoring weights, formulas, edge cases, and manual verification steps used by the Signals tab.",
        ],
        [],
    ]

    # --- Section 1: Signal Classifications (Priority Waterfall) ---
    rows.append(["1. Signal Classifications (Evaluated in Strict Priority Order — First Match Wins)"])
    s1_hdr = len(rows) + 1
    rows.append(["Priority", "Signal Badge", "Exact Qualification Rule", "Guards / Notes", "Included in KPI Card"])
    rows.extend(
        [
            [
                "#1",
                "Value Dislocation",
                "ALL 3 required (non-null): (1) Improving Financials: Rev YoY >= +10% OR TTM NI YoY >= +10%; (2) Blended Val %ile <= 30.0; (3) 52W DD <= -15.0%",
                "Evaluated independently of Buy/Trim scores. Tickers without >= 20 valid valuation history days (e.g. ETFs) cannot trigger Value Dislocation.",
                "Value Dislocations AND Accumulate / Buy Zones",
            ],
            [
                "#2",
                "Accumulate",
                "ALL 3 required: (1) Buy Score >= 52; (2) Buy Score >= Trim Score + 12; (3) Not technically stretched",
                "Anti-chase guard blocks Accumulate when RSI >= 65.0 AND 52W DD > -8.0% (strictly within 8% of 52W high). If blocked, falls through to Priority #3.",
                "Accumulate / Buy Zones",
            ],
            [
                "#3",
                "Trim Candidate",
                "BOTH required: (1) Trim Score >= 45; (2) Trim Score >= Buy Score + 10",
                "Flags positions stretched on historic valuation, momentum/RSI, 52W range, portfolio concentration, large gains, or shrinking fundamentals.",
                "Trim Candidates",
            ],
            [
                "#4 (Default)",
                "Hold / Neutral",
                "Fallback when none of #1-#3 match",
                "Covers balanced/mixed setups, narrow Buy vs Trim spreads, or high Buy scores blocked by the anti-chase guard.",
                "Hold / Neutral",
            ],
        ]
    )
    sections["classifications"] = (s1_hdr, len(rows))
    rows.append([])

    # --- Section 2: Buy / Accumulate Score Breakdown ---
    rows.append(["2. Buy / Accumulate Score Point Breakdown (Raw Max 108 -> Capped at 100)"])
    s2_hdr = len(rows) + 1
    rows.append(["Factor", "Signals Tab Column", "Tier Conditions (Mutually Exclusive Within Row)", "Points", "Stacking & Key Drivers Notes"])
    rows.extend(
        [
            [
                "Historic Val %ile",
                "Val %ile (Col F)",
                "<= 20.0  |  <= 35.0  |  <= 48.0*",
                "+35  |  +24  |  +10",
                "Highest matching tier only. *<= 48.0 (+10) is a silent tier (adds points without a Key Drivers badge).",
            ],
            [
                "Revenue YoY %",
                "Rev YoY % (Col K)",
                ">= +25.0%  |  >= +10.0%",
                "+20  |  +14",
                "Prefers ticker_fundamentals.revenue_growth; falls back to valuation_history TTM YoY.",
            ],
            [
                "Net Income YoY %",
                "NI YoY % (Col L)",
                ">= +15.0%",
                "+8",
                "Stacks additively with Revenue YoY (max fundamental Buy points = 20 + 8 = 28).",
            ],
            [
                "52W Drawdown",
                "52W DD % (Col Q)",
                "<= -30.0%  |  <= -20.0%  |  <= -12.0%",
                "+20  |  +15  |  +8",
                "Highest matching tier only. Formula: (Price - 52W High) / 52W High * 100.",
            ],
            [
                "RSI (14-day)",
                "RSI (14) (Col S)",
                "<= 35.0 (oversold)  |  <= 45.0 (cool)",
                "+18  |  +9",
                "14-day Wilder RSI on daily closes. Missing/blank RSI adds 0 points.",
            ],
            [
                "Discount Anchor",
                "vs Recent Buy % (Col T) / Unrealized P&L % (Col W)",
                "<= -10.0% vs last 5 buys  |  ELSE (avg_cost > 0 & P&L <= -10.0%)*",
                "+7  |  +5",
                "Mutually exclusive if/elif (max +7). *Cost-basis fallback (+5) is a silent tier.",
            ],
        ]
    )
    sections["buy_score"] = (s2_hdr, len(rows))
    rows.append([])

    # --- Section 3: Trim Score Breakdown ---
    rows.append(["3. Trim Score Point Breakdown (Raw Max 123 -> Capped at 100)"])
    s3_hdr = len(rows) + 1
    rows.append(["Factor", "Signals Tab Column", "Tier Conditions (Mutually Exclusive Within Row)", "Points", "Stacking & Key Drivers Notes"])
    rows.extend(
        [
            [
                "Historic Val %ile",
                "Val %ile (Col F)",
                ">= 85.0  |  >= 75.0  |  >= 65.0*",
                "+35  |  +24  |  +12",
                "Highest matching tier only. *>= 65.0 (+12) is a silent tier (adds points without a Key Drivers badge).",
            ],
            [
                "RSI (14-day)",
                "RSI (14) (Col S)",
                ">= 75.0 (overbought)  |  >= 65.0 (stretched)",
                "+24  |  +14",
                "14-day Wilder RSI on daily closes.",
            ],
            [
                "52W Range Position",
                "52W Pos % (Col R)",
                ">= 92.0%  |  >= 85.0% of 52W range",
                "+18  |  +10",
                "Formula: clamp(0, 100, (Price - 52W Low) / (52W High - 52W Low) * 100). Distinct from 52W DD %.",
            ],
            [
                "Portfolio Weight",
                "Weight % (Col U)",
                ">= 12.0%  |  >= 8.0% of total portfolio",
                "+16  |  +10",
                "Consolidated Market Value / Total Portfolio Value (including Cash, Options, Crypto).",
            ],
            [
                "Unrealized Gain",
                "Unrealized P&L % (Col W)",
                ">= +100.0%  |  >= +50.0%*",
                "+10  |  +5",
                "Highest matching tier only. *>= +50.0% (+5) is a silent tier.",
            ],
            [
                "Revenue YoY %",
                "Rev YoY % (Col K)",
                "< -5.0% (strictly less than -5%)",
                "+12",
                "Shrinking revenue adds trim bias.",
            ],
            [
                "Net Income YoY %",
                "NI YoY % (Col L)",
                "<= -15.0%",
                "+8",
                "Stacks additively with shrinking Revenue YoY (max fundamental Trim points = 12 + 8 = 20).",
            ],
        ]
    )
    sections["trim_score"] = (s3_hdr, len(rows))
    rows.append([])

    # --- Section 4: Exact Formulas, Data Sources & Edge Cases ---
    rows.append(["4. Exact Formulas, Data Sources & Edge Cases"])
    s4_hdr = len(rows) + 1
    rows.append(["Topic / Metric", "Formula / Definition", "Data Source & Filtering", "Edge Cases & Defaults", "Verification Impact"])
    rows.extend(
        [
            [
                "Universe & Consolidation",
                "Equity, ETF, and ADR rows consolidated by ticker across accounts",
                "positions_cache + live yfinance market_price when > 0",
                "Cash, Options, and Crypto are excluded from Signal rows, but INCLUDED in the Weight % denominator.",
                "Shares & Market Value sum across accounts; Cost Basis is share-weighted average.",
            ],
            [
                "Historic Val %ile",
                "Percentile = (days_lower + 0.5 * days_equal) / total_days * 100; Val %ile = avg(PE %ile, PS %ile)",
                "valuation_history over lookback window (1Y=365d, 2Y=730d default/Sheets, All=1,825d). Current P/E & P/S prefer ticker_fundamentals, else latest history.",
                "Excludes values <= 0 or >= 500. Requires >= 20 valid days per metric. If only one metric qualifies, Val %ile equals that single percentile.",
                "0 = cheapest day in window, 50 = median, 100 = richest day. ETFs / recent IPOs show blank (0 pts, cannot trigger Dislocation).",
            ],
            [
                "TTM Rev & NI YoY %",
                "(latest_ttm - prior_ttm) / |prior_ttm| * 100",
                "Rev prefers ticker_fundamentals.revenue_growth, else valuation_history. NI uses valuation_history ttm_ni vs first row >= 365d prior.",
                "If prior_ttm < 0 and latest_ttm > 0 (turned profitable), returns +100.0%. If prior_ttm < 0 and latest_ttm <= 0 (or prior == 0), returns blank.",
                "Missing growth metrics add 0 points and do not fail other scoring factors.",
            ],
            [
                "52W DD % vs 52W Pos %",
                "52W DD = (Price - 52W High) / 52W High * 100; 52W Pos = clamp(0, 100, (Price - 52W Low) / (52W High - 52W Low) * 100)",
                "ticker_market_data (yfinance 52-week high/low and live market price)",
                "52W DD is used by Dislocation, Buy Score, and Anti-chase guard; 52W Pos is used by Trim Score.",
                "Check Col Q (52W DD %) for Buy/Dislocation and Col R (52W Pos %) for Trim.",
            ],
            [
                "Forward Consensus (Display-Only)",
                "Fwd P/E = Price / (+1y EPS avg); Fwd Rev % = +1y revenue estimate growth; EPS Rev (30d) = upLast30days - downLast30days (0y or +1y)",
                "yfinance daily job (17:15 ET, 24h cache) for held non-ETF equities; daily Fwd P/E also snapshotted to valuation_history",
                "Fwd P/E is left blank when +1y EPS <= 0 or quote currency != reporting/estimate currency (prevents FX errors on ADRs). Display-only — does NOT affect Buy/Trim scores.",
                "Shown in Col M (Fwd P/E), Col N (Fwd Rev %), Col O (EPS Rev 30d). AI Context (Col AA) pulls from preserved 'AI Review' tab via XLOOKUP.",
            ],
            [
                "vs Recent Buy %",
                "(Price - Avg_Last_5_Buys) / Avg_Last_5_Buys * 100",
                "Last 5 BUY executions in account_activities (share-weighted average fill price)",
                "Negative means current price is cheaper than your last 5 buys. If absent or > -10%, Buy Score falls back to Unrealized P&L <= -10% (+5).",
                "Never stacks +7 and +5 together.",
            ],
            [
                "Key Drivers & Sorting",
                "Sorted by: Signal Priority -> max(Buy, Trim) desc -> Market Value desc",
                "Top 4 reasons shown for Dislocation/Accumulate/Trim; up to 2 Buy + 2 Trim (max 3) for Hold",
                "4 silent middle tiers add points without printing a Key Drivers badge (see * notes in Sections 2 & 3).",
                "Always verify scores from the metric columns, not solely from Key Drivers text.",
            ],
        ]
    )
    sections["formulas"] = (s4_hdr, len(rows))
    rows.append([])

    # --- Section 5: Step-by-Step Verification Checklist & Worked Example ---
    rows.append(["5. How to Verify Any Row on the Signals Tab (Step-by-Step & Worked Example)"])
    s5_hdr = len(rows) + 1
    rows.append(["Step", "Action", "Worked Example Input / Calculation", "Result", "Notes"])
    rows.extend(
        [
            [
                "Step 1",
                "Sum Buy Score (6 rows in Section 2), cap at 100",
                "Val %ile 18 (+35) + Rev +28% (+20) + NI +22% (+8) + 52W DD -22% (+15) + RSI 34 (+18) + vs Buys -12% (+7)",
                "Raw 103 -> Buy Score = 100",
                "Remember missing/blank metrics add 0; only highest tier per row counts.",
            ],
            [
                "Step 2",
                "Sum Trim Score (7 rows in Section 3), cap at 100",
                "Val %ile 18 (0) + RSI 34 (0) + 52W Pos 40% (0) + Weight 4% (0) + P&L +12% (0) + Rev +28% (0) + NI +22% (0)",
                "Trim Score = 0",
                "Check Col R (52W Pos %), Col U (Weight %), and Col W (Unrealized P&L %).",
            ],
            [
                "Step 3",
                "Evaluate Priority Waterfall (#1 -> #2 -> #3 -> #4)",
                "Check #1 Dislocation: Improving financials (Rev +28% >= 10%)? YES. Val %ile 18 <= 30? YES. 52W DD -22% <= -15%? YES.",
                "Signal = Value Dislocation",
                "Because #1 matched, stop here. Counted in both 'Value Dislocations' and 'Accumulate / Buy Zones' KPIs.",
            ],
            [
                "Step 4",
                "If #1 fails, check #2 Accumulate, then #3 Trim, else #4 Hold",
                "Example alternate: Buy 60, Trim 20, RSI 68, 52W DD -5% -> Anti-chase blocks #2 (RSI >= 65 & DD > -8%); #3 fails (Trim 20 < 45).",
                "Signal = Hold / Neutral",
                "Explains why a fast-growing stock near its 52W high with high RSI lands in Hold instead of Accumulate.",
            ],
        ]
    )
    sections["verification"] = (s5_hdr, len(rows))

    return rows, sections


def build_all_sheet_tables(snap: dict[str, Any]) -> tuple[dict[str, list[list[Any]]], dict[str, Any]]:
    portfolio_rows, p_end = build_portfolio_table(snap)
    signals_rows, s_end = build_signals_table(snap)
    orders_rows, o_end = build_orders_table(snap)
    recurring_rows, r_end = build_recurring_table(snap)
    overview_rows, ov_sections = build_overview_table(snap, p_end=p_end, s_end=s_end)
    guide_rows, guide_sections = build_signals_guide_table(snap)

    tables = {
        "Overview": overview_rows,
        "Portfolio": portfolio_rows,
        "Signals": signals_rows,
        "Orders": orders_rows,
        "Recurring": recurring_rows,
        "Signals Guide": guide_rows,
    }
    meta = {
        "p_end": p_end,
        "s_end": s_end,
        "o_end": o_end,
        "r_end": r_end,
        "ov_sections": ov_sections,
        "guide_sections": guide_sections,
    }
    return tables, meta


# ---------------------------------------------------------------------------
# 3. Google Sheets Writer & Idempotent Formatter
# ---------------------------------------------------------------------------

def _get_or_create_worksheet(sh: Any, title: str, rows: int, cols: int) -> Any:
    import gspread

    target_rows = max(rows + 20, 60)
    target_cols = max(cols + 2, 16)
    try:
        ws = sh.worksheet(title)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=title, rows=target_rows, cols=target_cols)
    else:
        if ws.row_count < rows or ws.col_count < cols:
            ws.resize(rows=max(ws.row_count, target_rows), cols=max(ws.col_count, target_cols))
    return ws


def _grid_range(sheet_id: int, r0: int, r1: int, c0: int, c1: int) -> dict[str, int]:
    return {
        "sheetId": sheet_id,
        "startRowIndex": r0,
        "endRowIndex": r1,
        "startColumnIndex": c0,
        "endColumnIndex": c1,
    }


def _fmt_num(sheet_id: int, r0: int, r1: int, c0: int, c1: int, num_type: str, pattern: str) -> dict[str, Any]:
    return {
        "repeatCell": {
            "range": _grid_range(sheet_id, r0, r1, c0, c1),
            "cell": {"userEnteredFormat": {"numberFormat": {"type": num_type, "pattern": pattern}}},
            "fields": "userEnteredFormat.numberFormat",
        }
    }


def _style_range(
    sheet_id: int,
    r0: int,
    r1: int,
    c0: int,
    c1: int,
    bg: dict[str, float] | None = None,
    fg: dict[str, float] | None = None,
    bold: bool | None = None,
    font_size: int | None = None,
    halign: str | None = None,
    wrap: str | None = None,
) -> dict[str, Any]:
    cell_fmt: dict[str, Any] = {}
    fields: list[str] = []
    if bg is not None:
        cell_fmt["backgroundColor"] = bg
        fields.append("userEnteredFormat.backgroundColor")
    text_fmt: dict[str, Any] = {}
    if fg is not None:
        text_fmt["foregroundColor"] = fg
        fields.append("userEnteredFormat.textFormat.foregroundColor")
    if bold is not None:
        text_fmt["bold"] = bold
        fields.append("userEnteredFormat.textFormat.bold")
    if font_size is not None:
        text_fmt["fontSize"] = font_size
        fields.append("userEnteredFormat.textFormat.fontSize")
    if text_fmt:
        cell_fmt["textFormat"] = text_fmt
    if halign is not None:
        cell_fmt["horizontalAlignment"] = halign
        fields.append("userEnteredFormat.horizontalAlignment")
    if wrap is not None:
        cell_fmt["wrapStrategy"] = wrap
        fields.append("userEnteredFormat.wrapStrategy")
    return {
        "repeatCell": {
            "range": _grid_range(sheet_id, r0, r1, c0, c1),
            "cell": {"userEnteredFormat": cell_fmt},
            "fields": ",".join(fields),
        }
    }


def _cf_rule(
    sheet_id: int,
    r0: int,
    r1: int,
    c0: int,
    c1: int,
    cond_type: str,
    values: list[str],
    bg: dict[str, float] | None = None,
    fg: dict[str, float] | None = None,
    bold: bool = False,
) -> dict[str, Any]:
    fmt: dict[str, Any] = {}
    if bg:
        fmt["backgroundColor"] = bg
    text_fmt: dict[str, Any] = {}
    if fg:
        text_fmt["foregroundColor"] = fg
    if bold:
        text_fmt["bold"] = True
    if text_fmt:
        fmt["textFormat"] = text_fmt
    return {
        "addConditionalFormatRule": {
            "rule": {
                "ranges": [_grid_range(sheet_id, r0, r1, c0, c1)],
                "booleanRule": {
                    "condition": {
                        "type": cond_type,
                        "values": [{"userEnteredValue": v} for v in values],
                    },
                    "format": fmt,
                },
            },
            "index": 0,
        }
    }


def _col_width(sheet_id: int, c0: int, c1: int, px: int) -> dict[str, Any]:
    return {
        "updateDimensionProperties": {
            "range": {
                "sheetId": sheet_id,
                "dimension": "COLUMNS",
                "startIndex": c0,
                "endIndex": c1,
            },
            "properties": {"pixelSize": px},
            "fields": "pixelSize",
        }
    }


def _row_height(sheet_id: int, r0: int, r1: int, px: int) -> dict[str, Any]:
    return {
        "updateDimensionProperties": {
            "range": {
                "sheetId": sheet_id,
                "dimension": "ROWS",
                "startIndex": r0,
                "endIndex": r1,
            },
            "properties": {"pixelSize": px},
            "fields": "pixelSize",
        }
    }


def _build_formatting_requests(
    ws_map: dict[str, Any],
    tables: dict[str, list[list[Any]]],
    meta: dict[str, Any],
    existing_meta: dict[str, Any],
    ai_review_created_ws: Any | None = None,
) -> list[dict[str, Any]]:
    reqs: list[dict[str, Any]] = []

    # Palette (crisp dark-slate headers + readable light-surface data for desktop & mobile)
    C_TITLE_BG = _rgb(15, 23, 42)     # slate-900
    C_HDR_BG = _rgb(30, 41, 59)       # slate-800
    C_KPI_LBL_BG = _rgb(241, 245, 249)  # slate-100
    C_KPI_VAL_BG = _rgb(248, 250, 252)  # slate-50
    C_SEC_BG = _rgb(226, 232, 240)    # slate-200
    C_WHITE = _rgb(255, 255, 255)
    C_SLATE_TEXT = _rgb(71, 85, 105)
    C_DARK_TEXT = _rgb(15, 23, 42)

    C_GREEN_BG = _rgb(220, 252, 231)
    C_GREEN_FG = _rgb(21, 128, 61)
    C_RED_BG = _rgb(254, 226, 226)
    C_RED_FG = _rgb(185, 28, 28)
    C_TEAL_BG = _rgb(204, 251, 241)
    C_TEAL_FG = _rgb(15, 118, 110)
    C_AMBER_BG = _rgb(254, 243, 199)
    C_AMBER_FG = _rgb(180, 83, 9)
    C_GRAY_BG = _rgb(241, 245, 249)
    C_GRAY_FG = _rgb(100, 116, 139)

    USD = "$#,##0.00;($#,##0.00);$0.00"
    PCT_SIGNED = "+0.00%;-0.00%;0.00%"
    PCT_PLAIN = "0.0%"
    QTY_FMT = "#,##0.####"
    DEC1 = "0.0"
    DEC2 = "0.00"
    INT_FMT = "#,##0"

    # Lookup existing sheet metadata (conditional formats & slicers) by title
    sheet_meta_by_title: dict[str, dict[str, Any]] = {}
    for sh_info in existing_meta.get("sheets") or []:
        title = (sh_info.get("properties") or {}).get("title")
        if title:
            sheet_meta_by_title[title] = sh_info

    # 1. Remove old conditional format rules on all managed tabs (prevents duplicate buildup)
    for title in TAB_ORDER:
        ws = ws_map[title]
        old_cf = (sheet_meta_by_title.get(title) or {}).get("conditionalFormats") or []
        for idx in range(len(old_cf) - 1, -1, -1):
            reqs.append({"deleteConditionalFormatRule": {"sheetId": ws.id, "index": idx}})

    # 2. Shared banner / KPI / header styling helper for tabular sheets (Portfolio, Signals, Orders, Recurring)
    def _style_tabular(title: str, ncols: int, last_row: int, freeze_cols: int, has_slicer_band: bool = False):
        ws = ws_map[title]
        sid = ws.id
        # Title banner (Row 1)
        reqs.append(_style_range(sid, 0, 1, 0, ncols, bg=C_TITLE_BG, fg=C_WHITE, bold=True, font_size=11))
        reqs.append(_row_height(sid, 0, 1, 30))
        # KPI labels (Row 2) & KPI values (Row 3)
        reqs.append(_style_range(sid, 1, 2, 0, ncols, bg=C_KPI_LBL_BG, fg=C_SLATE_TEXT, bold=True, font_size=9))
        reqs.append(_style_range(sid, 2, 3, 0, ncols, bg=C_KPI_VAL_BG, fg=C_DARK_TEXT, bold=True, font_size=12))
        reqs.append(_row_height(sid, 2, 3, 28))
        # Spacer / slicer band (Rows 4-5)
        if has_slicer_band:
            reqs.append(_row_height(sid, 3, 5, 30))
        else:
            reqs.append(_style_range(sid, 3, 4, 0, ncols, fg=C_SLATE_TEXT, font_size=9))
            reqs.append(_row_height(sid, 3, 5, 18))
        # Table header (Row 6)
        reqs.append(_style_range(sid, 5, 6, 0, ncols, bg=C_HDR_BG, fg=C_WHITE, bold=True, font_size=10))
        reqs.append(_row_height(sid, 5, 6, 28))
        # Reset data rows base styling
        if last_row > 6:
            reqs.append(_style_range(sid, 6, last_row, 0, ncols, bg=C_WHITE, fg=C_DARK_TEXT, bold=False, font_size=10))
        # Freeze rows 1..6 and optional Ticker column
        reqs.append(
            {
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": sid,
                        "gridProperties": {"frozenRowCount": 6, "frozenColumnCount": freeze_cols},
                    },
                    "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
                }
            }
        )
        # Basic filter on Row 6 through last_row
        reqs.append(
            {
                "setBasicFilter": {
                    "filter": {
                        "range": _grid_range(sid, 5, max(last_row, 7), 0, ncols),
                    }
                }
            }
        )

    # --- Portfolio Tab ---
    p_sid = ws_map["Portfolio"].id
    p_end = meta["p_end"]
    _style_tabular("Portfolio", 30, p_end, freeze_cols=1, has_slicer_band=True)
    # KPI number formats (Row 3: A=MV, B=CB, C=PnL$, D=PnL%, E=Day$, F=Day%, G=Count)
    reqs.extend(
        [
            _fmt_num(p_sid, 2, 3, 0, 3, "CURRENCY", USD),
            _fmt_num(p_sid, 2, 3, 3, 4, "PERCENT", PCT_SIGNED),
            _fmt_num(p_sid, 2, 3, 4, 5, "CURRENCY", USD),
            _fmt_num(p_sid, 2, 3, 5, 6, "PERCENT", PCT_SIGNED),
            _fmt_num(p_sid, 2, 3, 6, 7, "NUMBER", INT_FMT),
            # Data column formats (Rows 7..p_end)
            _fmt_num(p_sid, 6, p_end, 6, 7, "NUMBER", QTY_FMT),       # Units
            _fmt_num(p_sid, 6, p_end, 7, 9, "CURRENCY", USD),         # Price, Day Chg $
            _fmt_num(p_sid, 6, p_end, 9, 10, "PERCENT", PCT_SIGNED),  # Day Chg %
            _fmt_num(p_sid, 6, p_end, 10, 12, "CURRENCY", USD),       # Avg Cost, Market Value
            _fmt_num(p_sid, 6, p_end, 12, 13, "PERCENT", PCT_PLAIN),  # Weight %
            _fmt_num(p_sid, 6, p_end, 13, 15, "CURRENCY", USD),       # Cost Basis, Unrealized P&L $
            _fmt_num(p_sid, 6, p_end, 15, 16, "PERCENT", PCT_SIGNED), # Unrealized P&L %
            _fmt_num(p_sid, 6, p_end, 16, 17, "NUMBER", DEC1),        # RSI
            _fmt_num(p_sid, 6, p_end, 17, 19, "CURRENCY", USD),       # 52W Low, 52W High
            _fmt_num(p_sid, 6, p_end, 19, 20, "PERCENT", PCT_PLAIN),  # 52W Pos %
            _fmt_num(p_sid, 6, p_end, 20, 23, "PERCENT", PCT_SIGNED), # 1W, 1M, 1Y %
            _fmt_num(p_sid, 6, p_end, 23, 24, "NUMBER", DEC1),        # P/E
            _fmt_num(p_sid, 6, p_end, 24, 25, "NUMBER", DEC2),        # P/S
            _fmt_num(p_sid, 6, p_end, 25, 26, "PERCENT", PCT_SIGNED), # Rev Growth %
            _fmt_num(p_sid, 6, p_end, 27, 29, "CURRENCY", USD),       # Last 5 Buys/Sells Avg
            # Bold Ticker & Market Value columns
            _style_range(p_sid, 6, p_end, 0, 1, bold=True),
            _style_range(p_sid, 6, p_end, 11, 12, bold=True),
            # Conditional formatting: Day Chg ($ / %), Unrealized P&L ($ / %), 1W/1M/1Y
            _cf_rule(p_sid, 6, p_end, 8, 10, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG),
            _cf_rule(p_sid, 6, p_end, 8, 10, "NUMBER_LESS", ["0"], fg=C_RED_FG),
            _cf_rule(p_sid, 6, p_end, 14, 16, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG),
            _cf_rule(p_sid, 6, p_end, 14, 16, "NUMBER_LESS", ["0"], fg=C_RED_FG),
            _cf_rule(p_sid, 6, p_end, 20, 23, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG),
            _cf_rule(p_sid, 6, p_end, 20, 23, "NUMBER_LESS", ["0"], fg=C_RED_FG),
            # RSI oversold (<=35 green) / overbought (>=70 red)
            _cf_rule(p_sid, 6, p_end, 16, 17, "NUMBER_LESS_THAN_EQ", ["35"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True),
            _cf_rule(p_sid, 6, p_end, 16, 17, "NUMBER_GREATER_THAN_EQ", ["70"], bg=C_RED_BG, fg=C_RED_FG, bold=True),
            # Column widths
            _col_width(p_sid, 0, 1, 90),
            _col_width(p_sid, 1, 2, 220),
            _col_width(p_sid, 2, 3, 75),
            _col_width(p_sid, 3, 4, 130),
            _col_width(p_sid, 4, 5, 180),
            _col_width(p_sid, 5, 6, 135),
            _col_width(p_sid, 6, 16, 105),
            _col_width(p_sid, 16, 26, 88),
            _col_width(p_sid, 26, 27, 170),
            _col_width(p_sid, 27, 29, 115),
            _col_width(p_sid, 29, 30, 240),
        ]
    )

    # Idempotent Slicers on Portfolio (Broker=col 3, Account=col 4, Group=col 5)
    existing_slicers = (sheet_meta_by_title.get("Portfolio") or {}).get("slicers") or []
    slicer_by_title = {
        ((sl.get("spec") or {}).get("title") or ""): sl
        for sl in existing_slicers
    }
    slicer_defs = [
        ("Broker", 3, 0),   # anchor at Row 4, Col A
        ("Account", 4, 2),  # anchor at Row 4, Col C
        ("Group", 5, 5),    # anchor at Row 4, Col F
    ]
    slicer_range = _grid_range(p_sid, 5, max(p_end, 7), 0, 30)
    for sl_title, col_idx, anchor_col in slicer_defs:
        existing = slicer_by_title.get(sl_title)
        if existing and existing.get("slicerId") is not None:
            reqs.append(
                {
                    "updateSlicerSpec": {
                        "slicerId": existing["slicerId"],
                        "spec": {
                            "dataRange": slicer_range,
                            "columnIndex": col_idx,
                            "title": sl_title,
                            "applyToPivotTables": False,
                        },
                        "fields": "dataRange,columnIndex,title,applyToPivotTables",
                    }
                }
            )
        else:
            reqs.append(
                {
                    "addSlicer": {
                        "slicer": {
                            "spec": {
                                "dataRange": slicer_range,
                                "columnIndex": col_idx,
                                "title": sl_title,
                                "applyToPivotTables": False,
                            },
                            "position": {
                                "overlayPosition": {
                                    "anchorCell": {
                                        "sheetId": p_sid,
                                        "rowIndex": 3,
                                        "columnIndex": anchor_col,
                                    },
                                    "offsetXPixels": 4,
                                    "offsetYPixels": 4,
                                    "widthPixels": 210,
                                    "heightPixels": 50,
                                }
                            },
                        }
                    }
                }
            )

    # --- Signals Tab ---
    s_sid = ws_map["Signals"].id
    s_end = meta["s_end"]
    _style_tabular("Signals", 27, s_end, freeze_cols=1)
    reqs.extend(
        [
            _fmt_num(s_sid, 2, 3, 0, 5, "NUMBER", INT_FMT),
            _fmt_num(s_sid, 2, 3, 5, 6, "CURRENCY", USD),
            _fmt_num(s_sid, 6, s_end, 3, 5, "NUMBER", INT_FMT),       # Buy/Trim scores
            _fmt_num(s_sid, 6, s_end, 5, 6, "NUMBER", DEC1),          # Val %ile
            _fmt_num(s_sid, 6, s_end, 6, 8, "NUMBER", DEC1),          # P/E, P/E Med
            _fmt_num(s_sid, 6, s_end, 8, 10, "NUMBER", DEC2),         # P/S, P/S Med
            _fmt_num(s_sid, 6, s_end, 10, 12, "PERCENT", PCT_SIGNED), # Rev/NI YoY %
            _fmt_num(s_sid, 6, s_end, 12, 13, "NUMBER", DEC1),        # Fwd P/E
            _fmt_num(s_sid, 6, s_end, 13, 14, "PERCENT", PCT_SIGNED), # Fwd Rev %
            _fmt_num(s_sid, 6, s_end, 14, 15, "NUMBER", "+#,##0;-#,##0;0"),  # EPS Rev (30d)
            _fmt_num(s_sid, 6, s_end, 15, 16, "CURRENCY", USD),       # Price
            _fmt_num(s_sid, 6, s_end, 16, 17, "PERCENT", PCT_SIGNED), # 52W DD %
            _fmt_num(s_sid, 6, s_end, 17, 18, "PERCENT", PCT_PLAIN),  # 52W Pos %
            _fmt_num(s_sid, 6, s_end, 18, 19, "NUMBER", DEC1),        # RSI
            _fmt_num(s_sid, 6, s_end, 19, 20, "PERCENT", PCT_SIGNED), # vs Recent Buy %
            _fmt_num(s_sid, 6, s_end, 20, 21, "PERCENT", PCT_PLAIN),  # Weight %
            _fmt_num(s_sid, 6, s_end, 21, 22, "CURRENCY", USD),       # Market Value
            _fmt_num(s_sid, 6, s_end, 22, 23, "PERCENT", PCT_SIGNED), # Unrealized P&L %
            _style_range(s_sid, 6, s_end, 0, 1, bold=True),
            # Signal badge colors (Col C)
            _cf_rule(s_sid, 6, s_end, 2, 3, "TEXT_EQ", ["Value Dislocation"], bg=C_TEAL_BG, fg=C_TEAL_FG, bold=True),
            _cf_rule(s_sid, 6, s_end, 2, 3, "TEXT_EQ", ["Accumulate"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True),
            _cf_rule(s_sid, 6, s_end, 2, 3, "TEXT_EQ", ["Trim Candidate"], bg=C_RED_BG, fg=C_RED_FG, bold=True),
            _cf_rule(s_sid, 6, s_end, 2, 3, "TEXT_EQ", ["Hold / Neutral"], bg=C_GRAY_BG, fg=C_GRAY_FG),
            # Valuation %ile cheap (<=25 green) / rich (>=75 red)
            _cf_rule(s_sid, 6, s_end, 5, 6, "NUMBER_LESS_THAN_EQ", ["25"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True),
            _cf_rule(s_sid, 6, s_end, 5, 6, "NUMBER_GREATER_THAN_EQ", ["75"], bg=C_RED_BG, fg=C_RED_FG, bold=True),
            # EPS Rev (30d) net upgrades green / downgrades red (Col O)
            _cf_rule(s_sid, 6, s_end, 14, 15, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG, bold=True),
            _cf_rule(s_sid, 6, s_end, 14, 15, "NUMBER_LESS", ["0"], fg=C_RED_FG, bold=True),
            # RSI oversold / overbought (Col S)
            _cf_rule(s_sid, 6, s_end, 18, 19, "NUMBER_LESS_THAN_EQ", ["35"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True),
            _cf_rule(s_sid, 6, s_end, 18, 19, "NUMBER_GREATER_THAN_EQ", ["70"], bg=C_RED_BG, fg=C_RED_FG, bold=True),
            # P&L % green/red (Col W)
            _cf_rule(s_sid, 6, s_end, 22, 23, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG),
            _cf_rule(s_sid, 6, s_end, 22, 23, "NUMBER_LESS", ["0"], fg=C_RED_FG),
            # Column widths
            _col_width(s_sid, 0, 1, 85),
            _col_width(s_sid, 1, 2, 200),
            _col_width(s_sid, 2, 3, 140),
            _col_width(s_sid, 3, 23, 94),
            _col_width(s_sid, 23, 24, 190),
            _col_width(s_sid, 24, 25, 130),
            _col_width(s_sid, 25, 26, 320),
            _col_width(s_sid, 26, 27, 340),
            _style_range(s_sid, 6, s_end, 26, 27, wrap="WRAP"),
        ]
    )

    # --- Orders Tab ---
    o_sid = ws_map["Orders"].id
    o_end = meta["o_end"]
    _style_tabular("Orders", 12, o_end, freeze_cols=2)
    reqs.extend(
        [
            _fmt_num(o_sid, 2, 3, 0, 1, "NUMBER", INT_FMT),
            _fmt_num(o_sid, 2, 3, 1, 2, "CURRENCY", USD),
            _fmt_num(o_sid, 2, 3, 2, 4, "NUMBER", INT_FMT),
            _fmt_num(o_sid, 2, 3, 4, 6, "CURRENCY", USD),
            _fmt_num(o_sid, 6, o_end, 6, 7, "NUMBER", QTY_FMT),
            _fmt_num(o_sid, 6, o_end, 7, 10, "CURRENCY", USD),
            _style_range(o_sid, 6, o_end, 1, 2, bold=True),
            _cf_rule(o_sid, 6, o_end, 4, 5, "TEXT_EQ", ["BUY"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True),
            _cf_rule(o_sid, 6, o_end, 4, 5, "TEXT_EQ", ["SELL"], bg=C_RED_BG, fg=C_RED_FG, bold=True),
            _col_width(o_sid, 0, 1, 135),
            _col_width(o_sid, 1, 2, 85),
            _col_width(o_sid, 2, 3, 125),
            _col_width(o_sid, 3, 4, 180),
            _col_width(o_sid, 4, 6, 90),
            _col_width(o_sid, 6, 10, 105),
            _col_width(o_sid, 10, 11, 85),
            _col_width(o_sid, 11, 12, 240),
        ]
    )

    # --- Recurring Tab ---
    r_sid = ws_map["Recurring"].id
    r_end = meta["r_end"]
    _style_tabular("Recurring", 15, r_end, freeze_cols=1)
    reqs.extend(
        [
            _fmt_num(r_sid, 2, 3, 0, 2, "NUMBER", INT_FMT),
            _fmt_num(r_sid, 2, 3, 2, 5, "CURRENCY", USD),
            _fmt_num(r_sid, 2, 3, 5, 6, "NUMBER", INT_FMT),
            _fmt_num(r_sid, 6, r_end, 6, 8, "CURRENCY", USD),
            _fmt_num(r_sid, 6, r_end, 11, 12, "CURRENCY", USD),
            _fmt_num(r_sid, 6, r_end, 12, 13, "NUMBER", QTY_FMT),
            _style_range(r_sid, 6, r_end, 0, 1, bold=True),
            _cf_rule(r_sid, 6, r_end, 1, 2, "TEXT_EQ", ["Active"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True),
            _cf_rule(r_sid, 6, r_end, 1, 2, "TEXT_EQ", ["Paused"], bg=C_AMBER_BG, fg=C_AMBER_FG, bold=True),
            _col_width(r_sid, 0, 1, 90),
            _col_width(r_sid, 1, 2, 95),
            _col_width(r_sid, 2, 3, 120),
            _col_width(r_sid, 3, 4, 175),
            _col_width(r_sid, 4, 5, 135),
            _col_width(r_sid, 5, 6, 105),
            _col_width(r_sid, 6, 8, 120),
            _col_width(r_sid, 8, 9, 130),
            _col_width(r_sid, 9, 11, 130),
            _col_width(r_sid, 11, 13, 125),
            _col_width(r_sid, 13, 14, 180),
            _col_width(r_sid, 14, 15, 135),
        ]
    )

    # --- Overview Tab ---
    ov_sid = ws_map["Overview"].id
    ov_rows = len(tables["Overview"])
    ov_secs = meta["ov_sections"]
    reqs.extend(
        [
            _style_range(ov_sid, 0, 1, 0, 9, bg=C_TITLE_BG, fg=C_WHITE, bold=True, font_size=11),
            _row_height(ov_sid, 0, 1, 30),
            _style_range(ov_sid, 1, 2, 0, 9, bg=C_KPI_LBL_BG, fg=C_SLATE_TEXT, bold=True, font_size=9),
            _style_range(ov_sid, 2, 3, 0, 9, bg=C_KPI_VAL_BG, fg=C_DARK_TEXT, bold=True, font_size=12),
            _row_height(ov_sid, 2, 3, 28),
            # Reset below KPI strip
            _style_range(ov_sid, 3, max(ov_rows, 4), 0, 9, bg=C_WHITE, fg=C_DARK_TEXT, bold=False, font_size=10),
            # Overview KPI formats
            _fmt_num(ov_sid, 2, 3, 0, 4, "CURRENCY", USD),
            _fmt_num(ov_sid, 2, 3, 4, 5, "PERCENT", PCT_SIGNED),
            _fmt_num(ov_sid, 2, 3, 5, 6, "CURRENCY", USD),
            _fmt_num(ov_sid, 2, 3, 6, 7, "PERCENT", PCT_SIGNED),
            _fmt_num(ov_sid, 2, 3, 7, 9, "NUMBER", INT_FMT),
            # Freeze top 3 KPI rows
            {
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": ov_sid,
                        "gridProperties": {"frozenRowCount": 3, "frozenColumnCount": 0},
                    },
                    "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
                }
            },
            _col_width(ov_sid, 0, 1, 185),
            _col_width(ov_sid, 1, 2, 195),
            _col_width(ov_sid, 2, 7, 130),
            _col_width(ov_sid, 7, 9, 115),
        ]
    )

    for sec_name, (hdr_1idx, end_1idx) in ov_secs.items():
        # Section title row is hdr_1idx - 1 (1-based) => hdr_1idx - 2 (0-based)
        sec_title_r0 = hdr_1idx - 2
        hdr_r0 = hdr_1idx - 1
        data_r0 = hdr_1idx
        data_r1 = end_1idx
        ncols_sec = 9 if sec_name in ("brokers", "accounts") else (7 if sec_name == "groups" else (6 if sec_name == "providers" else 3))

        reqs.append(_style_range(ov_sid, sec_title_r0, sec_title_r0 + 1, 0, ncols_sec, bg=C_SEC_BG, fg=C_DARK_TEXT, bold=True, font_size=10))
        reqs.append(_style_range(ov_sid, hdr_r0, hdr_r0 + 1, 0, ncols_sec, bg=C_HDR_BG, fg=C_WHITE, bold=True, font_size=10))

        if data_r1 > data_r0:
            if sec_name in ("brokers", "accounts"):
                if sec_name == "brokers":
                    reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 1, 2, "NUMBER", INT_FMT))
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 2, 7, "CURRENCY", USD))
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 7, 8, "PERCENT", PCT_SIGNED))
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 8, 9, "PERCENT", PCT_PLAIN))
                reqs.append(_cf_rule(ov_sid, data_r0, data_r1, 5, 8, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG))
                reqs.append(_cf_rule(ov_sid, data_r0, data_r1, 5, 8, "NUMBER_LESS", ["0"], fg=C_RED_FG))
            elif sec_name == "groups":
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 1, 2, "NUMBER", INT_FMT))
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 2, 5, "CURRENCY", USD))
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 5, 6, "PERCENT", PCT_SIGNED))
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 6, 7, "PERCENT", PCT_PLAIN))
                reqs.append(_cf_rule(ov_sid, data_r0, data_r1, 3, 6, "NUMBER_GREATER", ["0"], fg=C_GREEN_FG))
                reqs.append(_cf_rule(ov_sid, data_r0, data_r1, 3, 6, "NUMBER_LESS", ["0"], fg=C_RED_FG))
            elif sec_name == "net_worth":
                reqs.append(_fmt_num(ov_sid, data_r0, data_r1, 1, 3, "CURRENCY", USD))

    # --- Signals Guide Tab ---
    g_sid = ws_map["Signals Guide"].id
    g_rows = len(tables["Signals Guide"])
    g_secs = meta["guide_sections"]
    reqs.extend(
        [
            _style_range(g_sid, 0, 1, 0, 5, bg=C_TITLE_BG, fg=C_WHITE, bold=True, font_size=11),
            _row_height(g_sid, 0, 1, 30),
            _style_range(g_sid, 1, 2, 0, 5, bg=C_KPI_LBL_BG, fg=C_SLATE_TEXT, bold=False, font_size=9, wrap="WRAP"),
            _row_height(g_sid, 1, 2, 24),
            _style_range(g_sid, 2, max(g_rows, 3), 0, 5, bg=C_WHITE, fg=C_DARK_TEXT, bold=False, font_size=10, wrap="WRAP"),
            {
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": g_sid,
                        "gridProperties": {"frozenRowCount": 2, "frozenColumnCount": 0},
                    },
                    "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
                }
            },
            _col_width(g_sid, 0, 1, 175),
            _col_width(g_sid, 1, 2, 215),
            _col_width(g_sid, 2, 3, 390),
            _col_width(g_sid, 3, 4, 210),
            _col_width(g_sid, 4, 5, 340),
        ]
    )
    for sec_name, (hdr_1idx, end_1idx) in g_secs.items():
        sec_title_r0 = hdr_1idx - 2
        hdr_r0 = hdr_1idx - 1
        data_r0 = hdr_1idx
        data_r1 = end_1idx
        reqs.append(_style_range(g_sid, sec_title_r0, sec_title_r0 + 1, 0, 5, bg=C_SEC_BG, fg=C_DARK_TEXT, bold=True, font_size=10))
        reqs.append(_row_height(g_sid, sec_title_r0, sec_title_r0 + 1, 26))
        reqs.append(_style_range(g_sid, hdr_r0, hdr_r0 + 1, 0, 5, bg=C_HDR_BG, fg=C_WHITE, bold=True, font_size=10))
        reqs.append(_row_height(g_sid, hdr_r0, hdr_r0 + 1, 26))
        if data_r1 > data_r0:
            reqs.append(_style_range(g_sid, data_r0, data_r1, 0, 1, bold=True))
            if sec_name == "classifications":
                reqs.append(_cf_rule(g_sid, data_r0, data_r1, 1, 2, "TEXT_EQ", ["Value Dislocation"], bg=C_TEAL_BG, fg=C_TEAL_FG, bold=True))
                reqs.append(_cf_rule(g_sid, data_r0, data_r1, 1, 2, "TEXT_EQ", ["Accumulate"], bg=C_GREEN_BG, fg=C_GREEN_FG, bold=True))
                reqs.append(_cf_rule(g_sid, data_r0, data_r1, 1, 2, "TEXT_EQ", ["Trim Candidate"], bg=C_RED_BG, fg=C_RED_FG, bold=True))
                reqs.append(_cf_rule(g_sid, data_r0, data_r1, 1, 2, "TEXT_EQ", ["Hold / Neutral"], bg=C_GRAY_BG, fg=C_GRAY_FG, bold=True))
            elif sec_name == "buy_score":
                reqs.append(_style_range(g_sid, data_r0, data_r1, 3, 4, fg=C_GREEN_FG, bold=True))
            elif sec_name == "trim_score":
                reqs.append(_style_range(g_sid, data_r0, data_r1, 3, 4, fg=C_RED_FG, bold=True))
            elif sec_name == "verification":
                reqs.append(_style_range(g_sid, data_r0, data_r1, 3, 4, bold=True))

    # --- AI Review Tab (formatted ONLY when newly created; never touched once it exists) ---
    if ai_review_created_ws is not None:
        ai_sid = ai_review_created_ws.id
        reqs.extend(
            [
                _style_range(ai_sid, 0, 1, 0, 3, bg=C_HDR_BG, fg=C_WHITE, bold=True, font_size=10),
                _row_height(ai_sid, 0, 1, 28),
                _style_range(ai_sid, 1, 100, 1, 2, wrap="WRAP"),
                {
                    "updateSheetProperties": {
                        "properties": {
                            "sheetId": ai_sid,
                            "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 1},
                        },
                        "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
                    }
                },
                _col_width(ai_sid, 0, 1, 110),
                _col_width(ai_sid, 1, 2, 460),
                _col_width(ai_sid, 2, 3, 160),
            ]
        )

    return reqs


def push_dashboard_to_sheets(snap: dict[str, Any]) -> dict[str, int]:
    """Write all managed tabs, preserve external 'AI Review' tab, and apply idempotent formatting."""
    import gspread

    spreadsheet_id = (settings.GOOGLE_SHEETS_DASHBOARD_ID or "").strip()
    if not spreadsheet_id:
        raise RuntimeError("GOOGLE_SHEETS_DASHBOARD_ID is not configured.")

    creds_path = os.path.expanduser(settings.GOOGLE_CREDS_PATH)
    if not os.path.isfile(creds_path):
        raise RuntimeError(f"Google service account credentials not found at {creds_path}.")

    tables, meta = build_all_sheet_tables(snap)

    gc = gspread.service_account(filename=creds_path)
    sh = gc.open_by_key(spreadsheet_id)

    ws_map: dict[str, Any] = {}
    ordered_ws: list[Any] = []
    for tab in TAB_ORDER:
        data = tables[tab]
        max_cols = max((len(r) for r in data), default=1)
        ws = _get_or_create_worksheet(sh, tab, rows=len(data), cols=max_cols)
        ws.clear()
        ws.update(
            values=data,
            range_name="A1",
            value_input_option="RAW" if tab == "Signals Guide" else "USER_ENTERED",
        )
        ws_map[tab] = ws
        ordered_ws.append(ws)

    # Preserve externally populated 'AI Review' tab if it already exists; create once with headers if missing.
    ai_review_created_ws = None
    try:
        ai_review_ws = sh.worksheet(AI_REVIEW_TAB)
    except gspread.WorksheetNotFound:
        ai_review_ws = sh.add_worksheet(title=AI_REVIEW_TAB, rows=100, cols=6)
        ai_review_ws.update(values=[AI_REVIEW_HEADERS], range_name="A1", value_input_option="RAW")
        ai_review_created_ws = ai_review_ws

    # Remove empty default Sheet1 if still present
    try:
        sheet1 = sh.worksheet("Sheet1")
        vals = sheet1.get_all_values()
        if not any(any(str(c).strip() for c in row) for row in vals):
            sh.del_worksheet(sheet1)
    except gspread.WorksheetNotFound:
        pass

    # Keep tabs in clean order (Overview first, AI Review right after Signals Guide)
    managed_and_ai = set(TAB_ORDER) | {AI_REVIEW_TAB}
    remaining = [w for w in sh.worksheets() if w.title not in managed_and_ai]
    sh.reorder_worksheets(ordered_ws + [ai_review_ws] + remaining)

    # Fetch metadata once to cleanly replace conditional format rules & update slicers idempotently
    existing_meta = sh.fetch_sheet_metadata(
        params={"fields": "sheets(properties(sheetId,title),conditionalFormats,slicers,basicFilter)"}
    )
    reqs = _build_formatting_requests(
        ws_map,
        tables,
        meta,
        existing_meta,
        ai_review_created_ws=ai_review_created_ws,
    )
    if reqs:
        sh.batch_update({"requests": reqs})

    return {
        "positions": len(snap["positions"]),
        "signals": len(snap["signals"]),
        "orders": len(snap["orders"]),
        "recurring": len(snap["recurring"]),
        "net_worth_days": len(snap["net_worth"]),
    }


def export_user_dashboard(db: Session, user: AppUser, dry_run: bool = False) -> dict[str, Any]:
    """Top-level helper called by worker.py and CLI."""
    snap = build_dashboard_snapshot(db, user)
    if dry_run:
        tables, _ = build_all_sheet_tables(snap)
        return {
            "dry_run": True,
            "updated_at": snap["updated_at"],
            "market_status": snap["market_status"],
            "provider_summary": snap["provider_summary"],
            "recurring_status": snap["recurring_status"],
            "counts": {
                "positions": len(snap["positions"]),
                "signals": len(snap["signals"]),
                "orders": len(snap["orders"]),
                "recurring": len(snap["recurring"]),
                "net_worth_days": len(snap["net_worth"]),
            },
            "portfolio_total_mv": round(sum(p["market_value"] for p in snap["positions"]), 2),
            "portfolio_total_pnl": round(sum(p["unrealized_pnl"] for p in snap["positions"]), 2),
            "signals_meta": snap["signals_meta"],
            "brokers": snap["brokers"],
            "accounts": [a for _, a in snap["accounts_pairs"]],
            "groups": snap["groups"],
            "tab_row_counts": {k: len(v) for k, v in tables.items()},
        }

    counts = push_dashboard_to_sheets(snap)
    return {
        "dry_run": False,
        "updated_at": snap["updated_at"],
        "counts": counts,
    }


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Export fresh_start dashboard to Google Sheets.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build all 5 sheet tables locally and print summary without calling Google Sheets API.",
    )
    parser.add_argument(
        "--user",
        default=None,
        help="Username to export (defaults to first active AppUser).",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [sheets_export] %(levelname)s %(message)s")

    db = SessionLocal()
    try:
        q = db.query(AppUser).filter(AppUser.is_active == True)  # noqa: E712
        if args.user:
            q = q.filter(AppUser.username == args.user)
        user = q.first()
        if not user:
            raise RuntimeError("No active AppUser found in database.")

        result = export_user_dashboard(db, user, dry_run=args.dry_run)
        if args.dry_run:
            print(json.dumps(result, indent=2))
        else:
            c = result["counts"]
            print(
                f"[{result['updated_at']}] Exported dashboard to Google Sheets: "
                f"{c['positions']} positions, {c['signals']} signals, "
                f"{c['orders']} orders, {c['recurring']} recurring schedules."
            )
    finally:
        db.close()


if __name__ == "__main__":
    main()

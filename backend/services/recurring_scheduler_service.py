"""
Software-managed recurring buy scheduler for Charles Schwab accounts.

Provides the same schedule lifecycle (create / list / pause / resume / edit / delete)
as Robinhood's native Bonfire recurring API, backed by SQLite (`recurring_schedules`)
and executed during US regular market hours by `worker.py`.
"""
from __future__ import annotations

import calendar
import json
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from models.orm_models import AppUser, OrderAuditLog, SoftwareRecurringSchedule
from services.brokers import broker_manager

log = logging.getLogger("recurring_scheduler")

ET_TZ = ZoneInfo("America/New_York")
SOFTWARE_SCHEDULE_PREFIX = "SW-REC-"

# Execute between 11:00 and 15:55 ET to avoid early-morning volatility and closing cutoff
EXEC_WINDOW_START_MINS = 11 * 60
EXEC_WINDOW_END_MINS = 15 * 60 + 55


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _to_et(dt_utc: datetime | None = None) -> datetime:
    base = dt_utc or _now_utc()
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base.astimezone(ET_TZ)


# ---------------------------------------------------------------------------
# US Equity Market Calendar (NYSE standard holidays)
# ---------------------------------------------------------------------------

def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l_val = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_val) // 451
    month = (h + l_val - 7 * m + 114) // 31
    day = ((h + l_val - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _observed_fixed(year: int, month: int, day: int) -> date:
    d = date(year, month, day)
    if d.weekday() == 5:  # Saturday -> Friday
        return d - timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> Monday
        return d + timedelta(days=1)
    return d


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    offset = (d.weekday() - weekday) % 7
    return d - timedelta(days=offset)


def us_market_holidays(year: int) -> set[date]:
    """Standard NYSE full-day market holidays for a given year."""
    holidays: set[date] = set()

    # New Year's Day (NYSE Rule 7.2: if Jan 1 is Sun -> Mon Jan 2; if Sat -> not observed on prior Dec 31)
    nyd = date(year, 1, 1)
    if nyd.weekday() == 6:
        holidays.add(date(year, 1, 2))
    elif nyd.weekday() < 5:
        holidays.add(nyd)

    # Martin Luther King Jr. Day (3rd Monday in January)
    holidays.add(_nth_weekday(year, 1, 0, 3))
    # Washington's Birthday / Presidents' Day (3rd Monday in February)
    holidays.add(_nth_weekday(year, 2, 0, 3))
    # Good Friday (2 days before Easter Sunday)
    holidays.add(_easter_sunday(year) - timedelta(days=2))
    # Memorial Day (last Monday in May)
    holidays.add(_last_weekday(year, 5, 0))
    # Juneteenth (June 19 observed, since 2022)
    if year >= 2022:
        holidays.add(_observed_fixed(year, 6, 19))
    # Independence Day (July 4 observed)
    holidays.add(_observed_fixed(year, 7, 4))
    # Labor Day (1st Monday in September)
    holidays.add(_nth_weekday(year, 9, 0, 1))
    # Thanksgiving Day (4th Thursday in November)
    holidays.add(_nth_weekday(year, 11, 3, 4))
    # Christmas Day (December 25 observed)
    holidays.add(_observed_fixed(year, 12, 25))
    return holidays


def is_us_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in us_market_holidays(d.year)


def next_trading_day(d: date) -> date:
    cur = d
    while not is_us_trading_day(cur):
        cur += timedelta(days=1)
    return cur


def is_within_execution_window(now_utc: datetime | None = None) -> bool:
    et = _to_et(now_utc)
    if not is_us_trading_day(et.date()):
        return False
    mins = et.hour * 60 + et.minute
    return EXEC_WINDOW_START_MINS <= mins < EXEC_WINDOW_END_MINS


# ---------------------------------------------------------------------------
# Schedule Date Math
# ---------------------------------------------------------------------------

def compute_initial_dates(
    start_date_str: str | None,
    now_utc: datetime | None = None,
) -> tuple[str, str]:
    """
    Compute `(start_date, next_investment_date)` ISO strings for a new schedule.
    If `start_date_str` falls on a weekend/holiday, `next_investment_date` rolls forward
    to the next US trading day. If `start_date` is today after the execution window,
    `next_investment_date` rolls to the next trading day.
    """
    et = _to_et(now_utc)
    today_et = et.date()
    after_cutoff = (et.hour * 60 + et.minute) >= EXEC_WINDOW_END_MINS

    if start_date_str:
        try:
            parsed = date.fromisoformat(start_date_str.strip()[:10])
        except ValueError as e:
            raise ValueError("Start date must be a valid YYYY-MM-DD date.") from e
        nxt = next_trading_day(parsed)
        if nxt == today_et and after_cutoff:
            nxt = next_trading_day(today_et + timedelta(days=1))
        return parsed.isoformat(), nxt.isoformat()

    if is_us_trading_day(today_et) and not after_cutoff:
        base = today_et
    else:
        base = next_trading_day(today_et + timedelta(days=1))
    return base.isoformat(), base.isoformat()


def compute_next_investment_date(
    frequency: str,
    from_date: date,
    start_date_str: str | None = None,
) -> str:
    """Compute the next US trading day strictly after `from_date` for `frequency`."""
    freq = (frequency or "daily").strip().lower()
    if freq == "daily":
        candidate = from_date + timedelta(days=1)
    elif freq == "weekly":
        candidate = from_date + timedelta(days=7)
    elif freq == "biweekly":
        candidate = from_date + timedelta(days=14)
    elif freq == "monthly":
        anchor_day = from_date.day
        if start_date_str:
            try:
                anchor_day = date.fromisoformat(start_date_str[:10]).day
            except ValueError:
                pass
        if from_date.month == 12:
            year, month = from_date.year + 1, 1
        else:
            year, month = from_date.year, from_date.month + 1
        max_day = calendar.monthrange(year, month)[1]
        candidate = date(year, month, min(anchor_day, max_day))
    else:
        candidate = from_date + timedelta(days=1)

    nxt = next_trading_day(candidate)
    if nxt <= from_date:
        nxt = next_trading_day(from_date + timedelta(days=1))
    return nxt.isoformat()


# ---------------------------------------------------------------------------
# DB Helpers & Normalization
# ---------------------------------------------------------------------------

def is_software_schedule_id(schedule_id: str | None) -> bool:
    return bool(schedule_id and schedule_id.startswith(SOFTWARE_SCHEDULE_PREFIX))


def schedule_row_to_dict(
    row: SoftwareRecurringSchedule,
    account_name_override: str | None = None,
) -> dict[str, Any]:
    return {
        "id": row.id,
        "broker_name": row.broker_name or "Schwab",
        "account_id": row.account_id,
        "account_name": account_name_override or row.account_name or row.account_id,
        "ticker": row.ticker.upper(),
        "instrument_id": None,
        "state": (row.state or "active").lower(),
        "frequency": (row.frequency or "daily").lower(),
        "amount": round(float(row.amount or 0.0), 2),
        "source_of_funds": (row.source_of_funds or "buying_power").lower(),
        "start_date": row.start_date,
        "next_investment_date": row.next_investment_date,
        "total_invested": round(float(row.total_invested or 0.0), 2),
        "total_purchased_quantity": (
            round(float(row.total_purchased_quantity), 6)
            if row.total_purchased_quantity is not None
            else 0.0
        ),
        "paused_reason": row.paused_reason,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "dry_run": False,
        "execution_mode": "software",
        "carryover_amount": round(float(row.carryover_amount or 0.0), 2),
        "last_executed_date": row.last_executed_date,
        "last_error": row.last_error,
    }


def list_software_schedules(
    user_id: str,
    db: Session,
    account_id: str | None = None,
) -> list[SoftwareRecurringSchedule]:
    q = db.query(SoftwareRecurringSchedule).filter(
        SoftwareRecurringSchedule.user_id == user_id,
        SoftwareRecurringSchedule.state != "canceled",
    )
    if account_id and account_id.upper() != "ALL":
        q = q.filter(SoftwareRecurringSchedule.account_id == account_id)
    rows = q.all()
    rows.sort(key=lambda r: (0 if r.state == "active" else 1, r.ticker, r.account_name))
    return rows


def get_software_schedule(
    user_id: str,
    schedule_id: str,
    db: Session,
) -> SoftwareRecurringSchedule | None:
    return (
        db.query(SoftwareRecurringSchedule)
        .filter(
            SoftwareRecurringSchedule.id == schedule_id,
            SoftwareRecurringSchedule.user_id == user_id,
        )
        .first()
    )


def create_software_schedule(
    user_id: str,
    account_id: str,
    account_name: str,
    broker_name: str,
    symbol: str,
    amount: float,
    frequency: str,
    start_date: str | None,
    source_of_funds: str,
    db: Session,
    now_utc: datetime | None = None,
) -> SoftwareRecurringSchedule:
    start_iso, next_iso = compute_initial_dates(start_date, now_utc=now_utc)
    ts = now_utc or _now_utc()
    row = SoftwareRecurringSchedule(
        id=f"{SOFTWARE_SCHEDULE_PREFIX}{uuid.uuid4().hex[:10].upper()}",
        user_id=user_id,
        broker_name=broker_name or "Schwab",
        account_id=account_id,
        account_name=account_name,
        ticker=symbol.upper(),
        state="active",
        frequency=frequency.lower(),
        amount=round(float(amount), 2),
        source_of_funds=(source_of_funds or "buying_power").lower(),
        start_date=start_iso,
        next_investment_date=next_iso,
        last_executed_date=None,
        last_order_id=None,
        last_error=None,
        carryover_amount=0.0,
        total_invested=0.0,
        total_purchased_quantity=0.0,
        paused_reason=None,
        created_at=ts,
        updated_at=ts,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_software_schedule(
    row: SoftwareRecurringSchedule,
    db: Session,
    state: str | None = None,
    amount: float | None = None,
    frequency: str | None = None,
    now_utc: datetime | None = None,
) -> SoftwareRecurringSchedule:
    if row.state == "canceled":
        raise ValueError("Cannot update a canceled recurring schedule.")

    ts = now_utc or _now_utc()
    et = _to_et(ts)
    today_et = et.date()
    after_cutoff = (et.hour * 60 + et.minute) >= EXEC_WINDOW_END_MINS

    was_paused = row.state == "paused"
    if state is not None:
        row.state = state.lower()
        if row.state == "active":
            row.paused_reason = None
            row.last_error = None
    if amount is not None:
        row.amount = round(float(amount), 2)
    if frequency is not None:
        row.frequency = frequency.lower()

    # If resuming from paused and next_investment_date is stale (in the past), advance to next valid day
    if was_paused and row.state == "active":
        needs_roll = not row.next_investment_date
        if row.next_investment_date:
            try:
                cur_next = date.fromisoformat(row.next_investment_date[:10])
                if cur_next < today_et or (cur_next == today_et and after_cutoff):
                    needs_roll = True
            except ValueError:
                needs_roll = True
        if needs_roll:
            if row.last_executed_date == today_et.isoformat() or after_cutoff:
                row.next_investment_date = next_trading_day(today_et + timedelta(days=1)).isoformat()
            else:
                row.next_investment_date = next_trading_day(today_et).isoformat()

    row.updated_at = ts
    db.commit()
    db.refresh(row)
    return row


def delete_software_schedule(
    row: SoftwareRecurringSchedule,
    db: Session,
    now_utc: datetime | None = None,
) -> SoftwareRecurringSchedule:
    row.state = "canceled"
    row.updated_at = now_utc or _now_utc()
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------------------------
# Background Execution Engine
# ---------------------------------------------------------------------------

def _write_audit(
    db: Session,
    *,
    user_id: str,
    action: str,
    broker_name: str,
    account_id: str,
    account_name: str,
    symbol: str,
    order_type: str,
    quantity: float | None = None,
    estimated_notional: float | None = None,
    dry_run: bool = True,
    broker_order_id: str | None = None,
    status: str = "ok",
    message: str | None = None,
    raw_response: Any = None,
) -> None:
    raw_str = None
    if raw_response is not None:
        try:
            raw_str = json.dumps(raw_response, default=str)[:4000]
        except Exception:
            raw_str = str(raw_response)[:4000]
    entry = OrderAuditLog(
        user_id=user_id,
        action=action,
        broker_name=broker_name,
        account_id=account_id,
        account_name=account_name,
        symbol=symbol,
        side="BUY",
        order_type=order_type,
        quantity=quantity,
        estimated_notional=estimated_notional,
        dry_run=dry_run,
        broker_order_id=broker_order_id,
        status=status,
        message=message,
        raw_response=raw_str,
    )
    db.add(entry)
    db.commit()


def execute_due_schwab_schedules(
    user: AppUser,
    db: Session,
    now_utc: datetime | None = None,
    ignore_window: bool = False,
) -> dict[str, Any]:
    """
    Execute all active due Schwab software recurring buy schedules for `user`.

    Safe to call repeatedly every 5 minutes:
      - Gated to US regular market trading hours (11:00 AM – 3:55 PM ET, non-holiday Mon–Fri).
      - Strictly idempotent per schedule per ET calendar day (`last_executed_date`).
      - Respects `TradingSettings.dry_run_mode` and `TradingSettings.max_order_notional`.
    """
    from services.trading_service import get_live_quote, get_or_create_settings

    ts = now_utc or _now_utc()
    if not ignore_window and not is_within_execution_window(ts):
        return {
            "checked": 0,
            "executed": 0,
            "simulated": 0,
            "carryover": 0,
            "errors": 0,
            "executed_accounts": [],
            "skipped_window": True,
        }

    et = _to_et(ts)
    today_et = et.date()
    today_iso = today_et.isoformat()

    due_rows = (
        db.query(SoftwareRecurringSchedule)
        .filter(
            SoftwareRecurringSchedule.user_id == user.id,
            SoftwareRecurringSchedule.state == "active",
            SoftwareRecurringSchedule.next_investment_date.isnot(None),
            SoftwareRecurringSchedule.next_investment_date <= today_iso,
        )
        .all()
    )

    cfg = get_or_create_settings(user.id, db)
    summary: dict[str, Any] = {
        "checked": 0,
        "executed": 0,
        "simulated": 0,
        "carryover": 0,
        "errors": 0,
        "executed_accounts": [],
        "skipped_window": False,
    }

    for row in due_rows:
        # Strict per-day idempotency guard
        if row.last_executed_date == today_iso:
            continue
        summary["checked"] += 1

        sym = row.ticker.upper()
        total_budget = round(float(row.amount or 0.0) + float(row.carryover_amount or 0.0), 2)

        # Enforce Max Order Notional cap
        if cfg.max_order_notional > 0 and total_budget > cfg.max_order_notional:
            err = (
                f"Recurring buy budget (${total_budget:,.2f}) exceeds Max Order Cap "
                f"(${cfg.max_order_notional:,.2f})."
            )
            if row.last_error != err:
                _write_audit(
                    db,
                    user_id=user.id,
                    action="REJECTED",
                    broker_name=row.broker_name,
                    account_id=row.account_id,
                    account_name=row.account_name,
                    symbol=sym,
                    order_type=f"recurring_{row.frequency}",
                    estimated_notional=total_budget,
                    dry_run=bool(cfg.dry_run_mode),
                    broker_order_id=row.id,
                    status="rejected",
                    message=err,
                )
            row.last_error = err
            row.updated_at = ts
            db.commit()
            summary["errors"] += 1
            continue

        # Live quote lookup
        quote = get_live_quote(user, sym, db, account_id=row.account_id)
        ref_price = float(quote.last_price) if (quote and quote.last_price > 0) else 0.0
        if ref_price <= 0:
            err = f"Live quote unavailable for {sym}; will retry."
            if row.last_error != err:
                _write_audit(
                    db,
                    user_id=user.id,
                    action="RECURRING_EXEC",
                    broker_name=row.broker_name,
                    account_id=row.account_id,
                    account_name=row.account_name,
                    symbol=sym,
                    order_type=f"recurring_{row.frequency}",
                    estimated_notional=total_budget,
                    dry_run=bool(cfg.dry_run_mode),
                    broker_order_id=row.id,
                    status="error",
                    message=err,
                )
            row.last_error = err
            row.updated_at = ts
            db.commit()
            summary["errors"] += 1
            continue

        # Dry-Run kill switch
        if cfg.dry_run_mode:
            est_qty = round(total_budget / ref_price, 6)
            sim_id = f"DRY-SWEXEC-{uuid.uuid4().hex[:8].upper()}"
            row.last_executed_date = today_iso
            row.last_order_id = sim_id
            row.last_error = None
            row.next_investment_date = compute_next_investment_date(
                row.frequency, today_et, row.start_date
            )
            row.updated_at = ts
            db.commit()
            _write_audit(
                db,
                user_id=user.id,
                action="RECURRING_EXEC",
                broker_name=row.broker_name,
                account_id=row.account_id,
                account_name=row.account_name,
                symbol=sym,
                order_type=f"recurring_{row.frequency}",
                quantity=est_qty,
                estimated_notional=total_budget,
                dry_run=True,
                broker_order_id=sim_id,
                status="simulated",
                message=(
                    f"Dry-Run: simulated ${total_budget:.2f} recurring buy "
                    f"(~{est_qty:.4f} sh @ ${ref_price:.2f}) for {sym}. "
                    f"Next buy: {row.next_investment_date}."
                ),
            )
            summary["simulated"] += 1
            continue

        # Live Schwab execution
        try:
            res = broker_manager.schwab.place_dollar_equity_order(
                user=user,
                account_id=row.account_id,
                account_name=row.account_name,
                broker_name=row.broker_name,
                symbol=sym,
                amount=float(row.amount),
                reference_price=ref_price,
                carryover_amount=float(row.carryover_amount or 0.0),
            )
        except Exception as exc:
            err = str(exc)
            if row.last_error != err:
                _write_audit(
                    db,
                    user_id=user.id,
                    action="RECURRING_EXEC",
                    broker_name=row.broker_name,
                    account_id=row.account_id,
                    account_name=row.account_name,
                    symbol=sym,
                    order_type=f"recurring_{row.frequency}",
                    estimated_notional=total_budget,
                    dry_run=False,
                    broker_order_id=row.id,
                    status="error",
                    message=err,
                )
            row.last_error = err
            row.updated_at = ts
            db.commit()
            summary["errors"] += 1
            log.warning("schwab recurring %s (%s) failed: %s", row.id, sym, err)
            continue

        next_date_iso = compute_next_investment_date(row.frequency, today_et, row.start_date)

        if res["status"] == "carryover":
            new_carry = round(float(res["new_carryover"]), 2)
            row.carryover_amount = new_carry
            row.last_executed_date = today_iso
            row.last_error = None
            row.next_investment_date = next_date_iso
            row.updated_at = ts
            db.commit()
            _write_audit(
                db,
                user_id=user.id,
                action="RECURRING_CARRYOVER",
                broker_name=row.broker_name,
                account_id=row.account_id,
                account_name=row.account_name,
                symbol=sym,
                order_type=f"recurring_{row.frequency}",
                estimated_notional=float(row.amount),
                dry_run=False,
                broker_order_id=row.id,
                status="carryover",
                message=(
                    f"Schwab API requires whole shares: banked ${row.amount:.2f} toward 1 sh of {sym} "
                    f"(carryover ${new_carry:.2f} / ~${ref_price:.2f}). Next check: {next_date_iso}."
                ),
                raw_response=res.get("raw"),
            )
            summary["carryover"] += 1
            continue

        # Order placed (dollars, fractional_shares, or whole_shares)
        exec_amt = round(float(res["executed_amount"]), 2)
        exec_qty = round(float(res["executed_quantity"]), 6)
        new_carry = round(float(res["new_carryover"]), 2)
        oid = res.get("order_id") or ""
        mode = res.get("mode", "dollars")

        row.total_invested = round(float(row.total_invested or 0.0) + exec_amt, 2)
        row.total_purchased_quantity = round(
            float(row.total_purchased_quantity or 0.0) + exec_qty, 6
        )
        row.carryover_amount = new_carry
        row.last_executed_date = today_iso
        row.last_order_id = oid or row.id
        row.last_error = None
        row.paused_reason = None
        row.next_investment_date = next_date_iso
        row.updated_at = ts
        db.commit()

        carry_note = f"; ${new_carry:.2f} carried over" if new_carry > 0 else ""
        _write_audit(
            db,
            user_id=user.id,
            action="RECURRING_EXEC",
            broker_name=row.broker_name,
            account_id=row.account_id,
            account_name=row.account_name,
            symbol=sym,
            order_type=f"recurring_{row.frequency}",
            quantity=exec_qty,
            estimated_notional=exec_amt,
            dry_run=False,
            broker_order_id=oid or row.id,
            status="executed",
            message=(
                f"Executed live Schwab recurring buy ({mode}): {exec_qty:g} {sym} "
                f"(~${exec_amt:.2f} @ ${ref_price:.2f}{carry_note}). Next buy: {next_date_iso}."
            ),
            raw_response=res.get("raw"),
        )
        summary["executed"] += 1
        if row.account_id not in summary["executed_accounts"]:
            summary["executed_accounts"].append(row.account_id)
        log.info(
            "schwab recurring %s executed: %s %g %s (~$%.2f, mode=%s, carryover=$%.2f)",
            row.id,
            row.account_id,
            exec_qty,
            sym,
            exec_amt,
            mode,
            new_carry,
        )

    return summary

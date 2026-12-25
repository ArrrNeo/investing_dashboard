"""Unit tests for Schwab software-managed recurring buy schedules & execution engine."""
from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from models.database import Base  # noqa: E402
from models.orm_models import (  # noqa: E402
    AppUser,
    OrderAuditLog,
    PositionCache,
    SoftwareRecurringSchedule,
    TradingSettings,
)
from models.schemas import (  # noqa: E402
    QuoteResponse,
    RecurringCreateRequest,
    RecurringUpdateRequest,
)
from services.account_prefs_service import upsert_preference  # noqa: E402
from services.brokers.schwab_provider import SchwabDirectProvider  # noqa: E402
from services.recurring_scheduler_service import (  # noqa: E402
    compute_initial_dates,
    compute_next_investment_date,
    execute_due_schwab_schedules,
    is_us_trading_day,
    is_within_execution_window,
    next_trading_day,
)
from services.sheets_export_service import build_dashboard_snapshot  # noqa: E402
from services import trading_service  # noqa: E402


def _make_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    user = AppUser(
        id="user-1",
        username="tester",
        hashed_password="x",
        snaptrade_user_id="st-1",
        snaptrade_user_secret="sec",
        is_active=True,
    )
    db.add(user)
    db.add(
        PositionCache(
            user_id=user.id,
            account_id="SCHWAB_INDIVIDUAL_4321",
            account_name="Schwab Individual ...4321",
            ticker="NVDA",
            asset_type="stock",
            units=5.0,
            price=135.0,
            cost_basis=120.0,
            market_value=675.0,
            unrealized_pnl=75.0,
            unrealized_pnl_pct=12.5,
        )
    )
    db.add(
        TradingSettings(
            user_id=user.id,
            dry_run_mode=False,
            max_order_notional=10000.0,
            require_confirmation=True,
            allow_extended_hours=False,
        )
    )
    db.commit()
    return db, user


def test_us_market_calendar_and_date_math():
    # Weekends are not trading days
    assert not is_us_trading_day(date(2026, 12, 26))  # Saturday
    assert not is_us_trading_day(date(2026, 12, 27))  # Sunday
    # Christmas 2026 (Fri Dec 25) is a holiday
    assert not is_us_trading_day(date(2026, 12, 25))
    # Good Friday 2026 is April 3
    assert not is_us_trading_day(date(2026, 4, 3))
    # July 4, 2026 is Saturday -> observed Friday July 3
    assert not is_us_trading_day(date(2026, 7, 3))
    # Normal weekday
    assert is_us_trading_day(date(2026, 12, 24))
    # Rolling forward over Christmas + weekend -> Monday Dec 28
    assert next_trading_day(date(2026, 12, 25)) == date(2026, 12, 28)

    # Window check: 11:00 AM ET (16:00 UTC in Dec EST) on Thu Dec 24 -> inside window
    assert is_within_execution_window(datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc))
    # 10:55 AM ET -> before 11:00 AM cutoff
    assert not is_within_execution_window(datetime(2026, 12, 24, 15, 55, tzinfo=timezone.utc))
    # 4:00 PM ET -> after 15:55 cutoff
    assert not is_within_execution_window(datetime(2026, 12, 24, 21, 0, tzinfo=timezone.utc))
    # Christmas 11:00 AM ET -> holiday
    assert not is_within_execution_window(datetime(2026, 12, 25, 16, 0, tzinfo=timezone.utc))

    # Daily skips Christmas + weekend
    assert compute_next_investment_date("daily", date(2026, 12, 24)) == "2026-12-28"
    # Weekly advances 7 days and rolls off holidays (Dec 24 + 7 = Dec 31, Thu trading day)
    assert compute_next_investment_date("weekly", date(2026, 12, 24)) == "2026-12-31"
    # Biweekly
    assert compute_next_investment_date("biweekly", date(2026, 12, 24)) == "2027-01-07"
    # Monthly anchors to start_date day and clamps Feb 28 (Feb 28, 2026 is Sat -> Mon Mar 2)
    assert compute_next_investment_date("monthly", date(2026, 1, 31), "2026-01-31") == "2026-03-02"
    # Initial dates roll weekend/holiday forward and respect post-close cutoff
    s_iso, n_iso = compute_initial_dates(
        "2026-12-25", now_utc=datetime(2026, 12, 24, 15, 0, tzinfo=timezone.utc)
    )
    assert s_iso == "2026-12-25"
    assert n_iso == "2026-12-28"
    _, n_after_close = compute_initial_dates(
        "2026-12-24", now_utc=datetime(2026, 12, 24, 21, 10, tzinfo=timezone.utc)
    )
    assert n_after_close == "2026-12-28"


def test_schwab_recurring_crud_and_unified_listing():
    db, user = _make_db()
    fake_rh = [
        {
            "id": "rh-sched-1",
            "broker_name": "Robinhood",
            "account_id": "RH_1111",
            "account_name": "Robinhood Individual",
            "ticker": "QQQ",
            "state": "active",
            "frequency": "daily",
            "amount": 25.0,
            "source_of_funds": "buying_power",
            "start_date": "2026-12-01",
            "next_investment_date": "2026-12-28",
            "total_invested": 250.0,
            "dry_run": False,
        }
    ]

    # Create Schwab live recurring schedule via exact same interface
    created = trading_service.create_recurring_schedule(
        user,
        RecurringCreateRequest(
            account_id="SCHWAB_INDIVIDUAL_4321",
            symbol="nvda",
            amount=50.0,
            frequency="daily",
            start_date="2026-12-24",
        ),
        db,
    )
    assert created.id.startswith("SW-REC-")
    assert created.broker_name == "Schwab"
    assert created.execution_mode == "software"
    assert created.ticker == "NVDA"
    assert created.amount == 50.0
    assert created.state == "active"
    assert created.dry_run is False

    # Unified listing combines Robinhood + Schwab and respects custom account display names
    upsert_preference(user.id, "SCHWAB_INDIVIDUAL_4321", db, display_name="My Schwab Brokerage")
    with patch("services.trading_service.broker_manager.get_recurring_schedules", return_value=fake_rh):
        all_scheds = trading_service.get_recurring_schedules(user, db, account_id="ALL")
        assert len(all_scheds) == 2
        by_id = {s.id: s for s in all_scheds}
        assert by_id[created.id].account_name == "My Schwab Brokerage"
        assert by_id[created.id].execution_mode == "software"
        assert by_id["rh-sched-1"].execution_mode == "broker"

        # Account filter isolates Schwab without calling Robinhood
        schwab_only = trading_service.get_recurring_schedules(
            user, db, account_id="SCHWAB_INDIVIDUAL_4321"
        )
        assert [s.id for s in schwab_only] == [created.id]

    # Pause & edit amount/frequency
    paused = trading_service.update_recurring_schedule(
        user,
        created.id,
        RecurringUpdateRequest(state="paused", amount=75.0, frequency="weekly"),
        db,
    )
    assert paused.state == "paused"
    assert paused.amount == 75.0
    assert paused.frequency == "weekly"

    # Resume
    resumed = trading_service.update_recurring_schedule(
        user,
        created.id,
        RecurringUpdateRequest(state="active"),
        db,
    )
    assert resumed.state == "active"

    # Delete (soft-cancels)
    del_res = trading_service.delete_recurring_schedule(user, created.id, db)
    assert del_res == {"success": True, "id": created.id, "dry_run": False}

    with patch("services.trading_service.broker_manager.get_recurring_schedules", return_value=[]):
        remaining = trading_service.get_recurring_schedules(user, db)
        assert remaining == []

    # Verify audit trail captured create, update, update, delete
    audits = db.query(OrderAuditLog).filter(OrderAuditLog.user_id == user.id).all()
    actions = [a.action for a in audits]
    assert actions == ["RECURRING_CREATE", "RECURRING_UPDATE", "RECURRING_UPDATE", "RECURRING_DELETE"]
    assert all(a.broker_name == "Schwab" for a in audits)


def test_schwab_recurring_dry_run_mode():
    db, user = _make_db()
    cfg = db.get(TradingSettings, user.id)
    cfg.dry_run_mode = True
    db.commit()

    sim = trading_service.create_recurring_schedule(
        user,
        RecurringCreateRequest(
            account_id="SCHWAB_INDIVIDUAL_4321",
            symbol="VOO",
            amount=100.0,
            frequency="weekly",
            start_date="2026-12-24",
        ),
        db,
    )
    assert sim.dry_run is True
    assert sim.broker_name == "Schwab"
    assert sim.execution_mode == "software"
    assert db.query(SoftwareRecurringSchedule).count() == 0


def test_schwab_provider_dollar_order_and_fallbacks():
    provider = SchwabDirectProvider("/nonexistent/creds.json", "/nonexistent/tokens.json")
    provider._account_directory = {
        "SCHWAB_INDIVIDUAL_4321": {
            "id": "SCHWAB_INDIVIDUAL_4321",
            "name": "Schwab Individual ...4321",
            "hash_value": "HASH_4321",
        }
    }
    provider._account_dir_ts = 1e12
    user = MagicMock()

    # Case 1: Schwab accepts DOLLARS notional order directly
    resp_ok = MagicMock(status_code=201, headers={"Location": "https://api.schwabapi.com/orders/99001"}, text="")
    with patch.object(provider, "_request", return_value=resp_ok) as mock_req:
        res = provider.place_dollar_equity_order(
            user=user,
            account_id="SCHWAB_INDIVIDUAL_4321",
            account_name="Schwab Individual ...4321",
            broker_name="Schwab",
            symbol="NVDA",
            amount=50.0,
            reference_price=125.0,
        )
    assert res["status"] == "placed"
    assert res["mode"] == "dollars"
    assert res["order_id"] == "99001"
    assert res["executed_amount"] == 50.0
    assert res["executed_quantity"] == 0.4
    assert res["new_carryover"] == 0.0
    sent_payload = mock_req.call_args.kwargs["json_body"]
    assert sent_payload["orderLegCollection"][0]["quantityType"] == "DOLLARS"
    assert sent_payload["orderLegCollection"][0]["quantity"] == 50.0

    # Case 2: Schwab rejects DOLLARS + fractional with 400 -> banks carryover when budget < share price
    resp_400 = MagicMock(status_code=400, headers={}, text="Fractional quantities are not supported")
    with patch.object(provider, "_request", side_effect=[resp_400, resp_400]) as mock_req:
        res_carry = provider.place_dollar_equity_order(
            user=user,
            account_id="SCHWAB_INDIVIDUAL_4321",
            account_name="Schwab Individual ...4321",
            broker_name="Schwab",
            symbol="NVDA",
            amount=50.0,
            reference_price=125.0,
            carryover_amount=0.0,
        )
    assert res_carry["status"] == "carryover"
    assert res_carry["new_carryover"] == 50.0
    assert mock_req.call_count == 2

    # Case 3: With $100 carryover + $50 today = $150 >= $125 -> buys 1 whole share, $25 new carryover
    resp_whole_ok = MagicMock(status_code=201, headers={"Location": "https://api.schwabapi.com/orders/99002"}, text="")
    with patch.object(provider, "_request", side_effect=[resp_400, resp_400, resp_whole_ok]) as mock_req:
        res_whole = provider.place_dollar_equity_order(
            user=user,
            account_id="SCHWAB_INDIVIDUAL_4321",
            account_name="Schwab Individual ...4321",
            broker_name="Schwab",
            symbol="NVDA",
            amount=50.0,
            reference_price=125.0,
            carryover_amount=100.0,
        )
    assert res_whole["status"] == "placed"
    assert res_whole["mode"] == "whole_shares"
    assert res_whole["order_id"] == "99002"
    assert res_whole["executed_quantity"] == 1.0
    assert res_whole["executed_amount"] == 125.0
    assert res_whole["new_carryover"] == 25.0
    assert mock_req.call_count == 3
    assert mock_req.call_args_list[2].kwargs["json_body"]["orderLegCollection"][0]["quantity"] == 1

    # Case 4: Insufficient buying power (400) or 500 server error -> NEVER retries!
    resp_funds = MagicMock(status_code=400, headers={}, text="Insufficient buying power for this order")
    with patch.object(provider, "_request", return_value=resp_funds) as mock_req:
        try:
            provider.place_dollar_equity_order(
                user=user,
                account_id="SCHWAB_INDIVIDUAL_4321",
                account_name="Schwab Individual ...4321",
                broker_name="Schwab",
                symbol="NVDA",
                amount=50.0,
                reference_price=125.0,
            )
            raise AssertionError("Expected RuntimeError on insufficient buying power")
        except RuntimeError as e:
            assert "Insufficient buying power" in str(e)
    assert mock_req.call_count == 1


def test_execution_engine_idempotency_carryover_and_dry_run_guard():
    db, user = _make_db()
    # Thu Dec 24, 2026 at 11:30 AM ET (16:30 UTC) — inside market execution window
    market_open_utc = datetime(2026, 12, 24, 16, 30, tzinfo=timezone.utc)
    early_morning_utc = datetime(2026, 12, 24, 15, 30, tzinfo=timezone.utc)  # 10:30 AM ET -> before 11 AM
    after_close_utc = datetime(2026, 12, 24, 21, 30, tzinfo=timezone.utc)

    sched = SoftwareRecurringSchedule(
        id="SW-REC-TEST0001",
        user_id=user.id,
        broker_name="Schwab",
        account_id="SCHWAB_INDIVIDUAL_4321",
        account_name="Schwab Individual ...4321",
        ticker="NVDA",
        state="active",
        frequency="daily",
        amount=50.0,
        source_of_funds="buying_power",
        start_date="2026-12-24",
        next_investment_date="2026-12-24",
    )
    db.add(sched)
    db.commit()

    fake_quote = QuoteResponse(
        symbol="NVDA",
        last_price=125.0,
        source="schwab",
        timestamp=market_open_utc.isoformat(),
    )

    # Outside window (early morning 10:30 AM ET and after close) -> skipped
    res_early = execute_due_schwab_schedules(user, db, now_utc=early_morning_utc)
    assert res_early["skipped_window"] is True
    assert res_early["executed"] == 0
    res_closed = execute_due_schwab_schedules(user, db, now_utc=after_close_utc)
    assert res_closed["skipped_window"] is True
    assert res_closed["executed"] == 0

    # Day 1 inside window -> carryover ($50 banked)
    with (
        patch("services.trading_service.get_live_quote", return_value=fake_quote),
        patch(
            "services.recurring_scheduler_service.broker_manager.schwab.place_dollar_equity_order",
            return_value={
                "status": "carryover",
                "mode": "carryover",
                "order_id": None,
                "executed_amount": 0.0,
                "executed_quantity": 0.0,
                "new_carryover": 50.0,
                "raw": {"mode": "carryover"},
            },
        ) as mock_place,
    ):
        res1 = execute_due_schwab_schedules(user, db, now_utc=market_open_utc)
        assert res1["carryover"] == 1
        assert res1["executed"] == 0

        # Calling again 5 minutes later on the SAME day -> strictly idempotent, 0 calls
        res1_repeat = execute_due_schwab_schedules(
            user, db, now_utc=datetime(2026, 12, 24, 16, 35, tzinfo=timezone.utc)
        )
        assert res1_repeat["checked"] == 0
        assert mock_place.call_count == 1

    db.refresh(sched)
    assert sched.carryover_amount == 50.0
    assert sched.last_executed_date == "2026-12-24"
    # Skipped Christmas (Fri Dec 25) + weekend -> Mon Dec 28
    assert sched.next_investment_date == "2026-12-28"

    # Next trading day (Mon Dec 28, 11:30 AM ET) -> executes live order!
    mon_open_utc = datetime(2026, 12, 28, 16, 30, tzinfo=timezone.utc)
    with (
        patch("services.trading_service.get_live_quote", return_value=fake_quote),
        patch(
            "services.recurring_scheduler_service.broker_manager.schwab.place_dollar_equity_order",
            return_value={
                "status": "placed",
                "mode": "dollars",
                "order_id": "SCHWAB-ORD-77",
                "executed_amount": 100.0,
                "executed_quantity": 0.8,
                "new_carryover": 0.0,
                "raw": {"mode": "dollars"},
            },
        ),
    ):
        res2 = execute_due_schwab_schedules(user, db, now_utc=mon_open_utc)
    assert res2["executed"] == 1
    assert res2["executed_accounts"] == ["SCHWAB_INDIVIDUAL_4321"]
    db.refresh(sched)
    assert sched.total_invested == 100.0
    assert sched.total_purchased_quantity == 0.8
    assert sched.carryover_amount == 0.0
    assert sched.last_order_id == "SCHWAB-ORD-77"
    assert sched.next_investment_date == "2026-12-29"

    # Dry-run kill switch protects live schedules on Tue Dec 29
    cfg = db.get(TradingSettings, user.id)
    cfg.dry_run_mode = True
    db.commit()
    tue_open_utc = datetime(2026, 12, 29, 16, 30, tzinfo=timezone.utc)
    with (
        patch("services.trading_service.get_live_quote", return_value=fake_quote),
        patch(
            "services.recurring_scheduler_service.broker_manager.schwab.place_dollar_equity_order"
        ) as mock_never,
    ):
        res3 = execute_due_schwab_schedules(user, db, now_utc=tue_open_utc)
    assert res3["simulated"] == 1
    assert res3["executed"] == 0
    mock_never.assert_not_called()
    db.refresh(sched)
    assert sched.total_invested == 100.0  # Dry-run does not inflate real total_invested
    assert sched.next_investment_date == "2026-12-30"


def test_sheets_export_includes_schwab_software_recurring():
    db, user = _make_db()
    db.add(
        SoftwareRecurringSchedule(
            id="SW-REC-SHEET1",
            user_id=user.id,
            broker_name="Schwab",
            account_id="SCHWAB_INDIVIDUAL_4321",
            account_name="Schwab Individual ...4321",
            ticker="NVDA",
            state="active",
            frequency="daily",
            amount=50.0,
            source_of_funds="buying_power",
            start_date="2026-12-24",
            next_investment_date="2026-12-28",
            total_invested=200.0,
            total_purchased_quantity=1.5,
        )
    )
    db.commit()
    upsert_preference(user.id, "SCHWAB_INDIVIDUAL_4321", db, display_name="Schwab Core")

    with (
        patch("services.sheets_export_service.broker_manager.get_accounts", return_value=[]),
        patch("services.sheets_export_service.broker_manager.get_recurring_schedules", return_value=[]),
        patch("services.sheets_export_service.broker_manager.get_status", return_value={"providers": {}}),
    ):
        snap = build_dashboard_snapshot(db, user)

    assert len(snap["recurring"]) == 1
    r = snap["recurring"][0]
    assert r["ticker"] == "NVDA"
    assert r["broker"] == "Charles Schwab"
    assert r["account"] == "Schwab Core"
    assert r["amount"] == 50.0
    assert r["state"] == "Active"


if __name__ == "__main__":
    test_us_market_calendar_and_date_math()
    test_schwab_recurring_crud_and_unified_listing()
    test_schwab_recurring_dry_run_mode()
    test_schwab_provider_dollar_order_and_fallbacks()
    test_execution_engine_idempotency_carryover_and_dry_run_guard()
    test_sheets_export_includes_schwab_software_recurring()
    print("ALL SCHWAB RECURRING TESTS PASSED")

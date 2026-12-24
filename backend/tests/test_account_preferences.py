"""Unit tests for account visibility (show/hide) and custom display names across API & Sheets export."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from models.database import Base  # noqa: E402
from models.orm_models import (  # noqa: E402
    AccountActivity,
    AppUser,
    PositionCache,
)
from models.schemas import AccountSummary  # noqa: E402
from routers.accounts import _enrich_with_connections  # noqa: E402
from routers.orders import get_all_orders  # noqa: E402
from routers.portfolio import get_all_portfolios, get_portfolio  # noqa: E402
from services.account_prefs_service import (  # noqa: E402
    get_hidden_account_ids,
    get_preferences_map,
    resolve_display_name,
    upsert_preference,
)
from services.sheets_export_service import build_dashboard_snapshot  # noqa: E402
from services.signals_service import compute_signals  # noqa: E402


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
        snaptrade_user_secret="sec-1",
    )
    db.add(user)
    db.commit()
    return db, user


def _seed_positions_and_orders(db, user: AppUser):
    now = datetime.now(timezone.utc)
    db.add_all([
        PositionCache(
            user_id=user.id,
            account_id="SCHWAB_MARGIN_2428",
            account_name="Schwab Margin ...2428",
            ticker="MSFT",
            asset_type="stock",
            units=10.0,
            price=450.0,
            cost_basis=300.0,
            market_value=4500.0,
            unrealized_pnl=1500.0,
            unrealized_pnl_pct=50.0,
            description="Microsoft",
            fetched_at=now,
        ),
        PositionCache(
            user_id=user.id,
            account_id="RH_5QR11032",
            account_name="Robinhood Individual",
            ticker="BTC",
            asset_type="crypto",
            units=0.0001,
            price=32400.0,
            cost_basis=30000.0,
            market_value=3.24,
            unrealized_pnl=0.24,
            unrealized_pnl_pct=8.0,
            description="Bitcoin",
            fetched_at=now,
        ),
        PositionCache(
            user_id=user.id,
            account_id="RH_116821660259",
            account_name="Robinhood Joint",
            ticker="NVDA",
            asset_type="stock",
            units=20.0,
            price=150.0,
            cost_basis=100.0,
            market_value=3000.0,
            unrealized_pnl=1000.0,
            unrealized_pnl_pct=50.0,
            description="NVIDIA",
            fetched_at=now,
        ),
        AccountActivity(
            id="act-1",
            user_id=user.id,
            account_id="SCHWAB_MARGIN_2428",
            account_name="Schwab Margin ...2428",
            ticker="MSFT",
            type="BUY",
            units=10.0,
            price=300.0,
            amount=-3000.0,
            fee=0.0,
            trade_date=now,
            description="Buy MSFT",
        ),
        AccountActivity(
            id="act-2",
            user_id=user.id,
            account_id="RH_5QR11032",
            account_name="Robinhood Individual",
            ticker="BTC",
            type="BUY",
            units=0.0001,
            price=30000.0,
            amount=-3.0,
            fee=0.0,
            trade_date=now,
            description="Buy BTC",
        ),
    ])
    db.commit()


def test_upsert_and_partial_updates():
    db, user = _make_db()
    # Set display name only
    pref = upsert_preference(user.id, "SCHWAB_MARGIN_2428", db, display_name="  Schwab Traditional IRA  ")
    assert pref.display_name == "Schwab Traditional IRA"
    assert pref.is_hidden is False

    # Hide without clearing display_name
    pref = upsert_preference(user.id, "SCHWAB_MARGIN_2428", db, is_hidden=True)
    assert pref.display_name == "Schwab Traditional IRA"
    assert pref.is_hidden is True

    # Unhide and clear display_name with empty string
    pref = upsert_preference(user.id, "SCHWAB_MARGIN_2428", db, display_name="   ", is_hidden=False)
    assert pref.display_name is None
    assert pref.is_hidden is False

    prefs = get_preferences_map(user.id, db)
    assert resolve_display_name("SCHWAB_MARGIN_2428", "Schwab Margin ...2428", prefs) == "Schwab Margin ...2428"
    assert get_hidden_account_ids(user.id, db) == set()


def test_accounts_enrichment_filters_hidden_and_applies_display_name():
    db, user = _make_db()
    upsert_preference(user.id, "SCHWAB_MARGIN_2428", db, display_name="Traditional IRA")
    upsert_preference(user.id, "RH_5QR11032", db, is_hidden=True)

    raw_accounts = [
        AccountSummary(
            id="SCHWAB_MARGIN_2428",
            name="Schwab Margin ...2428",
            number="****2428",
            institution_name="Charles Schwab",
            broker_name="Schwab",
            total_value=129727.43,
            cash_value=1698.88,
            authorization_id="direct_schwab",
            connection_type="trade",
            tradable=True,
        ),
        AccountSummary(
            id="RH_5QR11032",
            name="Robinhood Individual",
            number="****1032",
            institution_name="Robinhood",
            broker_name="Robinhood",
            total_value=3.24,
            cash_value=0.0,
            authorization_id="direct_robinhood",
            connection_type="trade",
            tradable=True,
        ),
    ]

    visible = _enrich_with_connections([a.model_copy() for a in raw_accounts], user.id, db, include_hidden=False)
    assert [a.id for a in visible] == ["SCHWAB_MARGIN_2428"]
    assert visible[0].name == "Traditional IRA"
    assert visible[0].raw_name == "Schwab Margin ...2428"
    assert visible[0].display_name == "Traditional IRA"
    assert visible[0].is_hidden is False

    all_accts = _enrich_with_connections([a.model_copy() for a in raw_accounts], user.id, db, include_hidden=True)
    assert [a.id for a in all_accts] == ["SCHWAB_MARGIN_2428", "RH_5QR11032"]
    assert all_accts[1].is_hidden is True
    assert all_accts[1].name == "Robinhood Individual"


def test_portfolio_orders_signals_and_sheets_respect_preferences():
    db, user = _make_db()
    _seed_positions_and_orders(db, user)

    # Rename Schwab IRA to a name that does NOT contain "Schwab" (tests broker inference stays Charles Schwab)
    upsert_preference(user.id, "SCHWAB_MARGIN_2428", db, display_name="Retirement IRA")
    # Hide Robinhood Individual (BTC)
    upsert_preference(user.id, "RH_5QR11032", db, is_hidden=True)

    # 1. Portfolio ALL
    with patch("routers.portfolio.get_user_accounts_map", return_value={}):
        resp = get_all_portfolios(current_user=user, db=db)
    tickers = {p.ticker for p in resp.positions}
    assert tickers == {"MSFT", "NVDA"}
    msft = next(p for p in resp.positions if p.ticker == "MSFT")
    assert msft.account_name == "Retirement IRA"
    assert msft.broker_name == "Schwab"

    # Single portfolio endpoint also resolves custom display name
    with patch("routers.portfolio.get_user_accounts_map", return_value={}):
        single = get_portfolio("SCHWAB_MARGIN_2428", current_user=user, db=db)
    assert single.account_name == "Retirement IRA"
    assert single.positions[0].account_name == "Retirement IRA"

    # 2. Orders ALL
    orders = get_all_orders(current_user=user, db=db)
    assert len(orders) == 1
    assert orders[0].ticker == "MSFT"
    assert orders[0].account_name == "Retirement IRA"

    # 3. Signals ALL
    sigs = compute_signals(user=user, db=db, account_id=None, lookback_days=730)
    msft_sig = next(i for i in sigs.items if i.ticker == "MSFT")
    assert msft_sig.accounts == ["Retirement IRA"]
    # Hidden RH_5QR11032 ($3.24) must NOT be counted in total_portfolio_value
    assert sigs.total_portfolio_value == 7500.0

    # 4. Google Sheets Snapshot
    fake_broker_accounts = [
        {"id": "SCHWAB_MARGIN_2428", "name": "Schwab Margin ...2428", "broker_name": "Schwab"},
        {"id": "RH_5QR11032", "name": "Robinhood Individual", "broker_name": "Robinhood"},
        {"id": "RH_116821660259", "name": "Robinhood Joint", "broker_name": "Robinhood"},
    ]
    fake_recurring = [
        {
            "ticker": "NVDA",
            "state": "active",
            "broker_name": "Robinhood",
            "account_id": "RH_116821660259",
            "account_name": "Robinhood Joint",
            "frequency": "daily",
            "amount": 25.0,
        },
        {
            "ticker": "BTC",
            "state": "active",
            "broker_name": "Robinhood",
            "account_id": "RH_5QR11032",
            "account_name": "Robinhood Individual",
            "frequency": "weekly",
            "amount": 10.0,
        },
    ]
    with (
        patch("services.sheets_export_service.broker_manager.get_accounts", return_value=fake_broker_accounts),
        patch("services.sheets_export_service.broker_manager.get_recurring_schedules", return_value=fake_recurring),
        patch("services.sheets_export_service.broker_manager.get_status", return_value={"providers": {}}),
    ):
        snap = build_dashboard_snapshot(db, user)

    assert {p["ticker"] for p in snap["positions"]} == {"MSFT", "NVDA"}
    msft_row = next(p for p in snap["positions"] if p["ticker"] == "MSFT")
    assert msft_row["account"] == "Retirement IRA"
    assert msft_row["broker"] == "Charles Schwab"
    assert ("Charles Schwab", "Retirement IRA") in snap["accounts_pairs"]
    assert all(acct != "Robinhood Individual" for _, acct in snap["accounts_pairs"])

    assert len(snap["orders"]) == 1
    assert snap["orders"][0]["account"] == "Retirement IRA"
    assert snap["orders"][0]["broker"] == "Charles Schwab"

    assert len(snap["recurring"]) == 1
    assert snap["recurring"][0]["ticker"] == "NVDA"

    sig_msft = next(s for s in snap["signals"] if s["ticker"] == "MSFT")
    assert sig_msft["accounts"] == "Retirement IRA"


if __name__ == "__main__":
    test_upsert_and_partial_updates()
    test_accounts_enrichment_filters_hidden_and_applies_display_name()
    test_portfolio_orders_signals_and_sheets_respect_preferences()
    print("ALL ACCOUNT PREFERENCES TESTS PASSED")

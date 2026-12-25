"""
Background worker — proactively keeps all DB cache tables fresh.

Runs as a separate process alongside uvicorn. Shares the same SQLite DB
(WAL mode allows concurrent reads from the API server).

Schedule:
  - Positions:        every 5 min (market open) / 60 min (closed)
  - Market data:      daily at 16:30 ET + immediate on startup
  - Fundamentals:     daily at 17:00 ET + immediate on startup
  - Activities:       every 60 min
  - Schwab recurring: every 5 min (Mon–Fri 11:00–15:55 ET, non-holiday)
  - Sheets export:    every 15 min (Mon–Fri 9:30–16:15 ET) + daily at 17:45 ET
  - Priority jobs:    poll every 30 s for user-triggered urgent jobs
"""

import sys
import os
import time
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Ensure backend/ is on the path when run as `python worker.py`
sys.path.insert(0, str(Path(__file__).parent))

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from config import settings
from models.database import SessionLocal
from models.orm_models import (
    AppUser, PositionCache, TickerMarketData, TickerDetails,
    TickerFundamentals, WorkerJob, HistoricalSnapshot, AccountActivity,
    ValuationHistory,
)
from services.brokers import broker_manager
from services.polygon_service import polygon
from services.simfin_service import simfin
from services.fmp_service import fmp
from services.yfinance_service import yfinance_svc
from services.activity_service import sync_account
from services.auth_service import decrypt_secret
from services.sheets_export_service import (
    export_user_dashboard,
    is_sheets_export_configured,
)
from services.recurring_scheduler_service import (
    execute_due_schwab_schedules,
    is_within_execution_window,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [worker] %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("worker")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_market_open() -> bool:
    et = datetime.now(timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("America/New_York")
    )
    if et.weekday() >= 5:
        return False
    mins = et.hour * 60 + et.minute
    return 9 * 60 + 30 <= mins < 16 * 60


def _is_sheets_market_window() -> bool:
    """Mon–Fri 9:30–16:15 ET so the closing-bell prices are captured."""
    et = datetime.now(timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("America/New_York")
    )
    if et.weekday() >= 5:
        return False
    mins = et.hour * 60 + et.minute
    return 9 * 60 + 30 <= mins <= 16 * 60 + 15


def _all_users(db) -> list[AppUser]:
    return db.query(AppUser).filter(AppUser.is_active == True).all()


def _held_tickers(db) -> set[str]:
    """All unique non-cash tickers currently in positions_cache across all users."""
    rows = db.query(PositionCache.ticker).filter(
        PositionCache.asset_type.notin_(["cash", "option", "crypto"])
    ).distinct().all()
    return {r[0] for r in rows}


def _held_equity_tickers(db) -> set[str]:
    """Held non-ETF equity tickers (excludes cash, option, crypto, and any ticker tagged etf)."""
    rows = db.query(PositionCache.ticker, PositionCache.asset_type).filter(
        PositionCache.asset_type.notin_(["cash", "option", "crypto"])
    ).distinct().all()
    etf_tickers = {t for t, at in rows if (at or "").lower() == "etf"}
    return {t for t, _ in rows if t not in etf_tickers and not t.startswith("$")}


def _parse_position_row(raw: dict, account_id: str, account_name: str) -> dict | None:
    """Convert SnapTrade raw position → dict for PositionCache. Returns None to skip."""
    instrument = raw.get("instrument") or {}
    kind = instrument.get("kind", "stock")

    if kind == "option":
        underlying = instrument.get("underlying") or {}
        ticker = underlying.get("symbol") or underlying.get("raw_symbol") or instrument.get("symbol", "")
    else:
        ticker = instrument.get("symbol") or instrument.get("raw_symbol", "")

    if not ticker:
        return None

    units = float(raw.get("units") or 0)
    price = float(raw.get("price") or 0)
    cost_basis = float(raw.get("cost_basis") or 0)
    market_value = round(units * price, 4)

    if cost_basis and kind != "option":
        unrealized_pnl = round((price - cost_basis) * units, 2)
        unrealized_pnl_pct = round((price - cost_basis) / cost_basis * 100, 2)
    else:
        unrealized_pnl = 0.0
        unrealized_pnl_pct = 0.0

    option_type = strike = expiry = dte = None
    if kind == "option":
        option_type = instrument.get("option_type")
        s = instrument.get("strike_price")
        strike = float(s) if s else None
        expiry = instrument.get("expiration_date")
        if expiry:
            try:
                dte = (datetime.fromisoformat(expiry.split("T")[0]) - datetime.now()).days
            except Exception:
                pass

    return dict(
        account_id=account_id,
        account_name=account_name,
        ticker=ticker.upper(),
        asset_type=kind,
        units=units,
        price=price,
        cost_basis=cost_basis,
        market_value=market_value,
        unrealized_pnl=unrealized_pnl,
        unrealized_pnl_pct=unrealized_pnl_pct,
        description=instrument.get("description") or ticker,
        option_type=option_type,
        strike_price=strike,
        expiry_date=expiry,
        days_to_expiry=dte,
    )


# ---------------------------------------------------------------------------
# Job: Positions
# ---------------------------------------------------------------------------

def job_positions():
    log.info("positions: starting")
    db = SessionLocal()
    try:
        users = _all_users(db)
        for user in users:
            try:
                _sync_user_positions(user, db)
            except Exception as e:
                log.error(f"positions: user {user.username} failed: {e}")
    finally:
        db.close()
    log.info("positions: done")


def job_quotes():
    """Refresh live price + day change for every held ticker from a single source
    (yfinance). Runs on the 5-min cadence so day change stays fresh through the session.

    This is the authoritative source for `day_change_pct` and `prev_close` in
    TickerMarketData — it replaces the old approach of differencing the broker price
    against Polygon's (misaligned, sometimes split-mismatched) previous close."""
    log.info("quotes: starting")
    db = SessionLocal()
    try:
        tickers = sorted(_held_tickers(db))
        if not tickers:
            log.info("quotes: no held tickers")
            return
        quotes = yfinance_svc.get_quotes(tickers)
        updated = 0
        for ticker, q in quotes.items():
            md = db.get(TickerMarketData, ticker)
            if md:
                md.prev_close = q["prev_close"]
                md.day_change_pct = q["day_change_pct"]
                md.market_price = q["price"]
                md.fetched_at = _now()
            else:
                db.add(TickerMarketData(
                    ticker=ticker,
                    prev_close=q["prev_close"],
                    day_change_pct=q["day_change_pct"],
                    market_price=q["price"],
                    fetched_at=_now(),
                ))
            updated += 1
        db.commit()
        missing = sorted(set(tickers) - set(quotes))
        log.info(f"quotes: updated {updated}/{len(tickers)}" +
                 (f", no quote for {missing}" if missing else ""))
    except Exception as e:
        log.error(f"quotes: failed: {e}")
    finally:
        db.close()


def _option_cost_basis_from_activities(
    user_id: str, account_id: str, ticker: str,
    strike: float | None, expiry: str | None, option_type: str | None,
    db,
) -> float | None:
    """
    Derive average open price for an option leg from account_activities.
    Matches BUY/SELL-to-open rows by ticker + strike keyword in description.
    Returns per-contract price (already multiplied by 100 for dollar value)
    or None if no matching activity found.
    """
    if not strike or not option_type:
        return None

    strike_str = str(int(strike)) if strike == int(strike) else str(strike)
    opt_lower = option_type.lower()  # "call" or "put"

    acts = db.query(AccountActivity).filter(
        AccountActivity.user_id == user_id,
        AccountActivity.account_id == account_id,
        AccountActivity.ticker == ticker,
    ).all()

    opens: list[tuple[float, float]] = []  # (units, price_per_contract)
    for a in acts:
        desc = (a.description or "").lower()
        # Match strike and option type in description
        if strike_str not in desc or opt_lower not in desc:
            continue
        if "to open" not in desc:
            continue
        opens.append((abs(a.units or 0), abs(a.price or 0) * 100))

    if not opens:
        return None

    total_units = sum(u for u, _ in opens)
    if total_units == 0:
        return None
    wavg = sum(u * p for u, p in opens) / total_units
    return round(wavg, 2)


def _sync_user_positions(user: AppUser, db):
    accounts = broker_manager.get_accounts(user)
    if not accounts:
        log.warning(f"positions: no accounts returned for user {user.username}; keeping existing cache")
        return

    now = _now()
    today = now.strftime("%Y-%m-%d")
    active_ids = {acct["id"] for acct in accounts}

    # Prune cached positions belonging to accounts no longer returned by active providers
    # (e.g., after switching from SnapTrade UUIDs to direct RH_/SCHWAB_ providers).
    db.query(PositionCache).filter(
        PositionCache.user_id == user.id,
        ~PositionCache.account_id.in_(active_ids),
    ).delete(synchronize_session=False)

    for acct in accounts:
        acct_id = acct["id"]
        acct_name = acct.get("name", acct_id)
        try:
            norm_positions = broker_manager.get_positions(user, acct_id)
            cash = broker_manager.get_cash_balance(user, acct_id)
        except Exception as e:
            log.warning(f"positions: fetch failed {acct_name}: {e}")
            continue

        # Delete stale rows for this account, re-insert fresh
        db.query(PositionCache).filter(
            PositionCache.user_id == user.id,
            PositionCache.account_id == acct_id,
        ).delete(synchronize_session=False)

        # Cash row
        if cash > 0:
            db.add(PositionCache(
                user_id=user.id,
                account_id=acct_id,
                account_name=acct_name,
                ticker="CASH",
                asset_type="cash",
                units=1.0,
                price=round(cash, 2),
                cost_basis=cash,
                market_value=round(cash, 2),
                unrealized_pnl=0.0,
                unrealized_pnl_pct=0.0,
                description="Cash & Cash Equivalents",
                fetched_at=now,
            ))

        # Aggregate multiple lots of the same (ticker, asset_type) into one row
        agg: dict[tuple, dict] = {}
        for pos in norm_positions:
            row = {
                "account_id": acct_id,
                "account_name": acct_name,
                "ticker": pos["ticker"],
                "asset_type": pos["asset_type"],
                "units": float(pos.get("units") or 0.0),
                "price": float(pos.get("price") or 0.0),
                "cost_basis": float(pos.get("cost_basis") or 0.0),
                "market_value": float(pos.get("market_value") or 0.0),
                "unrealized_pnl": float(pos.get("unrealized_pnl") or 0.0),
                "description": pos.get("description") or pos["ticker"],
                "option_type": pos.get("option_type"),
                "strike_price": pos.get("strike_price"),
                "expiry_date": pos.get("expiry_date"),
                "days_to_expiry": pos.get("days_to_expiry"),
            }
            if row["asset_type"] == "option":
                key = (row["ticker"], row["asset_type"],
                       row.get("strike_price"), row.get("expiry_date"), row.get("option_type"))
            else:
                key = (row["ticker"], row["asset_type"])
            if key not in agg:
                agg[key] = dict(row, units=0.0, cost_basis_total=0.0,
                                market_value=0.0, unrealized_pnl=0.0)
            a = agg[key]
            a["units"] += row["units"]
            a["cost_basis_total"] += row["cost_basis"] * abs(row["units"])
            a["market_value"] += row["market_value"]
            a["unrealized_pnl"] += row["unrealized_pnl"]

        for a in agg.values():
            if a["asset_type"] == "option":
                # Prefer direct provider cost basis if available, else derive from activities
                if a["cost_basis_total"] > 0 and a["units"]:
                    avg_cost = round(a["cost_basis_total"] / abs(a["units"]), 4)
                else:
                    activity_cost = _option_cost_basis_from_activities(
                        user.id, a["account_id"], a["ticker"],
                        a.get("strike_price"), a.get("expiry_date"), a.get("option_type"),
                        db,
                    )
                    avg_cost = activity_cost or 0.0
            else:
                avg_cost = a["cost_basis_total"] / a["units"] if a["units"] else 0.0

            if avg_cost and a["price"]:
                pnl_dollar = round((a["price"] - avg_cost) * abs(a["units"]), 2)
                if a["units"] and a["units"] < 0:
                    pnl_dollar = round((avg_cost - a["price"]) * abs(a["units"]), 2)
                pnl_pct = round(pnl_dollar / (avg_cost * abs(a["units"])) * 100, 2) if avg_cost else 0.0
            else:
                pnl_dollar = a["unrealized_pnl"]
                pnl_pct = 0.0

            db.add(PositionCache(
                user_id=user.id, fetched_at=now,
                account_id=a["account_id"], account_name=a["account_name"],
                ticker=a["ticker"], asset_type=a["asset_type"],
                units=a["units"], price=a["price"], cost_basis=avg_cost,
                market_value=round(a["market_value"], 4),
                unrealized_pnl=pnl_dollar,
                unrealized_pnl_pct=pnl_pct,
                description=a["description"],
                option_type=a["option_type"], strike_price=a["strike_price"],
                expiry_date=a["expiry_date"], days_to_expiry=a["days_to_expiry"],
            ))

            # Historical snapshot — write once per ticker per day
            if a["asset_type"] not in ("option", "crypto", "cash"):
                existing = db.query(HistoricalSnapshot).filter(
                    HistoricalSnapshot.user_id == user.id,
                    HistoricalSnapshot.ticker == a["ticker"],
                    HistoricalSnapshot.date == today,
                ).first()
                if not existing:
                    db.add(HistoricalSnapshot(
                        user_id=user.id,
                        ticker=a["ticker"],
                        date=today,
                        close=a["price"],
                        market_value=round(a["market_value"], 4),
                        unrealized_pnl=round(a["unrealized_pnl"], 2),
                    ))

        db.commit()
        log.info(f"positions: {acct_name} ({len(norm_positions)} positions, cash={cash:.2f})")


# ---------------------------------------------------------------------------
# Job: Market data (Polygon OHLCV → RSI + 52wk)
# ---------------------------------------------------------------------------

def job_market_data():
    log.info("market_data: starting")
    db = SessionLocal()
    try:
        tickers = sorted(_held_tickers(db))
        log.info(f"market_data: {len(tickers)} tickers to refresh")
        # Pre-fetch all prev closes and split ratios in one pass so rate-limit gaps
        # are shared across the batch rather than incurred inside _refresh_market_data.
        prev_closes: dict[str, float | None] = {}
        split_ratios: dict[str, float | None] = {}
        for ticker in tickers:
            try:
                prev_closes[ticker] = polygon.get_prev_close(ticker)
            except Exception as e:
                log.warning(f"market_data: prev_close fetch failed {ticker}: {e}")
                prev_closes[ticker] = None
            try:
                split_ratios[ticker] = polygon.get_recent_split(ticker)
                if split_ratios[ticker]:
                    log.info(f"market_data: {ticker} recent split ratio={split_ratios[ticker]:.4f}")
            except Exception as e:
                log.warning(f"market_data: split fetch failed {ticker}: {e}")
                split_ratios[ticker] = None
        for ticker in tickers:
            try:
                _refresh_market_data(ticker, db, prev_close=prev_closes.get(ticker), split_ratio=split_ratios.get(ticker))
            except Exception as e:
                log.error(f"market_data: {ticker} failed: {e}")
    finally:
        db.close()
    log.info("market_data: done")


def _refresh_market_data(ticker: str, db, prev_close: float | None = None, split_ratio: float | None = None):
    data = polygon.get_aggs(ticker)    # returns list of bars or None
    details = polygon.get_details(ticker)  # returns dict or None
    if prev_close is None:
        prev_close = polygon.get_prev_close(ticker)
    if split_ratio is None:
        split_ratio = polygon.get_recent_split(ticker)

    # Use the current price from positions_cache for derive_enrichment
    pos_row = db.query(PositionCache).filter(PositionCache.ticker == ticker).first()
    current_price = pos_row.price if pos_row else 0.0

    en = polygon.derive_enrichment(ticker, current_price, data or [], details or {}, prev_close=prev_close, split_ratio=split_ratio)

    # NOTE: prev_close and day_change_pct are owned exclusively by job_quotes (yfinance,
    # single source, refreshed every 5 min). This job only manages the Polygon-derived
    # technicals (RSI, 52-week range, week/month/year change) so the two don't fight.
    existing = db.get(TickerMarketData, ticker)
    if existing:
        existing.rsi            = en.get("rsi")
        existing.week_52_high   = en.get("week_52_high")
        existing.week_52_low    = en.get("week_52_low")
        existing.one_week_change  = en.get("one_week_change")
        existing.one_month_change = en.get("one_month_change")
        existing.one_year_change  = en.get("one_year_change")
        existing.fetched_at = _now()
    else:
        db.add(TickerMarketData(
            ticker=ticker,
            rsi=en.get("rsi"),
            week_52_high=en.get("week_52_high"),
            week_52_low=en.get("week_52_low"),
            prev_close=en.get("prev_close"),
            day_change_pct=en.get("day_change_pct"),
            one_week_change=en.get("one_week_change"),
            one_month_change=en.get("one_month_change"),
            one_year_change=en.get("one_year_change"),
            fetched_at=_now(),
        ))

    if details:
        existing_d = db.get(TickerDetails, ticker)
        if existing_d:
            existing_d.name = details.get("name")
            existing_d.sector = details.get("sic_description")
            existing_d.market_cap = details.get("market_cap")
            existing_d.description = details.get("description")
            existing_d.fetched_at = _now()
        else:
            db.add(TickerDetails(
                ticker=ticker,
                name=details.get("name"),
                sector=details.get("sic_description"),
                market_cap=details.get("market_cap"),
                description=details.get("description"),
                fetched_at=_now(),
            ))

    db.commit()
    log.info(f"market_data: {ticker} rsi={en.get('rsi')} 52wk={en.get('week_52_low')}–{en.get('week_52_high')} 1y={en.get('one_year_change')}")


# ---------------------------------------------------------------------------
# Job: Fundamentals (SimFin → P/E, P/S, rev growth)
# ---------------------------------------------------------------------------

def job_fundamentals():
    log.info("fundamentals: starting")
    db = SessionLocal()
    try:
        tickers = _held_tickers(db)
        log.info(f"fundamentals: {len(tickers)} tickers")
        for ticker in sorted(tickers):
            try:
                _refresh_fundamentals(ticker, db)
            except Exception as e:
                log.error(f"fundamentals: {ticker} failed: {e}")
    finally:
        db.close()
    log.info("fundamentals: done")


def _refresh_fundamentals(ticker: str, db):
    data = simfin.get_fundamentals(ticker)
    if not any(data.values()):
        # SimFin had no data — try FMP
        try:
            data = fmp.get_fundamentals(ticker) or data
        except Exception:
            pass
    if not any(data.values()):
        # FMP also empty — yfinance fallback for ADRs / foreign stocks
        # NOTE: yfinance is for dev/personal use only — replace with a licensed
        # international fundamentals API (e.g. FMP International) before commercial launch.
        try:
            data = yfinance_svc.get_fundamentals(ticker) or data
        except Exception:
            pass

    existing = db.get(TickerFundamentals, ticker)
    if existing:
        existing.pe_ratio = data.get("pe_ratio")
        existing.ps_ratio = data.get("ps_ratio")
        existing.revenue_growth = data.get("revenue_growth")
        existing.fetched_at = _now()
    else:
        db.add(TickerFundamentals(
            ticker=ticker,
            pe_ratio=data.get("pe_ratio"),
            ps_ratio=data.get("ps_ratio"),
            revenue_growth=data.get("revenue_growth"),
            fetched_at=_now(),
        ))
    db.commit()
    log.info(f"fundamentals: {ticker} pe={data.get('pe_ratio')} ps={data.get('ps_ratio')}")


# ---------------------------------------------------------------------------
# Job: Forward Consensus (yfinance → forward_pe, forward_rev_growth, eps_rev_30d)
# ---------------------------------------------------------------------------

def _trading_today_et() -> str:
    return datetime.now(timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("America/New_York")
    ).strftime("%Y-%m-%d")


def job_forward_consensus(polite_delay: float = 0.5):
    """Fetch daily forward consensus for held non-ETF equities via yfinance (24h disk cache)
    and snapshot today's forward_pe into valuation_history independently of SimFin."""
    log.info("forward_consensus: starting")
    db = SessionLocal()
    try:
        tickers = sorted(_held_equity_tickers(db))
        log.info(f"forward_consensus: {len(tickers)} non-ETF equities")
        today_str = _trading_today_et()
        for ticker in tickers:
            was_cached = yfinance_svc.is_forward_cached(ticker)
            try:
                _refresh_forward_consensus(ticker, db, snapshot_date=today_str)
            except Exception as e:
                log.error(f"forward_consensus: {ticker} failed: {e}")
            if not was_cached and polite_delay > 0:
                time.sleep(polite_delay)
    finally:
        db.close()
    log.info("forward_consensus: done")


def _refresh_forward_consensus(ticker: str, db, snapshot_date: str | None = None):
    md = db.get(TickerMarketData, ticker)
    price = float(md.market_price) if (md and md.market_price and md.market_price > 0) else None
    if price is None:
        pos = db.query(PositionCache).filter(PositionCache.ticker == ticker).first()
        if pos and pos.price and pos.price > 0:
            price = float(pos.price)

    data = yfinance_svc.get_forward_consensus(ticker, market_price=price)
    fwd_pe = data.get("forward_pe")
    fwd_rev = data.get("forward_rev_growth")
    eps_rev = data.get("eps_rev_30d")

    existing = db.get(TickerFundamentals, ticker)
    if existing:
        existing.forward_pe = fwd_pe
        existing.forward_rev_growth = fwd_rev
        existing.eps_rev_30d = eps_rev
        existing.fetched_at = _now()
    else:
        db.add(TickerFundamentals(
            ticker=ticker,
            forward_pe=fwd_pe,
            forward_rev_growth=fwd_rev,
            eps_rev_30d=eps_rev,
            fetched_at=_now(),
        ))

    # Upsert today's forward_pe into valuation_history independently of SimFin so
    # equities missing SimFin data (e.g. ASML, IOT, NBIS, NIO, RBRK, TSEM) still build history.
    if fwd_pe is not None:
        snap_date = snapshot_date or _trading_today_et()
        vh_existing = db.query(ValuationHistory).filter(
            ValuationHistory.ticker == ticker,
            ValuationHistory.date == snap_date,
        ).first()
        if vh_existing:
            vh_existing.forward_pe = fwd_pe
            if vh_existing.price is None and price is not None:
                vh_existing.price = price
        else:
            db.add(ValuationHistory(
                ticker=ticker,
                date=snap_date,
                price=price,
                forward_pe=fwd_pe,
            ))

    db.commit()
    log.info(
        f"forward_consensus: {ticker} fwd_pe={fwd_pe} fwd_rev={fwd_rev} eps_rev_30d={eps_rev}"
    )


# ---------------------------------------------------------------------------
# Job: Valuation history (P/E and P/S time series)
# ---------------------------------------------------------------------------

def job_valuation_history():
    log.info("valuation_history: starting")
    db = SessionLocal()
    try:
        tickers = [t for t in _held_tickers(db) if not t.startswith("$")]
        log.info(f"valuation_history: {len(tickers)} tickers")
        for ticker in sorted(tickers):
            try:
                _refresh_valuation_history(ticker, db)
            except Exception as e:
                log.error(f"valuation_history: {ticker} failed: {e}")
    finally:
        db.close()
    log.info("valuation_history: done")


def _refresh_valuation_history(ticker: str, db):
    """Reconstruct daily P/E and P/S for up to 2 years by joining quarterly
    SimFin financials with Polygon daily price bars.

    Strategy: use current shares outstanding from Polygon details (stable enough
    for valuation bands; shares don't change dramatically quarter to quarter).
    P/E = price / (ttm_net_income / shares); P/S = price / (ttm_revenue / shares).
    """
    hist = simfin.get_quarterly_history(ticker)
    if not hist or not hist.get("quarters"):
        log.info(f"valuation_history: {ticker} no quarterly data")
        return

    quarters = hist["quarters"]  # sorted oldest→newest, each has end_date/ttm_revenue/ttm_ni

    # Get shares outstanding from Polygon details (current, used for all historical dates)
    details = polygon.get_details(ticker) or {}
    shares = details.get("weighted_shares_outstanding") or details.get("share_class_shares_outstanding")
    if not shares or shares <= 0:
        log.info(f"valuation_history: {ticker} no shares outstanding")
        return

    # Fetch 2 years of daily bars from Polygon
    bars = polygon.get_aggs(ticker, days=730) or []
    if not bars:
        log.info(f"valuation_history: {ticker} no price bars")
        return

    # For each bar, use the most recent quarter whose report_date <= bar date
    # (financials are only known after the quarter ends / published)
    def _quarter_as_of(bar_date: str):
        candidates = [q for q in quarters if q["end_date"] <= bar_date]
        return candidates[-1] if candidates else None

    rows_upserted = 0
    for bar in bars:
        ts_ms = bar.get("t", 0)
        bar_date = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        price = bar.get("c")
        if not price:
            continue

        q = _quarter_as_of(bar_date)
        if not q:
            continue

        ttm_ni  = q.get("ttm_ni")
        ttm_rev = q.get("ttm_revenue")

        pe: float | None = None
        ps: float | None = None

        if ttm_ni and ttm_ni > 0:
            eps = ttm_ni / shares
            pe = round(price / eps, 2) if eps > 0 else None
        if ttm_rev and ttm_rev > 0:
            rps = ttm_rev / shares
            ps = round(price / rps, 2) if rps > 0 else None

        existing = db.query(ValuationHistory).filter(
            ValuationHistory.ticker == ticker,
            ValuationHistory.date == bar_date,
        ).first()
        if existing:
            existing.price       = price
            existing.pe          = pe
            existing.ps          = ps
            existing.ttm_revenue = q.get("ttm_revenue")
            existing.ttm_ni      = q.get("ttm_ni")
            # Intentionally preserve existing.forward_pe (owned by job_forward_consensus)
        else:
            db.add(ValuationHistory(
                ticker=ticker, date=bar_date, price=price,
                pe=pe, ps=ps,
                ttm_revenue=q.get("ttm_revenue"), ttm_ni=q.get("ttm_ni"),
            ))
        rows_upserted += 1

    db.commit()
    log.info(f"valuation_history: {ticker} upserted {rows_upserted} rows")


# ---------------------------------------------------------------------------
# Job: Activities (incremental sync)
# ---------------------------------------------------------------------------

def job_activities():
    log.info("activities: starting")
    db = SessionLocal()
    try:
        for user in _all_users(db):
            try:
                accounts = broker_manager.get_accounts(user)
                for acct in accounts:
                    sync_account(
                        user,
                        acct["id"], acct.get("name", acct["id"]),
                        db,
                    )
            except Exception as e:
                log.error(f"activities: user {user.username} failed: {e}")
    finally:
        db.close()
    log.info("activities: done")


# ---------------------------------------------------------------------------
# Job: Google Sheets dashboard export
# ---------------------------------------------------------------------------

def job_sheets_export(force: bool = False):
    if not is_sheets_export_configured():
        return
    if not force and not _is_sheets_market_window():
        return

    log.info("sheets_export: starting (force=%s)", force)
    db = SessionLocal()
    try:
        users = _all_users(db)
        if not users:
            log.warning("sheets_export: no active users found")
            return
        user = users[0]
        res = export_user_dashboard(db, user, dry_run=False)
        c = res["counts"]
        log.info(
            "sheets_export: synced %d positions, %d signals, %d orders, %d recurring",
            c["positions"],
            c["signals"],
            c["orders"],
            c["recurring"],
        )
    except Exception as e:
        log.error(f"sheets_export: failed: {e}")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Job: Schwab software-managed recurring buy schedules
# ---------------------------------------------------------------------------

def job_schwab_recurring():
    if not is_within_execution_window():
        return

    db = SessionLocal()
    try:
        for user in _all_users(db):
            try:
                res = execute_due_schwab_schedules(user, db)
                if res["checked"] > 0:
                    log.info(
                        "schwab_recurring (%s): checked=%d executed=%d simulated=%d carryover=%d errors=%d",
                        user.username,
                        res["checked"],
                        res["executed"],
                        res["simulated"],
                        res["carryover"],
                        res["errors"],
                    )
                if res["executed"] > 0:
                    # Trigger a fresh positions sync so updated cash/holdings appear promptly
                    db.add(WorkerJob(user_id=user.id, job_type="positions", priority=1))
                    db.commit()
            except Exception as e:
                log.error(f"schwab_recurring: user {user.username} failed: {e}")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Job: Priority queue poll (user-triggered urgent jobs)
# ---------------------------------------------------------------------------

def job_priority_poll():
    db = SessionLocal()
    try:
        pending = db.query(WorkerJob).filter(
            WorkerJob.priority == 1,
            WorkerJob.started_at == None,  # noqa: E711
        ).all()
        for job in pending:
            job.started_at = _now()
            db.commit()
            try:
                if job.job_type == "positions":
                    user = db.get(AppUser, job.user_id)
                    if user:
                        _sync_user_positions(user, db)
                elif job.job_type == "market_data" and job.target:
                    _refresh_market_data(job.target, db)
                elif job.job_type == "fundamentals" and job.target:
                    _refresh_fundamentals(job.target, db)
                elif job.job_type == "sheets_export":
                    job_sheets_export(force=True)
                job.completed_at = _now()
                db.commit()
                log.info(f"priority job {job.id[:8]} ({job.job_type}) completed")
            except Exception as e:
                job.error = str(e)
                job.completed_at = _now()
                db.commit()
                log.error(f"priority job {job.id[:8]} ({job.job_type}) failed: {e}")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Seed from existing file caches (one-time migration)
# ---------------------------------------------------------------------------

def _seed_from_file_cache():
    """Import valid file-cached data into new DB tables to avoid cold-start re-fetch."""
    import json
    from pathlib import Path

    cache_root = Path(__file__).parent / "cache"
    db = SessionLocal()
    now = _now()

    try:
        # Polygon aggregates → ticker_market_data
        poly_dir = cache_root / "polygon"
        if poly_dir.exists():
            for f in poly_dir.glob("aggs_*.json"):
                ticker = f.stem[5:]  # strip "aggs_"
                try:
                    payload = json.loads(f.read_text())
                    bars = payload.get("data", payload)
                    if not isinstance(bars, list):
                        continue
                    closes = [b["c"] for b in bars if b.get("c")]
                    highs  = [b["h"] for b in bars if b.get("h")]
                    lows   = [b["l"] for b in bars if b.get("l")]
                    if not closes:
                        continue
                    rsi = polygon._rsi(closes) if len(closes) >= 15 else None
                    if not db.get(TickerMarketData, ticker):
                        db.add(TickerMarketData(
                            ticker=ticker,
                            rsi=rsi,
                            week_52_high=max(highs) if highs else None,
                            week_52_low=min(lows) if lows else None,
                            fetched_at=now,
                        ))
                except Exception:
                    pass

        # Polygon details → ticker_details
        if poly_dir.exists():
            for f in poly_dir.glob("details_*.json"):
                ticker = f.stem[8:]  # strip "details_"
                try:
                    payload = json.loads(f.read_text())
                    d = payload.get("data", payload)
                    if isinstance(d, dict) and not db.get(TickerDetails, ticker):
                        db.add(TickerDetails(
                            ticker=ticker,
                            name=d.get("name"),
                            sector=d.get("sic_description"),
                            market_cap=d.get("market_cap"),
                            description=d.get("description"),
                            fetched_at=now,
                        ))
                except Exception:
                    pass

        # SimFin → ticker_fundamentals
        simfin_dir = cache_root / "simfin"
        if simfin_dir.exists():
            for f in simfin_dir.glob("fundamentals_*.json"):
                ticker = f.stem[13:]  # strip "fundamentals_"
                try:
                    payload = json.loads(f.read_text())
                    d = payload.get("data", payload)
                    if isinstance(d, dict) and not db.get(TickerFundamentals, ticker):
                        db.add(TickerFundamentals(
                            ticker=ticker,
                            pe_ratio=d.get("pe_ratio"),
                            ps_ratio=d.get("ps_ratio"),
                            revenue_growth=d.get("revenue_growth"),
                            fetched_at=now,
                        ))
                except Exception:
                    pass

        db.commit()
        log.info("seed: imported existing file caches into DB")
    except Exception as e:
        log.error(f"seed: failed: {e}")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main():
    log.info("worker starting")

    # One-time: import existing file caches into DB
    _seed_from_file_cache()

    # Run all jobs immediately on startup
    log.info("running initial job cycle...")
    job_positions()
    job_quotes()
    job_market_data()
    job_fundamentals()
    job_forward_consensus()
    job_activities()
    job_valuation_history()
    job_sheets_export(force=True)
    log.info("initial cycle complete")

    scheduler = BlockingScheduler(timezone="UTC")

    # Positions: every 5 min — the handler itself checks market hours
    # and skips if within the last cycle (idempotent delete+insert)
    scheduler.add_job(
        job_positions,
        trigger=IntervalTrigger(minutes=5),
        id="positions",
        max_instances=1,
        coalesce=True,
    )

    # Quotes: every 5 min — live price + day change from yfinance (single source).
    # This keeps day_change_pct fresh through the session.
    scheduler.add_job(
        job_quotes,
        trigger=IntervalTrigger(minutes=5),
        id="quotes",
        max_instances=1,
        coalesce=True,
    )

    # Market data: daily 16:30 ET (20:30 UTC in standard time, 21:30 in DST)
    # Run twice to handle DST transitions
    scheduler.add_job(
        job_market_data,
        trigger=CronTrigger(hour=20, minute=30, timezone="America/New_York"),
        id="market_data",
        max_instances=1,
        coalesce=True,
    )

    # Fundamentals: daily 17:00 ET
    scheduler.add_job(
        job_fundamentals,
        trigger=CronTrigger(hour=17, minute=0, timezone="America/New_York"),
        id="fundamentals",
        max_instances=1,
        coalesce=True,
    )

    # Forward consensus (yfinance): daily 17:15 ET (between fundamentals and valuation_history)
    scheduler.add_job(
        job_forward_consensus,
        trigger=CronTrigger(hour=17, minute=15, timezone="America/New_York"),
        id="forward_consensus",
        max_instances=1,
        coalesce=True,
    )

    # Activities: every 60 min
    scheduler.add_job(
        job_activities,
        trigger=IntervalTrigger(minutes=60),
        id="activities",
        max_instances=1,
        coalesce=True,
    )

    # Valuation history: daily 17:30 ET (after fundamentals job)
    scheduler.add_job(
        job_valuation_history,
        trigger=CronTrigger(hour=17, minute=30, timezone="America/New_York"),
        id="valuation_history",
        max_instances=1,
        coalesce=True,
    )

    # Google Sheets export: every 15 min during US market hours (Mon-Fri 9:30-16:15 ET)
    scheduler.add_job(
        job_sheets_export,
        trigger=IntervalTrigger(minutes=settings.GOOGLE_SHEETS_SYNC_INTERVAL_MINUTES),
        kwargs={"force": False},
        id="sheets_export_market",
        max_instances=1,
        coalesce=True,
    )

    # Google Sheets export: post-close nightly sync at 17:45 ET (after valuation_history)
    scheduler.add_job(
        job_sheets_export,
        trigger=CronTrigger(hour=17, minute=45, timezone="America/New_York"),
        kwargs={"force": True},
        id="sheets_export_nightly",
        max_instances=1,
        coalesce=True,
    )

    # Schwab software-managed recurring buys: every 5 min (self-gated to 11:00–15:55 ET trading days)
    scheduler.add_job(
        job_schwab_recurring,
        trigger=IntervalTrigger(minutes=5),
        id="schwab_recurring",
        max_instances=1,
        coalesce=True,
    )

    # Priority poll: every 30 sec
    scheduler.add_job(
        job_priority_poll,
        trigger=IntervalTrigger(seconds=30),
        id="priority_poll",
        max_instances=1,
        coalesce=True,
    )

    log.info("scheduler started")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("worker shutting down")


if __name__ == "__main__":
    main()

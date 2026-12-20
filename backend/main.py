from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import pytz

from config import settings
from startup import run_startup
from routers import auth, brokers, accounts, portfolio, orders, notes, groups, historical, trading


def _daily_snapshot():
    """
    Runs nightly at 4:30 PM ET (after market close).
    Snapshots every held position's price, market value, and unrealized P&L
    into the historical_snapshots SQLite table for P&L trend charts.
    """
    from models.database import SessionLocal
    from models.orm_models import AppUser, HistoricalSnapshot
    from services.auth_service import decrypt_secret
    from services.snaptrade_service import snaptrade

    today = datetime.now(pytz.timezone("America/New_York")).strftime("%Y-%m-%d")
    db = SessionLocal()
    try:
        for user in db.query(AppUser).filter(AppUser.is_active).all():
            try:
                secret = decrypt_secret(user.snaptrade_user_secret)
                accounts_list = snaptrade.get_accounts(user.snaptrade_user_id, secret)
                for acct in accounts_list:
                    for raw in snaptrade.get_positions(user.snaptrade_user_id, secret, acct["id"]):
                        inst = raw.get("instrument") or {}
                        if inst.get("kind") == "option":
                            continue
                        ticker = (inst.get("symbol") or "").upper()
                        if not ticker:
                            continue
                        price      = float(raw.get("price") or 0)
                        units      = float(raw.get("units") or 0)
                        cost_basis = float(raw.get("cost_basis") or 0)
                        mkt_val    = round(units * price, 2)
                        upnl       = round((price - cost_basis) * units, 2) if cost_basis else 0.0

                        row = db.query(HistoricalSnapshot).filter(
                            HistoricalSnapshot.user_id == user.id,
                            HistoricalSnapshot.ticker  == ticker,
                            HistoricalSnapshot.date    == today,
                        ).first()
                        if row:
                            row.close           = price
                            row.market_value    = mkt_val
                            row.unrealized_pnl  = upnl
                        else:
                            db.add(HistoricalSnapshot(
                                user_id=user.id, ticker=ticker, date=today,
                                close=price, market_value=mkt_val, unrealized_pnl=upnl,
                            ))
                db.commit()
                print(f"[snapshot] {today} — snapshotted positions for user {user.username}")
            except Exception as e:
                print(f"[snapshot] failed for user {user.id}: {e}")
                db.rollback()
    finally:
        db.close()


_scheduler = BackgroundScheduler(timezone=pytz.timezone("America/New_York"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    run_startup()
    _scheduler.add_job(
        _daily_snapshot,
        CronTrigger(hour=16, minute=30, timezone=pytz.timezone("America/New_York")),
        id="daily_snapshot",
        replace_existing=True,
    )
    _scheduler.start()
    print("[scheduler] daily snapshot job scheduled at 16:30 ET")
    yield
    _scheduler.shutdown(wait=False)


app = FastAPI(
    title="Portfolio Tracker API",
    version="0.1.0",
    description="Multi-broker portfolio tracker powered by SnapTrade",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(brokers.router)
app.include_router(accounts.router)
app.include_router(portfolio.router)
app.include_router(orders.router)
app.include_router(notes.router)
app.include_router(groups.router)
app.include_router(historical.router)
app.include_router(trading.router)


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}

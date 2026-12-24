from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from models.database import get_db
from models.orm_models import (
    AppUser, Note, Group, PositionGroup,
    PositionCache, TickerMarketData, TickerDetails, TickerFundamentals,
)
from models.schemas import Position, PortfolioResponse
from services.account_prefs_service import (
    get_hidden_account_ids,
    get_preferences_map,
    resolve_display_name,
)
from services.auth_service import get_current_user
from services.brokers import broker_manager
from services.trading_service import get_user_accounts_map, _infer_broker_from_name

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


# ---------------------------------------------------------------------------
# Cold-start helpers (only used when positions_cache is empty for the user)
# ---------------------------------------------------------------------------

def _parse_position(raw: dict, account_id: str, account_name: str) -> Position | None:
    instrument = raw.get("instrument") or {}
    kind = instrument.get("kind", "stock")

    if kind == "option":
        underlying = instrument.get("underlying") or {}
        ticker = underlying.get("symbol") or underlying.get("raw_symbol") or instrument.get("symbol", "")
    else:
        ticker = instrument.get("symbol") or instrument.get("raw_symbol", "")

    if not ticker:
        return None

    units      = float(raw.get("units") or 0)
    price      = float(raw.get("price") or 0)
    cost_basis = float(raw.get("cost_basis") or 0)
    market_value = units * price

    if cost_basis and kind != "option":
        unrealized_pnl     = (price - cost_basis) * units
        unrealized_pnl_pct = round((price - cost_basis) / cost_basis * 100, 2)
    else:
        unrealized_pnl     = 0.0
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

    return Position(
        ticker=ticker.upper(),
        description=instrument.get("description") or ticker,
        asset_type=kind,
        units=units,
        price=price,
        market_value=round(market_value, 4),
        average_purchase_price=cost_basis,
        unrealized_pnl=round(unrealized_pnl, 2),
        unrealized_pnl_pct=unrealized_pnl_pct,
        account_id=account_id,
        account_name=account_name,
        option_type=option_type,
        strike_price=strike,
        expiry_date=expiry,
        days_to_expiry=dte,
    )


def _cold_start_fetch(user: AppUser, db: Session, account_id: str | None = None) -> None:
    """
    Fetch positions live from active broker providers and write them into positions_cache.
    Only called when the cache is empty (first ever load).
    """
    try:
        accounts = broker_manager.get_accounts(user)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Broker error: {e}")

    now = datetime.now(timezone.utc)
    for acct in accounts:
        if account_id and acct["id"] != account_id:
            continue
        acct_id = acct["id"]
        acct_name = acct.get("name", acct_id)
        try:
            norm_positions = broker_manager.get_positions(user, acct_id)
            cash = broker_manager.get_cash_balance(user, acct_id)
        except Exception:
            continue

        db.query(PositionCache).filter(
            PositionCache.user_id == user.id,
            PositionCache.account_id == acct_id,
        ).delete(synchronize_session=False)

        if cash > 0:
            db.add(PositionCache(
                user_id=user.id, account_id=acct_id, account_name=acct_name,
                ticker="CASH", asset_type="cash",
                units=1.0, price=round(cash, 2), cost_basis=cash,
                market_value=round(cash, 2), unrealized_pnl=0.0,
                unrealized_pnl_pct=0.0, description="Cash & Cash Equivalents",
                fetched_at=now,
            ))

        # Aggregate multiple lots of the same (ticker, asset_type) into one row
        agg: dict[tuple, dict] = {}
        for pos in norm_positions:
            if pos["asset_type"] == "option":
                key = (pos["ticker"], pos["asset_type"], pos.get("strike_price"), pos.get("expiry_date"), pos.get("option_type"))
            else:
                key = (pos["ticker"], pos["asset_type"])
            if key not in agg:
                agg[key] = {
                    "ticker": pos["ticker"], "asset_type": pos["asset_type"],
                    "description": pos.get("description") or pos["ticker"],
                    "option_type": pos.get("option_type"), "strike_price": pos.get("strike_price"),
                    "expiry_date": pos.get("expiry_date"), "days_to_expiry": pos.get("days_to_expiry"),
                    "units": 0.0, "cost_basis_total": 0.0, "market_value": 0.0,
                    "unrealized_pnl": 0.0, "price": float(pos.get("price") or 0.0),
                }
            r = agg[key]
            units = float(pos.get("units") or 0.0)
            cost_basis = float(pos.get("cost_basis") or 0.0)
            r["units"] += units
            r["cost_basis_total"] += cost_basis * units
            r["market_value"] += float(pos.get("market_value") or 0.0)
            r["unrealized_pnl"] += float(pos.get("unrealized_pnl") or 0.0)

        for r in agg.values():
            avg_cost = r["cost_basis_total"] / r["units"] if r["units"] else 0.0
            pnl_pct = round((r["price"] - avg_cost) / avg_cost * 100, 2) if avg_cost else 0.0
            db.add(PositionCache(
                user_id=user.id, account_id=acct_id, account_name=acct_name,
                ticker=r["ticker"], asset_type=r["asset_type"],
                units=r["units"], price=r["price"], cost_basis=avg_cost,
                market_value=round(r["market_value"], 4),
                unrealized_pnl=round(r["unrealized_pnl"], 2),
                unrealized_pnl_pct=pnl_pct,
                description=r["description"],
                option_type=r["option_type"], strike_price=r["strike_price"],
                expiry_date=r["expiry_date"], days_to_expiry=r["days_to_expiry"],
                fetched_at=now,
            ))
    db.commit()


# ---------------------------------------------------------------------------
# DB → Position assembly
# ---------------------------------------------------------------------------

def _cache_rows_to_positions(
    rows: list[PositionCache],
    market: dict[str, TickerMarketData],
    details: dict[str, TickerDetails],
    fundamentals: dict[str, TickerFundamentals],
    notes: dict,
    assignments: dict,
    broker_by_account: dict[str, str] | None = None,
    account_prefs: dict | None = None,
) -> list[Position]:
    positions = []
    broker_map = broker_by_account or {}
    prefs = account_prefs or {}
    for row in rows:
        t = row.ticker
        md = market.get(t)
        det = details.get(t)
        fund = fundamentals.get(t)
        note = notes.get((t, row.account_id)) or notes.get((t, None))
        pg   = assignments.get(t)

        # Price / market value / P&L: prefer the yfinance market price (single source) over
        # the per-account broker price, which can be stale for a given account (e.g. MU
        # reported $1,133.99 in one account while the real price was ~$894). Only for
        # stocks/ETFs — options and cash keep their broker price.
        price = row.price
        market_value = row.market_value
        unrealized_pnl = row.unrealized_pnl
        unrealized_pnl_pct = row.unrealized_pnl_pct
        if (md and md.market_price and md.market_price > 0
                and row.asset_type not in ("option", "cash")):
            price = md.market_price
            market_value = round(price * row.units, 4)
            unrealized_pnl = round((price - row.cost_basis) * row.units, 2)
            unrealized_pnl_pct = (
                round((price - row.cost_basis) / row.cost_basis * 100, 2)
                if row.cost_basis else 0.0
            )

        pos = Position(
            ticker=t,
            description=row.description or t,
            asset_type=row.asset_type,
            units=row.units,
            price=price,
            market_value=market_value,
            average_purchase_price=row.cost_basis,
            unrealized_pnl=unrealized_pnl,
            unrealized_pnl_pct=unrealized_pnl_pct,
            account_id=row.account_id,
            account_name=resolve_display_name(row.account_id, row.account_name, prefs),
            broker_name=broker_map.get(row.account_id) or _infer_broker_from_name(row.account_name),
            option_type=row.option_type,
            strike_price=row.strike_price,
            expiry_date=row.expiry_date,
            days_to_expiry=row.days_to_expiry,
            # Market data
            rsi=md.rsi if md else None,
            week_52_high=md.week_52_high if md else None,
            week_52_low=md.week_52_low if md else None,
            prev_close=md.prev_close if (md and row.asset_type != "option") else None,
            # day_change_pct comes from yfinance (single source, self-consistent, same for
            # every account) via job_quotes — see services/yfinance_service.get_quotes.
            day_change_pct=md.day_change_pct if (md and row.asset_type != "option") else None,
            one_week_change=md.one_week_change if md else None,
            one_month_change=md.one_month_change if md else None,
            one_year_change=md.one_year_change if md else None,
            # Details
            sector=det.sector if det else None,
            market_cap=det.market_cap if det else None,
            # Fundamentals
            pe_ratio=fund.pe_ratio if fund else None,
            ps_ratio=fund.ps_ratio if fund else None,
            revenue_growth=fund.revenue_growth if fund else None,
            # User data
            note=note.note_text if note else None,
            comment=note.comment if note else None,
            group_id=pg.group_id if pg else None,
            group_name=pg.group.name if pg else None,
            group_color=pg.group.color if pg else None,
        )
        positions.append(pos)
    return positions


def _load_enrichment(tickers: set[str], user_id: str, db: Session):
    """Load all supporting data from DB for a set of tickers."""
    market = {r.ticker: r for r in db.query(TickerMarketData).filter(
        TickerMarketData.ticker.in_(tickers)).all()} if tickers else {}

    details = {r.ticker: r for r in db.query(TickerDetails).filter(
        TickerDetails.ticker.in_(tickers)).all()} if tickers else {}

    fundamentals = {r.ticker: r for r in db.query(TickerFundamentals).filter(
        TickerFundamentals.ticker.in_(tickers)).all()} if tickers else {}

    notes = {
        (n.ticker, n.account_id): n
        for n in db.query(Note).filter(Note.user_id == user_id).all()
    }
    assignments: dict = {}
    for pg in (db.query(PositionGroup).join(Group)
               .filter(Group.user_id == user_id).all()):
        assignments[pg.ticker] = pg

    return market, details, fundamentals, notes, assignments


def _build_response(
    account_id: str,
    account_name: str,
    cache_rows: list[PositionCache],
    user: AppUser,
    db: Session,
) -> PortfolioResponse:
    tickers = {r.ticker for r in cache_rows if r.asset_type not in ("cash",)}
    market, details, fundamentals, notes, assignments = _load_enrichment(tickers, user.id, db)
    acct_map = get_user_accounts_map(user, db)
    broker_by_account = {aid: meta["broker_name"] for aid, meta in acct_map.items()}
    prefs = get_preferences_map(user.id, db)
    positions = _cache_rows_to_positions(
        cache_rows, market, details, fundamentals, notes, assignments, broker_by_account, prefs
    )

    data_as_of = min((r.fetched_at for r in cache_rows), default=datetime.now(timezone.utc))
    if data_as_of.tzinfo is None:
        data_as_of = data_as_of.replace(tzinfo=timezone.utc)

    resolved_acct_name = (
        account_name if account_id == "ALL" else resolve_display_name(account_id, account_name, prefs)
    )

    return PortfolioResponse(
        account_id=account_id,
        account_name=resolved_acct_name,
        positions=positions,
        total_market_value=round(sum(p.market_value for p in positions), 2),
        total_unrealized_pnl=round(sum(p.unrealized_pnl for p in positions), 2),
        position_count=len(positions),
        last_updated=data_as_of,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/{account_id}", response_model=PortfolioResponse)
def get_portfolio(
    account_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(PositionCache).filter(
        PositionCache.user_id == current_user.id,
        PositionCache.account_id == account_id,
    ).all()

    if not rows:
        _cold_start_fetch(current_user, db, account_id=account_id)
        rows = db.query(PositionCache).filter(
            PositionCache.user_id == current_user.id,
            PositionCache.account_id == account_id,
        ).all()

    account_name = rows[0].account_name if rows else account_id
    return _build_response(account_id, account_name, rows, current_user, db)


@router.get("/ALL/accounts", response_model=PortfolioResponse)
def get_all_portfolios(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(PositionCache).filter(
        PositionCache.user_id == current_user.id,
    ).all()

    if not rows:
        _cold_start_fetch(current_user, db)
        rows = db.query(PositionCache).filter(
            PositionCache.user_id == current_user.id,
        ).all()

    hidden_ids = get_hidden_account_ids(current_user.id, db)
    if hidden_ids:
        rows = [r for r in rows if r.account_id not in hidden_ids]

    return _build_response("ALL", "All Accounts", rows, current_user, db)

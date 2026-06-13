from datetime import datetime, timezone
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.orm_models import AppUser, Note, Group, PositionGroup
from models.schemas import Position, PortfolioResponse
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade
from services.enrichment_service import enrich_positions
from cache.cache_manager import CacheManager, market_aware_ttl

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

_pos_cache = CacheManager(Path(__file__).parent.parent / "cache" / "positions")

def _positions_ttl() -> int:
    return market_aware_ttl(5 * 60, 60 * 60)  # 5 min open, 60 min closed


def _parse_position(raw: dict, account_id: str, account_name: str) -> Position | None:
    """Parse a SnapTrade v11 position dict into a Position schema.

    Shape: {"instrument": {"kind", "symbol", "description", ...}, "units", "price", "cost_basis"}
    Options additionally have: "option_type", "strike_price", "expiration_date", "underlying".
    """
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


def _cash_position(account_id: str, account_name: str, cash: float) -> Position:
    return Position(
        ticker="CASH",
        description="Cash & Cash Equivalents",
        asset_type="cash",
        units=1.0,
        price=round(cash, 2),
        market_value=round(cash, 2),
        average_purchase_price=cash,
        unrealized_pnl=0.0,
        unrealized_pnl_pct=0.0,
        account_id=account_id,
        account_name=account_name,
    )


def _merge_user_data(positions: list[Position], user_id: str, db: Session) -> list[Position]:
    """Merge SQLite notes and group assignments into positions."""
    notes = {
        (n.ticker, n.account_id): n
        for n in db.query(Note).filter(Note.user_id == user_id).all()
    }
    # Groups are global: keyed by ticker only, same assignment across all accounts
    assignments: dict[str, PositionGroup] = {}
    for pg in (db.query(PositionGroup).join(Group)
               .filter(Group.user_id == user_id).all()):
        assignments[pg.ticker] = pg

    result = []
    for pos in positions:
        note = notes.get((pos.ticker, pos.account_id)) or notes.get((pos.ticker, None))
        pg   = assignments.get(pos.ticker)
        updates: dict = {}
        if note:
            if note.note_text:
                updates["note"] = note.note_text
            if note.comment:
                updates["comment"] = note.comment
        if pg:
            updates["group_id"]    = pg.group_id
            updates["group_name"]  = pg.group.name
            updates["group_color"] = pg.group.color
        result.append(pos.model_copy(update=updates) if updates else pos)
    return result


def _build_response(
    account_id: str,
    account_name: str,
    positions: list[Position],
    background_tasks: BackgroundTasks,
    user_id: str,
    db: Session,
) -> PortfolioResponse:
    enriched  = enrich_positions(positions, background_tasks)
    with_data = _merge_user_data(enriched, user_id, db)
    total_value = sum(p.market_value for p in with_data)
    total_pnl   = sum(p.unrealized_pnl for p in with_data)
    return PortfolioResponse(
        account_id=account_id,
        account_name=account_name,
        positions=with_data,
        total_market_value=round(total_value, 2),
        total_unrealized_pnl=round(total_pnl, 2),
        position_count=len(with_data),
        last_updated=datetime.now(timezone.utc),
    )


@router.get("/{account_id}", response_model=PortfolioResponse)
def get_portfolio(
    account_id: str,
    background_tasks: BackgroundTasks,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    force: bool = False,
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    cache_key   = f"positions_{current_user.id}_{account_id}"
    ttl         = _positions_ttl()

    cached = None if force else _pos_cache.get(cache_key, ttl)
    if cached:
        positions    = [Position(**p) for p in cached["positions"]]
        account_name = cached["account_name"]
    else:
        try:
            accounts = snaptrade.get_accounts(current_user.snaptrade_user_id, user_secret)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

        account_name = next(
            (a.get("name", account_id) for a in accounts if a["id"] == account_id),
            account_id,
        )
        try:
            raw_positions = snaptrade.get_positions(current_user.snaptrade_user_id, user_secret, account_id)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

        positions = [p for raw in raw_positions if (p := _parse_position(raw, account_id, account_name))]
        cash = snaptrade.get_cash_balance(current_user.snaptrade_user_id, user_secret, account_id)
        if cash > 0:
            positions = [_cash_position(account_id, account_name, cash)] + positions
        _pos_cache.set(cache_key, {"account_name": account_name, "positions": [p.model_dump() for p in positions]})

    return _build_response(account_id, account_name, positions, background_tasks, current_user.id, db)


@router.get("/ALL/accounts", response_model=PortfolioResponse)
def get_all_portfolios(
    background_tasks: BackgroundTasks,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    force: bool = False,
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    cache_key   = f"positions_{current_user.id}_ALL"
    ttl         = _positions_ttl()

    cached = None if force else _pos_cache.get(cache_key, ttl)
    if cached:
        all_positions = [Position(**p) for p in cached["positions"]]
    else:
        try:
            accounts = snaptrade.get_accounts(current_user.snaptrade_user_id, user_secret)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

        all_positions = []
        for acct in accounts:
            acct_id   = acct["id"]
            acct_name = acct.get("name", acct_id)
            try:
                raw = snaptrade.get_positions(current_user.snaptrade_user_id, user_secret, acct_id)
                acct_positions = [p for raw_pos in raw if (p := _parse_position(raw_pos, acct_id, acct_name))]
                cash = snaptrade.get_cash_balance(current_user.snaptrade_user_id, user_secret, acct_id)
                if cash > 0:
                    acct_positions = [_cash_position(acct_id, acct_name, cash)] + acct_positions
                all_positions.extend(acct_positions)
            except Exception:
                continue

        _pos_cache.set(cache_key, {"positions": [p.model_dump() for p in all_positions]})

    return _build_response("ALL", "All Accounts", all_positions, background_tasks, current_user.id, db)

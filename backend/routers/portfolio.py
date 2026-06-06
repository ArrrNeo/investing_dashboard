from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from models.orm_models import AppUser
from models.schemas import Position, PortfolioResponse
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade
from services.enrichment_service import enrich_positions

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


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


def _build_response(
    account_id: str,
    account_name: str,
    positions: list[Position],
    background_tasks: BackgroundTasks,
) -> PortfolioResponse:
    enriched = enrich_positions(positions, background_tasks)
    total_value = sum(p.market_value for p in enriched)
    total_pnl   = sum(p.unrealized_pnl for p in enriched)
    return PortfolioResponse(
        account_id=account_id,
        account_name=account_name,
        positions=enriched,
        total_market_value=round(total_value, 2),
        total_unrealized_pnl=round(total_pnl, 2),
        position_count=len(enriched),
        last_updated=datetime.now(timezone.utc),
    )


@router.get("/{account_id}", response_model=PortfolioResponse)
def get_portfolio(
    account_id: str,
    background_tasks: BackgroundTasks,
    current_user: AppUser = Depends(get_current_user),
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)

    try:
        accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id, user_secret=user_secret
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    account_name = next(
        (a.get("name", account_id) for a in accounts if a["id"] == account_id),
        account_id,
    )

    try:
        raw_positions = snaptrade.get_positions(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
            account_id=account_id,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    positions = [p for raw in raw_positions if (p := _parse_position(raw, account_id, account_name))]
    return _build_response(account_id, account_name, positions, background_tasks)


@router.get("/ALL/accounts", response_model=PortfolioResponse)
def get_all_portfolios(
    background_tasks: BackgroundTasks,
    current_user: AppUser = Depends(get_current_user),
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)

    try:
        accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id, user_secret=user_secret
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    all_positions: list[Position] = []
    for acct in accounts:
        try:
            raw = snaptrade.get_positions(
                user_id=current_user.snaptrade_user_id,
                user_secret=user_secret,
                account_id=acct["id"],
            )
            for raw_pos in raw:
                p = _parse_position(raw_pos, acct["id"], acct.get("name", acct["id"]))
                if p:
                    all_positions.append(p)
        except Exception:
            continue

    return _build_response("ALL", "All Accounts", all_positions, background_tasks)

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from models.orm_models import AppUser
from models.schemas import Position, PortfolioResponse
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade
from routers.accounts import get_accounts

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


def _parse_position(raw: dict, account_id: str, account_name: str) -> Position | None:
    """Parse a SnapTrade position dict into a Position schema.

    Actual SDK response shape (v11):
      {
        "instrument": {"kind": "stock"|"etf"|"option"|"adr"|"crypto",
                       "symbol": str, "description": str,
                       "option_type": str, "strike_price": str,
                       "expiration_date": str,
                       "underlying": {"symbol": str, ...}},
        "units": "10.5",      # string
        "price": "150.25",    # string — per-share for stocks; total contract value for options
        "cost_basis": "125.0",# string — avg purchase price per share (absent for options)
        "currency": "USD"
      }
    """
    instrument = raw.get("instrument") or {}
    kind = instrument.get("kind", "stock")  # stock, etf, option, adr, crypto

    if kind == "option":
        underlying = instrument.get("underlying") or {}
        ticker = underlying.get("symbol") or underlying.get("raw_symbol", "")
        if not ticker:
            ticker = instrument.get("symbol", "")  # fallback to OCC symbol
    else:
        ticker = instrument.get("symbol") or instrument.get("raw_symbol", "")

    if not ticker:
        return None

    units = float(raw.get("units") or 0)
    price = float(raw.get("price") or 0)
    cost_basis = float(raw.get("cost_basis") or 0)
    market_value = units * price

    # Unrealized P&L: (current_price - cost_basis) * units for stocks/ETFs.
    # Options: cost_basis is often absent; use 0 until Phase 2 enrichment.
    if cost_basis and kind != "option":
        unrealized_pnl = (price - cost_basis) * units
        unrealized_pnl_pct = round((price - cost_basis) / cost_basis * 100, 2)
    else:
        unrealized_pnl = 0.0
        unrealized_pnl_pct = 0.0

    # Option-specific fields
    option_type = None
    strike = None
    expiry = None
    dte = None
    if kind == "option":
        option_type = instrument.get("option_type")
        strike_raw = instrument.get("strike_price")
        strike = float(strike_raw) if strike_raw else None
        expiry = instrument.get("expiration_date")
        if expiry:
            try:
                exp_dt = datetime.fromisoformat(expiry.split("T")[0])
                dte = (exp_dt - datetime.now()).days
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


@router.get("/{account_id}", response_model=PortfolioResponse)
def get_portfolio(
    account_id: str,
    current_user: AppUser = Depends(get_current_user),
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)

    # Get account name from accounts list
    try:
        accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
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

    positions = [
        p for raw in raw_positions
        if (p := _parse_position(raw, account_id, account_name)) is not None
    ]

    total_value = sum(p.market_value for p in positions)
    total_pnl = sum(p.unrealized_pnl for p in positions)

    return PortfolioResponse(
        account_id=account_id,
        account_name=account_name,
        positions=positions,
        total_market_value=round(total_value, 2),
        total_unrealized_pnl=round(total_pnl, 2),
        position_count=len(positions),
        last_updated=datetime.now(timezone.utc),
    )


@router.get("/ALL/accounts", response_model=PortfolioResponse)
def get_all_portfolios(current_user: AppUser = Depends(get_current_user)):
    """Aggregate positions across all accounts."""
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)

    try:
        accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    all_positions: list[Position] = []
    for acct in accounts:
        acct_id = acct["id"]
        acct_name = acct.get("name", acct_id)
        try:
            raw = snaptrade.get_positions(
                user_id=current_user.snaptrade_user_id,
                user_secret=user_secret,
                account_id=acct_id,
            )
            for raw_pos in raw:
                p = _parse_position(raw_pos, acct_id, acct_name)
                if p:
                    all_positions.append(p)
        except Exception:
            continue  # skip accounts that error; don't fail the whole response

    total_value = sum(p.market_value for p in all_positions)
    total_pnl = sum(p.unrealized_pnl for p in all_positions)

    return PortfolioResponse(
        account_id="ALL",
        account_name="All Accounts",
        positions=all_positions,
        total_market_value=round(total_value, 2),
        total_unrealized_pnl=round(total_pnl, 2),
        position_count=len(all_positions),
        last_updated=datetime.now(timezone.utc),
    )

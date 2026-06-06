from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from models.orm_models import AppUser
from models.schemas import Order
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _parse_order(raw: dict, account_id: str, account_name: str) -> Order | None:
    sym = raw.get("universal_symbol") or {}
    opt = raw.get("option_symbol")

    if opt:
        underlying = opt.get("underlying_symbol") or opt.get("underlyingSymbol") or {}
        ticker = underlying.get("symbol") or underlying.get("rawSymbol", "")
        asset_type = "option"
        option_type = opt.get("option_type") or opt.get("optionType")
        strike = opt.get("strike_price") or opt.get("strikePrice")
        expiry = opt.get("expiration_date") or opt.get("expirationDate")
    else:
        ticker = sym.get("symbol") or sym.get("raw_symbol", "")
        code = (sym.get("type") or {}).get("code", "cs")
        asset_type = {"cs": "stock", "et": "etf", "crypto": "crypto", "etf": "etf"}.get(code, "stock")
        option_type = strike = expiry = None

    if not ticker:
        return None

    def _f(v) -> float | None:
        try:
            return float(v) if v is not None else None
        except (ValueError, TypeError):
            return None

    def _dt(v) -> datetime | None:
        if not v:
            return None
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except Exception:
            return None

    filled_qty = _f(raw.get("filled_quantity")) or 0.0
    exec_price = _f(raw.get("execution_price"))
    total_value = round(exec_price * filled_qty, 2) if exec_price and filled_qty else None

    return Order(
        id=raw.get("brokerage_order_id", ""),
        ticker=ticker.upper(),
        description=sym.get("description") or ticker,
        asset_type=asset_type,
        action=raw.get("action", ""),
        order_type=raw.get("order_type") or "Market",
        status=raw.get("status", ""),
        total_quantity=_f(raw.get("total_quantity")) or 0.0,
        filled_quantity=filled_qty,
        execution_price=exec_price,
        limit_price=_f(raw.get("limit_price")),
        total_value=total_value,
        time_placed=_dt(raw.get("time_placed")),
        time_executed=_dt(raw.get("time_executed")),
        account_id=account_id,
        account_name=account_name,
        option_type=option_type,
        strike_price=_f(strike),
        expiry_date=expiry,
    )


@router.get("/{account_id}", response_model=list[Order])
def get_orders(
    account_id: str,
    state: str = "all",
    current_user: AppUser = Depends(get_current_user),
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)

    # Resolve account name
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
        raw_orders = snaptrade.get_orders(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
            account_id=account_id,
            state=state,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    orders = [o for raw in raw_orders if (o := _parse_order(raw, account_id, account_name))]
    # Newest first
    orders.sort(key=lambda o: o.time_placed or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return orders


@router.get("/ALL/accounts", response_model=list[Order])
def get_all_orders(
    state: str = "all",
    current_user: AppUser = Depends(get_current_user),
):
    user_secret = decrypt_secret(current_user.snaptrade_user_secret)

    try:
        accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id, user_secret=user_secret
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    all_orders: list[Order] = []
    for acct in accounts:
        try:
            raw = snaptrade.get_orders(
                user_id=current_user.snaptrade_user_id,
                user_secret=user_secret,
                account_id=acct["id"],
                state=state,
            )
            for raw_order in raw:
                o = _parse_order(raw_order, acct["id"], acct.get("name", acct["id"]))
                if o:
                    all_orders.append(o)
        except Exception:
            continue

    all_orders.sort(key=lambda o: o.time_placed or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return all_orders

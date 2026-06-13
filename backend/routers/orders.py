from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from models.orm_models import AppUser
from models.schemas import Order, TradeSide, TickerTradeStats, TradeStatsResponse
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade
from cache.cache_manager import CacheManager

_order_cache = CacheManager(Path(__file__).parent.parent / "cache" / "orders")
_ORDER_CACHE_TTL = 24 * 3600  # orders are historical; refresh daily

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



@router.get("/trade-stats", response_model=TradeStatsResponse)
def get_trade_stats(
    n: int = 5,
    current_user: AppUser = Depends(get_current_user),
):
    """Return per-ticker last-N buy and sell stats across all accounts (executed orders only)."""
    cache_key = f"trade_stats_{current_user.id}"
    cached = _order_cache.get(cache_key, _ORDER_CACHE_TTL)
    if cached:
        all_orders = [Order(**o) for o in cached]
    else:
        user_secret = decrypt_secret(current_user.snaptrade_user_secret)
        try:
            accounts = snaptrade.get_accounts(current_user.snaptrade_user_id, user_secret)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

        all_orders = []
        for acct in accounts:
            try:
                raw = snaptrade.get_orders(
                    current_user.snaptrade_user_id, user_secret, acct["id"], state="all"
                )
                for raw_order in raw:
                    o = _parse_order(raw_order, acct["id"], acct.get("name", acct["id"]))
                    if o:
                        all_orders.append(o)
            except Exception:
                continue

        all_orders.sort(
            key=lambda o: o.time_placed or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )
        _order_cache.set(cache_key, [o.model_dump() for o in all_orders])

    # Group executed stock/etf orders by ticker, newest-first (already sorted)
    buys: dict[str, list[Order]] = defaultdict(list)
    sells: dict[str, list[Order]] = defaultdict(list)
    for o in all_orders:
        if o.status != "EXECUTED" or o.filled_quantity <= 0 or o.execution_price is None:
            continue
        if o.action == "BUY":
            buys[o.ticker].append(o)
        elif o.action == "SELL":
            sells[o.ticker].append(o)

    def _side(orders: list[Order], limit: int) -> TradeSide | None:
        taken = orders[:limit]
        if not taken:
            return None
        total_qty = sum(o.filled_quantity for o in taken)
        avg_price = sum(o.execution_price * o.filled_quantity for o in taken) / total_qty if total_qty else 0
        return TradeSide(count=len(taken), avg_price=round(avg_price, 4), total_qty=round(total_qty, 6))

    all_tickers = set(buys) | set(sells)
    stats = {
        ticker: TickerTradeStats(buys=_side(buys[ticker], n), sells=_side(sells[ticker], n))
        for ticker in all_tickers
    }
    return TradeStatsResponse(n=n, stats=stats)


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

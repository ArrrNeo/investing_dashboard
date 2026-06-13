from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from models.orm_models import AppUser
from models.schemas import AccountSummary
from services.auth_service import get_current_user, decrypt_secret
from services.snaptrade_service import snaptrade
from cache.cache_manager import CacheManager, market_aware_ttl

router = APIRouter(prefix="/api/accounts", tags=["accounts"])
_acct_cache = CacheManager(Path(__file__).parent.parent / "cache" / "accounts")


def _parse_amount(val) -> float:
    if val is None:
        return 0.0
    if isinstance(val, dict):
        return float(val.get("amount", 0) or 0)
    return float(val or 0)


@router.get("", response_model=list[AccountSummary])
def get_accounts(current_user: AppUser = Depends(get_current_user)):
    cache_key = f"accounts_{current_user.id}"
    ttl = market_aware_ttl(5 * 60, 60 * 60)
    cached = _acct_cache.get(cache_key, ttl)
    if cached:
        return [AccountSummary(**a) for a in cached]

    user_secret = decrypt_secret(current_user.snaptrade_user_secret)
    try:
        raw_accounts = snaptrade.get_accounts(
            user_id=current_user.snaptrade_user_id,
            user_secret=user_secret,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SnapTrade error: {e}")

    result = []
    for acct in raw_accounts:
        balance = acct.get("balance") or {}
        total = _parse_amount(balance.get("total"))
        cash = _parse_amount(balance.get("cash"))
        result.append(AccountSummary(
            id=acct["id"],
            name=acct.get("name", "Account"),
            number=acct.get("number", ""),
            institution_name=acct.get("institutionName") or acct.get("institution_name", ""),
            broker_name=acct.get("broker_name", ""),
            total_value=total,
            cash_value=cash,
            authorization_id=acct.get("authorization_id", ""),
        ))

    _acct_cache.set(cache_key, [a.model_dump() for a in result])
    return result

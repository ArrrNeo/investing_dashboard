"""
Per-user account preferences service:
  - Custom display names (override broker API names across webpage & Google Sheets)
  - Visibility (show/hide accounts across webpage & Google Sheets)
"""
from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy.orm import Session

from models.orm_models import AccountPreference

_UNSET = object()
MAX_DISPLAY_NAME_LEN = 80


def get_preferences_map(user_id: str, db: Session) -> dict[str, AccountPreference]:
    """Return {account_id: AccountPreference} for a user."""
    rows = (
        db.query(AccountPreference)
        .filter(AccountPreference.user_id == user_id)
        .all()
    )
    return {r.account_id: r for r in rows}


def get_hidden_account_ids(
    user_id: str,
    db: Session,
    prefs: dict[str, AccountPreference] | None = None,
) -> set[str]:
    """Return set of account_ids hidden by the user."""
    pref_map = prefs if prefs is not None else get_preferences_map(user_id, db)
    return {aid for aid, pref in pref_map.items() if bool(pref.is_hidden)}


def is_account_hidden(
    account_id: str,
    prefs: dict[str, AccountPreference],
) -> bool:
    pref = prefs.get(account_id)
    return bool(pref.is_hidden) if pref else False


def resolve_display_name(
    account_id: str,
    raw_name: str,
    prefs: dict[str, AccountPreference],
) -> str:
    """Return the user's custom display name if configured, otherwise the raw provider name."""
    pref = prefs.get(account_id)
    if pref and pref.display_name and pref.display_name.strip():
        return pref.display_name.strip()
    return raw_name


def upsert_preference(
    user_id: str,
    account_id: str,
    db: Session,
    *,
    display_name: str | None | object = _UNSET,
    is_hidden: bool | object = _UNSET,
) -> AccountPreference:
    """Create or update an AccountPreference row for (user_id, account_id)."""
    clean_acct_id = (account_id or "").strip()
    if not clean_acct_id:
        raise ValueError("account_id is required")

    row = (
        db.query(AccountPreference)
        .filter(
            AccountPreference.user_id == user_id,
            AccountPreference.account_id == clean_acct_id,
        )
        .first()
    )
    now = datetime.now(timezone.utc)

    if row is None:
        row = AccountPreference(
            user_id=user_id,
            account_id=clean_acct_id,
            display_name=None,
            is_hidden=False,
            updated_at=now,
        )
        db.add(row)

    if display_name is not _UNSET:
        if display_name is None:
            row.display_name = None
        else:
            trimmed = str(display_name).strip()
            if len(trimmed) > MAX_DISPLAY_NAME_LEN:
                trimmed = trimmed[:MAX_DISPLAY_NAME_LEN]
            row.display_name = trimmed or None

    if is_hidden is not _UNSET and is_hidden is not None:
        row.is_hidden = bool(is_hidden)

    row.updated_at = now
    db.commit()
    db.refresh(row)
    return row

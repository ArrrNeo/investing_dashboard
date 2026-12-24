"""Unit tests for Robinhood Bonfire recurring schedule create / delete / list."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.brokers.robinhood_provider import RobinhoodDirectProvider


def _make_provider() -> RobinhoodDirectProvider:
    with patch.object(RobinhoodDirectProvider, "_try_restore_pickle", return_value=False):
        provider = RobinhoodDirectProvider("/nonexistent/creds.json")
    provider._authenticated = True
    provider._account_directory = {
        "RH_619430457": {
            "id": "RH_619430457",
            "name": "Robinhood Roth IRA",
            "account_number": "619430457",
            "account_type": "ira_roth",
        }
    }
    provider._account_dir_ts = 1e12
    return provider


def test_delete_recurring_schedule_uses_patch_state_deleted():
    provider = _make_provider()
    mock_resp = MagicMock()
    mock_resp.ok = True
    mock_resp.text = '{"id": "sched-123", "state": "deleted"}'
    mock_resp.json.return_value = {"id": "sched-123", "state": "deleted"}

    with (
        patch.object(provider, "_bonfire_headers", return_value={"Authorization": "Bearer tok"}),
        patch("services.brokers.robinhood_provider.requests.patch", return_value=mock_resp) as mock_patch,
        patch("services.brokers.robinhood_provider.requests.delete") as mock_delete,
    ):
        res = provider.delete_recurring_schedule("sched-123")

    mock_delete.assert_not_called()
    mock_patch.assert_called_once_with(
        "https://bonfire.robinhood.com/recurring_schedules/sched-123/",
        headers={"Authorization": "Bearer tok"},
        json={"state": "deleted"},
        timeout=15,
    )
    assert res == {"id": "sched-123", "state": "deleted"}


def test_create_recurring_schedule_uses_investment_asset_payload():
    provider = _make_provider()
    created_raw = {
        "id": "sched-new",
        "account_number": "619430457",
        "account_type": "ira_roth",
        "amount": {"amount": "25.0000", "currency_code": "USD"},
        "frequency": "daily",
        "state": "active",
        "source_of_funds": "buying_power",
        "start_date": "2026-12-23",
        "next_investment_date": "2026-12-23",
        "investment_asset": {
            "asset_id": "inst-uuid-1",
            "asset_symbol": "PL",
            "asset_type": "equity",
        },
    }
    mock_resp = MagicMock()
    mock_resp.ok = True
    mock_resp.json.return_value = created_raw

    with (
        patch.object(provider, "_bonfire_headers", return_value={"Authorization": "Bearer tok"}),
        patch.object(provider, "_resolve_instrument_id_by_symbol", return_value="inst-uuid-1"),
        patch.object(provider, "_refresh_account_directory", return_value=provider._account_directory),
        patch("services.brokers.robinhood_provider.requests.post", return_value=mock_resp) as mock_post,
    ):
        norm, raw = provider.create_recurring_schedule(
            account_id="RH_619430457",
            symbol="pl",
            amount=25.0,
            frequency="daily",
            start_date="2026-12-23",
            source_of_funds="buying_power",
        )

    assert raw == created_raw
    assert norm["ticker"] == "PL"
    assert norm["instrument_id"] == "inst-uuid-1"
    assert norm["account_name"] == "Robinhood Roth IRA"

    mock_post.assert_called_once()
    call_args, call_kwargs = mock_post.call_args
    assert call_args[0] == "https://bonfire.robinhood.com/recurring_schedules/?account_number=619430457"
    payload = call_kwargs["json"]
    assert payload["account_number"] == "619430457"
    assert payload["ach_relationship_id"] is None
    assert payload["direct_deposit_relationship_id"] is None
    assert payload["is_backup_ach_enabled"] is False
    assert payload["percentage_of_direct_deposit"] is None
    assert payload["amount"] == {"amount": "25.00", "currency_code": "USD"}
    assert payload["frequency"] == "daily"
    assert payload["source_of_funds"] == "buying_power"
    assert payload["start_date"] == "2026-12-23"
    assert payload["investment_asset"] == {
        "asset_id": "inst-uuid-1",
        "asset_symbol": "PL",
        "asset_type": "equity",
    }
    assert "investment_target" not in payload
    assert payload["ref_id"]


def test_get_recurring_schedules_filters_deleted_states():
    provider = _make_provider()
    mock_resp = MagicMock()
    mock_resp.ok = True
    mock_resp.json.return_value = {
        "results": [
            {
                "id": "s1",
                "account_number": "619430457",
                "state": "active",
                "frequency": "daily",
                "amount": {"amount": "25.00"},
                "investment_asset": {"asset_id": "a1", "asset_symbol": "GOOGL", "asset_type": "equity"},
            },
            {
                "id": "s2",
                "account_number": "619430457",
                "state": "deleted",
                "frequency": "daily",
                "amount": {"amount": "50.00"},
                "investment_asset": {"asset_id": "a2", "asset_symbol": "MU", "asset_type": "equity"},
            },
        ],
        "next": None,
    }

    with (
        patch.object(provider, "_bonfire_headers", return_value={"Authorization": "Bearer tok"}),
        patch.object(provider, "_refresh_account_directory", return_value=provider._account_directory),
        patch("services.brokers.robinhood_provider.requests.get", return_value=mock_resp),
    ):
        rows = provider.get_recurring_schedules()

    assert [r["ticker"] for r in rows] == ["GOOGL"]

"""Unit tests for Google Sheets dashboard export service."""
from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from services.sheets_export_service import (  # noqa: E402
    AI_REVIEW_HEADERS,
    AI_REVIEW_TAB,
    TAB_ORDER,
    _normalize_broker,
    _pct_decimal,
    build_all_sheet_tables,
    is_sheets_export_configured,
    push_dashboard_to_sheets,
)


def _sample_snapshot() -> dict:
    return {
        "updated_at": "2026-12-22 22:00 PST",
        "market_status": "Closed",
        "provider_summary": "Robinhood: OK · Charles Schwab: OK",
        "positions": [
            {
                "ticker": "NVDA",
                "description": "NVIDIA Corp",
                "asset_type": "STOCK",
                "broker": "Robinhood",
                "account_id": "RH_1",
                "account": "Robinhood Joint",
                "group": "ai_infra",
                "units": 10.0,
                "price": 150.0,
                "day_change_dollar": 30.0,
                "day_change_pct": 2.04,
                "avg_cost": 100.0,
                "market_value": 1500.0,
                "cost_basis_total": 1000.0,
                "unrealized_pnl": 500.0,
                "unrealized_pnl_pct": 50.0,
                "rsi": 32.5,
                "week_52_low": 90.0,
                "week_52_high": 160.0,
                "range_52w_pos": 0.8571,
                "one_week_change": 3.5,
                "one_month_change": 8.0,
                "one_year_change": 45.0,
                "pe_ratio": 42.1,
                "ps_ratio": 20.5,
                "revenue_growth": 65.0,
                "sector": "Semiconductors",
                "last_5_buys_avg": 120.0,
                "last_5_sells_avg": None,
                "note": "Core AI holding",
            },
            {
                "ticker": "CASH",
                "description": "Cash & Cash Equivalents",
                "asset_type": "CASH",
                "broker": "Charles Schwab",
                "account_id": "SCHWAB_1",
                "account": "Schwab Margin ...2428",
                "group": "Cash",
                "units": 1.0,
                "price": 500.0,
                "day_change_dollar": 0.0,
                "day_change_pct": 0.0,
                "avg_cost": None,
                "market_value": 500.0,
                "cost_basis_total": 500.0,
                "unrealized_pnl": 0.0,
                "unrealized_pnl_pct": 0.0,
                "rsi": None,
                "week_52_low": None,
                "week_52_high": None,
                "range_52w_pos": None,
                "one_week_change": None,
                "one_month_change": None,
                "one_year_change": None,
                "pe_ratio": None,
                "ps_ratio": None,
                "revenue_growth": None,
                "sector": "",
                "last_5_buys_avg": None,
                "last_5_sells_avg": None,
                "note": "",
            },
        ],
        "signals": [
            {
                "ticker": "NVDA",
                "description": "NVIDIA Corp",
                "signal": "Value Dislocation",
                "accumulate_score": 78,
                "trim_score": 10,
                "val_percentile": 18.5,
                "pe_current": 42.1,
                "pe_median": 55.0,
                "ps_current": 20.5,
                "ps_median": 25.0,
                "revenue_growth_pct": 65.0,
                "ni_growth_pct": 70.0,
                "forward_pe": 28.4,
                "forward_rev_growth": 42.5,
                "eps_rev_30d": 14,
                "price": 150.0,
                "drawdown_pct": -18.0,
                "range_52w_pct": 85.7,
                "rsi": 32.5,
                "vs_recent_buy_pct": -5.0,
                "weight_pct": 75.0,
                "market_value": 1500.0,
                "unrealized_pnl_pct": 50.0,
                "accounts": "Robinhood Joint",
                "group": "ai_infra",
                "reasons": "Val 18th %ile • Rev +65% YoY",
            }
        ],
        "signals_meta": {
            "lookback_days": 730,
            "total_portfolio_value": 2000.0,
            "analyzed_count": 1,
            "dislocation_count": 1,
            "accumulate_count": 0,
            "trim_count": 0,
            "hold_count": 0,
        },
        "orders": [
            {
                "date": "2026-12-21 10:30",
                "ticker": "NVDA",
                "broker": "Robinhood",
                "account": "Robinhood Joint",
                "action": "BUY",
                "order_type": "Market",
                "qty": 2.0,
                "price": 148.0,
                "total_value": 296.0,
                "fee": 0.0,
                "status": "Filled",
                "description": "Robinhood BUY NVDA",
            }
        ],
        "recurring": [
            {
                "ticker": "NVDA",
                "state": "Active",
                "broker": "Robinhood",
                "account": "Robinhood Joint",
                "group": "ai_infra",
                "frequency": "Daily",
                "amount": 25.0,
                "source_of_funds": "Buying Power",
                "start_date": "2026-01-01",
                "next_investment_date": "2026-12-23",
                "total_invested": 2500.0,
                "total_purchased_quantity": 20.5,
                "paused_reason": "",
                "updated_at": "2026-12-22 10:00",
            },
            {
                "ticker": "MSFT",
                "state": "Paused",
                "broker": "Robinhood",
                "account": "Robinhood Joint",
                "group": "core_position",
                "frequency": "Weekly",
                "amount": 100.0,
                "source_of_funds": "Buying Power",
                "start_date": "2026-02-01",
                "next_investment_date": "",
                "total_invested": 1200.0,
                "total_purchased_quantity": 3.0,
                "paused_reason": "user_paused",
                "updated_at": "2026-12-10 08:00",
            },
        ],
        "recurring_status": "OK (2 schedules)",
        "providers": [
            {
                "provider": "Robinhood",
                "enabled": "Yes",
                "authenticated": "Yes",
                "accounts": 3,
                "notes": "",
                "error": "",
            }
        ],
        "net_worth": [
            {"date": "2026-12-21", "total_value": 1950.0, "total_pnl": 450.0},
            {"date": "2026-12-22", "total_value": 2000.0, "total_pnl": 500.0},
        ],
        "brokers": ["Charles Schwab", "Robinhood"],
        "accounts_pairs": [
            ("Charles Schwab", "Schwab Margin ...2428"),
            ("Robinhood", "Robinhood Joint"),
        ],
        "groups": ["ai_infra"],
    }


def test_build_all_sheet_tables_structure_and_formulas():
    tables, meta = build_all_sheet_tables(_sample_snapshot())
    assert list(tables.keys()) == TAB_ORDER

    # Portfolio tab: SUBTOTAL formulas + raw numeric values (decimals for %)
    p_rows = tables["Portfolio"]
    assert p_rows[2][0] == "=SUBTOTAL(109, L7:L8)"
    assert p_rows[2][6] == "=SUBTOTAL(103, A7:A8)"
    assert p_rows[5][3:6] == ["Broker", "Account", "Group"]
    nvda_row = p_rows[6]
    assert nvda_row[0] == "NVDA"
    assert nvda_row[9] == 0.0204  # Day Chg % stored as decimal
    assert nvda_row[12] == "=IFERROR(L7/$A$3, 0)"
    assert nvda_row[15] == 0.5  # +50% stored as decimal

    # Signals tab
    s_rows = tables["Signals"]
    assert s_rows[5][12:15] == ["Fwd P/E", "Fwd Rev %", "EPS Rev (30d)"]
    assert s_rows[5][17] == "52W Pos %"
    assert s_rows[5][-1] == "AI Context"
    assert s_rows[5][26] == "AI Context"
    assert s_rows[6][2] == "Value Dislocation"
    assert s_rows[6][10] == 0.65
    assert s_rows[6][12] == 28.4
    assert s_rows[6][13] == 0.425
    assert s_rows[6][14] == 14
    assert s_rows[6][17] == 0.857
    assert s_rows[6][26] == '=IFERROR(XLOOKUP(A7, \'AI Review\'!$A:$A, \'AI Review\'!$B:$B, ""), "")'

    # Signals Guide tab
    g_rows = tables["Signals Guide"]
    assert g_rows[0][0] == "Signals & Metrics Reference Guide"
    assert set(meta["guide_sections"].keys()) == {
        "classifications",
        "buy_score",
        "trim_score",
        "formulas",
        "verification",
    }

    # Orders tab
    o_rows = tables["Orders"]
    assert o_rows[2][0] == "=SUBTOTAL(103, B7:B7)"
    assert o_rows[6][4] == "BUY"

    # Recurring tab includes both Active and Paused + Est Monthly formula
    r_rows = tables["Recurring"]
    assert r_rows[6][1] == "Active"
    assert r_rows[7][1] == "Paused"
    assert r_rows[6][7].startswith('=IF(F7="Daily"')

    # Overview tab links to Portfolio & Signals
    ov_rows = tables["Overview"]
    assert ov_rows[2][0] == "=SUM(Portfolio!L7:L8)"
    assert "brokers" in meta["ov_sections"]
    assert "net_worth" in meta["ov_sections"]


def test_helpers():
    assert _pct_decimal(12.34) == 0.1234
    assert _pct_decimal(None) == ""
    assert _normalize_broker("Schwab", "") == "Charles Schwab"
    assert _normalize_broker(None, "Robinhood Roth IRA") == "Robinhood"


def test_is_sheets_export_configured_false_when_unset():
    with patch("services.sheets_export_service.settings") as mock_settings:
        mock_settings.GOOGLE_SHEETS_DASHBOARD_ID = None
        mock_settings.GOOGLE_CREDS_PATH = "/nonexistent/creds.json"
        assert is_sheets_export_configured() is False


class _FakeWorksheetNotFound(Exception):
    pass


class _FakeWorksheet:
    def __init__(self, title: str, sheet_id: int, rows: int = 100, cols: int = 30):
        self.title = title
        self.id = sheet_id
        self.row_count = rows
        self.col_count = cols
        self.clear_calls = 0
        self.update_calls: list[dict] = []

    def resize(self, rows: int, cols: int) -> None:
        self.row_count = rows
        self.col_count = cols

    def clear(self) -> None:
        self.clear_calls += 1

    def update(self, values, range_name="A1", value_input_option="USER_ENTERED") -> None:
        self.update_calls.append(
            {
                "values": values,
                "range_name": range_name,
                "value_input_option": value_input_option,
            }
        )

    def get_all_values(self):
        return []


class _FakeSpreadsheet:
    def __init__(self, initial_tabs: list[str]):
        self._next_id = 1
        self._sheets: dict[str, _FakeWorksheet] = {}
        for t in initial_tabs:
            self._sheets[t] = _FakeWorksheet(t, self._next_id)
            self._next_id += 1
        self.deleted_titles: list[str] = []
        self.reordered_titles: list[str] = []
        self.batch_requests: list[dict] = []

    def worksheet(self, title: str) -> _FakeWorksheet:
        if title not in self._sheets:
            raise _FakeWorksheetNotFound(title)
        return self._sheets[title]

    def add_worksheet(self, title: str, rows: int, cols: int) -> _FakeWorksheet:
        ws = _FakeWorksheet(title, self._next_id, rows=rows, cols=cols)
        self._next_id += 1
        self._sheets[title] = ws
        return ws

    def del_worksheet(self, ws: _FakeWorksheet) -> None:
        self.deleted_titles.append(ws.title)
        self._sheets.pop(ws.title, None)

    def worksheets(self) -> list[_FakeWorksheet]:
        return list(self._sheets.values())

    def reorder_worksheets(self, ws_list: list[_FakeWorksheet]) -> None:
        self.reordered_titles = [w.title for w in ws_list]

    def fetch_sheet_metadata(self, params=None) -> dict:
        return {
            "sheets": [
                {"properties": {"sheetId": w.id, "title": w.title}}
                for w in self._sheets.values()
            ]
        }

    def batch_update(self, body: dict) -> None:
        self.batch_requests.extend(body.get("requests") or [])


def _run_push_with_fake_sheet(initial_tabs: list[str], snap: dict | None = None) -> _FakeSpreadsheet:
    sh = _FakeSpreadsheet(initial_tabs)
    fake_gc = MagicMock()
    fake_gc.open_by_key.return_value = sh

    fake_gspread = types.ModuleType("gspread")
    fake_gspread.WorksheetNotFound = _FakeWorksheetNotFound
    fake_gspread.service_account = MagicMock(return_value=fake_gc)

    with (
        patch.dict(sys.modules, {"gspread": fake_gspread}),
        patch("services.sheets_export_service.settings") as mock_settings,
        patch("services.sheets_export_service.os.path.isfile", return_value=True),
    ):
        mock_settings.GOOGLE_SHEETS_DASHBOARD_ID = "sheet-id-123"
        mock_settings.GOOGLE_CREDS_PATH = "/tmp/fake-creds.json"
        mock_settings.GOOGLE_SHEETS_ORDERS_LIMIT = 500
        push_dashboard_to_sheets(snap or _sample_snapshot())
    return sh


def test_signals_ai_context_xlookup_increments_per_row():
    snap = _sample_snapshot()
    second = dict(snap["signals"][0], ticker="MSFT")
    snap["signals"] = [snap["signals"][0], second]
    tables, _ = build_all_sheet_tables(snap)
    s_rows = tables["Signals"]
    assert s_rows[5][-1] == "AI Context"
    assert s_rows[6][-1] == '=IFERROR(XLOOKUP(A7, \'AI Review\'!$A:$A, \'AI Review\'!$B:$B, ""), "")'
    assert s_rows[7][-1] == '=IFERROR(XLOOKUP(A8, \'AI Review\'!$A:$A, \'AI Review\'!$B:$B, ""), "")'


def test_push_creates_ai_review_once_when_missing():
    sh = _run_push_with_fake_sheet(initial_tabs=list(TAB_ORDER))

    ai_ws = sh.worksheet(AI_REVIEW_TAB)
    assert ai_ws.clear_calls == 0
    assert len(ai_ws.update_calls) == 1
    assert ai_ws.update_calls[0]["values"] == [AI_REVIEW_HEADERS]
    assert ai_ws.update_calls[0]["range_name"] == "A1"
    assert sh.reordered_titles == TAB_ORDER + [AI_REVIEW_TAB]

    # Signals tab uses USER_ENTERED so final AI Context XLOOKUP formula evaluates in Sheets
    sig_ws = sh.worksheet("Signals")
    assert sig_ws.update_calls[0]["value_input_option"] == "USER_ENTERED"
    assert sig_ws.update_calls[0]["values"][5][-1] == "AI Context"
    assert sig_ws.update_calls[0]["values"][6][-1] == '=IFERROR(XLOOKUP(A7, \'AI Review\'!$A:$A, \'AI Review\'!$B:$B, ""), "")'


def test_push_preserves_existing_ai_review_tab():
    sh = _run_push_with_fake_sheet(initial_tabs=list(TAB_ORDER) + [AI_REVIEW_TAB, "My Custom Notes"])

    ai_ws = sh.worksheet(AI_REVIEW_TAB)
    assert ai_ws.clear_calls == 0
    assert ai_ws.update_calls == []
    assert AI_REVIEW_TAB not in sh.deleted_titles
    assert sh.reordered_titles == TAB_ORDER + [AI_REVIEW_TAB, "My Custom Notes"]

    # Ensure zero batch_update formatting requests target the preserved AI Review tab
    def _mentions_sheet_id(obj, target_id: int) -> bool:
        if isinstance(obj, dict):
            if obj.get("sheetId") == target_id:
                return True
            return any(_mentions_sheet_id(v, target_id) for v in obj.values())
        if isinstance(obj, list):
            return any(_mentions_sheet_id(v, target_id) for v in obj)
        return False

    assert not _mentions_sheet_id(sh.batch_requests, ai_ws.id)


if __name__ == "__main__":
    test_build_all_sheet_tables_structure_and_formulas()
    test_helpers()
    test_is_sheets_export_configured_false_when_unset()
    test_signals_ai_context_xlookup_increments_per_row()
    test_push_creates_ai_review_once_when_missing()
    test_push_preserves_existing_ai_review_tab()
    print("ALL UNIT TESTS PASSED")

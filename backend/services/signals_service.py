"""
Opportunities & Signals Engine.

Computes portfolio-wide Trim, Accumulate, and Valuation-Dislocation signals
purely from local DB tables (positions_cache, valuation_history,
ticker_market_data, ticker_fundamentals, account_activities) — zero external
API calls on the request path.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from sqlalchemy.orm import Session

from models.orm_models import (
    AppUser,
    PositionCache,
    TickerFundamentals,
    TickerMarketData,
    ValuationHistory,
)
from models.schemas import OpportunityItem, SignalsResponse
from services.account_prefs_service import (
    get_hidden_account_ids,
    get_preferences_map,
    resolve_display_name,
)
from services.activity_service import query_trade_stats


def _ordinal(n: float) -> str:
    val = int(round(n))
    if 11 <= (val % 100) <= 13:
        return f"{val}th"
    return f"{val}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(val % 10, 'th') }"


def _percentile_rank(values: list[float], current: float) -> float:
    """Return percentile rank (0..100) of `current` within `values`."""
    if not values:
        return 50.0
    below = sum(1 for v in values if v < current)
    equal = sum(1 for v in values if v == current)
    return round((below + 0.5 * equal) / len(values) * 100.0, 1)


def _compute_ttm_yoy_growth(rows: list[ValuationHistory], attr: str) -> float | None:
    """Compute YoY % change in a TTM metric (ttm_revenue or ttm_ni) from daily valuation_history."""
    pts = [(r.date, getattr(r, attr)) for r in rows if getattr(r, attr) is not None]
    if len(pts) < 2:
        return None
    latest_date, latest_val = pts[-1]
    if latest_val is None:
        return None
    try:
        dt_latest = datetime.strptime(latest_date, "%Y-%m-%d")
        target_str = (dt_latest - timedelta(days=365)).strftime("%Y-%m-%d")
    except ValueError:
        return None

    # Find the point closest to ~1 year prior (within [250d .. 450d] ago)
    prior_val = None
    for d, v in pts:
        if d >= target_str:
            prior_val = v
            break
    if prior_val is None or prior_val == 0:
        return None
    # Guard against misleading % when prior net income was deeply negative
    if prior_val < 0:
        if latest_val > 0:
            return 100.0  # turned profitable!
        return None
    return round((latest_val - prior_val) / abs(prior_val) * 100.0, 1)


def compute_signals(
    user: AppUser,
    db: Session,
    account_id: str | None = None,
    lookback_days: int = 730,
) -> SignalsResponse:
    prefs = get_preferences_map(user.id, db)
    hidden_ids = get_hidden_account_ids(user.id, db, prefs=prefs)

    q = db.query(PositionCache).filter(PositionCache.user_id == user.id)
    if account_id and account_id.upper() != "ALL":
        q = q.filter(PositionCache.account_id == account_id)
    elif hidden_ids:
        q = q.filter(PositionCache.account_id.notin_(hidden_ids))
    raw_rows = q.all()

    total_portfolio_value = sum(max(0.0, float(r.market_value or 0.0)) for r in raw_rows)

    # Consolidate equity/ETF/ADR positions by ticker across selected accounts
    grouped: dict[str, dict[str, Any]] = {}
    for r in raw_rows:
        if r.asset_type in ("cash", "option", "crypto"):
            continue
        t = r.ticker.upper()
        if t not in grouped:
            grouped[t] = {
                "ticker": t,
                "description": r.description or t,
                "asset_type": r.asset_type,
                "units": 0.0,
                "cost_total": 0.0,
                "market_value": 0.0,
                "price": float(r.price or 0.0),
                "accounts": [],
                "primary_account_id": r.account_id,
                "primary_mv": -1.0,
            }
        g = grouped[t]
        u = float(r.units or 0.0)
        mv = float(r.market_value or 0.0)
        cb = float(r.cost_basis or 0.0)
        g["units"] += u
        g["cost_total"] += cb * u
        g["market_value"] += mv
        acct_label = resolve_display_name(r.account_id, r.account_name, prefs)
        if acct_label not in g["accounts"]:
            g["accounts"].append(acct_label)
        if mv > g["primary_mv"]:
            g["primary_mv"] = mv
            g["primary_account_id"] = r.account_id

    tickers = sorted(grouped.keys())
    if not tickers:
        return SignalsResponse(
            lookback_days=lookback_days,
            total_portfolio_value=round(total_portfolio_value, 2),
            analyzed_count=0,
            dislocation_count=0,
            accumulate_count=0,
            trim_count=0,
            hold_count=0,
            items=[],
        )

    market_map = {
        r.ticker: r
        for r in db.query(TickerMarketData).filter(TickerMarketData.ticker.in_(tickers)).all()
    }
    fund_map = {
        r.ticker: r
        for r in db.query(TickerFundamentals).filter(TickerFundamentals.ticker.in_(tickers)).all()
    }

    cutoff = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    vh_rows = (
        db.query(ValuationHistory)
        .filter(ValuationHistory.ticker.in_(tickers), ValuationHistory.date >= cutoff)
        .order_by(ValuationHistory.date.asc())
        .all()
    )
    vh_by_ticker: dict[str, list[ValuationHistory]] = defaultdict(list)
    for row in vh_rows:
        vh_by_ticker[row.ticker].append(row)

    trade_stats = query_trade_stats(user.id, 5, db)

    # Recompute authoritative market value using yfinance market_price (consistent with PortfolioTable)
    recomputed_total = 0.0
    for t, g in grouped.items():
        md = market_map.get(t)
        if md and md.market_price and md.market_price > 0:
            g["price"] = float(md.market_price)
            g["market_value"] = round(g["price"] * g["units"], 2)
        recomputed_total += max(0.0, g["market_value"])
    # Include cash/options in denominator for accurate portfolio weight
    non_eq_mv = sum(
        max(0.0, float(r.market_value or 0.0))
        for r in raw_rows
        if r.asset_type in ("cash", "option", "crypto")
    )
    denom_total = recomputed_total + non_eq_mv

    items: list[OpportunityItem] = []

    for t in tickers:
        g = grouped[t]
        md = market_map.get(t)
        fund = fund_map.get(t)
        vh = vh_by_ticker.get(t, [])

        price = g["price"]
        units = g["units"]
        mv = round(g["market_value"], 2)
        avg_cost = round(g["cost_total"] / units, 4) if units else 0.0
        upnl = round((price - avg_cost) * units, 2) if avg_cost else 0.0
        upnl_pct = round((price - avg_cost) / avg_cost * 100.0, 2) if avg_cost else 0.0
        weight_pct = round(mv / denom_total * 100.0, 2) if denom_total > 0 else 0.0

        # Technicals & Drawdown
        rsi = round(float(md.rsi), 1) if (md and md.rsi is not None) else None
        lo_52 = float(md.week_52_low) if (md and md.week_52_low) else None
        hi_52 = float(md.week_52_high) if (md and md.week_52_high) else None
        drawdown_pct = round((price - hi_52) / hi_52 * 100.0, 1) if (hi_52 and hi_52 > 0 and price > 0) else None
        range_52w_pct = (
            round(max(0.0, min(100.0, (price - lo_52) / (hi_52 - lo_52) * 100.0)), 1)
            if (lo_52 and hi_52 and hi_52 > lo_52 and price > 0)
            else None
        )
        chg_1m = round(float(md.one_month_change), 1) if (md and md.one_month_change is not None) else None
        chg_1y = round(float(md.one_year_change), 1) if (md and md.one_year_change is not None) else None

        # Historic Valuation Percentiles (filter out extreme outliers & negative values)
        pe_series = [float(r.pe) for r in vh if r.pe is not None and 0 < r.pe < 500]
        ps_series = [float(r.ps) for r in vh if r.ps is not None and 0 < r.ps < 500]

        pe_cur = None
        if fund and fund.pe_ratio is not None and 0 < fund.pe_ratio < 500:
            pe_cur = round(float(fund.pe_ratio), 1)
        elif pe_series:
            pe_cur = round(pe_series[-1], 1)

        ps_cur = None
        if fund and fund.ps_ratio is not None and 0 < fund.ps_ratio < 500:
            ps_cur = round(float(fund.ps_ratio), 2)
        elif ps_series:
            ps_cur = round(ps_series[-1], 2)

        pe_med = round(median(pe_series), 1) if len(pe_series) >= 20 else None
        pe_min = round(min(pe_series), 1) if len(pe_series) >= 20 else None
        pe_max = round(max(pe_series), 1) if len(pe_series) >= 20 else None
        pe_pct = _percentile_rank(pe_series, pe_cur) if (pe_cur is not None and len(pe_series) >= 20) else None

        ps_med = round(median(ps_series), 2) if len(ps_series) >= 20 else None
        ps_min = round(min(ps_series), 2) if len(ps_series) >= 20 else None
        ps_max = round(max(ps_series), 2) if len(ps_series) >= 20 else None
        ps_pct = _percentile_rank(ps_series, ps_cur) if (ps_cur is not None and len(ps_series) >= 20) else None

        pct_vals = [p for p in (pe_pct, ps_pct) if p is not None]
        val_percentile = round(sum(pct_vals) / len(pct_vals), 1) if pct_vals else None

        # Financial trajectory (YoY TTM Revenue & Net Income growth)
        ttm_rev_growth = _compute_ttm_yoy_growth(vh, "ttm_revenue")
        ttm_ni_growth = _compute_ttm_yoy_growth(vh, "ttm_ni")
        rev_growth = (
            round(float(fund.revenue_growth), 1)
            if (fund and fund.revenue_growth is not None)
            else ttm_rev_growth
        )
        financials_improving = bool(
            (rev_growth is not None and rev_growth >= 10.0)
            or (ttm_ni_growth is not None and ttm_ni_growth >= 10.0)
        )

        # Forward consensus (display-only, populated daily by worker from yfinance)
        forward_pe = (
            round(float(fund.forward_pe), 2)
            if (fund and fund.forward_pe is not None and 0 < fund.forward_pe < 5000)
            else None
        )
        forward_rev_growth = (
            round(float(fund.forward_rev_growth), 1)
            if (fund and fund.forward_rev_growth is not None)
            else None
        )
        eps_rev_30d = int(fund.eps_rev_30d) if (fund and fund.eps_rev_30d is not None) else None

        # Recent buy anchor
        buy_side = (trade_stats.get(t) or {}).get("buys")
        avg_recent_buy = round(float(buy_side["avg_price"]), 2) if (buy_side and buy_side.get("avg_price")) else None
        vs_recent_buy_pct = (
            round((price - avg_recent_buy) / avg_recent_buy * 100.0, 1)
            if (avg_recent_buy and avg_recent_buy > 0 and price > 0)
            else None
        )

        # --- Scoring Engine ---
        acc_score = 0
        trim_score = 0
        acc_reasons: list[str] = []
        trim_reasons: list[str] = []

        # 1. Historic valuation percentile (up to 35 pts each side)
        if val_percentile is not None:
            ord_str = _ordinal(val_percentile)
            if val_percentile <= 20:
                acc_score += 35
                acc_reasons.append(f"Val {ord_str} %ile (cheap vs history)")
            elif val_percentile <= 35:
                acc_score += 24
                acc_reasons.append(f"Val {ord_str} %ile (below median)")
            elif val_percentile <= 48:
                acc_score += 10

            if val_percentile >= 85:
                trim_score += 35
                trim_reasons.append(f"Val {ord_str} %ile (rich vs history)")
            elif val_percentile >= 75:
                trim_score += 24
                trim_reasons.append(f"Val {ord_str} %ile (above median)")
            elif val_percentile >= 65:
                trim_score += 12

        # 2. Fundamental trajectory (up to 25 pts accumulate; deterioration adds trim bias)
        if rev_growth is not None:
            if rev_growth >= 25:
                acc_score += 20
                acc_reasons.append(f"Rev +{rev_growth:.0f}% YoY")
            elif rev_growth >= 10:
                acc_score += 14
                acc_reasons.append(f"Rev +{rev_growth:.0f}% YoY")
            elif rev_growth < -5:
                trim_score += 12
                trim_reasons.append(f"Rev {rev_growth:.0f}% YoY")

        if ttm_ni_growth is not None:
            if ttm_ni_growth >= 15:
                acc_score += 8
                if not any("NI " in r for r in acc_reasons):
                    acc_reasons.append(f"NI +{ttm_ni_growth:.0f}% YoY")
            elif ttm_ni_growth <= -15:
                trim_score += 8
                trim_reasons.append(f"NI {ttm_ni_growth:.0f}% YoY")

        # 3. Drawdown & 52-week range position (up to 20 pts)
        if drawdown_pct is not None:
            if drawdown_pct <= -30:
                acc_score += 20
                acc_reasons.append(f"{drawdown_pct:.0f}% off 52W high")
            elif drawdown_pct <= -20:
                acc_score += 15
                acc_reasons.append(f"{drawdown_pct:.0f}% off 52W high")
            elif drawdown_pct <= -12:
                acc_score += 8
                acc_reasons.append(f"{drawdown_pct:.0f}% off 52W high")

        if range_52w_pct is not None:
            if range_52w_pct >= 92:
                trim_score += 18
                trim_reasons.append(f"Near 52W high ({range_52w_pct:.0f}%)")
            elif range_52w_pct >= 85:
                trim_score += 10
                trim_reasons.append(f"Top of 52W range ({range_52w_pct:.0f}%)")

        # 4. RSI Technicals (up to 20 pts)
        if rsi is not None:
            if rsi <= 35:
                acc_score += 18
                acc_reasons.append(f"RSI {rsi:.1f} oversold")
            elif rsi <= 45:
                acc_score += 9
                acc_reasons.append(f"RSI {rsi:.1f} cool")
            elif rsi >= 75:
                trim_score += 24
                trim_reasons.append(f"RSI {rsi:.1f} overbought")
            elif rsi >= 65:
                trim_score += 14
                trim_reasons.append(f"RSI {rsi:.1f} stretched")

        # 5. Portfolio Concentration & Cost / Recent Buy Anchor
        if weight_pct >= 12.0:
            trim_score += 16
            trim_reasons.append(f"Large weight ({weight_pct:.1f}%)")
        elif weight_pct >= 8.0:
            trim_score += 10
            trim_reasons.append(f"Weight {weight_pct:.1f}%")

        if upnl_pct >= 100.0:
            trim_score += 10
            trim_reasons.append(f"Gain +{upnl_pct:.0f}%")
        elif upnl_pct >= 50.0:
            trim_score += 5

        if vs_recent_buy_pct is not None and vs_recent_buy_pct <= -10.0:
            acc_score += 7
            acc_reasons.append(f"{vs_recent_buy_pct:.0f}% below recent buy avg")
        elif avg_cost > 0 and upnl_pct <= -10.0:
            acc_score += 5

        acc_score = min(100, acc_score)
        trim_score = min(100, trim_score)

        # Value Dislocation: improving business + cheap historic valuation + depressed price
        dislocation_flag = bool(
            financials_improving
            and val_percentile is not None
            and val_percentile <= 30.0
            and drawdown_pct is not None
            and drawdown_pct <= -15.0
        )

        # Primary Signal classification
        is_technically_stretched = bool(
            (rsi is not None and rsi >= 65.0)
            and (drawdown_pct is not None and drawdown_pct > -8.0)
        )
        if dislocation_flag:
            signal = "dislocation"
            reasons = acc_reasons[:4]
        elif acc_score >= 52 and acc_score >= trim_score + 12 and not is_technically_stretched:
            signal = "accumulate"
            reasons = acc_reasons[:4]
        elif trim_score >= 45 and trim_score >= acc_score + 10:
            signal = "trim"
            reasons = trim_reasons[:4]
        else:
            signal = "hold"
            reasons = (acc_reasons[:2] + trim_reasons[:2])[:3]

        items.append(
            OpportunityItem(
                ticker=t,
                description=g["description"],
                asset_type=g["asset_type"],
                primary_account_id=g["primary_account_id"],
                accounts=g["accounts"],
                units=round(units, 4),
                price=round(price, 2),
                market_value=mv,
                portfolio_weight_pct=weight_pct,
                average_cost=round(avg_cost, 2),
                unrealized_pnl=upnl,
                unrealized_pnl_pct=upnl_pct,
                rsi=rsi,
                week_52_low=round(lo_52, 2) if lo_52 else None,
                week_52_high=round(hi_52, 2) if hi_52 else None,
                drawdown_pct=drawdown_pct,
                range_52w_pct=range_52w_pct,
                one_month_change=chg_1m,
                one_year_change=chg_1y,
                pe_current=pe_cur,
                pe_median=pe_med,
                pe_min=pe_min,
                pe_max=pe_max,
                pe_percentile=pe_pct,
                ps_current=ps_cur,
                ps_median=ps_med,
                ps_min=ps_min,
                ps_max=ps_max,
                ps_percentile=ps_pct,
                val_percentile=val_percentile,
                valuation_days=len(vh),
                revenue_growth_pct=rev_growth,
                ni_growth_pct=ttm_ni_growth,
                financials_improving=financials_improving,
                forward_pe=forward_pe,
                forward_rev_growth=forward_rev_growth,
                eps_rev_30d=eps_rev_30d,
                avg_recent_buy=avg_recent_buy,
                vs_recent_buy_pct=vs_recent_buy_pct,
                signal=signal,
                dislocation_flag=dislocation_flag,
                accumulate_score=acc_score,
                trim_score=trim_score,
                reasons=reasons,
            )
        )

    # Default sort: Dislocations first, then highest actionable score (accumulate or trim), then weight
    priority_order = {"dislocation": 0, "accumulate": 1, "trim": 2, "hold": 3}
    items.sort(
        key=lambda x: (
            priority_order.get(x.signal, 9),
            -max(x.accumulate_score, x.trim_score),
            -x.market_value,
        )
    )

    return SignalsResponse(
        lookback_days=lookback_days,
        total_portfolio_value=round(denom_total, 2),
        analyzed_count=len(items),
        dislocation_count=sum(1 for i in items if i.signal == "dislocation"),
        accumulate_count=sum(1 for i in items if i.signal == "accumulate"),
        trim_count=sum(1 for i in items if i.signal == "trim"),
        hold_count=sum(1 for i in items if i.signal == "hold"),
        items=items,
    )

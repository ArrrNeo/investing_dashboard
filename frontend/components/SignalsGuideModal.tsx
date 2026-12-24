"use client";

import { useEffect } from "react";

interface Props {
  open: boolean;
  onClose: () => void;
  lookbackDays: number;
}

export function SignalsGuideModal({ open, onClose, lookbackDays }: Props) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const windowLabel =
    lookbackDays <= 365 ? "1-year" : lookbackDays <= 730 ? "2-year" : "all-history";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="flex max-h-[88vh] w-full max-w-4xl flex-col rounded-xl border border-gray-800 bg-gray-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-gray-800 px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold text-white">
              Signals &amp; Metrics Reference Guide
            </h2>
            <p className="text-xs text-gray-400">
              Exact formulas, thresholds, and scoring weights used on this page (current valuation window: {windowLabel}).
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg px-2.5 py-1 text-gray-400 hover:bg-gray-800 hover:text-gray-200"
          >
            ✕
          </button>
        </div>

        {/* Body */}
        <div className="overflow-y-auto px-6 py-5 space-y-6 text-sm text-gray-300">
          {/* 1. Signal Classifications */}
          <section className="space-y-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-indigo-300">
              1. Signal Classifications (Evaluated in Strict Priority Order)
            </h3>
            <p className="text-xs text-gray-400">
              Each holding receives <strong>one</strong> primary badge by testing rules #1 → #4 in order and stopping at the first match. Note that the top KPI card <strong>&ldquo;Accumulate / Buy Zones&rdquo;</strong> combines <code>Value Dislocation + Accumulate</code> rows.
            </p>
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-lg border border-teal-800/70 bg-teal-950/30 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-teal-600/80 bg-teal-950/70 px-2 py-0.5 text-[11px] font-semibold text-teal-300">
                    Value Dislocation
                  </span>
                  <span className="text-[11px] text-teal-400">Priority #1</span>
                </div>
                <p className="text-xs text-gray-300">
                  The business is growing, yet the market has compressed its multiple and beaten down the share price. Requires <strong>all 3</strong> (with non-null values):
                </p>
                <ul className="list-disc pl-4 text-xs text-gray-400 space-y-0.5">
                  <li>
                    <strong>Improving Financials:</strong> Revenue YoY <code>≥ +10%</code> <em>or</em> TTM Net Income YoY <code>≥ +10%</code>
                  </li>
                  <li>
                    <strong>Historically Cheap:</strong> Blended Valuation Percentile <code>≤ 30.0</code>
                  </li>
                  <li>
                    <strong>Depressed Price:</strong> Drawdown from 52-week high <code>≤ -15.0%</code>
                  </li>
                </ul>
                <p className="text-[11px] text-teal-200/70">
                  Checked independently of Buy/Trim scores; tickers without ≥ 20 valuation history days (e.g. ETFs) cannot trigger Dislocation.
                </p>
              </div>

              <div className="rounded-lg border border-emerald-800/70 bg-emerald-950/25 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-emerald-700/80 bg-emerald-950/70 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                    Accumulate
                  </span>
                  <span className="text-[11px] text-emerald-400">Priority #2</span>
                </div>
                <p className="text-xs text-gray-300">
                  Attractive buying/pullback setup even if it doesn&apos;t meet all 3 strict Dislocation rules. Requires <strong>all 3</strong>:
                </p>
                <ul className="list-disc pl-4 text-xs text-gray-400 space-y-0.5">
                  <li><code>Buy Score ≥ 52</code></li>
                  <li><code>Buy Score ≥ Trim Score + 12</code> (Buy leads Trim by at least 12 pts)</li>
                  <li>
                    <strong>Anti-chase guard:</strong> Not technically stretched — blocked if <code>RSI ≥ 65.0</code> <em>and</em> <code>52W DD &gt; -8.0%</code> (strictly within 8% of 52W high; if blocked, evaluation falls through to Priority #3).
                  </li>
                </ul>
              </div>

              <div className="rounded-lg border border-rose-800/70 bg-rose-950/25 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-rose-700/80 bg-rose-950/70 px-2 py-0.5 text-[11px] font-semibold text-rose-300">
                    Trim Candidate
                  </span>
                  <span className="text-[11px] text-rose-400">Priority #3</span>
                </div>
                <p className="text-xs text-gray-300">
                  Position looks stretched on valuation, momentum, or concentration — good candidate to take partial profits or rebalance. Requires <strong>both</strong>:
                </p>
                <ul className="list-disc pl-4 text-xs text-gray-400 space-y-0.5">
                  <li><code>Trim Score ≥ 45</code></li>
                  <li><code>Trim Score ≥ Buy Score + 10</code> (Trim leads Buy by at least 10 pts)</li>
                </ul>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-gray-700 bg-gray-800/80 px-2 py-0.5 text-[11px] font-semibold text-gray-400">
                    Hold / Neutral
                  </span>
                  <span className="text-[11px] text-gray-500">Priority #4 (Default)</span>
                </div>
                <p className="text-xs text-gray-400">
                  Assigned whenever none of #1–#3 match — e.g. neither score clears its minimum threshold, the spread between Buy and Trim is too narrow, or an otherwise high Buy score was blocked by the anti-chase guard.
                </p>
              </div>
            </div>
          </section>

          {/* 2. Exact Scoring Tables */}
          <section className="space-y-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-indigo-300">
              2. Exact Score Point Breakdown (0 – 100)
            </h3>
            <p className="text-xs text-gray-400">
              <strong>How points add up:</strong> Within any single row, tiers separated by <code>/</code> are <strong>mutually exclusive</strong> (only the highest matching tier counts). Separate rows <strong>stack additively</strong>. Missing/N/A metrics contribute <code>0</code> points. Final scores are capped at <code>min(100, raw)</code> (max raw: <code>108</code> Buy, <code>123</code> Trim).
            </p>
            <div className="grid gap-4 md:grid-cols-2">
              {/* Buy / Accumulate Score */}
              <div className="rounded-lg border border-gray-800 bg-gray-950/60 p-4 space-y-2">
                <div className="text-xs font-semibold text-emerald-300">
                  Buy / Accumulate Score (max raw 108 → capped at 100)
                </div>
                <table className="w-full text-xs">
                  <thead className="border-b border-gray-800 text-gray-500">
                    <tr>
                      <th className="py-1 text-left font-medium">Factor</th>
                      <th className="py-1 text-left font-medium">Condition (highest tier)</th>
                      <th className="py-1 text-right font-medium">Pts</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-800/70 text-gray-300">
                    <tr>
                      <td className="py-1.5">Historic Val %ile</td>
                      <td className="py-1.5 text-gray-400">≤ 20 / ≤ 35 / ≤ 48*</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+35 / +24 / +10</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Revenue YoY</td>
                      <td className="py-1.5 text-gray-400">≥ +25% / ≥ +10%</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+20 / +14</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Net Income YoY</td>
                      <td className="py-1.5 text-gray-400">≥ +15% (stacks with Rev)</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+8</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">52W Drawdown</td>
                      <td className="py-1.5 text-gray-400">≤ -30% / ≤ -20% / ≤ -12%</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+20 / +15 / +8</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">RSI (14-day)</td>
                      <td className="py-1.5 text-gray-400">≤ 35 (oversold) / ≤ 45</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+18 / +9</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Discount Anchor</td>
                      <td className="py-1.5 text-gray-400">≤ -10% vs last 5 buys; <em>else</em> P&amp;L ≤ -10%*</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+7 / +5</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Trim Score */}
              <div className="rounded-lg border border-gray-800 bg-gray-950/60 p-4 space-y-2">
                <div className="text-xs font-semibold text-rose-300">
                  Trim Score (max raw 123 → capped at 100)
                </div>
                <table className="w-full text-xs">
                  <thead className="border-b border-gray-800 text-gray-500">
                    <tr>
                      <th className="py-1 text-left font-medium">Factor</th>
                      <th className="py-1 text-left font-medium">Condition (highest tier)</th>
                      <th className="py-1 text-right font-medium">Pts</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-800/70 text-gray-300">
                    <tr>
                      <td className="py-1.5">Historic Val %ile</td>
                      <td className="py-1.5 text-gray-400">≥ 85 / ≥ 75 / ≥ 65*</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+35 / +24 / +12</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">RSI (14-day)</td>
                      <td className="py-1.5 text-gray-400">≥ 75 (overbought) / ≥ 65</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+24 / +14</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">52W Range Pos</td>
                      <td className="py-1.5 text-gray-400">≥ 92% / ≥ 85% of 52W range</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+18 / +10</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Portfolio Weight</td>
                      <td className="py-1.5 text-gray-400">≥ 12% / ≥ 8% of portfolio</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+16 / +10</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Unrealized Gain</td>
                      <td className="py-1.5 text-gray-400">≥ +100% / ≥ +50%*</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+10 / +5</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Revenue YoY</td>
                      <td className="py-1.5 text-gray-400">&lt; -5% (shrinking revenue)</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+12</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Net Income YoY</td>
                      <td className="py-1.5 text-gray-400">≤ -15% (stacks with Rev)</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+8</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <p className="text-[11px] text-gray-500">
              * <strong>Silent tiers:</strong> These four middle tiers (Val %ile 36–48 Buy +10, Val %ile 65–74 Trim +12, Cost-basis fallback ≤ -10% Buy +5, Unrealized Gain +50%–99.9% Trim +5) still add to the numeric score even though they are not printed as a badge in the <em>Key Drivers</em> column. Key Drivers shows up to 4 top reasons (or up to 2 Buy + 2 Trim, max 3 total, for Hold).
            </p>
          </section>

          {/* 3. Column & Metric Glossary */}
          <section className="space-y-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-indigo-300">
              3. Exact Formulas, Data Sources &amp; Universe Rules
            </h3>
            <div className="space-y-2.5 text-xs">
              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Universe, Consolidation &amp; Sorting</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  Analyzes equity, ETF, and ADR positions across the selected accounts (<code>cash</code>, <code>option</code>, and <code>crypto</code> rows are excluded from Signals, but <strong>are included</strong> in the total portfolio denominator used to calculate <code>Weight %</code>). Positions in the same ticker across multiple accounts are consolidated (summed units &amp; market value, share-weighted average cost, using live yfinance <code>market_price</code> when available). Default sort: Signal priority (Dislocation → Accumulate → Trim → Hold), then highest <code>max(Buy Score, Trim Score)</code>, then highest Market Value.
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Historic Valuation (Val %ile, P/E, P/S, med)</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  Measures where today&apos;s <strong>P/E</strong> and <strong>P/S</strong> sit relative to the stock&apos;s <em>own</em> daily valuation history over the selected window: <code>1Y = 365d</code>, <code>2Y = 730d</code> (default &amp; Google Sheets), <code>All = 1,825d (~5Y)</code>.
                  Current P/E &amp; P/S prefer <code>ticker_fundamentals</code> (if <code>0 &lt; val &lt; 500</code>), falling back to the latest day in <code>valuation_history</code>.
                  Historical series exclude values <code>≤ 0</code> or <code>≥ 500</code> and require <code>≥ 20</code> valid days per metric.
                  Formula: <code>(days_lower + 0.5 × days_equal) / total_days × 100</code>.{" "}
                  <strong>Val %ile</strong> is the mean of available P/E %ile and P/S %ile (or whichever single metric has ≥ 20 days): <strong>0 = cheapest day</strong>, <strong>50 = median</strong> (<code>med</code>), <strong>100 = richest day</strong>.
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Financials (YoY): Rev, NI, Discount Anchor (vs Buys / Cost)</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  <strong>Rev YoY %</strong> prefers <code>ticker_fundamentals.revenue_growth</code> (SimFin/FMP/yfinance), falling back to TTM revenue YoY from <code>valuation_history</code>.{" "}
                  <strong>NI YoY %</strong> compares latest <code>ttm_ni</code> against the first <code>valuation_history</code> entry on or after <code>latest_date − 365d</code>: <code>(latest − prior) / |prior| × 100</code> (if prior NI &lt; 0 and latest NI &gt; 0, returns <code>+100.0%</code>; if both ≤ 0, returns N/A).{" "}
                  <strong>vs Recent Buy %</strong> = <code>(Price − Avg_Last_5_Buys) / Avg_Last_5_Buys × 100</code> using the share-weighted average fill price of your 5 most recent BUY fills. If that is not ≤ -10% (or absent), Buy Score checks the cost-basis fallback (<code>Unrealized P&amp;L % ≤ -10%</code> with <code>avg_cost &gt; 0</code>) for +5 pts instead of +7.
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Price / 52W DD / 52W Range Pos / RSI</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  <strong>52W DD (Drawdown, used by Dislocation, Buy Score &amp; Anti-chase)</strong> = <code>(Price − 52W High) / 52W High × 100</code>.{" "}
                  <strong>52W Range Pos (used by Trim Score)</strong> = <code>clamp(0, 100, (Price − 52W Low) / (52W High − 52W Low) × 100)</code> — 0% is at the 52W low, 100% is at the 52W high.{" "}
                  <strong>RSI</strong> = 14-day Wilder Relative Strength Index from daily OHLCV closes (<code>≤ 35</code> oversold/green, <code>65–69</code> stretched/amber, <code>≥ 70</code> overbought/red).
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Position (Weight %, Value, Unrealized P&amp;L %)</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  <strong>Weight %</strong> = <code>Consolidated Market Value ÷ Total Portfolio Value (incl. Cash/Options/Crypto) × 100</code>.{" "}
                  <strong>Unrealized P&amp;L %</strong> = <code>(Price − Weighted Avg Cost) / Weighted Avg Cost × 100</code>. Clicking <strong>Buy</strong> or <strong>Trim</strong> opens the Order Ticket pre-filled with the account holding the largest share of that ticker.
                </p>
              </div>

              <div className="rounded-lg border border-amber-900/50 bg-amber-950/20 p-3 text-amber-200/90">
                <strong>Note on ETFs &amp; Recent IPOs:</strong> ETFs (e.g. VGT, VOOG, VEA) and tickers without 20+ valid days in <code>valuation_history</code> display <em>No history</em> for Val %ile (contributing 0 valuation points and ineligible for Value Dislocation) and are scored purely on Drawdown, 52W Range Pos, RSI, Portfolio Weight, Unrealized P&amp;L, and Recent Buy discount.
              </div>
            </div>
          </section>

          {/* 4. Manual Verification Walkthrough */}
          <section className="space-y-2.5">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-indigo-300">
              4. How to Verify Any Ticker by Hand
            </h3>
            <div className="rounded-lg border border-indigo-900/60 bg-indigo-950/20 p-3.5 text-xs text-gray-300 space-y-2">
              <ol className="list-decimal pl-4 space-y-1 text-gray-300">
                <li>
                  <strong>Sum Buy Score:</strong> Add the highest matching tier from each of the 6 Buy rows (Val %ile, Rev YoY, NI YoY, 52W DD, RSI, Discount Anchor) and cap at <code>100</code>.
                </li>
                <li>
                  <strong>Sum Trim Score:</strong> Add the highest matching tier from each of the 7 Trim rows (Val %ile, RSI, 52W Range Pos, Weight %, Unrealized Gain, Rev YoY, NI YoY) and cap at <code>100</code>.
                </li>
                <li>
                  <strong>Walk the Priority Waterfall:</strong>
                  <span className="text-gray-400">
                    {" "}Check Dislocation (<code>Rev ≥ 10% or NI ≥ 10%</code> AND <code>Val %ile ≤ 30</code> AND <code>52W DD ≤ -15%</code>) → else Accumulate (<code>Buy ≥ 52</code> AND <code>Buy ≥ Trim + 12</code> AND NOT [<code>RSI ≥ 65</code> &amp; <code>52W DD &gt; -8%</code>]) → else Trim (<code>Trim ≥ 45</code> AND <code>Trim ≥ Buy + 10</code>) → else Hold.
                  </span>
                </li>
              </ol>
              <div className="rounded border border-gray-800 bg-gray-950/70 p-2.5 text-[11px] text-gray-400">
                <strong className="text-gray-200">Worked Example:</strong> Ticker with <code>Val %ile = 18</code>, <code>Rev = +28%</code>, <code>NI = +22%</code>, <code>52W DD = -22%</code>, <code>52W Pos = 40%</code>, <code>RSI = 34</code>, <code>Weight = 4%</code>, <code>P&amp;L = +12%</code>, <code>vs Buys = -12%</code> →
                <br />
                Buy = <code>35 (Val ≤20) + 20 (Rev ≥25%) + 8 (NI ≥15%) + 15 (DD ≤-20%) + 18 (RSI ≤35) + 7 (vs Buys ≤-10%) = 103 → capped at 100</code>.
                <br />
                Trim = <code>0</code>. Priority #1 matches all 3 Dislocation gates (improving financials, Val 18 ≤ 30, DD -22% ≤ -15%) → <strong>Value Dislocation</strong> (also counted in the <em>Accumulate / Buy Zones</em> KPI card).
              </div>
            </div>
          </section>
        </div>

        {/* Footer */}
        <div className="flex justify-end border-t border-gray-800 px-6 py-3">
          <button
            onClick={onClose}
            className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
          >
            Got it
          </button>
        </div>
      </div>
    </div>
  );
}

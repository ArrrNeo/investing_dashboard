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
              1. Signal Classifications (Evaluated in Priority Order)
            </h3>
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-lg border border-teal-800/70 bg-teal-950/30 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-teal-600/80 bg-teal-950/70 px-2 py-0.5 text-[11px] font-semibold text-teal-300">
                    Value Dislocation
                  </span>
                  <span className="text-[11px] text-teal-400">Priority #1</span>
                </div>
                <p className="text-xs text-gray-300">
                  The business is growing, yet the market has compressed its multiple and beaten down the share price. Requires <strong>all 3</strong>:
                </p>
                <ul className="list-disc pl-4 text-xs text-gray-400 space-y-0.5">
                  <li>
                    <strong>Improving Financials:</strong> Revenue YoY <code>≥ +10%</code> <em>or</em> TTM Net Income YoY <code>≥ +10%</code>
                  </li>
                  <li>
                    <strong>Historically Cheap:</strong> Blended Valuation Percentile <code>≤ 30th %ile</code>
                  </li>
                  <li>
                    <strong>Depressed Price:</strong> Drawdown from 52-week high <code>≤ -15%</code>
                  </li>
                </ul>
              </div>

              <div className="rounded-lg border border-emerald-800/70 bg-emerald-950/25 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-emerald-700/80 bg-emerald-950/70 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                    Accumulate
                  </span>
                  <span className="text-[11px] text-emerald-400">Priority #2</span>
                </div>
                <p className="text-xs text-gray-300">
                  Attractive buying/pullback setup even if it doesn&apos;t meet all 3 strict Dislocation rules. Requires:
                </p>
                <ul className="list-disc pl-4 text-xs text-gray-400 space-y-0.5">
                  <li><code>Buy Score ≥ 52</code> and <code>Buy Score ≥ Trim Score + 12</code></li>
                  <li>
                    <strong>Anti-chase guard:</strong> Not technically stretched (blocked if <code>RSI ≥ 65</code> while within <code>8%</code> of 52W high)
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
                  Position looks stretched on valuation, momentum, or concentration — good candidate to take partial profits or rebalance. Requires:
                </p>
                <ul className="list-disc pl-4 text-xs text-gray-400 space-y-0.5">
                  <li><code>Trim Score ≥ 45</code> and <code>Trim Score ≥ Buy Score + 10</code></li>
                </ul>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="rounded border border-gray-700 bg-gray-800/80 px-2 py-0.5 text-[11px] font-semibold text-gray-400">
                    Hold / Neutral
                  </span>
                  <span className="text-[11px] text-gray-500">Default</span>
                </div>
                <p className="text-xs text-gray-400">
                  Neither Buy nor Trim signals are dominant (or signals are mixed, e.g. growing fast but already near 52W highs with elevated RSI).
                </p>
              </div>
            </div>
          </section>

          {/* 2. Exact Scoring Tables */}
          <section className="space-y-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-indigo-300">
              2. Exact Score Point Breakdown (0 – 100)
            </h3>
            <div className="grid gap-4 md:grid-cols-2">
              {/* Buy / Accumulate Score */}
              <div className="rounded-lg border border-gray-800 bg-gray-950/60 p-4 space-y-2">
                <div className="text-xs font-semibold text-emerald-300">
                  Buy / Accumulate Score (capped at 100)
                </div>
                <table className="w-full text-xs">
                  <thead className="border-b border-gray-800 text-gray-500">
                    <tr>
                      <th className="py-1 text-left font-medium">Factor</th>
                      <th className="py-1 text-left font-medium">Condition</th>
                      <th className="py-1 text-right font-medium">Pts</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-800/70 text-gray-300">
                    <tr>
                      <td className="py-1.5">Historic Val %ile</td>
                      <td className="py-1.5 text-gray-400">≤ 20th / ≤ 35th / ≤ 48th</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+35 / +24 / +10</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Revenue YoY</td>
                      <td className="py-1.5 text-gray-400">≥ +25% / ≥ +10%</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+20 / +14</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Net Income YoY</td>
                      <td className="py-1.5 text-gray-400">≥ +15%</td>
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
                      <td className="py-1.5">Discount vs Buys</td>
                      <td className="py-1.5 text-gray-400">≤ -10% vs last 5 buys (or cost)</td>
                      <td className="py-1.5 text-right tabular-nums text-emerald-400">+7 (+5)</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Trim Score */}
              <div className="rounded-lg border border-gray-800 bg-gray-950/60 p-4 space-y-2">
                <div className="text-xs font-semibold text-rose-300">
                  Trim Score (capped at 100)
                </div>
                <table className="w-full text-xs">
                  <thead className="border-b border-gray-800 text-gray-500">
                    <tr>
                      <th className="py-1 text-left font-medium">Factor</th>
                      <th className="py-1 text-left font-medium">Condition</th>
                      <th className="py-1 text-right font-medium">Pts</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-800/70 text-gray-300">
                    <tr>
                      <td className="py-1.5">Historic Val %ile</td>
                      <td className="py-1.5 text-gray-400">≥ 85th / ≥ 75th / ≥ 65th</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+35 / +24 / +12</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">RSI (14-day)</td>
                      <td className="py-1.5 text-gray-400">≥ 75 (overbought) / ≥ 65</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+24 / +14</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">52W Range Pos</td>
                      <td className="py-1.5 text-gray-400">≥ 92% / ≥ 85% of range</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+18 / +10</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Portfolio Weight</td>
                      <td className="py-1.5 text-gray-400">≥ 12% / ≥ 8% of portfolio</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+16 / +10</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Unrealized Gain</td>
                      <td className="py-1.5 text-gray-400">≥ +100% / ≥ +50%</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+10 / +5</td>
                    </tr>
                    <tr>
                      <td className="py-1.5">Weak Financials</td>
                      <td className="py-1.5 text-gray-400">Rev &lt; -5% (+12) / NI ≤ -15% (+8)</td>
                      <td className="py-1.5 text-right tabular-nums text-rose-400">+12 / +8</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          {/* 3. Column & Metric Glossary */}
          <section className="space-y-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-indigo-300">
              3. Column &amp; Metric Glossary
            </h3>
            <div className="space-y-2.5 text-xs">
              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Historic Valuation (Val %ile, P/E, P/S, med)</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  Measures where today&apos;s <strong>P/E</strong> and <strong>P/S</strong> sit relative to the stock&apos;s <em>own</em> daily valuation history over the selected window (<code>1Y</code>, <code>2Y</code>, or <code>All</code>).
                  Formula: <code>(days_lower + 0.5 × days_equal) / total_days × 100</code> (filtering out negative values and extreme outliers &gt; 500x; requires ≥ 20 days).
                  <strong> Val %ile</strong> averages available P/E %ile and P/S %ile — so <strong>0th %ile = cheapest day</strong> in that window, <strong>50th = median</strong> (shown as <code>med</code>), and <strong>100th = richest day</strong>.
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Financials (YoY): Rev, NI, vs Buys</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  <strong>Rev</strong> = Trailing-12-Month (TTM) Revenue growth YoY % (from SimFin/FMP/yfinance).{" "}
                  <strong>NI</strong> = TTM Net Income YoY % comparing latest TTM net income vs ~1 year ago in <code>valuation_history</code> (stocks swinging from negative to positive net income show <code>+100%</code>).{" "}
                  <strong>vs Buys</strong> = % difference between today&apos;s price and the weighted average fill price of your last 5 BUY executions for that ticker (negative = cheaper than your recent buys).
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Price / 52W DD / RSI</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  <strong>52W DD (Drawdown)</strong> = <code>(Price − 52W High) / 52W High × 100</code>.{" "}
                  <strong>RSI</strong> = 14-day Wilder Relative Strength Index from daily OHLCV closes (<code>≤ 35</code> oversold/green, <code>65–69</code> stretched/amber, <code>≥ 70</code> overbought/red).
                </p>
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/50 p-3">
                <div className="font-semibold text-white">Position (Weight %, Value, P&amp;L %)</div>
                <p className="mt-1 text-gray-400 leading-relaxed">
                  Consolidated across all selected accounts. <strong>wt</strong> = position market value ÷ total portfolio value (including cash &amp; options). Clicking <strong>Buy</strong> or <strong>Trim</strong> opens the Order Ticket pre-filled with the account holding the largest share of that ticker.
                </p>
              </div>

              <div className="rounded-lg border border-amber-900/50 bg-amber-950/20 p-3 text-amber-200/90">
                <strong>Note on ETFs &amp; Recent IPOs:</strong> ETFs (e.g. VGT, VOOG, VEA) and tickers without 20+ days in <code>valuation_history</code> display <em>No history</em> for Val %ile and are scored using Drawdown, RSI, Portfolio Weight, and Recent Buy discount. Always click the ticker name to inspect its full 2Y charts &amp; your written Thesis before trading.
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

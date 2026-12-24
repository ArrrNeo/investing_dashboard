"use client";

import { useState, useEffect, useMemo } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Nav } from "@/components/Nav";
import { TradeModal, type TradePreset } from "@/components/TradeModal";
import { SignalsGuideModal } from "@/components/SignalsGuideModal";
import { api } from "@/lib/api";
import { isAuthenticated } from "@/lib/demo";
import type { OpportunityItem } from "@/lib/types";
import { useHideAmounts, HIDDEN } from "@/lib/hideAmounts";

function usd(n: number | null | undefined, decimals = 2) {
  if (n == null || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(n);
}

function pct(n: number | null | undefined, decimals = 1) {
  if (n == null || Number.isNaN(n)) return "—";
  return `${n >= 0 ? "+" : ""}${n.toFixed(decimals)}%`;
}

function SignalBadge({ signal }: { signal: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    dislocation: {
      label: "Value Dislocation",
      cls: "border-teal-600/80 bg-teal-950/70 text-teal-300",
    },
    accumulate: {
      label: "Accumulate",
      cls: "border-emerald-700/80 bg-emerald-950/70 text-emerald-300",
    },
    trim: {
      label: "Trim Candidate",
      cls: "border-rose-700/80 bg-rose-950/70 text-rose-300",
    },
    hold: {
      label: "Hold / Neutral",
      cls: "border-gray-700 bg-gray-800/80 text-gray-400",
    },
  };
  const cfg = map[signal] ?? map.hold;
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap ${cfg.cls}`}
    >
      {cfg.label}
    </span>
  );
}

function ValuationBar({ item }: { item: OpportunityItem }) {
  const valPct = item.val_percentile;
  if (valPct == null) {
    return (
      <div className="text-xs text-gray-500">
        {item.pe_current != null ? `P/E ${item.pe_current}x` : "No history"}
      </div>
    );
  }
  const dotColor =
    valPct <= 25
      ? "bg-emerald-400"
      : valPct >= 75
        ? "bg-rose-400"
        : "bg-indigo-400";
  const textColor =
    valPct <= 25
      ? "text-emerald-300"
      : valPct >= 75
        ? "text-rose-300"
        : "text-gray-200";

  return (
    <div className="min-w-[135px] space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className={`font-semibold tabular-nums ${textColor}`}>
          {valPct.toFixed(0)}th %ile
        </span>
        <span className="text-[10px] text-gray-500">
          {valPct <= 25 ? "Cheap" : valPct >= 75 ? "Rich" : "Mid"}
        </span>
      </div>
      <div className="relative h-1.5 w-full rounded-full bg-gradient-to-r from-emerald-900/80 via-gray-700 to-rose-900/80">
        <div
          className={`absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-1 ring-gray-950 ${dotColor}`}
          style={{ left: `${Math.max(3, Math.min(97, valPct))}%` }}
        />
      </div>
      <div className="text-[10px] text-gray-400 space-y-0.5 tabular-nums">
        {item.pe_current != null && (
          <div>
            P/E <span className="text-gray-200">{item.pe_current}x</span>
            {item.pe_median != null && (
              <span className="text-gray-500"> (med {item.pe_median}x)</span>
            )}
          </div>
        )}
        {item.ps_current != null && (
          <div>
            P/S <span className="text-gray-200">{item.ps_current}x</span>
            {item.ps_median != null && (
              <span className="text-gray-500"> (med {item.ps_median}x)</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function ScoreMeters({ acc, trim }: { acc: number; trim: number }) {
  return (
    <div className="min-w-[100px] space-y-1.5 text-[10px]">
      <div className="space-y-0.5">
        <div className="flex justify-between text-emerald-400/90 tabular-nums">
          <span>Buy</span>
          <span className="font-semibold">{acc}</span>
        </div>
        <div className="h-1 w-full rounded-full bg-gray-800 overflow-hidden">
          <div
            className="h-full rounded-full bg-emerald-500"
            style={{ width: `${acc}%` }}
          />
        </div>
      </div>
      <div className="space-y-0.5">
        <div className="flex justify-between text-rose-400/90 tabular-nums">
          <span>Trim</span>
          <span className="font-semibold">{trim}</span>
        </div>
        <div className="h-1 w-full rounded-full bg-gray-800 overflow-hidden">
          <div
            className="h-full rounded-full bg-rose-500"
            style={{ width: `${trim}%` }}
          />
        </div>
      </div>
    </div>
  );
}

type FilterBucket = "ALL" | "dislocation" | "accumulate" | "trim" | "hold";
type SortOption =
  | "priority"
  | "acc_desc"
  | "trim_desc"
  | "val_asc"
  | "val_desc"
  | "dd_asc"
  | "rsi_asc"
  | "weight_desc";

export default function SignalsPage() {
  const router = useRouter();
  const { hide } = useHideAmounts();

  useEffect(() => {
    if (!isAuthenticated()) router.push("/login");
  }, [router]);

  const [accountFilter, setAccountFilter] = useState("ALL");
  const [lookbackDays, setLookbackDays] = useState(730);
  const [bucket, setBucket] = useState<FilterBucket>("ALL");
  const [sortBy, setSortBy] = useState<SortOption>("priority");
  const [search, setSearch] = useState("");
  const [showGuide, setShowGuide] = useState(false);

  const [tradeOpen, setTradeOpen] = useState(false);
  const [tradePreset, setTradePreset] = useState<TradePreset | null>(null);

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => api.accounts.list(),
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["signals", accountFilter, lookbackDays],
    queryFn: () => api.signals.list(accountFilter, lookbackDays),
    staleTime: 60_000,
  });

  function openTrade(preset?: TradePreset) {
    setTradePreset(preset ?? null);
    setTradeOpen(true);
  }

  const visibleItems = useMemo(() => {
    const raw = data?.items ?? [];
    const filtered = raw.filter((it) => {
      if (bucket === "dislocation" && it.signal !== "dislocation") return false;
      if (
        bucket === "accumulate" &&
        it.signal !== "accumulate" &&
        it.signal !== "dislocation"
      )
        return false;
      if (bucket === "trim" && it.signal !== "trim") return false;
      if (bucket === "hold" && it.signal !== "hold") return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        if (
          !it.ticker.toLowerCase().includes(q) &&
          !it.description.toLowerCase().includes(q)
        ) {
          return false;
        }
      }
      return true;
    });

    if (sortBy === "priority") return filtered;

    return [...filtered].sort((a, b) => {
      switch (sortBy) {
        case "acc_desc":
          return b.accumulate_score - a.accumulate_score;
        case "trim_desc":
          return b.trim_score - a.trim_score;
        case "val_asc":
          return (a.val_percentile ?? 999) - (b.val_percentile ?? 999);
        case "val_desc":
          return (b.val_percentile ?? -1) - (a.val_percentile ?? -1);
        case "dd_asc":
          return (a.drawdown_pct ?? 999) - (b.drawdown_pct ?? 999);
        case "rsi_asc":
          return (a.rsi ?? 999) - (b.rsi ?? 999);
        case "weight_desc":
          return b.portfolio_weight_pct - a.portfolio_weight_pct;
        default:
          return 0;
      }
    });
  }, [data, bucket, search, sortBy]);

  return (
    <div className="min-h-screen">
      <Nav onNewTrade={() => openTrade()} />

      <main className="w-full space-y-5 px-6 py-6">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">Opportunities &amp; Signals</h1>
            <p className="text-xs text-gray-400">
              Historic valuation percentiles, improving-fundamentals dislocations, oversold accumulation zones, and trim candidates.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => setShowGuide(true)}
              className="flex items-center gap-1.5 rounded-lg border border-indigo-700/70 bg-indigo-950/40 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-900/50"
            >
              <span className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-indigo-400/70 text-[10px] font-bold">
                ?
              </span>
              Signals &amp; Metrics Guide
            </button>
            <button
              onClick={() => refetch()}
              className="rounded-lg border border-gray-700 px-3 py-1.5 text-xs text-gray-300 hover:bg-gray-800"
            >
              Refresh
            </button>
          </div>
        </div>

        {/* Interactive KPI Cards */}
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <button
            onClick={() => setBucket(bucket === "dislocation" ? "ALL" : "dislocation")}
            className={`rounded-xl border p-4 text-left transition-colors ${
              bucket === "dislocation"
                ? "border-teal-500 bg-teal-950/50"
                : "border-gray-800 bg-gray-900 hover:border-gray-700"
            }`}
          >
            <div className="text-xs text-teal-300 font-medium">Value Dislocations</div>
            <div className="mt-1 text-2xl font-bold text-white tabular-nums">
              {data?.dislocation_count ?? 0}
            </div>
            <div className="mt-0.5 text-[11px] text-gray-400">
              Improving financials + cheap vs history
            </div>
          </button>

          <button
            onClick={() => setBucket(bucket === "accumulate" ? "ALL" : "accumulate")}
            className={`rounded-xl border p-4 text-left transition-colors ${
              bucket === "accumulate"
                ? "border-emerald-500 bg-emerald-950/50"
                : "border-gray-800 bg-gray-900 hover:border-gray-700"
            }`}
          >
            <div className="text-xs text-emerald-300 font-medium">Accumulate / Buy Zones</div>
            <div className="mt-1 text-2xl font-bold text-white tabular-nums">
              {(data?.dislocation_count ?? 0) + (data?.accumulate_count ?? 0)}
            </div>
            <div className="mt-0.5 text-[11px] text-gray-400">
              Dislocations + high accumulate score
            </div>
          </button>

          <button
            onClick={() => setBucket(bucket === "trim" ? "ALL" : "trim")}
            className={`rounded-xl border p-4 text-left transition-colors ${
              bucket === "trim"
                ? "border-rose-500 bg-rose-950/50"
                : "border-gray-800 bg-gray-900 hover:border-gray-700"
            }`}
          >
            <div className="text-xs text-rose-300 font-medium">Trim Candidates</div>
            <div className="mt-1 text-2xl font-bold text-white tabular-nums">
              {data?.trim_count ?? 0}
            </div>
            <div className="mt-0.5 text-[11px] text-gray-400">
              Rich multiple, overbought, or overweight
            </div>
          </button>

          <button
            onClick={() => setBucket("ALL")}
            className={`rounded-xl border p-4 text-left transition-colors ${
              bucket === "ALL"
                ? "border-indigo-500 bg-indigo-950/40"
                : "border-gray-800 bg-gray-900 hover:border-gray-700"
            }`}
          >
            <div className="text-xs text-gray-400 font-medium">All Analyzed Holdings</div>
            <div className="mt-1 text-2xl font-bold text-white tabular-nums">
              {data?.analyzed_count ?? 0}
            </div>
            <div className="mt-0.5 text-[11px] text-gray-400">
              {data?.hold_count ?? 0} neutral / hold
            </div>
          </button>
        </div>

        {/* Filters & Controls */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ticker…"
              className="w-40 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
            />

            <select
              value={accountFilter}
              onChange={(e) => setAccountFilter(e.target.value)}
              className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
            >
              <option value="ALL">All Accounts</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  [{a.broker_name}] {a.name}
                </option>
              ))}
            </select>

            <div className="flex items-center gap-1 rounded-lg border border-gray-800 bg-gray-900 p-0.5">
              {[
                { label: "1Y", days: 365 },
                { label: "2Y", days: 730 },
                { label: "All", days: 1825 },
              ].map((opt) => (
                <button
                  key={opt.label}
                  onClick={() => setLookbackDays(opt.days)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    lookbackDays === opt.days
                      ? "bg-indigo-600 text-white"
                      : "text-gray-400 hover:text-gray-200"
                  }`}
                >
                  {opt.label} Val
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs text-gray-400">Sort:</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortOption)}
              className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs outline-none focus:border-indigo-500"
            >
              <option value="priority">Signal Priority</option>
              <option value="acc_desc">Accumulate Score ↓</option>
              <option value="trim_desc">Trim Score ↓</option>
              <option value="val_asc">Valuation %ile (Cheapest ↑)</option>
              <option value="val_desc">Valuation %ile (Richest ↓)</option>
              <option value="dd_asc">Drawdown off 52W High</option>
              <option value="rsi_asc">RSI (Most Oversold ↑)</option>
              <option value="weight_desc">Portfolio Weight ↓</option>
            </select>
          </div>
        </div>

        {/* Screener Table */}
        {isLoading ? (
          <div className="py-16 text-center text-sm text-gray-400">
            Analyzing historic valuations and fundamentals…
          </div>
        ) : error ? (
          <div className="rounded-lg border border-red-800 bg-red-950/50 p-4 text-sm text-red-300">
            {String(error)}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-gray-800">
            <table className="w-full text-sm">
              <thead className="border-b border-gray-800 bg-gray-900">
                <tr>
                  {[
                    { label: "Ticker", tip: "Click ticker to open full 2Y charts & investment thesis" },
                    { label: "Signal", tip: "Primary classification: Value Dislocation > Accumulate > Trim Candidate > Hold. Click ? for exact rules." },
                    { label: "Scores", tip: "Buy (0–100) vs Trim (0–100) composite scores. Click ? for exact point breakdown." },
                    { label: "Historic Valuation", tip: "Blended P/E & P/S percentile vs the stock's own history (0th = cheapest, 50th = median, 100th = richest)." },
                    { label: "Financials (YoY)", tip: "TTM Revenue & Net Income YoY growth + discount/premium vs your last 5 BUY fills." },
                    { label: "Price / Drawdown / RSI", tip: "Live price, % below 52-week high (52W DD), and 14-day Wilder RSI (≤35 oversold, ≥70 overbought)." },
                    { label: "Position", tip: "Consolidated portfolio weight %, total value, and unrealized P&L % across selected accounts." },
                    { label: "Key Drivers", tip: "Exact factors that contributed to this ticker's Buy or Trim score." },
                    { label: "Trade", tip: "Open pre-filled Equity Order Ticket for this ticker." },
                  ].map((h) => (
                    <th
                      key={h.label}
                      title={h.tip}
                      className="whitespace-nowrap px-3 py-2.5 text-left text-xs font-medium text-gray-400"
                    >
                      <span className="inline-flex items-center gap-1">
                        {h.label}
                        {["Signal", "Scores", "Historic Valuation", "Financials (YoY)", "Price / Drawdown / RSI"].includes(h.label) && (
                          <button
                            type="button"
                            onClick={() => setShowGuide(true)}
                            title={h.tip}
                            className="inline-flex h-3.5 w-3.5 items-center justify-center rounded-full border border-gray-700 text-[9px] text-gray-500 hover:border-indigo-500 hover:text-indigo-300"
                          >
                            ?
                          </button>
                        )}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-800">
                {visibleItems.map((it) => {
                  const rsiColor =
                    it.rsi == null
                      ? "text-gray-500"
                      : it.rsi <= 35
                        ? "text-emerald-400 font-semibold"
                        : it.rsi >= 70
                          ? "text-rose-400 font-semibold"
                          : it.rsi >= 65
                            ? "text-amber-400"
                            : "text-gray-300";

                  return (
                    <tr key={it.ticker} className="hover:bg-gray-900/50 align-top">
                      {/* Ticker */}
                      <td className="px-3 py-3">
                        <Link
                          href={`/analysis/${it.ticker}`}
                          className="font-semibold text-white hover:text-indigo-400 transition-colors"
                        >
                          {it.ticker}
                        </Link>
                        <div className="max-w-[140px] truncate text-xs text-gray-400">
                          {it.description}
                        </div>
                        <div className="mt-0.5 text-[10px] text-gray-500">
                          {it.accounts.join(" · ")}
                        </div>
                      </td>

                      {/* Signal */}
                      <td className="px-3 py-3">
                        <SignalBadge signal={it.signal} />
                      </td>

                      {/* Scores */}
                      <td className="px-3 py-3">
                        <ScoreMeters acc={it.accumulate_score} trim={it.trim_score} />
                      </td>

                      {/* Historic Valuation */}
                      <td className="px-3 py-3">
                        <ValuationBar item={it} />
                      </td>

                      {/* Financials */}
                      <td className="px-3 py-3 whitespace-nowrap text-xs space-y-1 tabular-nums">
                        <div>
                          <span className="text-gray-500">Rev: </span>
                          {it.revenue_growth_pct != null ? (
                            <span
                              className={
                                it.revenue_growth_pct >= 0
                                  ? "text-emerald-400 font-medium"
                                  : "text-rose-400 font-medium"
                              }
                            >
                              {pct(it.revenue_growth_pct)}
                            </span>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </div>
                        <div>
                          <span className="text-gray-500">NI: </span>
                          {it.ni_growth_pct != null ? (
                            <span
                              className={
                                it.ni_growth_pct >= 0
                                  ? "text-emerald-400 font-medium"
                                  : "text-rose-400 font-medium"
                              }
                            >
                              {pct(it.ni_growth_pct)}
                            </span>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </div>
                        {it.vs_recent_buy_pct != null && (
                          <div className="text-[10px] text-gray-400">
                            vs Buys:{" "}
                            <span
                              className={
                                it.vs_recent_buy_pct <= 0
                                  ? "text-emerald-300"
                                  : "text-amber-300"
                              }
                            >
                              {pct(it.vs_recent_buy_pct, 0)}
                            </span>
                          </div>
                        )}
                      </td>

                      {/* Price / Drawdown / RSI */}
                      <td className="px-3 py-3 whitespace-nowrap text-xs space-y-1 tabular-nums">
                        <div className="font-medium text-white">{usd(it.price)}</div>
                        <div>
                          <span className="text-gray-500">52W DD: </span>
                          {it.drawdown_pct != null ? (
                            <span
                              className={
                                it.drawdown_pct <= -20
                                  ? "text-emerald-400"
                                  : it.drawdown_pct >= -6
                                    ? "text-rose-400"
                                    : "text-gray-300"
                              }
                            >
                              {it.drawdown_pct.toFixed(1)}%
                            </span>
                          ) : (
                            "—"
                          )}
                        </div>
                        <div>
                          <span className="text-gray-500">RSI: </span>
                          <span className={rsiColor}>
                            {it.rsi != null ? it.rsi.toFixed(1) : "—"}
                          </span>
                        </div>
                      </td>

                      {/* Position */}
                      <td className="px-3 py-3 whitespace-nowrap text-xs space-y-1 tabular-nums">
                        <div className="font-medium text-gray-100">
                          {it.portfolio_weight_pct.toFixed(1)}%{" "}
                          <span className="text-gray-500 font-normal">wt</span>
                        </div>
                        <div className="text-gray-400">
                          {hide ? HIDDEN : usd(it.market_value, 0)}
                        </div>
                        <div
                          className={
                            it.unrealized_pnl >= 0
                              ? "text-emerald-400"
                              : "text-rose-400"
                          }
                        >
                          {hide ? HIDDEN : pct(it.unrealized_pnl_pct)}
                        </div>
                      </td>

                      {/* Key Drivers */}
                      <td className="px-3 py-3">
                        <div className="flex flex-wrap gap-1 max-w-[260px]">
                          {it.reasons.length > 0 ? (
                            it.reasons.map((r, idx) => (
                              <span
                                key={idx}
                                className="rounded bg-gray-800/90 px-1.5 py-0.5 text-[10px] text-gray-300"
                              >
                                {r}
                              </span>
                            ))
                          ) : (
                            <span className="text-xs text-gray-600">—</span>
                          )}
                        </div>
                      </td>

                      {/* Trade Actions */}
                      <td className="px-3 py-3 whitespace-nowrap">
                        <div className="flex items-center gap-1">
                          <button
                            onClick={() =>
                              openTrade({
                                accountId: it.primary_account_id,
                                symbol: it.ticker,
                                side: "BUY",
                                heldUnits: it.units,
                                currentPrice: it.price,
                              })
                            }
                            className="rounded border border-emerald-800/70 bg-emerald-950/50 px-2 py-1 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-900/60"
                          >
                            Buy
                          </button>
                          <button
                            onClick={() =>
                              openTrade({
                                accountId: it.primary_account_id,
                                symbol: it.ticker,
                                side: "SELL",
                                heldUnits: it.units,
                                currentPrice: it.price,
                              })
                            }
                            className="rounded border border-rose-800/70 bg-rose-950/50 px-2 py-1 text-[11px] font-semibold text-rose-300 hover:bg-rose-900/60"
                          >
                            Trim
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {visibleItems.length === 0 && (
                  <tr>
                    <td colSpan={9} className="py-12 text-center text-sm text-gray-500">
                      No holdings match the selected signal filter.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </main>

      <TradeModal
        open={tradeOpen}
        onClose={() => setTradeOpen(false)}
        accounts={accounts}
        preset={tradePreset}
      />

      <SignalsGuideModal
        open={showGuide}
        onClose={() => setShowGuide(false)}
        lookbackDays={lookbackDays}
      />
    </div>
  );
}

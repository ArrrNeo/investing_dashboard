"use client";

import { useState, useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { IS_DEMO, isAuthenticated } from "@/lib/demo";
import { Nav } from "@/components/Nav";
import { AccountSelector } from "@/components/AccountSelector";
import { PortfolioTable } from "@/components/PortfolioTable";
import { NetWorthChart } from "@/components/Charts";
import { TradeModal, type TradePreset } from "@/components/TradeModal";
import { normalizeBrokerLabel } from "@/components/BrokerBadge";

function isMarketOpen(): boolean {
  const now = new Date();
  const et = new Date(now.toLocaleString("en-US", { timeZone: "America/New_York" }));
  const day = et.getDay();
  if (day === 0 || day === 6) return false;
  const mins = et.getHours() * 60 + et.getMinutes();
  return mins >= 9 * 60 + 30 && mins < 16 * 60;
}

const MARKET_INTERVAL = 5  * 60 * 1000;
const CLOSED_INTERVAL = 60 * 60 * 1000;

// How stale is too stale before showing the amber banner
const STALE_THRESHOLD_OPEN   = 6 * 60 * 1000;   // 6 min during market hours
const STALE_THRESHOLD_CLOSED = 65 * 60 * 1000;   // 65 min outside hours

export default function DashboardPage() {
  const router = useRouter();
  const [selectedId, setSelectedId] = useState<string>(
    () => (typeof window !== "undefined" && localStorage.getItem("selected_account")) || "ALL"
  );
  const [brokerFilter, setBrokerFilter] = useState<string>("ALL");
  const [tradeOpen, setTradeOpen] = useState(false);
  const [tradePreset, setTradePreset] = useState<TradePreset | null>(null);
  const [marketOpen, setMarketOpen] = useState(isMarketOpen);

  function openTrade(preset?: TradePreset) {
    setTradePreset(preset ?? null);
    setTradeOpen(true);
  }

  useEffect(() => {
    if (!isAuthenticated()) { router.push("/login"); return; }
    const id = setInterval(() => setMarketOpen(isMarketOpen()), 60_000);
    return () => clearInterval(id);
  }, [router]);

  const refetchInterval = marketOpen ? MARKET_INTERVAL : CLOSED_INTERVAL;

  const { data: accounts = [], isLoading: accountsLoading } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => api.accounts.list(),
    refetchInterval,
  });

  // If the previously selected account was hidden in Settings, fall back to ALL
  useEffect(() => {
    if (
      !accountsLoading &&
      selectedId !== "ALL" &&
      accounts.length > 0 &&
      !accounts.some((a) => a.id === selectedId)
    ) {
      localStorage.setItem("selected_account", "ALL");
      setSelectedId("ALL");
    }
  }, [accounts, accountsLoading, selectedId]);

  const { data: portfolio, isLoading: portfolioLoading, error, refetch } = useQuery({
    queryKey: ["portfolio", selectedId],
    queryFn: () => selectedId === "ALL" ? api.portfolio.all() : api.portfolio.get(selectedId),
    enabled: isAuthenticated(),
    refetchInterval,
    staleTime: 4 * 60 * 1000,
  });

  const { data: groups = [] } = useQuery({
    queryKey: ["groups"],
    queryFn: api.groups.list,
    staleTime: 5 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
  });

  const [tradeN] = useState<number>(() =>
    typeof window !== "undefined" ? parseInt(localStorage.getItem("trade_history_n") || "5", 10) : 5
  );

  const { data: tradeStats } = useQuery({
    queryKey: ["trade-stats", tradeN],
    queryFn: () => api.orders.tradeStats(tradeN),
    staleTime: 60 * 60 * 1000,
    gcTime: 2 * 60 * 60 * 1000,
  });

  const { data: netWorth = [] } = useQuery({
    queryKey: ["net-worth"],
    queryFn: () => api.historical.netWorth(365),
    staleTime: 60 * 60 * 1000,
  });

  const isLoading = accountsLoading || portfolioLoading;

  // Staleness banner — based on last_updated from the backend (worker fetch time)
  const dataAsOf = portfolio?.last_updated ? new Date(portfolio.last_updated) : null;
  const stalenessMs = dataAsOf ? Date.now() - dataAsOf.getTime() : 0;
  const staleThreshold = marketOpen ? STALE_THRESHOLD_OPEN : STALE_THRESHOLD_CLOSED;
  const isStale = !!dataAsOf && stalenessMs > staleThreshold;

  function formatAge(ms: number): string {
    const mins = Math.floor(ms / 60_000);
    if (mins < 1) return "just now";
    if (mins === 1) return "1 min ago";
    if (mins < 60) return `${mins} min ago`;
    const hrs = Math.floor(mins / 60);
    return hrs === 1 ? "1 hr ago" : `${hrs} hrs ago`;
  }

  // Enrichment pending — worker is still populating market data for some tickers
  const enrichPending = portfolio
    ? [...new Set(portfolio.positions
        .filter(p => p.rsi == null && p.asset_type !== "option" && p.asset_type !== "crypto" && p.asset_type !== "cash")
        .map(p => p.ticker))]
    : [];
  const needsEnrich = enrichPending.length > 0;

  const [dots, setDots] = useState(".");
  useEffect(() => {
    if (!needsEnrich) return;
    const id = setInterval(() => setDots(d => d.length >= 3 ? "." : d + "."), 500);
    return () => clearInterval(id);
  }, [needsEnrich]);

  // Poll every 15s while enrichment is pending (worker populates DB, we re-read)
  const refetchRef = useRef(refetch);
  useEffect(() => { refetchRef.current = refetch; });
  useEffect(() => {
    if (!needsEnrich) return;
    const id = setInterval(() => refetchRef.current(), 15_000);
    return () => clearInterval(id);
  }, [needsEnrich]);

  const navRight = (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${marketOpen ? "bg-emerald-900/60 text-emerald-300" : "bg-gray-800 text-gray-400"}`}>
      {marketOpen ? "Market Open" : "Market Closed"}
    </span>
  );

  const visiblePositions = portfolio
    ? brokerFilter === "ALL" || selectedId !== "ALL"
      ? portfolio.positions
      : portfolio.positions.filter(
          (p) => normalizeBrokerLabel(p.broker_name) === brokerFilter
        )
    : [];

  return (
    <div className="min-h-screen">
      <Nav right={navRight} onNewTrade={() => openTrade()} />

      <main className="w-full space-y-4 px-6 py-6">

        {/* Staleness banner */}
        {isStale && (
          <div className="flex items-center gap-2 rounded-lg border border-amber-800 bg-amber-900/20 px-4 py-2 text-sm text-amber-300">
            <svg className="h-3.5 w-3.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
            </svg>
            <span>Data as of {formatAge(stalenessMs)} — background worker refreshing</span>
          </div>
        )}

        {/* Status line */}
        {dataAsOf && !isStale && (
          <p className="text-xs text-gray-500">
            {IS_DEMO
              ? "Synthetic demo dataset · multi-broker showcase (Robinhood + Schwab)"
              : `Data as of ${formatAge(stalenessMs)} · worker refreshes every ${marketOpen ? "5m" : "60m"}`}
          </p>
        )}

        {accountsLoading ? (
          <div className="text-sm text-gray-400">Loading accounts…</div>
        ) : (
          <AccountSelector
            accounts={accounts}
            selectedId={selectedId}
            brokerFilter={brokerFilter}
            onBrokerFilterChange={setBrokerFilter}
            onChange={(id) => {
              localStorage.setItem("selected_account", id);
              setSelectedId(id);
            }}
          />
        )}

        {/* Net worth chart */}
        {netWorth.length > 0 && (
          <div className="rounded-xl border border-gray-800 bg-gray-900 p-4">
            <h2 className="mb-4 text-sm font-medium text-gray-300">
              Portfolio Net Worth
              <span className="ml-2 text-xs text-gray-500">daily snapshots · last {netWorth.length} trading days</span>
            </h2>
            <NetWorthChart data={netWorth} />
          </div>
        )}

        {isLoading ? (
          <div className="flex items-center justify-center py-20 text-gray-400">
            <svg className="mr-2 h-5 w-5 animate-spin" viewBox="0 0 24 24" fill="none">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/>
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"/>
            </svg>
            Loading positions…
          </div>
        ) : error ? (
          <div className="rounded-lg border border-red-800 bg-red-900/20 p-4 text-red-400">{String(error)}</div>
        ) : portfolio ? (
          <>
            {needsEnrich && (
              <div className="flex items-center gap-2 rounded-lg border border-indigo-900 bg-indigo-900/20 px-4 py-2 text-sm text-indigo-300">
                <svg className="h-3.5 w-3.5 animate-spin shrink-0" viewBox="0 0 24 24" fill="none">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/>
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"/>
                </svg>
                <span>Fetching market data for {enrichPending.length} ticker{enrichPending.length !== 1 ? "s" : ""}{dots} RSI &amp; 52-wk will auto-update when ready.</span>
              </div>
            )}
            <PortfolioTable
              positions={visiblePositions}
              showAccount={selectedId === "ALL"}
              groups={groups}
              tradeStats={tradeStats?.stats}
              tradeN={tradeN}
              onTrade={(preset) => openTrade(preset)}
            />
          </>
        ) : null}
      </main>

      <TradeModal
        open={tradeOpen}
        onClose={() => setTradeOpen(false)}
        accounts={accounts}
        preset={tradePreset}
      />
    </div>
  );
}

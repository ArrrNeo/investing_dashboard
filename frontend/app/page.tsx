"use client";

import { useState, useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { Nav } from "@/components/Nav";
import { AccountSelector } from "@/components/AccountSelector";
import { PortfolioTable } from "@/components/PortfolioTable";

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

export default function DashboardPage() {
  const router = useRouter();
  const [selectedId, setSelectedId]   = useState<string>(
    () => (typeof window !== "undefined" && localStorage.getItem("selected_account")) || "ALL"
  );
  const [marketOpen, setMarketOpen]   = useState(isMarketOpen);

  useEffect(() => {
    if (!localStorage.getItem("token")) { router.push("/login"); return; }
    const id = setInterval(() => setMarketOpen(isMarketOpen()), 60_000);
    return () => clearInterval(id);
  }, [router]);

  const refetchInterval = marketOpen ? MARKET_INTERVAL : CLOSED_INTERVAL;

  const { data: accounts = [], isLoading: accountsLoading } = useQuery({
    queryKey: ["accounts"],
    queryFn: api.accounts.list,
    refetchInterval,
  });

  const forceRef = useRef(false);

  const { data: portfolio, isLoading: portfolioLoading, error, dataUpdatedAt, refetch } = useQuery({
    queryKey: ["portfolio", selectedId],
    queryFn: () => {
      const force = forceRef.current;
      forceRef.current = false;
      return selectedId === "ALL" ? api.portfolio.all(force) : api.portfolio.get(selectedId, force);
    },
    enabled: typeof window !== "undefined" && !!localStorage.getItem("token"),
    refetchInterval,
    staleTime: 4 * 60 * 1000,
  });

  function forceRefresh() {
    forceRef.current = true;
    refetch();
  }

  // Groups are global (not account-scoped)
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
    staleTime: 60 * 60 * 1000,  // orders are historical — cache 1h in React Query
    gcTime: 2 * 60 * 60 * 1000,
  });

  const isLoading  = accountsLoading || portfolioLoading;
  const updatedAt  = dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString() : null;
  const enrichPending = portfolio
    ? [...new Set(portfolio.positions
        .filter(p => p.rsi == null && p.asset_type !== "option" && p.asset_type !== "crypto" && p.asset_type !== "cash")
        .map(p => p.ticker))]
    : [];
  const needsEnrich = enrichPending.length > 0;

  // Animated dots for enrichment indicator
  const [dots, setDots] = useState(".");
  useEffect(() => {
    if (!needsEnrich) return;
    const id = setInterval(() => setDots(d => d.length >= 3 ? "." : d + "."), 500);
    return () => clearInterval(id);
  }, [needsEnrich]);

  // Auto-refetch every 15s while enrichment is pending.
  // IMPORTANT: refetch must NOT be in deps — it changes on every render and
  // would cause infinite interval recreation. Store it in a ref instead.
  const refetchRef = useRef(refetch);
  useEffect(() => { refetchRef.current = refetch; });
  useEffect(() => {
    if (!needsEnrich) return;
    const id = setInterval(() => refetchRef.current(), 15_000);
    return () => clearInterval(id);
  }, [needsEnrich]); // only re-run when enrichment state changes

  const navRight = (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${marketOpen ? "bg-emerald-900/60 text-emerald-300" : "bg-gray-800 text-gray-400"}`}>
      {marketOpen ? "Market Open" : "Market Closed"}
    </span>
  );

  return (
    <div className="min-h-screen">
      <Nav right={navRight} />

      <main className="mx-auto max-w-[1600px] space-y-4 px-4 py-6">
        {updatedAt && (
          <div className="flex items-center gap-3">
            <p className="text-xs text-gray-500">
              Updated {updatedAt} · auto-refresh every {marketOpen ? "5m" : "60m"} · cached {marketOpen ? "5m" : "60m"}
            </p>
            <button
              onClick={forceRefresh}
              disabled={portfolioLoading}
              className="rounded border border-gray-700 bg-gray-800 px-2 py-0.5 text-xs text-gray-400 hover:bg-gray-700 disabled:opacity-40"
            >
              ↺ Refresh now
            </button>
          </div>
        )}

        {accountsLoading ? (
          <div className="text-sm text-gray-400">Loading accounts…</div>
        ) : (
          <AccountSelector accounts={accounts} selectedId={selectedId} onChange={id => {
            localStorage.setItem("selected_account", id);
            setSelectedId(id);
          }} />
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
              positions={portfolio.positions}
              showAccount={selectedId === "ALL"}
              groups={groups}
              tradeStats={tradeStats?.stats}
              tradeN={tradeN}
            />
          </>
        ) : null}
      </main>
    </div>
  );
}

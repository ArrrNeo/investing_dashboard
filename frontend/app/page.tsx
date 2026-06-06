"use client";

import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { AccountSelector } from "@/components/AccountSelector";
import { PortfolioTable } from "@/components/PortfolioTable";

// ── Market hours (approximate ET, good enough for a personal app) ────────────
function isMarketOpen(): boolean {
  const now = new Date();
  const et = new Date(now.toLocaleString("en-US", { timeZone: "America/New_York" }));
  const day = et.getDay();
  if (day === 0 || day === 6) return false;
  const mins = et.getHours() * 60 + et.getMinutes();
  return mins >= 9 * 60 + 30 && mins < 16 * 60;
}

const MARKET_INTERVAL  = 5 * 60 * 1000;   // 5 min during market hours
const CLOSED_INTERVAL  = 60 * 60 * 1000;  // 60 min when closed

export default function DashboardPage() {
  const router = useRouter();
  const [selectedId, setSelectedId] = useState<string>("ALL");
  const [marketOpen, setMarketOpen] = useState(isMarketOpen);

  // Re-check market status every minute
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

  const { data: portfolio, isLoading: portfolioLoading, error, dataUpdatedAt } = useQuery({
    queryKey: ["portfolio", selectedId],
    queryFn: () => selectedId === "ALL" ? api.portfolio.all() : api.portfolio.get(selectedId),
    enabled: accounts.length > 0,
    refetchInterval,
  });

  function handleLogout() {
    localStorage.removeItem("token");
    router.push("/login");
  }

  const isLoading = accountsLoading || portfolioLoading;
  const updatedAt = dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString() : null;

  return (
    <div className="min-h-screen">
      {/* Nav */}
      <header className="border-b border-gray-800 bg-gray-900">
        <div className="mx-auto flex max-w-[1600px] items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3">
            <span className="text-lg font-semibold">Portfolio Tracker</span>
            <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${marketOpen ? "bg-emerald-900/60 text-emerald-300" : "bg-gray-800 text-gray-400"}`}>
              {marketOpen ? "Market Open" : "Market Closed"}
            </span>
          </div>
          <div className="flex items-center gap-4">
            {updatedAt && (
              <span className="text-xs text-gray-500">
                Updated {updatedAt} · refreshes every {marketOpen ? "5m" : "60m"}
              </span>
            )}
            <button
              onClick={handleLogout}
              className="rounded-lg px-3 py-1.5 text-sm text-gray-400 hover:bg-gray-800 hover:text-gray-200 transition-colors"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1600px] space-y-4 px-4 py-6">
        {/* Account selector */}
        {accountsLoading ? (
          <div className="text-sm text-gray-400">Loading accounts…</div>
        ) : (
          <AccountSelector accounts={accounts} selectedId={selectedId} onChange={setSelectedId} />
        )}

        {/* Portfolio table */}
        {isLoading ? (
          <div className="flex items-center justify-center py-20 text-gray-400">
            <svg className="mr-2 h-5 w-5 animate-spin" viewBox="0 0 24 24" fill="none">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z" />
            </svg>
            Loading positions…
          </div>
        ) : error ? (
          <div className="rounded-lg border border-red-800 bg-red-900/20 p-4 text-red-400">
            {String(error)}
          </div>
        ) : portfolio ? (
          <>
            {portfolio.positions.some(p => p.rsi == null && p.asset_type !== "option") && (
              <div className="rounded-lg border border-indigo-900 bg-indigo-900/20 px-4 py-2 text-sm text-indigo-300">
                Enrichment data loading in the background — RSI, 52-wk, and sector will appear on the next refresh.
              </div>
            )}
            <PortfolioTable positions={portfolio.positions} showAccount={selectedId === "ALL"} />
          </>
        ) : null}
      </main>
    </div>
  );
}

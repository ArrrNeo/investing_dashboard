"use client";

import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { AccountSelector } from "@/components/AccountSelector";
import { PortfolioTable } from "@/components/PortfolioTable";

export default function DashboardPage() {
  const router = useRouter();
  const [selectedId, setSelectedId] = useState<string>("ALL");

  // Redirect to login if not authenticated
  useEffect(() => {
    if (!localStorage.getItem("token")) router.push("/login");
  }, [router]);

  const { data: accounts = [], isLoading: accountsLoading } = useQuery({
    queryKey: ["accounts"],
    queryFn: api.accounts.list,
  });

  const { data: portfolio, isLoading: portfolioLoading, error } = useQuery({
    queryKey: ["portfolio", selectedId],
    queryFn: () =>
      selectedId === "ALL" ? api.portfolio.all() : api.portfolio.get(selectedId),
    enabled: accounts.length > 0,
  });

  function handleLogout() {
    localStorage.removeItem("token");
    router.push("/login");
  }

  const isLoading = accountsLoading || portfolioLoading;

  return (
    <div className="min-h-screen">
      {/* Nav */}
      <header className="border-b border-gray-800 bg-gray-900">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3">
            <span className="text-lg font-semibold">Portfolio Tracker</span>
            {portfolio && (
              <span className="text-sm text-gray-400">
                Updated {new Date(portfolio.last_updated).toLocaleTimeString()}
              </span>
            )}
          </div>
          <button
            onClick={handleLogout}
            className="rounded-lg px-3 py-1.5 text-sm text-gray-400 hover:bg-gray-800 hover:text-gray-200 transition-colors"
          >
            Sign out
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-4 px-4 py-6">
        {/* Account selector */}
        {accountsLoading ? (
          <div className="text-sm text-gray-400">Loading accounts…</div>
        ) : (
          <AccountSelector
            accounts={accounts}
            selectedId={selectedId}
            onChange={setSelectedId}
          />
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
            Error loading portfolio: {String(error)}
          </div>
        ) : portfolio ? (
          <PortfolioTable positions={portfolio.positions} showAccount={selectedId === "ALL"} />
        ) : null}
      </main>
    </div>
  );
}

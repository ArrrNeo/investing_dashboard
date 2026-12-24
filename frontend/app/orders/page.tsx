"use client";

import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Nav } from "@/components/Nav";
import { api } from "@/lib/api";
import { isAuthenticated } from "@/lib/demo";
import type { Order, Account } from "@/lib/types";

function usd(n: number | null | undefined) {
  if (n == null) return "—";
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(n);
}

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    EXECUTED:           "bg-emerald-900/60 text-emerald-300",
    PARTIALLY_EXECUTED: "bg-amber-900/60 text-amber-300",
    CANCELED:           "bg-gray-800 text-gray-400",
    CANCEL_PENDING:     "bg-gray-800 text-gray-400",
    PENDING:            "bg-blue-900/60 text-blue-300",
    REJECTED:           "bg-red-900/60 text-red-400",
    EXPIRED:            "bg-gray-800 text-gray-500",
  };
  return (
    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${map[status] ?? "bg-gray-800 text-gray-400"}`}>
      {status.replace(/_/g, " ")}
    </span>
  );
}

function ActionBadge({ action }: { action: string }) {
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-semibold ${action === "BUY" ? "bg-emerald-900/60 text-emerald-300" : "bg-red-900/60 text-red-400"}`}>
      {action}
    </span>
  );
}

export default function OrdersPage() {
  const router = useRouter();
  const [selectedAccount, setSelectedAccount] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [actionFilter, setActionFilter] = useState("ALL");
  const [search, setSearch] = useState("");

  useEffect(() => {
    if (!isAuthenticated()) router.push("/login");
  }, [router]);

  const { data: accounts = [] } = useQuery({ queryKey: ["accounts"], queryFn: () => api.accounts.list() });

  const { data: orders = [], isLoading } = useQuery({
    queryKey: ["orders", selectedAccount],
    queryFn: () => selectedAccount === "ALL" ? api.orders.all() : api.orders.forAccount(selectedAccount),
    enabled: true,
    staleTime: 5 * 60_000,
  });

  const filtered = orders.filter(o => {
    if (statusFilter !== "ALL" && o.status !== statusFilter) return false;
    if (actionFilter !== "ALL" && o.action !== actionFilter) return false;
    if (search) {
      const q = search.toLowerCase();
      if (!o.ticker.toLowerCase().includes(q) && !o.description.toLowerCase().includes(q)) return false;
    }
    return true;
  });

  const totalValue = filtered
    .filter(o => o.status === "EXECUTED")
    .reduce((s, o) => s + (o.total_value ?? 0), 0);

  const statuses = ["ALL", ...Array.from(new Set(orders.map(o => o.status))).sort()];

  return (
    <div className="min-h-screen">
      <Nav />
      <main className="w-full space-y-4 px-6 py-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-semibold">Order History</h1>
          <div className="flex flex-wrap items-center gap-2">
            {/* Account filter */}
            <select
              value={selectedAccount}
              onChange={e => setSelectedAccount(e.target.value)}
              className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
            >
              <option value="ALL">All Accounts</option>
              {accounts.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>

            {/* Status filter */}
            <select
              value={statusFilter}
              onChange={e => setStatusFilter(e.target.value)}
              className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
            >
              {statuses.map(s => <option key={s} value={s}>{s === "ALL" ? "All Statuses" : s.replace(/_/g, " ")}</option>)}
            </select>

            {/* Action filter */}
            <select
              value={actionFilter}
              onChange={e => setActionFilter(e.target.value)}
              className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
            >
              <option value="ALL">Buy &amp; Sell</option>
              <option value="BUY">Buy only</option>
              <option value="SELL">Sell only</option>
            </select>

            <input
              type="text" placeholder="Search ticker…" value={search}
              onChange={e => setSearch(e.target.value)}
              className="w-36 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
            />
          </div>
        </div>

        {/* Stats */}
        <div className="flex flex-wrap gap-6 rounded-lg border border-gray-800 bg-gray-900 px-4 py-3">
          <div><div className="text-xs text-gray-400">Showing</div><div className="text-lg font-semibold">{filtered.length}</div></div>
          <div><div className="text-xs text-gray-400">Executed Value</div><div className="text-lg font-semibold">{usd(totalValue)}</div></div>
        </div>

        {/* Table */}
        {isLoading ? (
          <div className="flex items-center justify-center py-20 text-gray-400">
            <svg className="mr-2 h-5 w-5 animate-spin" viewBox="0 0 24 24" fill="none">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/>
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"/>
            </svg>
            Loading orders…
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-gray-800">
            <table className="w-full text-sm">
              <thead className="border-b border-gray-800 bg-gray-900">
                <tr>
                  {["Date", "Ticker", "Account", "Action", "Type", "Qty", "Price", "Total", "Status"].map(h => (
                    <th key={h} className="whitespace-nowrap px-3 py-2 text-left text-xs font-medium text-gray-400">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-800">
                {filtered.map(order => (
                  <tr key={order.id} className="hover:bg-gray-900/50">
                    <td className="px-3 py-2 text-xs text-gray-400 whitespace-nowrap">
                      {order.time_executed
                        ? new Date(order.time_executed).toLocaleDateString()
                        : order.time_placed
                          ? new Date(order.time_placed).toLocaleDateString()
                          : "—"}
                    </td>
                    <td className="px-3 py-2">
                      <div className="font-medium">{order.ticker}</div>
                      {order.asset_type === "option" && (
                        <div className="text-xs text-gray-500">
                          {order.option_type} ${order.strike_price} {order.expiry_date?.slice(0, 10)}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2 text-xs text-gray-400">{order.account_name}</td>
                    <td className="px-3 py-2"><ActionBadge action={order.action} /></td>
                    <td className="px-3 py-2 text-xs text-gray-400">{order.order_type}</td>
                    <td className="px-3 py-2 tabular-nums">{order.filled_quantity}</td>
                    <td className="px-3 py-2 tabular-nums">{usd(order.execution_price)}</td>
                    <td className="px-3 py-2 tabular-nums font-medium">{usd(order.total_value)}</td>
                    <td className="px-3 py-2"><StatusBadge status={order.status} /></td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr><td colSpan={9} className="py-10 text-center text-gray-500">No orders found</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}

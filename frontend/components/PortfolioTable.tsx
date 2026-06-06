"use client";

import { useState } from "react";
import type { Position } from "@/lib/types";

interface Props {
  positions: Position[];
  showAccount?: boolean;
}

type SortKey = keyof Position;
type SortDir = "asc" | "desc";

function fmtUsd(n: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(n);
}

function fmtPct(n: number) {
  return `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
}

function fmtUnits(n: number) {
  return n % 1 === 0 ? n.toString() : n.toFixed(4);
}

function PnlCell({ value, pct }: { value: number; pct: number }) {
  const pos = value >= 0;
  return (
    <div className={pos ? "text-emerald-400" : "text-red-400"}>
      <div>{fmtUsd(value)}</div>
      <div className="text-xs opacity-75">{fmtPct(pct)}</div>
    </div>
  );
}

function TypeBadge({ type }: { type: string }) {
  const colors: Record<string, string> = {
    stock: "bg-blue-900 text-blue-300",
    etf: "bg-purple-900 text-purple-300",
    option: "bg-amber-900 text-amber-300",
    crypto: "bg-orange-900 text-orange-300",
    adr: "bg-teal-900 text-teal-300",
    other: "bg-gray-800 text-gray-400",
  };
  return (
    <span className={`rounded px-1.5 py-0.5 text-xs font-medium uppercase ${colors[type] ?? colors.other}`}>
      {type}
    </span>
  );
}

export function PortfolioTable({ positions, showAccount = false }: Props) {
  const [sortKey, setSortKey] = useState<SortKey>("market_value");
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [filter, setFilter] = useState("");

  function handleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("desc");
    }
  }

  const filtered = positions.filter((p) => {
    if (!filter) return true;
    const q = filter.toLowerCase();
    return p.ticker.toLowerCase().includes(q) || p.description.toLowerCase().includes(q);
  });

  const sorted = [...filtered].sort((a, b) => {
    const av = a[sortKey] ?? 0;
    const bv = b[sortKey] ?? 0;
    const cmp = av < bv ? -1 : av > bv ? 1 : 0;
    return sortDir === "asc" ? cmp : -cmp;
  });

  const totalValue = positions.reduce((s, p) => s + p.market_value, 0);
  const totalPnl = positions.reduce((s, p) => s + p.unrealized_pnl, 0);

  function Th({ label, k }: { label: string; k: SortKey }) {
    const active = sortKey === k;
    return (
      <th
        className="cursor-pointer select-none whitespace-nowrap px-3 py-2 text-left text-xs font-medium text-gray-400 hover:text-gray-200"
        onClick={() => handleSort(k)}
      >
        {label}
        {active && <span className="ml-1">{sortDir === "asc" ? "↑" : "↓"}</span>}
      </th>
    );
  }

  return (
    <div className="space-y-3">
      {/* Summary bar */}
      <div className="flex flex-wrap gap-6 rounded-lg border border-gray-800 bg-gray-900 px-4 py-3">
        <div>
          <div className="text-xs text-gray-400">Positions</div>
          <div className="text-lg font-semibold">{positions.length}</div>
        </div>
        <div>
          <div className="text-xs text-gray-400">Market Value</div>
          <div className="text-lg font-semibold">{fmtUsd(totalValue)}</div>
        </div>
        <div>
          <div className="text-xs text-gray-400">Unrealized P&amp;L</div>
          <div className={`text-lg font-semibold ${totalPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>
            {fmtUsd(totalPnl)}
          </div>
        </div>
      </div>

      {/* Filter */}
      <input
        type="text"
        placeholder="Filter by ticker or name…"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        className="w-full max-w-xs rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
      />

      {/* Table */}
      <div className="overflow-x-auto rounded-lg border border-gray-800">
        <table className="w-full text-sm">
          <thead className="border-b border-gray-800 bg-gray-900">
            <tr>
              <Th label="Ticker" k="ticker" />
              <Th label="Type" k="asset_type" />
              {showAccount && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Account</th>}
              <Th label="Units" k="units" />
              <Th label="Price" k="price" />
              <Th label="Avg Cost" k="average_purchase_price" />
              <Th label="Market Value" k="market_value" />
              <Th label="Unrealized P&L" k="unrealized_pnl" />
              <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-800">
            {sorted.map((pos, i) => (
              <tr key={`${pos.ticker}-${pos.account_id}-${i}`} className="hover:bg-gray-900/50">
                <td className="px-3 py-2">
                  <div className="font-medium">{pos.ticker}</div>
                  <div className="max-w-[180px] truncate text-xs text-gray-400">{pos.description}</div>
                </td>
                <td className="px-3 py-2">
                  <TypeBadge type={pos.asset_type} />
                </td>
                {showAccount && (
                  <td className="px-3 py-2 text-xs text-gray-400">{pos.account_name}</td>
                )}
                <td className="px-3 py-2 tabular-nums">{fmtUnits(pos.units)}</td>
                <td className="px-3 py-2 tabular-nums">{fmtUsd(pos.price)}</td>
                <td className="px-3 py-2 tabular-nums">
                  {pos.average_purchase_price ? fmtUsd(pos.average_purchase_price) : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums font-medium">{fmtUsd(pos.market_value)}</td>
                <td className="px-3 py-2 tabular-nums">
                  {pos.average_purchase_price ? (
                    <PnlCell value={pos.unrealized_pnl} pct={pos.unrealized_pnl_pct} />
                  ) : (
                    <span className="text-gray-500">—</span>
                  )}
                </td>
                <td className="px-3 py-2 text-xs text-gray-400">
                  {pos.asset_type === "option" && (
                    <div>
                      <span className={pos.option_type === "CALL" ? "text-emerald-400" : "text-red-400"}>
                        {pos.option_type}
                      </span>
                      {" "}${pos.strike_price} exp {pos.expiry_date?.slice(0, 10)}
                      {pos.days_to_expiry != null && (
                        <span className="ml-1 text-gray-500">({pos.days_to_expiry}d)</span>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            ))}
            {sorted.length === 0 && (
              <tr>
                <td colSpan={9} className="px-3 py-8 text-center text-gray-500">
                  No positions found
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

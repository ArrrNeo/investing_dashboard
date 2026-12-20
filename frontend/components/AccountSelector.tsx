"use client";

import type { Account } from "@/lib/types";
import { useHideAmounts, HIDDEN } from "@/lib/hideAmounts";
import { BrokerBadge, normalizeBrokerLabel } from "./BrokerBadge";

interface Props {
  accounts: Account[];
  selectedId: string;
  onChange: (id: string) => void;
  brokerFilter?: string;
  onBrokerFilterChange?: (broker: string) => void;
}

function fmt(n: number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(n);
}

export function AccountSelector({
  accounts,
  selectedId,
  onChange,
  brokerFilter = "ALL",
  onBrokerFilterChange,
}: Props) {
  const { hide } = useHideAmounts();

  // Compute per-broker breakdown
  const brokerMap = new Map<string, { value: number; cash: number; count: number; tradable: boolean }>();
  for (const acct of accounts) {
    const label = normalizeBrokerLabel(acct.broker_name);
    const cur = brokerMap.get(label) || { value: 0, cash: 0, count: 0, tradable: false };
    cur.value += acct.total_value;
    cur.cash += acct.cash_value;
    cur.count += 1;
    cur.tradable = cur.tradable || Boolean(acct.tradable);
    brokerMap.set(label, cur);
  }
  const brokers = Array.from(brokerMap.entries());
  const totalAll = accounts.reduce((s, a) => s + a.total_value, 0);

  const visibleAccounts =
    brokerFilter === "ALL"
      ? accounts
      : accounts.filter((a) => normalizeBrokerLabel(a.broker_name) === brokerFilter);
  const visibleTotal = visibleAccounts.reduce((s, a) => s + a.total_value, 0);

  return (
    <div className="space-y-3">
      {/* Per-Broker Breakdown & Filter */}
      {brokers.length > 1 && onBrokerFilterChange && (
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => {
              onBrokerFilterChange("ALL");
              onChange("ALL");
            }}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              brokerFilter === "ALL"
                ? "border-indigo-500 bg-indigo-950/60 text-white"
                : "border-gray-800 bg-gray-900 text-gray-400 hover:border-gray-700 hover:text-gray-200"
            }`}
          >
            All Brokers
            <span className="ml-2 tabular-nums text-gray-300">
              {hide ? HIDDEN : fmt(totalAll)}
            </span>
          </button>

          {brokers.map(([label, stats]) => (
            <button
              key={label}
              onClick={() => {
                onBrokerFilterChange(label);
                onChange("ALL");
              }}
              className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                brokerFilter === label
                  ? "border-indigo-500 bg-indigo-950/60 text-white"
                  : "border-gray-800 bg-gray-900 text-gray-400 hover:border-gray-700 hover:text-gray-200"
              }`}
            >
              <BrokerBadge broker={label} compact />
              <span className="tabular-nums text-gray-200">
                {hide ? HIDDEN : fmt(stats.value)}
              </span>
              <span className="text-[10px] text-gray-500">
                ({stats.count} acct{stats.count !== 1 ? "s" : ""})
              </span>
            </button>
          ))}
        </div>
      )}

      {/* Account Tabs */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          onClick={() => onChange("ALL")}
          className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
            selectedId === "ALL"
              ? "bg-indigo-600 text-white"
              : "bg-gray-800 text-gray-300 hover:bg-gray-700"
          }`}
        >
          {brokerFilter === "ALL" ? "All Accounts" : `All ${brokerFilter}`}
          <span className="ml-2 text-xs opacity-70">
            {hide ? HIDDEN : fmt(visibleTotal)}
          </span>
        </button>

        {visibleAccounts.map((acct) => (
          <button
            key={acct.id}
            onClick={() => onChange(acct.id)}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
              selectedId === acct.id
                ? "bg-indigo-600 text-white"
                : "bg-gray-800 text-gray-300 hover:bg-gray-700"
            }`}
          >
            <BrokerBadge broker={acct.broker_name} compact />
            <span>{acct.name}</span>
            <span className="text-xs opacity-70">{hide ? HIDDEN : fmt(acct.total_value)}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

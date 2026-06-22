"use client";

import type { Account } from "@/lib/types";
import { useHideAmounts, HIDDEN } from "@/lib/hideAmounts";

interface Props {
  accounts: Account[];
  selectedId: string;
  onChange: (id: string) => void;
}

function fmt(n: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0 }).format(n);
}

export function AccountSelector({ accounts, selectedId, onChange }: Props) {
  const totalValue = accounts.reduce((s, a) => s + a.total_value, 0);
  const { hide } = useHideAmounts();

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        onClick={() => onChange("ALL")}
        className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
          selectedId === "ALL"
            ? "bg-indigo-600 text-white"
            : "bg-gray-800 text-gray-300 hover:bg-gray-700"
        }`}
      >
        All Accounts
        <span className="ml-2 text-xs opacity-70">{hide ? HIDDEN : fmt(totalValue)}</span>
      </button>

      {accounts.map((acct) => (
        <button
          key={acct.id}
          onClick={() => onChange(acct.id)}
          className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
            selectedId === acct.id
              ? "bg-indigo-600 text-white"
              : "bg-gray-800 text-gray-300 hover:bg-gray-700"
          }`}
        >
          {acct.name}
          <span className="ml-2 text-xs opacity-70">{hide ? HIDDEN : fmt(acct.total_value)}</span>
        </button>
      ))}
    </div>
  );
}

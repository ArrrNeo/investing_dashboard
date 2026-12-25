"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { IS_DEMO, DEMO_READONLY_TOOLTIP } from "@/lib/demo";
import type { Account, RecurringSchedule } from "@/lib/types";
import { BrokerBadge } from "./BrokerBadge";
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

const FREQ_LABELS: Record<string, string> = {
  daily: "Daily",
  weekly: "Weekly",
  biweekly: "Bi-weekly",
  monthly: "Monthly",
};

interface Props {
  schedules: RecurringSchedule[];
  isLoading: boolean;
  accounts: Account[];
  dryRun: boolean;
}

export function RecurringBuysPanel({ schedules, isLoading, accounts, dryRun }: Props) {
  const qc = useQueryClient();
  const { hide } = useHideAmounts();

  const [stateFilter, setStateFilter] = useState<"ALL" | "active" | "paused">("ALL");
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create modal state (Robinhood native + Schwab software-scheduled)
  const eligibleAccounts = accounts.filter(
    (a) => a.id.startsWith("RH_") || a.id.startsWith("SCHWAB_")
  );
  const [createOpen, setCreateOpen] = useState(false);
  const [newAcctId, setNewAcctId] = useState("");
  const [newSymbol, setNewSymbol] = useState("");
  const [newAmount, setNewAmount] = useState("25");
  const [newFreq, setNewFreq] = useState<"daily" | "weekly" | "biweekly" | "monthly">("daily");
  const [newStartDate, setNewStartDate] = useState(() => new Date().toISOString().slice(0, 10));

  // Edit modal state
  const [editing, setEditing] = useState<RecurringSchedule | null>(null);
  const [editAmount, setEditAmount] = useState("");
  const [editFreq, setEditFreq] = useState<"daily" | "weekly" | "biweekly" | "monthly">("daily");

  function openCreate() {
    setNewAcctId(
      eligibleAccounts.find((a) => a.name.toLowerCase().includes("joint"))?.id ||
        eligibleAccounts[0]?.id ||
        ""
    );
    setNewSymbol("");
    setNewAmount("25");
    setNewFreq("daily");
    setNewStartDate(new Date().toISOString().slice(0, 10));
    setErrorMsg(null);
    setCreateOpen(true);
  }

  function openEdit(s: RecurringSchedule) {
    setEditing(s);
    setEditAmount(String(s.amount));
    const f = s.frequency as "daily" | "weekly" | "biweekly" | "monthly";
    setEditFreq(["daily", "weekly", "biweekly", "monthly"].includes(f) ? f : "daily");
    setErrorMsg(null);
  }

  const createMutation = useMutation({
    mutationFn: () =>
      api.trading.recurring.create({
        account_id: newAcctId,
        symbol: newSymbol.trim().toUpperCase(),
        amount: parseFloat(newAmount) || 0,
        frequency: newFreq,
        start_date: newStartDate || null,
        source_of_funds: "buying_power",
      }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["recurring-schedules"] });
      qc.invalidateQueries({ queryKey: ["trading-audit"] });
      setCreateOpen(false);
      setErrorMsg(null);
      setNotice(
        res.dry_run
          ? `[DRY RUN] Simulated creating $${res.amount.toFixed(2)} ${res.frequency} recurring buy for ${res.ticker} on ${res.broker_name}. Switch to LIVE TRADING to activate.`
          : res.execution_mode === "software"
            ? `Created software-scheduled $${res.amount.toFixed(2)} ${res.frequency} recurring buy for ${res.ticker} on ${res.broker_name} (next buy: ${res.next_investment_date || "next market day"}).`
            : `Created $${res.amount.toFixed(2)} ${res.frequency} recurring buy for ${res.ticker}.`
      );
    },
    onError: (e) => setErrorMsg(e instanceof Error ? e.message : String(e)),
  });

  const updateMutation = useMutation({
    mutationFn: (vars: {
      id: string;
      state?: "active" | "paused";
      amount?: number;
      frequency?: "daily" | "weekly" | "biweekly" | "monthly";
      account_id: string;
      symbol: string;
    }) =>
      api.trading.recurring.update(vars.id, {
        state: vars.state,
        amount: vars.amount,
        frequency: vars.frequency,
        account_id: vars.account_id,
        symbol: vars.symbol,
      }),
    onSuccess: (res, vars) => {
      qc.invalidateQueries({ queryKey: ["recurring-schedules"] });
      qc.invalidateQueries({ queryKey: ["trading-audit"] });
      setEditing(null);
      setErrorMsg(null);
      const actionLabel = vars.state
        ? vars.state === "paused"
          ? `Paused ${vars.symbol}`
          : `Resumed ${vars.symbol}`
        : `Updated ${vars.symbol}`;
      setNotice(
        res.dry_run
          ? `[DRY RUN] Simulated: ${actionLabel} (not applied while Dry Run Mode is enabled).`
          : `${actionLabel} successfully.`
      );
    },
    onError: (e) => setErrorMsg(e instanceof Error ? e.message : String(e)),
  });

  const deleteMutation = useMutation({
    mutationFn: (s: RecurringSchedule) =>
      api.trading.recurring.remove(s.id, s.account_id, s.ticker),
    onSuccess: (res, s) => {
      qc.invalidateQueries({ queryKey: ["recurring-schedules"] });
      qc.invalidateQueries({ queryKey: ["trading-audit"] });
      setErrorMsg(null);
      setNotice(
        res.dry_run
          ? `[DRY RUN] Simulated deleting ${s.ticker} recurring buy (not applied while Dry Run Mode is enabled).`
          : `Deleted ${s.ticker} recurring buy.`
      );
    },
    onError: (e) => setErrorMsg(e instanceof Error ? e.message : String(e)),
  });

  const filtered = schedules.filter((s) => {
    if (stateFilter !== "ALL" && s.state !== stateFilter) return false;
    return true;
  });

  const activeList = schedules.filter((s) => s.state === "active");
  const pausedCount = schedules.filter((s) => s.state === "paused").length;
  const activeDailySpend = activeList
    .filter((s) => s.frequency === "daily")
    .reduce((sum, s) => sum + s.amount, 0);
  const totalInvested = schedules.reduce((sum, s) => sum + (s.total_invested || 0), 0);

  return (
    <div className="space-y-4">
      {/* Summary & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-gray-800 bg-gray-900 px-4 py-3">
        <div className="flex flex-wrap gap-6">
          <div>
            <div className="text-xs text-gray-400">Active</div>
            <div className="text-lg font-semibold text-emerald-400">{activeList.length}</div>
          </div>
          <div>
            <div className="text-xs text-gray-400">Paused</div>
            <div className="text-lg font-semibold text-amber-300">{pausedCount}</div>
          </div>
          <div>
            <div className="text-xs text-gray-400">Active Daily Buy</div>
            <div className="text-lg font-semibold tabular-nums">
              {hide ? HIDDEN : usd(activeDailySpend)}
            </div>
          </div>
          <div>
            <div className="text-xs text-gray-400">Total Invested</div>
            <div className="text-lg font-semibold tabular-nums">
              {hide ? HIDDEN : usd(totalInvested, 0)}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(["ALL", "active", "paused"] as const).map((st) => (
            <button
              key={st}
              onClick={() => setStateFilter(st)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium capitalize transition-colors ${
                stateFilter === st
                  ? "bg-indigo-600 text-white"
                  : "border border-gray-700 bg-gray-800 text-gray-300 hover:bg-gray-700"
              }`}
            >
              {st === "ALL" ? `All (${schedules.length})` : st}
            </button>
          ))}
          <button
            onClick={openCreate}
            disabled={IS_DEMO || eligibleAccounts.length === 0}
            title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
            className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-600 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            + New Recurring Buy
          </button>
        </div>
      </div>

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-indigo-800 bg-indigo-950/50 px-3.5 py-2 text-xs text-indigo-200">
          <span>{notice}</span>
          <button onClick={() => setNotice(null)} className="text-indigo-400 hover:text-indigo-200">
            ✕
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-center justify-between rounded-lg border border-red-800 bg-red-950/50 px-3.5 py-2 text-xs text-red-300">
          <span>{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)} className="text-red-400 hover:text-red-200">
            ✕
          </button>
        </div>
      )}

      {isLoading ? (
        <div className="py-14 text-center text-sm text-gray-400">Loading recurring schedules…</div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-gray-800">
          <table className="w-full text-sm">
            <thead className="border-b border-gray-800 bg-gray-900">
              <tr>
                {[
                  "Broker",
                  "Account",
                  "Ticker",
                  "Amount",
                  "Frequency",
                  "Funding",
                  "Next Buy",
                  "Total Invested",
                  "State",
                  "Actions",
                ].map((h) => (
                  <th
                    key={h}
                    className="whitespace-nowrap px-3 py-2 text-left text-xs font-medium text-gray-400"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-800">
              {filtered.map((s) => {
                const isActive = s.state === "active";
                return (
                  <tr key={s.id} className="hover:bg-gray-900/50">
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-1">
                        <BrokerBadge broker={s.broker_name} compact />
                        {s.execution_mode === "software" && (
                          <span
                            title="Software-scheduled recurring buy (executed by background worker during US market hours)"
                            className="rounded border border-sky-800/70 bg-sky-950/60 px-1 py-0.5 text-[9px] font-semibold uppercase text-sky-300"
                          >
                            SW
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-xs text-gray-300">{s.account_name}</td>
                    <td className="px-3 py-2.5 font-semibold">
                      <Link
                        href={`/analysis/${s.ticker}`}
                        className="text-white hover:text-indigo-400 transition-colors"
                      >
                        {s.ticker}
                      </Link>
                    </td>
                    <td className="px-3 py-2.5 tabular-nums font-medium">
                      <div>{hide ? HIDDEN : usd(s.amount)}</div>
                      {s.carryover_amount != null && s.carryover_amount > 0 && (
                        <div
                          className="text-[10px] font-normal text-sky-400"
                          title="Banked toward next whole share when Schwab API enforces whole-share orders"
                        >
                          +{hide ? HIDDEN : usd(s.carryover_amount)} carryover
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-gray-300">
                      {FREQ_LABELS[s.frequency] || s.frequency}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-gray-400">
                      {s.source_of_funds.replace(/_/g, " ")}
                    </td>
                    <td className="px-3 py-2.5 text-xs tabular-nums text-gray-300">
                      {s.next_investment_date || "—"}
                    </td>
                    <td className="px-3 py-2.5 tabular-nums text-gray-300">
                      {hide ? HIDDEN : usd(s.total_invested, 0)}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-1">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                            isActive
                              ? "bg-emerald-900/60 text-emerald-300"
                              : "bg-amber-900/50 text-amber-300"
                          }`}
                        >
                          {s.state}
                        </span>
                        {s.last_error && (
                          <span
                            title={s.last_error}
                            className="cursor-help rounded bg-red-900/60 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-red-300"
                          >
                            ERR
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <button
                          onClick={() =>
                            updateMutation.mutate({
                              id: s.id,
                              state: isActive ? "paused" : "active",
                              account_id: s.account_id,
                              symbol: s.ticker,
                            })
                          }
                          disabled={IS_DEMO || updateMutation.isPending}
                          title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                          className={`rounded border px-2.5 py-1 text-xs font-medium disabled:opacity-40 disabled:cursor-not-allowed ${
                            isActive
                              ? "border-amber-700/70 bg-amber-950/40 text-amber-300 hover:bg-amber-900/50"
                              : "border-emerald-700/70 bg-emerald-950/40 text-emerald-300 hover:bg-emerald-900/50"
                          }`}
                        >
                          {isActive ? "Pause" : "Resume"}
                        </button>
                        <button
                          onClick={() => openEdit(s)}
                          disabled={IS_DEMO}
                          title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                          className="rounded border border-indigo-700/70 bg-indigo-950/40 px-2.5 py-1 text-xs font-medium text-indigo-300 hover:bg-indigo-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
                        >
                          Edit
                        </button>
                        <button
                          onClick={() => {
                            if (
                              confirm(
                                `${dryRun ? "[DRY RUN] " : ""}Delete $${s.amount} ${s.frequency} recurring buy for ${s.ticker}?`
                              )
                            ) {
                              deleteMutation.mutate(s);
                            }
                          }}
                          disabled={IS_DEMO || deleteMutation.isPending}
                          title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                          className="rounded border border-red-800/70 bg-red-950/40 px-2.5 py-1 text-xs font-medium text-red-300 hover:bg-red-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={10} className="py-12 text-center text-sm text-gray-500">
                    No recurring buy schedules match this filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Create Recurring Buy Modal */}
      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-md rounded-xl border border-gray-800 bg-gray-900 p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h3 className="text-base font-semibold">New Recurring Buy</h3>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    dryRun
                      ? "bg-amber-900/50 text-amber-300"
                      : "bg-red-900/60 text-red-300"
                  }`}
                >
                  {dryRun ? "Dry Run" : "Live"}
                </span>
              </div>
              <button onClick={() => setCreateOpen(false)} className="text-gray-400 hover:text-gray-200">
                ✕
              </button>
            </div>

            <div className="space-y-3">
              <div className="space-y-1">
                <label className="text-xs text-gray-400">Account</label>
                <select
                  value={newAcctId}
                  onChange={(e) => setNewAcctId(e.target.value)}
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                >
                  {eligibleAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      [{a.broker_name}] {a.name} — Cash {usd(a.cash_value, 0)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs text-gray-400">Ticker</label>
                  <input
                    value={newSymbol}
                    onChange={(e) => setNewSymbol(e.target.value.toUpperCase())}
                    placeholder="e.g. QQQ, NVDA"
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm uppercase outline-none focus:border-indigo-500"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs text-gray-400">Amount ($ USD)</label>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={newAmount}
                    onChange={(e) => setNewAmount(e.target.value)}
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm tabular-nums outline-none focus:border-indigo-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs text-gray-400">Frequency</label>
                  <select
                    value={newFreq}
                    onChange={(e) =>
                      setNewFreq(e.target.value as "daily" | "weekly" | "biweekly" | "monthly")
                    }
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                  >
                    <option value="daily">Daily (market days)</option>
                    <option value="weekly">Weekly</option>
                    <option value="biweekly">Bi-weekly</option>
                    <option value="monthly">Monthly</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-xs text-gray-400">Start Date</label>
                  <input
                    type="date"
                    value={newStartDate}
                    onChange={(e) => setNewStartDate(e.target.value)}
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                  />
                </div>
              </div>

              <div className="text-[11px] text-gray-500">
                Funding source: <span className="text-gray-300">Buying Power</span>
              </div>

              {newAcctId.startsWith("SCHWAB_") && (
                <div className="rounded-lg border border-sky-800/60 bg-sky-950/30 px-3 py-2 text-[11px] text-sky-200/90">
                  <strong>Software-scheduled (Schwab):</strong> Managed locally and executed
                  automatically by the background worker during US market hours
                  (11:00 AM–3:55 PM ET). If Schwab&apos;s API requires whole shares, any unused
                  dollars carry over automatically to the next buy.
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setCreateOpen(false)}
                className="rounded-lg border border-gray-700 px-3.5 py-1.5 text-sm text-gray-300 hover:bg-gray-800"
              >
                Cancel
              </button>
              <button
                onClick={() => createMutation.mutate()}
                disabled={!newAcctId || !newSymbol.trim() || createMutation.isPending}
                className="rounded-lg bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
              >
                {createMutation.isPending
                  ? "Saving…"
                  : dryRun
                    ? "Simulate Recurring Buy"
                    : "Create Live Recurring Buy"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit Recurring Buy Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-sm rounded-xl border border-gray-800 bg-gray-900 p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">
                Edit {editing.ticker} Recurring Buy
              </h3>
              <button onClick={() => setEditing(null)} className="text-gray-400 hover:text-gray-200">
                ✕
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs text-gray-400">Amount ($ USD)</label>
                <input
                  type="number"
                  min="1"
                  step="1"
                  value={editAmount}
                  onChange={(e) => setEditAmount(e.target.value)}
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm tabular-nums outline-none focus:border-indigo-500"
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs text-gray-400">Frequency</label>
                <select
                  value={editFreq}
                  onChange={(e) =>
                    setEditFreq(e.target.value as "daily" | "weekly" | "biweekly" | "monthly")
                  }
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                >
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="biweekly">Bi-weekly</option>
                  <option value="monthly">Monthly</option>
                </select>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setEditing(null)}
                className="rounded-lg border border-gray-700 px-3.5 py-1.5 text-sm text-gray-300 hover:bg-gray-800"
              >
                Cancel
              </button>
              <button
                onClick={() =>
                  updateMutation.mutate({
                    id: editing.id,
                    amount: parseFloat(editAmount) || editing.amount,
                    frequency: editFreq,
                    account_id: editing.account_id,
                    symbol: editing.ticker,
                  })
                }
                disabled={updateMutation.isPending}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                {updateMutation.isPending ? "Saving…" : dryRun ? "Simulate Save" : "Save Changes"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

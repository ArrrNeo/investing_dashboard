"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Nav } from "@/components/Nav";
import { BrokerBadge } from "@/components/BrokerBadge";
import { TradeModal } from "@/components/TradeModal";
import { RecurringBuysPanel } from "@/components/RecurringBuysPanel";
import { api } from "@/lib/api";
import { IS_DEMO, isAuthenticated, DEMO_READONLY_TOOLTIP } from "@/lib/demo";
import type { WorkingOrder } from "@/lib/types";

function usd(n: number | null | undefined, decimals = 2) {
  if (n == null) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(n);
}

function StateBadge({ state, dryRun }: { state: string; dryRun?: boolean }) {
  const s = state.toLowerCase();
  const cls =
    s === "working" || s === "open"
      ? "bg-blue-900/60 text-blue-300"
      : s === "filled" || s === "executed"
        ? "bg-emerald-900/60 text-emerald-300"
        : s === "rejected" || s === "error"
          ? "bg-red-900/60 text-red-300"
          : "bg-gray-800 text-gray-400";
  return (
    <span className="inline-flex items-center gap-1">
      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${cls}`}>
        {state}
      </span>
      {dryRun && (
        <span className="rounded bg-amber-900/50 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-300">
          DRY
        </span>
      )}
    </span>
  );
}

export default function TradingDeskPage() {
  const router = useRouter();
  const qc = useQueryClient();

  useEffect(() => {
    if (!isAuthenticated()) router.push("/login");
  }, [router]);

  const [tab, setTab] = useState<"open" | "recurring" | "audit">("open");
  const [accountFilter, setAccountFilter] = useState("ALL");
  const [tradeOpen, setTradeOpen] = useState(false);

  // Replace modal state
  const [replacing, setReplacing] = useState<WorkingOrder | null>(null);
  const [repType, setRepType] = useState<"market" | "limit" | "stop" | "stop_limit">("limit");
  const [repQty, setRepQty] = useState("");
  const [repLimit, setRepLimit] = useState("");
  const [repStop, setRepStop] = useState("");
  const [repTif, setRepTif] = useState<"day" | "gtc">("day");
  const [repErr, setRepErr] = useState<string | null>(null);

  const { data: accounts = [] } = useQuery({
    queryKey: ["accounts"],
    queryFn: () => api.accounts.list(),
  });

  const { data: directStatus } = useQuery({
    queryKey: ["direct-brokers-status"],
    queryFn: api.brokers.directStatus,
  });

  const { data: settings } = useQuery({
    queryKey: ["trading-settings"],
    queryFn: api.trading.getSettings,
  });

  const {
    data: openOrders = [],
    isLoading: openLoading,
    refetch: refetchOpen,
  } = useQuery({
    queryKey: ["open-orders", accountFilter],
    queryFn: () => api.trading.openOrders(accountFilter),
  });

  const {
    data: recurringSchedules = [],
    isLoading: recurringLoading,
    refetch: refetchRecurring,
  } = useQuery({
    queryKey: ["recurring-schedules", accountFilter],
    queryFn: () => api.trading.recurring.list(accountFilter),
  });

  const {
    data: auditLog = [],
    isLoading: auditLoading,
    refetch: refetchAudit,
  } = useQuery({
    queryKey: ["trading-audit", accountFilter],
    queryFn: () => api.trading.audit(150, accountFilter),
  });

  const [capInput, setCapInput] = useState<string>("10000");
  useEffect(() => {
    if (settings) setCapInput(String(settings.max_order_notional));
  }, [settings]);

  const updateSettingsMutation = useMutation({
    mutationFn: api.trading.updateSettings,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["trading-settings"] });
    },
  });

  const cancelMutation = useMutation({
    mutationFn: ({ accountId, orderId }: { accountId: string; orderId: string }) =>
      api.trading.cancel(accountId, orderId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["open-orders"] });
      qc.invalidateQueries({ queryKey: ["trading-audit"] });
    },
  });

  const replaceMutation = useMutation({
    mutationFn: () => {
      if (!replacing) throw new Error("No order selected");
      return api.trading.replace(replacing.account_id, replacing.order_id, {
        symbol: replacing.ticker,
        side: replacing.side.toUpperCase() === "SELL" ? "SELL" : "BUY",
        order_type: repType,
        quantity: parseFloat(repQty) || 0,
        limit_price: repType === "limit" || repType === "stop_limit" ? parseFloat(repLimit) || null : null,
        stop_price: repType === "stop" || repType === "stop_limit" ? parseFloat(repStop) || null : null,
        time_in_force: repTif,
        extended_hours: replacing.extended_hours,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["open-orders"] });
      qc.invalidateQueries({ queryKey: ["trading-audit"] });
      setReplacing(null);
      setRepErr(null);
    },
    onError: (e) => setRepErr(e instanceof Error ? e.message : String(e)),
  });

  function openReplace(o: WorkingOrder) {
    setReplacing(o);
    const ot = o.order_type as "market" | "limit" | "stop" | "stop_limit";
    setRepType(["market", "limit", "stop", "stop_limit"].includes(ot) ? ot : "limit");
    setRepQty(String(o.quantity));
    setRepLimit(o.limit_price != null ? String(o.limit_price) : "");
    setRepStop(o.stop_price != null ? String(o.stop_price) : "");
    setRepTif(o.time_in_force === "gtc" ? "gtc" : "day");
    setRepErr(null);
  }

  function handleToggleDryRun() {
    const currentlyDry = settings?.dry_run_mode ?? true;
    if (currentlyDry) {
      const confirmed = window.confirm(
        "Switch to LIVE TRADING mode? Confirmed orders on trade-enabled broker accounts will be sent to the market with real money."
      );
      if (!confirmed) return;
      updateSettingsMutation.mutate({ dry_run_mode: false });
    } else {
      updateSettingsMutation.mutate({ dry_run_mode: true });
    }
  }

  const dryRun = settings?.dry_run_mode ?? true;

  return (
    <div className="min-h-screen">
      <Nav onNewTrade={() => setTradeOpen(true)} />

      <main className="w-full space-y-5 px-6 py-6">
        {/* Header Row */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">Central Trading Desk</h1>
            <p className="text-xs text-gray-400">
              Multi-broker equity order execution, working order management, safety guardrails, and audit trail.
            </p>
          </div>
          <div className="flex items-center gap-2">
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
            <button
              onClick={() => {
                refetchOpen();
                refetchRecurring();
                refetchAudit();
              }}
              className="rounded-lg border border-gray-700 px-3 py-1.5 text-sm text-gray-300 hover:bg-gray-800"
            >
              Refresh
            </button>
            <button
              onClick={() => setTradeOpen(true)}
              className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-500"
            >
              + New Order
            </button>
          </div>
        </div>

        {/* Safety Guardrails Bar */}
        <section className="rounded-xl border border-gray-800 bg-gray-900 p-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-4">
              {/* Dry Run vs Live toggle */}
              <div className="flex items-center gap-2.5">
                <button
                  onClick={handleToggleDryRun}
                  disabled={IS_DEMO || updateSettingsMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className={`rounded-lg px-3.5 py-1.5 text-xs font-bold uppercase tracking-wide transition-colors disabled:opacity-60 disabled:cursor-not-allowed ${
                    dryRun
                      ? "border border-amber-700 bg-amber-900/50 text-amber-300 hover:bg-amber-900/80"
                      : "border border-red-700 bg-red-900/60 text-red-200 hover:bg-red-900/90"
                  }`}
                >
                  {dryRun ? "● DRY RUN MODE" : "● LIVE TRADING"}
                </button>
                <span className="text-xs text-gray-400">
                  {IS_DEMO
                    ? "Locked in read-only demo"
                    : dryRun
                      ? "Orders simulate locally"
                      : "Real orders sent to broker"}
                </span>
              </div>

              {/* Max Notional Cap */}
              <div className="flex items-center gap-2 border-l border-gray-800 pl-4">
                <label className="text-xs text-gray-400">Max Order Cap ($):</label>
                <input
                  type="number"
                  min="0"
                  step="500"
                  value={capInput}
                  disabled={IS_DEMO}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  onChange={(e) => setCapInput(e.target.value)}
                  className="w-28 rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1 text-xs tabular-nums outline-none focus:border-indigo-500 disabled:opacity-60 disabled:cursor-not-allowed"
                />
                <button
                  onClick={() =>
                    updateSettingsMutation.mutate({
                      max_order_notional: Math.max(0, parseFloat(capInput) || 0),
                    })
                  }
                  disabled={IS_DEMO || updateSettingsMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className="rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1 text-xs text-gray-200 hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Save
                </button>
              </div>

              {/* Extended Hours Toggle */}
              <label
                title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                className={`flex items-center gap-2 border-l border-gray-800 pl-4 text-xs text-gray-300 ${
                  IS_DEMO ? "opacity-60 cursor-not-allowed" : "cursor-pointer"
                }`}
              >
                <input
                  type="checkbox"
                  checked={settings?.allow_extended_hours ?? false}
                  disabled={IS_DEMO}
                  onChange={(e) =>
                    updateSettingsMutation.mutate({ allow_extended_hours: e.target.checked })
                  }
                  className="accent-indigo-500"
                />
                Allow Extended Hours
              </label>
            </div>

            {/* Broker Readiness Pills */}
            <div className="flex flex-wrap items-center gap-2">
              {(directStatus?.active_providers || []).map((pid) => {
                const p = directStatus?.providers?.[pid];
                if (!p) return null;
                return (
                  <Link
                    key={pid}
                    href="/settings"
                    className="flex items-center gap-1.5 rounded-lg border border-gray-800 bg-gray-950/60 px-2.5 py-1 text-xs hover:border-gray-700"
                  >
                    <BrokerBadge broker={p.display_name} compact />
                    <span
                      className={
                        p.authenticated
                          ? p.needs_reauth
                            ? "text-amber-400"
                            : "text-emerald-400"
                          : "text-amber-400"
                      }
                    >
                      {p.authenticated
                        ? `${p.account_count} acct${p.account_count !== 1 ? "s" : ""} · Trade Ready`
                        : p.configured
                          ? "Login Needed"
                          : "Setup Needed"}
                    </span>
                  </Link>
                );
              })}
            </div>
          </div>
        </section>

        {/* Tabs */}
        <div className="flex items-center gap-2 border-b border-gray-800">
          <button
            onClick={() => setTab("open")}
            className={`border-b-2 px-4 py-2 text-sm font-medium transition-colors ${
              tab === "open"
                ? "border-indigo-500 text-white"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            Working Orders ({openOrders.length})
          </button>
          <button
            onClick={() => setTab("recurring")}
            className={`border-b-2 px-4 py-2 text-sm font-medium transition-colors ${
              tab === "recurring"
                ? "border-indigo-500 text-white"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            Recurring Buys ({recurringSchedules.length})
          </button>
          <button
            onClick={() => setTab("audit")}
            className={`border-b-2 px-4 py-2 text-sm font-medium transition-colors ${
              tab === "audit"
                ? "border-indigo-500 text-white"
                : "border-transparent text-gray-400 hover:text-gray-200"
            }`}
          >
            Audit Log ({auditLog.length})
          </button>
        </div>

        {/* Working Orders / Recurring Buys / Audit Log */}
        {tab === "recurring" ? (
          <RecurringBuysPanel
            schedules={recurringSchedules}
            isLoading={recurringLoading}
            accounts={accounts}
            dryRun={dryRun}
          />
        ) : tab === "open" ? (
          openLoading ? (
            <div className="py-16 text-center text-sm text-gray-400">Loading working orders…</div>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-gray-800">
              <table className="w-full text-sm">
                <thead className="border-b border-gray-800 bg-gray-900">
                  <tr>
                    {[
                      "Broker",
                      "Account",
                      "Ticker",
                      "Side",
                      "Type",
                      "Qty",
                      "Limit / Stop",
                      "TIF",
                      "Est. Value",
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
                  {openOrders.map((o) => (
                    <tr key={`${o.account_id}-${o.id}`} className="hover:bg-gray-900/50">
                      <td className="px-3 py-2.5">
                        <BrokerBadge broker={o.broker_name} compact />
                      </td>
                      <td className="px-3 py-2.5 text-xs text-gray-300">{o.account_name}</td>
                      <td className="px-3 py-2.5 font-semibold text-white">{o.ticker}</td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`rounded px-2 py-0.5 text-xs font-semibold ${
                            o.side.toUpperCase() === "BUY"
                              ? "bg-emerald-900/60 text-emerald-300"
                              : "bg-red-900/60 text-red-400"
                          }`}
                        >
                          {o.side.toUpperCase()}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-xs uppercase text-gray-300">
                        {o.order_type.replace("_", " ")}
                      </td>
                      <td className="px-3 py-2.5 tabular-nums">{o.quantity}</td>
                      <td className="px-3 py-2.5 text-xs tabular-nums text-gray-300">
                        {o.limit_price != null && <div>Lmt {usd(o.limit_price)}</div>}
                        {o.stop_price != null && <div>Stp {usd(o.stop_price)}</div>}
                        {o.limit_price == null && o.stop_price == null && "Market"}
                      </td>
                      <td className="px-3 py-2.5 text-xs uppercase text-gray-400">
                        {o.time_in_force}
                        {o.extended_hours ? " · EXT" : ""}
                      </td>
                      <td className="px-3 py-2.5 tabular-nums">{usd(o.net_amount)}</td>
                      <td className="px-3 py-2.5">
                        <StateBadge state={o.state} dryRun={o.dry_run} />
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex items-center gap-1.5">
                          {o.replaceable && (
                            <button
                              onClick={() => openReplace(o)}
                              disabled={IS_DEMO}
                              title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                              className="rounded border border-indigo-700/70 bg-indigo-950/40 px-2.5 py-1 text-xs font-medium text-indigo-300 hover:bg-indigo-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              Replace
                            </button>
                          )}
                          {o.cancelable && (
                            <button
                              onClick={() => {
                                if (confirm(`Cancel ${o.side} ${o.quantity} ${o.ticker}?`)) {
                                  cancelMutation.mutate({
                                    accountId: o.account_id,
                                    orderId: o.order_id,
                                  });
                                }
                              }}
                              disabled={IS_DEMO || cancelMutation.isPending}
                              title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                              className="rounded border border-red-800/70 bg-red-950/40 px-2.5 py-1 text-xs font-medium text-red-300 hover:bg-red-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              Cancel
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {openOrders.length === 0 && (
                    <tr>
                      <td colSpan={11} className="py-12 text-center text-sm text-gray-500">
                        No open working orders. Click <strong>+ New Order</strong> to test a Dry-Run Limit order or place a trade.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )
        ) : /* Audit Log Table */ auditLoading ? (
          <div className="py-16 text-center text-sm text-gray-400">Loading audit log…</div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-gray-800">
            <table className="w-full text-sm">
              <thead className="border-b border-gray-800 bg-gray-900">
                <tr>
                  {[
                    "Time",
                    "Action",
                    "Broker",
                    "Account",
                    "Order",
                    "Notional",
                    "Status",
                    "Message",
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
                {auditLog.map((e) => (
                  <tr key={e.id} className="hover:bg-gray-900/50">
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-gray-400 tabular-nums">
                      {e.timestamp ? new Date(e.timestamp).toLocaleString() : "—"}
                    </td>
                    <td className="px-3 py-2 text-xs font-semibold text-gray-200">{e.action}</td>
                    <td className="px-3 py-2">
                      <BrokerBadge broker={e.broker_name} compact />
                    </td>
                    <td className="px-3 py-2 text-xs text-gray-300">{e.account_name}</td>
                    <td className="px-3 py-2 text-xs text-gray-200">
                      {e.symbol ? (
                        <>
                          <span
                            className={
                              e.side === "BUY"
                                ? "font-semibold text-emerald-400"
                                : "font-semibold text-red-400"
                            }
                          >
                            {e.side}
                          </span>{" "}
                          {e.quantity} <strong>{e.symbol}</strong>{" "}
                          <span className="uppercase text-gray-400">{e.order_type}</span>
                          {e.limit_price != null && ` @ ${usd(e.limit_price)}`}
                          {e.stop_price != null && ` (stop ${usd(e.stop_price)})`}
                        </>
                      ) : (
                        e.broker_order_id || "—"
                      )}
                    </td>
                    <td className="px-3 py-2 text-xs tabular-nums">{usd(e.estimated_notional)}</td>
                    <td className="px-3 py-2">
                      <StateBadge state={e.status} dryRun={e.dry_run} />
                    </td>
                    <td className="max-w-xs truncate px-3 py-2 text-xs text-gray-400" title={e.message || ""}>
                      {e.message || "—"}
                    </td>
                  </tr>
                ))}
                {auditLog.length === 0 && (
                  <tr>
                    <td colSpan={8} className="py-12 text-center text-sm text-gray-500">
                      No trading audit events yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </main>

      {/* Replace Order Modal */}
      {replacing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-md rounded-xl border border-gray-800 bg-gray-900 p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">
                Replace {replacing.side} {replacing.ticker}
              </h3>
              <button
                onClick={() => setReplacing(null)}
                className="text-gray-400 hover:text-gray-200"
              >
                ✕
              </button>
            </div>

            {repErr && (
              <div className="rounded border border-red-800 bg-red-950/60 p-2.5 text-xs text-red-300">
                {repErr}
              </div>
            )}

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs text-gray-400">Order Type</label>
                <select
                  value={repType}
                  onChange={(e) =>
                    setRepType(e.target.value as "market" | "limit" | "stop" | "stop_limit")
                  }
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-sm outline-none focus:border-indigo-500"
                >
                  <option value="limit">Limit</option>
                  <option value="market">Market</option>
                  <option value="stop">Stop</option>
                  <option value="stop_limit">Stop-Limit</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-xs text-gray-400">Quantity</label>
                <input
                  type="number"
                  step="any"
                  value={repQty}
                  onChange={(e) => setRepQty(e.target.value)}
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-sm tabular-nums outline-none focus:border-indigo-500"
                />
              </div>
              {(repType === "limit" || repType === "stop_limit") && (
                <div className="space-y-1">
                  <label className="text-xs text-gray-400">Limit Price ($)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={repLimit}
                    onChange={(e) => setRepLimit(e.target.value)}
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-sm tabular-nums outline-none focus:border-indigo-500"
                  />
                </div>
              )}
              {(repType === "stop" || repType === "stop_limit") && (
                <div className="space-y-1">
                  <label className="text-xs text-gray-400">Stop Price ($)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={repStop}
                    onChange={(e) => setRepStop(e.target.value)}
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-sm tabular-nums outline-none focus:border-indigo-500"
                  />
                </div>
              )}
              <div className="space-y-1">
                <label className="text-xs text-gray-400">Time in Force</label>
                <select
                  value={repTif}
                  onChange={(e) => setRepTif(e.target.value as "day" | "gtc")}
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-sm outline-none focus:border-indigo-500"
                >
                  <option value="day">DAY</option>
                  <option value="gtc">GTC</option>
                </select>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setReplacing(null)}
                className="rounded-lg border border-gray-700 px-3.5 py-1.5 text-sm text-gray-300 hover:bg-gray-800"
              >
                Cancel
              </button>
              <button
                onClick={() => replaceMutation.mutate()}
                disabled={replaceMutation.isPending}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                {replaceMutation.isPending ? "Replacing…" : "Confirm Replace"}
              </button>
            </div>
          </div>
        </div>
      )}

      <TradeModal open={tradeOpen} onClose={() => setTradeOpen(false)} accounts={accounts} />
    </div>
  );
}

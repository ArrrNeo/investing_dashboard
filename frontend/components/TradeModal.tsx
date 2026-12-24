"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { IS_DEMO, DEMO_READONLY_TOOLTIP } from "@/lib/demo";
import type { Account, EquityOrderRequest, OrderPreview, Quote } from "@/lib/types";
import { BrokerBadge } from "./BrokerBadge";

export interface TradePreset {
  accountId?: string;
  symbol?: string;
  side?: "BUY" | "SELL";
  heldUnits?: number;
  currentPrice?: number;
}

interface Props {
  open: boolean;
  onClose: () => void;
  accounts: Account[];
  preset?: TradePreset | null;
}

function usd(n: number | null | undefined, decimals = 2) {
  if (n == null || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(n);
}

export function TradeModal({ open, onClose, accounts, preset }: Props) {
  const qc = useQueryClient();

  const { data: settings } = useQuery({
    queryKey: ["trading-settings"],
    queryFn: api.trading.getSettings,
    enabled: open,
  });

  const [accountId, setAccountId] = useState<string>("");
  const [symbol, setSymbol] = useState<string>("");
  const [side, setSide] = useState<"BUY" | "SELL">("BUY");
  const [orderType, setOrderType] = useState<"market" | "limit" | "stop" | "stop_limit">("limit");
  const [quantity, setQuantity] = useState<string>("1");
  const [limitPrice, setLimitPrice] = useState<string>("");
  const [stopPrice, setStopPrice] = useState<string>("");
  const [timeInForce, setTimeInForce] = useState<"day" | "gtc">("day");
  const [extendedHours, setExtendedHours] = useState<boolean>(false);

  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const [quoteError, setQuoteError] = useState<string | null>(null);

  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Sync preset whenever modal opens
  useEffect(() => {
    if (!open) return;
    const defaultAcct =
      preset?.accountId ||
      accounts.find((a) => a.tradable)?.id ||
      accounts[0]?.id ||
      "";
    setAccountId(defaultAcct);
    setSymbol((preset?.symbol || "").toUpperCase());
    setSide(preset?.side || "BUY");
    setOrderType("limit");
    setQuantity(preset?.side === "SELL" && preset?.heldUnits ? String(preset.heldUnits) : "1");
    setLimitPrice(preset?.currentPrice ? preset.currentPrice.toFixed(2) : "");
    setStopPrice("");
    setTimeInForce("day");
    setExtendedHours(false);
    setQuote(null);
    setQuoteError(null);
    setPreview(null);
    setErrorMsg(null);
    setSuccessMsg(null);
  }, [open, preset, accounts]);

  // Fetch live quote when symbol is typed (debounced)
  useEffect(() => {
    if (!open) return;
    const clean = symbol.trim().toUpperCase();
    if (!clean || clean.length < 1) {
      setQuote(null);
      setQuoteError(null);
      return;
    }
    const timer = setTimeout(async () => {
      setQuoteLoading(true);
      setQuoteError(null);
      try {
        const q = await api.trading.quote(clean, accountId || undefined);
        setQuote(q);
        setLimitPrice((prev) => (prev ? prev : q.last_price.toFixed(2)));
      } catch (e) {
        setQuote(null);
        setQuoteError(e instanceof Error ? e.message : "Quote unavailable");
      } finally {
        setQuoteLoading(false);
      }
    }, 350);
    return () => clearTimeout(timer);
  }, [open, symbol, accountId]);

  const buildPayload = (): EquityOrderRequest => ({
    account_id: accountId,
    symbol: symbol.trim().toUpperCase(),
    side,
    order_type: orderType,
    quantity: parseFloat(quantity) || 0,
    limit_price:
      orderType === "limit" || orderType === "stop_limit"
        ? parseFloat(limitPrice) || null
        : null,
    stop_price:
      orderType === "stop" || orderType === "stop_limit"
        ? parseFloat(stopPrice) || null
        : null,
    time_in_force: timeInForce,
    extended_hours: extendedHours,
  });

  const previewMutation = useMutation({
    mutationFn: () => api.trading.preview(buildPayload()),
    onSuccess: (data) => {
      setPreview(data);
      setErrorMsg(null);
    },
    onError: (e) => {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    },
  });

  const placeMutation = useMutation({
    mutationFn: () => api.trading.place(buildPayload()),
    onSuccess: (order) => {
      qc.invalidateQueries({ queryKey: ["open-orders"] });
      qc.invalidateQueries({ queryKey: ["trading-audit"] });
      qc.invalidateQueries({ queryKey: ["portfolio"] });
      qc.invalidateQueries({ queryKey: ["accounts"] });
      setSuccessMsg(
        `${order.dry_run ? "[DRY RUN] " : ""}${order.side} ${order.quantity} ${order.ticker} (${order.order_type.toUpperCase()}) → ${order.state.toUpperCase()} (${order.order_id})`
      );
      setPreview(null);
      setErrorMsg(null);
    },
    onError: (e) => {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    },
  });

  if (!open) return null;

  const selectedAccount = accounts.find((a) => a.id === accountId);
  const dryRun = settings?.dry_run_mode ?? true;
  const allowExtended = settings?.allow_extended_hours ?? false;
  const heldUnits = preset?.symbol?.toUpperCase() === symbol.trim().toUpperCase() ? preset?.heldUnits : undefined;

  function applySellFraction(fraction: number) {
    if (!heldUnits || heldUnits <= 0) return;
    const raw = heldUnits * fraction;
    const val = Number.isInteger(heldUnits) && fraction === 1 ? heldUnits : Math.floor(raw * 10000) / 10000;
    setQuantity(String(val > 0 ? val : heldUnits));
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs">
      <div className="w-full max-w-lg rounded-xl border border-gray-800 bg-gray-900 shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-gray-800 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <h2 className="text-base font-semibold text-gray-100">Equity Order Ticket</h2>
            <span
              className={`rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
                dryRun
                  ? "bg-amber-900/50 text-amber-300 border border-amber-700/60"
                  : "bg-red-900/60 text-red-300 border border-red-700/70"
              }`}
            >
              {dryRun ? "Dry Run" : "Live Trading"}
            </span>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg px-2 py-1 text-gray-400 hover:bg-gray-800 hover:text-gray-200"
          >
            ✕
          </button>
        </div>

        <div className="max-h-[82vh] overflow-y-auto p-5 space-y-4">
          {IS_DEMO && (
            <div className="rounded-lg border border-indigo-800/70 bg-indigo-950/40 px-3 py-2 text-xs text-indigo-200">
              Read-only demo showcase — live mock quotes and guardrail order previews work, while final order submission is disabled.
            </div>
          )}

          {successMsg && (
            <div className="rounded-lg border border-emerald-800 bg-emerald-950/60 p-3 text-sm text-emerald-300 space-y-2">
              <div className="font-medium">Order Submitted</div>
              <div className="text-xs">{successMsg}</div>
              <div className="flex gap-2 pt-1">
                <button
                  onClick={() => setSuccessMsg(null)}
                  className="rounded bg-emerald-800/70 px-3 py-1 text-xs font-medium text-emerald-100 hover:bg-emerald-700"
                >
                  Place Another
                </button>
                <button
                  onClick={onClose}
                  className="rounded border border-gray-700 px-3 py-1 text-xs text-gray-300 hover:bg-gray-800"
                >
                  Done
                </button>
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="rounded-lg border border-red-800 bg-red-950/60 p-3 text-xs text-red-300">
              {errorMsg}
            </div>
          )}

          {/* Step 2: Order Review Confirmation */}
          {preview ? (
            <div className="space-y-4">
              <div
                className={`rounded-lg border p-3 text-xs ${
                  preview.dry_run
                    ? "border-amber-800 bg-amber-950/40 text-amber-200"
                    : "border-red-800 bg-red-950/40 text-red-200"
                }`}
              >
                {preview.dry_run
                  ? "SIMULATED DRY-RUN ORDER — will be recorded locally in the Trading Desk without sending to the broker."
                  : "LIVE BROKER ORDER — confirming will immediately submit this order to your brokerage account."}
              </div>

              <div className="rounded-lg border border-gray-800 bg-gray-950/70 p-4 space-y-2 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-gray-400">Account</span>
                  <span className="flex items-center gap-2 font-medium text-gray-100">
                    <BrokerBadge broker={preview.broker_name} compact />
                    {preview.account_name}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-gray-400">Order</span>
                  <span className="font-semibold text-gray-100">
                    <span className={preview.side === "BUY" ? "text-emerald-400" : "text-red-400"}>
                      {preview.side}
                    </span>{" "}
                    {preview.quantity} {preview.symbol} · {preview.order_type.toUpperCase()}
                  </span>
                </div>
                {preview.limit_price != null && (
                  <div className="flex items-center justify-between">
                    <span className="text-gray-400">Limit Price</span>
                    <span className="tabular-nums text-gray-100">{usd(preview.limit_price)}</span>
                  </div>
                )}
                {preview.stop_price != null && (
                  <div className="flex items-center justify-between">
                    <span className="text-gray-400">Stop Price</span>
                    <span className="tabular-nums text-gray-100">{usd(preview.stop_price)}</span>
                  </div>
                )}
                <div className="flex items-center justify-between">
                  <span className="text-gray-400">Time in Force</span>
                  <span className="uppercase text-gray-200">
                    {preview.time_in_force} {preview.extended_hours ? "· Extended Hours" : "· Regular"}
                  </span>
                </div>
                <div className="flex items-center justify-between border-t border-gray-800 pt-2">
                  <span className="text-gray-400">Estimated Notional</span>
                  <span className="text-base font-semibold tabular-nums text-white">
                    {usd(preview.estimated_notional)}
                  </span>
                </div>
              </div>

              {preview.blocking_errors.length > 0 && (
                <div className="rounded-lg border border-red-800 bg-red-950/50 p-3 space-y-1">
                  <div className="text-xs font-semibold text-red-300">Blocked by Guardrails</div>
                  {preview.blocking_errors.map((err, i) => (
                    <div key={i} className="text-xs text-red-300">• {err}</div>
                  ))}
                </div>
              )}

              {preview.warnings.length > 0 && (
                <div className="rounded-lg border border-amber-800/70 bg-amber-950/30 p-3 space-y-1">
                  <div className="text-xs font-semibold text-amber-300">Notices</div>
                  {preview.warnings.map((w, i) => (
                    <div key={i} className="text-xs text-amber-200/90">• {w}</div>
                  ))}
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  onClick={() => setPreview(null)}
                  className="rounded-lg border border-gray-700 px-4 py-2 text-sm text-gray-300 hover:bg-gray-800"
                >
                  ← Edit Order
                </button>
                <button
                  onClick={() => placeMutation.mutate()}
                  disabled={IS_DEMO || !preview.valid || placeMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className={`rounded-lg px-5 py-2 text-sm font-semibold text-white disabled:opacity-40 disabled:cursor-not-allowed ${
                    preview.side === "BUY"
                      ? "bg-emerald-600 hover:bg-emerald-500"
                      : "bg-red-600 hover:bg-red-500"
                  }`}
                >
                  {IS_DEMO
                    ? "Submit Disabled (Read-Only Demo)"
                    : placeMutation.isPending
                      ? "Submitting…"
                      : preview.dry_run
                        ? `Confirm Dry-Run ${preview.side}`
                        : `Confirm Live ${preview.side}`}
                </button>
              </div>
            </div>
          ) : (
            /* Step 1: Order Entry Form */
            <div className="space-y-4">
              {/* Account selector */}
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-gray-400">Account</label>
                <select
                  value={accountId}
                  onChange={(e) => setAccountId(e.target.value)}
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm text-gray-100 outline-none focus:border-indigo-500"
                >
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      [{a.broker_name || "Broker"}] {a.name} — Cash {usd(a.cash_value, 0)}
                      {a.tradable ? " · Trade Ready" : " · Read-Only"}
                    </option>
                  ))}
                </select>
                {selectedAccount && !selectedAccount.tradable && (
                  <p className="text-[11px] text-amber-400/90">
                    {selectedAccount.disabled
                      ? `${selectedAccount.broker_name} auth is expired — Dry Run works, or reconnect in Settings.`
                      : `${selectedAccount.broker_name} is read-only — Dry Run works; upgrade to Trade in Settings for live orders.`}
                  </p>
                )}
              </div>

              {/* Buy / Sell toggle */}
              <div className="grid grid-cols-2 gap-2">
                {(["BUY", "SELL"] as const).map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => setSide(s)}
                    className={`rounded-lg py-2 text-sm font-semibold transition-colors ${
                      side === s
                        ? s === "BUY"
                          ? "bg-emerald-600 text-white"
                          : "bg-red-600 text-white"
                        : "border border-gray-700 bg-gray-800 text-gray-400 hover:text-gray-200"
                    }`}
                  >
                    {s}
                  </button>
                ))}
              </div>

              {/* Symbol & Live Quote Bar */}
              <div className="space-y-2">
                <label className="text-xs font-medium text-gray-400">Ticker Symbol</label>
                <input
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                  placeholder="e.g. AAPL, NVDA, MSFT"
                  className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm font-medium uppercase tracking-wide outline-none focus:border-indigo-500"
                />

                {/* Quote strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-gray-800 bg-gray-950/60 px-3 py-2 text-xs">
                  {quoteLoading ? (
                    <span className="text-gray-400">Fetching quote…</span>
                  ) : quote ? (
                    <>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-white tabular-nums">
                          Last {usd(quote.last_price)}
                        </span>
                        {quote.change_pct != null && (
                          <span
                            className={`tabular-nums ${
                              quote.change_pct >= 0 ? "text-emerald-400" : "text-red-400"
                            }`}
                          >
                            {quote.change_pct >= 0 ? "+" : ""}
                            {quote.change_pct.toFixed(2)}%
                          </span>
                        )}
                        <span className="text-[10px] uppercase text-gray-500">({quote.source})</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        {quote.bid != null && (
                          <button
                            type="button"
                            onClick={() => {
                              setOrderType("limit");
                              setLimitPrice(quote.bid!.toFixed(2));
                            }}
                            className="rounded border border-emerald-800/70 bg-emerald-950/40 px-2 py-0.5 text-[11px] text-emerald-300 hover:bg-emerald-900/50 tabular-nums"
                          >
                            Bid {usd(quote.bid)}
                          </button>
                        )}
                        {quote.ask != null && (
                          <button
                            type="button"
                            onClick={() => {
                              setOrderType("limit");
                              setLimitPrice(quote.ask!.toFixed(2));
                            }}
                            className="rounded border border-red-800/70 bg-red-950/40 px-2 py-0.5 text-[11px] text-red-300 hover:bg-red-900/50 tabular-nums"
                          >
                            Ask {usd(quote.ask)}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            if (orderType === "market") setOrderType("limit");
                            setLimitPrice(quote.last_price.toFixed(2));
                          }}
                          className="rounded border border-gray-700 bg-gray-800 px-2 py-0.5 text-[11px] text-gray-300 hover:bg-gray-700"
                        >
                          Use Last
                        </button>
                      </div>
                    </>
                  ) : quoteError ? (
                    <span className="text-gray-500">Quote unavailable</span>
                  ) : (
                    <span className="text-gray-500">Enter a ticker to load live quote</span>
                  )}
                </div>
              </div>

              {/* Order Type */}
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-gray-400">Order Type</label>
                <div className="grid grid-cols-4 gap-1.5">
                  {(
                    [
                      { k: "market", label: "Market" },
                      { k: "limit", label: "Limit" },
                      { k: "stop", label: "Stop" },
                      { k: "stop_limit", label: "Stop-Limit" },
                    ] as const
                  ).map(({ k, label }) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setOrderType(k)}
                      className={`rounded-lg py-1.5 text-xs font-medium transition-colors ${
                        orderType === k
                          ? "bg-indigo-600 text-white"
                          : "border border-gray-700 bg-gray-800 text-gray-300 hover:bg-gray-700"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Quantity + Prices */}
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-medium text-gray-400">Shares</label>
                    {side === "SELL" && heldUnits != null && heldUnits > 0 && (
                      <div className="flex gap-1">
                        {[0.25, 0.5, 1].map((frac) => (
                          <button
                            key={frac}
                            type="button"
                            onClick={() => applySellFraction(frac)}
                            className="rounded bg-gray-800 px-1.5 py-0.5 text-[10px] text-gray-300 hover:bg-gray-700"
                          >
                            {Math.round(frac * 100)}%
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                    className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm tabular-nums outline-none focus:border-indigo-500"
                  />
                </div>

                {(orderType === "limit" || orderType === "stop_limit") && (
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-gray-400">Limit Price ($)</label>
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={limitPrice}
                      onChange={(e) => setLimitPrice(e.target.value)}
                      placeholder="0.00"
                      className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm tabular-nums outline-none focus:border-indigo-500"
                    />
                  </div>
                )}

                {(orderType === "stop" || orderType === "stop_limit") && (
                  <div className="space-y-1">
                    <label className="text-xs font-medium text-gray-400">Stop Trigger ($)</label>
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      value={stopPrice}
                      onChange={(e) => setStopPrice(e.target.value)}
                      placeholder="0.00"
                      className="w-full rounded-lg border border-gray-700 bg-gray-800 px-3 py-2 text-sm tabular-nums outline-none focus:border-indigo-500"
                    />
                  </div>
                )}
              </div>

              {/* Time in Force & Extended Hours */}
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <div className="flex items-center gap-2">
                  <span className="text-xs text-gray-400">TIF:</span>
                  {(["day", "gtc"] as const).map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => setTimeInForce(t)}
                      className={`rounded px-2.5 py-1 text-xs font-medium uppercase ${
                        timeInForce === t
                          ? "bg-gray-700 text-white"
                          : "bg-gray-800/70 text-gray-400 hover:text-gray-200"
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>

                <label className="flex items-center gap-2 text-xs text-gray-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={extendedHours}
                    disabled={!allowExtended}
                    onChange={(e) => setExtendedHours(e.target.checked)}
                    className="accent-indigo-500"
                  />
                  <span className={!allowExtended ? "text-gray-500" : ""}>
                    Extended Hours {!allowExtended && "(disabled)"}
                  </span>
                </label>
              </div>

              {/* Footer */}
              <div className="flex items-center justify-between border-t border-gray-800 pt-3">
                <div className="text-xs text-gray-400">
                  Max Cap:{" "}
                  <span className="font-medium text-gray-200 tabular-nums">
                    {usd(settings?.max_order_notional ?? 10000, 0)}
                  </span>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={onClose}
                    className="rounded-lg border border-gray-700 px-4 py-2 text-sm text-gray-300 hover:bg-gray-800"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={() => previewMutation.mutate()}
                    disabled={!accountId || !symbol.trim() || previewMutation.isPending}
                    className="rounded-lg bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
                  >
                    {previewMutation.isPending ? "Checking…" : "Review Order →"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

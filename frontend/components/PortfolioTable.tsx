"use client";

import { useState, useRef } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { IS_DEMO } from "@/lib/demo";
import type { Position, Group, TickerTradeStats } from "@/lib/types";
import { useHideAmounts, HIDDEN } from "@/lib/hideAmounts";
import { BrokerBadge } from "./BrokerBadge";
import type { TradePreset } from "./TradeModal";

interface Props {
  positions: Position[];
  showAccount?: boolean;
  groups?: Group[];
  tradeStats?: Record<string, TickerTradeStats>;
  tradeN?: number;
  onTrade?: (preset: TradePreset) => void;
}

type SortKey = keyof Position;
type CycleSortMode = "abs_desc" | "abs_asc" | "pct_desc" | "pct_asc";
const CYCLE: CycleSortMode[] = ["abs_desc", "abs_asc", "pct_desc", "pct_asc"];
const CYCLE_LABELS: Record<CycleSortMode, string> = {
  abs_desc: "$↓", abs_asc: "$↑", pct_desc: "%↓", pct_asc: "%↑",
};

// ── Formatters ──────────────────────────────────────────────────────────────

function usd(n: number | null | undefined, decimals = 2) {
  if (n == null) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", minimumFractionDigits: decimals, maximumFractionDigits: decimals,
  }).format(n);
}

function pct(n: number | null | undefined) {
  if (n == null) return "—";
  return `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
}

function units(n: number) {
  return n % 1 === 0 ? n.toString() : n.toFixed(4);
}

// ── Sub-components ───────────────────────────────────────────────────────────

function PnlCell({ value, p }: { value: number; p: number }) {
  const { hide } = useHideAmounts();
  const pos = value >= 0;
  return (
    <div className={pos ? "text-emerald-400" : "text-red-400"}>
      <div className="tabular-nums">{hide ? HIDDEN : usd(value)}</div>
      <div className="text-xs opacity-70">{hide ? HIDDEN : pct(p)}</div>
    </div>
  );
}

function ChgCell({ value }: { value: number | null }) {
  if (value == null) return <span className="text-gray-600">—</span>;
  return <span className={`tabular-nums ${value >= 0 ? "text-emerald-400" : "text-red-400"}`}>{pct(value)}</span>;
}

function DayChgCell({ pos }: { pos: Position }) {
  const { hide } = useHideAmounts();
  const { day_change_pct, price, prev_close, units } = pos;
  if (day_change_pct == null || prev_close == null) return <span className="text-gray-600">—</span>;
  const dayDollar = (price - prev_close) * units;
  const color = day_change_pct >= 0 ? "text-emerald-400" : "text-red-400";
  return (
    <div className={color}>
      <div className="tabular-nums">{hide ? HIDDEN : usd(dayDollar)}</div>
      <div className="text-xs opacity-70">{hide ? HIDDEN : pct(day_change_pct)}</div>
    </div>
  );
}

function RsiCell({ value }: { value: number | null }) {
  if (value == null) return <span className="text-gray-600">—</span>;
  const color =
    value <= 35 ? "text-emerald-400" :
    value >= 75 ? "text-red-400" :
    value >= 65 ? "text-amber-400" : "text-gray-300";
  return <span className={`tabular-nums font-medium ${color}`}>{value.toFixed(1)}</span>;
}

function WeekRange({ lo, hi, current }: { lo: number | null; hi: number | null; current: number }) {
  if (!lo || !hi || hi <= lo) return <span className="text-gray-600">—</span>;
  const pct = Math.min(Math.max((current - lo) / (hi - lo), 0), 1);
  return (
    <div className="min-w-[80px] space-y-0.5">
      <div className="relative h-1.5 w-full rounded-full bg-gray-700">
        <div
          className="absolute top-0 h-full w-1.5 -translate-x-1/2 rounded-full bg-indigo-400"
          style={{ left: `${pct * 100}%` }}
        />
      </div>
      <div className="flex justify-between text-[10px] text-gray-500">
        <span>{usd(lo, 0)}</span>
        <span>{usd(hi, 0)}</span>
      </div>
    </div>
  );
}

function TypeBadge({ type }: { type: string }) {
  const colors: Record<string, string> = {
    stock: "bg-blue-900/60 text-blue-300",
    etf: "bg-purple-900/60 text-purple-300",
    option: "bg-amber-900/60 text-amber-300",
    spread: "bg-violet-900/60 text-violet-300",
    crypto: "bg-orange-900/60 text-orange-300",
    adr: "bg-teal-900/60 text-teal-300",
    other: "bg-gray-800 text-gray-400",
  };
  return (
    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${colors[type] ?? colors.other}`}>
      {type}
    </span>
  );
}

// ── Inline note editor ───────────────────────────────────────────────────────

function NoteCell({ pos, onSaved }: { pos: Position; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [val, setVal]         = useState(pos.note ?? "");
  const ref = useRef<HTMLTextAreaElement>(null);

  const save = useMutation({
    mutationFn: () =>
      api.notes.upsert({ ticker: pos.ticker, account_id: pos.account_id, note_text: val }),
    onSuccess: onSaved,
  });

  if (IS_DEMO) {
    return pos.note
      ? <span className="text-xs text-gray-300 line-clamp-1" title={pos.note}>{pos.note}</span>
      : <span className="text-xs text-gray-600">—</span>;
  }

  if (!editing) {
    return (
      <button
        onClick={() => { setEditing(true); setTimeout(() => ref.current?.focus(), 50); }}
        className="w-full text-left"
      >
        {pos.note
          ? <span className="text-xs text-gray-300 line-clamp-1">{pos.note}</span>
          : <span className="text-xs text-gray-600 hover:text-gray-400">+ add note</span>}
      </button>
    );
  }
  return (
    <div className="space-y-1">
      <textarea
        ref={ref}
        value={val}
        onChange={e => setVal(e.target.value)}
        rows={2}
        className="w-full rounded border border-gray-700 bg-gray-800 px-2 py-1 text-xs outline-none focus:border-indigo-500 resize-none"
      />
      <div className="flex gap-1">
        <button
          onClick={() => { save.mutate(); setEditing(false); }}
          className="rounded bg-indigo-600 px-2 py-0.5 text-xs hover:bg-indigo-500"
        >Save</button>
        <button onClick={() => setEditing(false)} className="rounded px-2 py-0.5 text-xs text-gray-400 hover:bg-gray-800">Cancel</button>
      </div>
    </div>
  );
}

// ── Group assignment cell ────────────────────────────────────────────────────

function GroupCell({ pos, groups, onChanged }: { pos: Position; groups: Group[]; onChanged: () => void }) {
  const qc = useQueryClient();

  const assign = useMutation({
    mutationFn: (groupId: string | null) =>
      api.groups.assign({ ticker: pos.ticker, group_id: groupId }),

    // Optimistically update the cached portfolio before the request completes
    onMutate: async (groupId) => {
      const group = groups.find(g => g.id === groupId) ?? null;
      // Patch every matching portfolio query entry
      qc.setQueriesData<import("@/lib/types").PortfolioResponse>(
        { queryKey: ["portfolio"], exact: false },
        (old) => {
          if (!old) return old;
          return {
            ...old,
            positions: old.positions.map(p =>
              p.ticker === pos.ticker
                ? { ...p, group_id: groupId, group_name: group?.name ?? null, group_color: group?.color ?? null }
                : p
            ),
          };
        }
      );
    },

    // On error revert by invalidating so the server state is fetched fresh
    onError: () => {
      qc.invalidateQueries({ queryKey: ["portfolio"] });
    },
  });

  const allGroups = groups;

  if (IS_DEMO) {
    return pos.group_name ? (
      <span className="text-xs font-medium" style={{ color: pos.group_color ?? undefined }}>
        {pos.group_name}
      </span>
    ) : (
      <span className="text-xs text-gray-600">—</span>
    );
  }

  return (
    <select
      value={pos.group_id ?? ""}
      onChange={e => assign.mutate(e.target.value || null)}
      className="w-full rounded border border-transparent bg-transparent text-xs outline-none hover:border-gray-700 focus:border-indigo-500 focus:bg-gray-800 cursor-pointer"
      style={{ color: pos.group_color ?? undefined }}
    >
      <option value="">— no group —</option>
      {allGroups.map(g => (
        <option key={g.id} value={g.id} style={{ color: g.color }}>{g.name}</option>
      ))}
    </select>
  );
}

// ── Column config ────────────────────────────────────────────────────────────

const ALL_COLUMNS = [
  { key: "ticker",       label: "Ticker",      default: true,  always: true  as const },
  { key: "asset_type",   label: "Type",        default: true,  always: false as const },
  { key: "broker_name",  label: "Broker",      default: true,  always: false as const },
  { key: "account_name", label: "Account",     default: false, always: false as const },
  { key: "units",        label: "Units",       default: true,  always: false as const },
  { key: "price",        label: "Price",       default: true,  always: false as const },
  { key: "day_change_pct", label: "Day Change", default: true,  always: false as const },
  { key: "average_purchase_price", label: "Avg Cost", default: true, always: false as const },
  { key: "market_value", label: "Value",       default: true,  always: false as const },
  { key: "unrealized_pnl", label: "P&L",       default: true,  always: true  as const },
  { key: "rsi",          label: "RSI",         default: true,  always: false as const },
  { key: "week_52",      label: "52-Wk Range", default: true,  always: false as const },
  { key: "sector",       label: "Sector",      default: false, always: false as const },
  { key: "one_week_change",  label: "1W",         default: false, always: false as const },
  { key: "one_month_change", label: "1M",         default: false, always: false as const },
  { key: "one_year_change",  label: "1Y",         default: true,  always: false as const },
  { key: "pe_ratio",         label: "P/E",        default: false, always: false as const },
  { key: "ps_ratio",         label: "P/S",        default: false, always: false as const },
  { key: "revenue_growth",   label: "Rev Growth", default: false, always: false as const },
  { key: "last_n_buys",      label: "Buys",       default: false, always: false as const },
  { key: "last_n_sells",     label: "Sells",      default: false, always: false as const },
  { key: "group_name",       label: "Group",      default: true,  always: false as const },
  { key: "note",             label: "Note",       default: false, always: false as const },
  { key: "trade",            label: "Trade",      default: true,  always: false as const },
] as const;

type ColKey = typeof ALL_COLUMNS[number]["key"];

// ── Position row (shared by flat and grouped views) ──────────────────────────

function PositionRow({
  pos, col, groups, invalidate, indent, tradeStats, tradeN = 5, totalValue = 0, onTrade,
}: {
  pos: Position;
  col: (k: ColKey) => boolean;
  groups: Group[];
  invalidate: () => void;
  indent: boolean;
  tradeStats?: Record<string, TickerTradeStats>;
  tradeN?: number;
  totalValue?: number;
  onTrade?: (preset: TradePreset) => void;
}) {
  const { hide } = useHideAmounts();
  return (
    <tr className="hover:bg-gray-900/50 transition-colors">
      <td className={`px-3 py-2 ${indent ? "pl-8" : ""}`}>
        {pos.asset_type !== "option" ? (
          <Link href={`/analysis/${pos.ticker}`} className="font-medium hover:text-indigo-400 transition-colors">
            {pos.ticker}
          </Link>
        ) : (
          <div className="font-medium">{pos.ticker}</div>
        )}
        <div className="max-w-[160px] truncate text-xs text-gray-400">
          {pos.asset_type === "option"
            ? `${pos.option_type} $${pos.strike_price} ${pos.expiry_date?.slice(0, 10)} (${pos.days_to_expiry}d)`
            : pos.description}
        </div>
      </td>
      {col("asset_type")   && <td className="px-3 py-2"><TypeBadge type={pos.asset_type} /></td>}
      {col("broker_name")  && <td className="px-3 py-2"><BrokerBadge broker={pos.broker_name} compact /></td>}
      {col("account_name") && <td className="px-3 py-2 text-xs text-gray-400">{pos.account_name}</td>}
      {col("units")        && <td className="px-3 py-2 tabular-nums">{hide ? HIDDEN : units(pos.units)}</td>}
      {col("price")        && <td className="px-3 py-2 tabular-nums">{hide ? HIDDEN : usd(pos.price)}</td>}
      {col("day_change_pct") && <td className="px-3 py-2"><DayChgCell pos={pos} /></td>}
      {col("average_purchase_price") && (
        <td className="px-3 py-2 tabular-nums">{hide ? HIDDEN : (pos.average_purchase_price ? usd(pos.average_purchase_price) : "—")}</td>
      )}
      {col("market_value") && (
        <td className="px-3 py-2">
          <div className="tabular-nums font-medium">{hide ? HIDDEN : usd(pos.market_value)}</div>
          {totalValue > 0 && <div className="text-xs opacity-60 tabular-nums">{(pos.market_value / totalValue * 100).toFixed(1)}%</div>}
        </td>
      )}
      {col("unrealized_pnl") && (
        <td className="px-3 py-2">
          {pos.average_purchase_price
            ? <PnlCell value={pos.unrealized_pnl} p={pos.unrealized_pnl_pct} />
            : <span className="text-gray-500">—</span>}
        </td>
      )}
      {col("rsi")     && <td className="px-3 py-2"><RsiCell value={pos.rsi} /></td>}
      {col("week_52") && <td className="px-3 py-2"><WeekRange lo={pos.week_52_low} hi={pos.week_52_high} current={pos.price} /></td>}
      {col("sector")  && <td className="px-3 py-2 text-xs text-gray-400">{pos.sector ?? "—"}</td>}
      {col("one_week_change")  && <td className="px-3 py-2"><ChgCell value={pos.one_week_change} /></td>}
      {col("one_month_change") && <td className="px-3 py-2"><ChgCell value={pos.one_month_change} /></td>}
      {col("one_year_change")  && <td className="px-3 py-2"><ChgCell value={pos.one_year_change} /></td>}
      {col("pe_ratio")       && <td className="px-3 py-2 tabular-nums text-gray-300">{pos.pe_ratio != null ? pos.pe_ratio.toFixed(1) : "—"}</td>}
      {col("ps_ratio")       && <td className="px-3 py-2 tabular-nums text-gray-300">{pos.ps_ratio != null ? pos.ps_ratio.toFixed(2) : "—"}</td>}
      {col("revenue_growth") && <td className="px-3 py-2"><ChgCell value={pos.revenue_growth} /></td>}
      {col("last_n_buys") && (
        <td className="px-3 py-2 tabular-nums text-xs">
          {(() => {
            const s = tradeStats?.[pos.ticker]?.buys;
            if (!s) return <span className="text-gray-600">—</span>;
            if (hide) return <span className="text-emerald-400">{HIDDEN}</span>;
            return <span className="text-emerald-400">{`$${s.avg_price.toFixed(2)} × ${s.total_qty % 1 === 0 ? s.total_qty : s.total_qty.toFixed(3)}`}</span>;
          })()}
        </td>
      )}
      {col("last_n_sells") && (
        <td className="px-3 py-2 tabular-nums text-xs">
          {(() => {
            const s = tradeStats?.[pos.ticker]?.sells;
            if (!s) return <span className="text-gray-600">—</span>;
            if (hide) return <span className="text-red-400">{HIDDEN}</span>;
            return <span className="text-red-400">{`$${s.avg_price.toFixed(2)} × ${s.total_qty % 1 === 0 ? s.total_qty : s.total_qty.toFixed(3)}`}</span>;
          })()}
        </td>
      )}
      {col("group_name") && (
        <td className="px-3 py-2 min-w-[110px]">
          {pos.asset_type === "cash"
            ? <span className="text-xs text-gray-600">—</span>
            : groups.length > 0
              ? <GroupCell pos={pos} groups={groups} onChanged={invalidate} />
              : pos.group_name
                ? <span className="rounded-full px-2 py-0.5 text-xs font-medium" style={{ backgroundColor: pos.group_color + "33", color: pos.group_color ?? undefined }}>{pos.group_name}</span>
                : <span className="text-xs text-gray-600">—</span>}
        </td>
      )}
      {col("note") && (
        <td className="px-3 py-2 min-w-[140px]">
          <NoteCell pos={pos} onSaved={invalidate} />
        </td>
      )}
      {col("trade") && (
        <td className="px-3 py-2 whitespace-nowrap">
          {onTrade && pos.asset_type !== "option" && pos.asset_type !== "cash" && pos.asset_type !== "crypto" ? (
            <div className="flex items-center gap-1">
              <button
                onClick={() =>
                  onTrade({
                    accountId: pos.account_id,
                    symbol: pos.ticker,
                    side: "BUY",
                    heldUnits: pos.units,
                    currentPrice: pos.price,
                  })
                }
                className="rounded border border-emerald-800/70 bg-emerald-950/50 px-2 py-0.5 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-900/60"
              >
                Buy
              </button>
              <button
                onClick={() =>
                  onTrade({
                    accountId: pos.account_id,
                    symbol: pos.ticker,
                    side: "SELL",
                    heldUnits: pos.units,
                    currentPrice: pos.price,
                  })
                }
                className="rounded border border-red-800/70 bg-red-950/50 px-2 py-0.5 text-[11px] font-semibold text-red-300 hover:bg-red-900/60"
              >
                Sell
              </button>
            </div>
          ) : (
            <span className="text-xs text-gray-600">—</span>
          )}
        </td>
      )}
    </tr>
  );
}

// ── Spread grouping ───────────────────────────────────────────────────────────

type DisplayItem =
  | { kind: "position"; pos: Position }
  | { kind: "spread_header"; legs: Position[]; spreadKey: string; expanded: boolean }
  | { kind: "spread_leg"; pos: Position; spreadKey: string };

// Group options sharing (ticker, account_id, expiry_date) with 2+ legs into spreads.
// Returns a flat list of DisplayItems preserving original sort order of non-spread rows.
function buildDisplayList(
  sorted: Position[],
  expandedSpreads: Set<string>,
): DisplayItem[] {
  // Find option groups that qualify as spreads
  const optionGroups = new Map<string, Position[]>();
  for (const pos of sorted) {
    if (pos.asset_type !== "option" || !pos.expiry_date) continue;
    const key = `${pos.ticker}__${pos.account_id}__${pos.expiry_date}`;
    if (!optionGroups.has(key)) optionGroups.set(key, []);
    optionGroups.get(key)!.push(pos);
  }
  const spreadKeys = new Set(
    [...optionGroups.entries()].filter(([, legs]) => legs.length >= 2).map(([k]) => k)
  );

  const result: DisplayItem[] = [];
  const emittedSpreads = new Set<string>();

  for (const pos of sorted) {
    if (pos.asset_type !== "option" || !pos.expiry_date) {
      result.push({ kind: "position", pos });
      continue;
    }
    const key = `${pos.ticker}__${pos.account_id}__${pos.expiry_date}`;
    if (!spreadKeys.has(key)) {
      result.push({ kind: "position", pos });
      continue;
    }
    if (!emittedSpreads.has(key)) {
      emittedSpreads.add(key);
      const legs = optionGroups.get(key)!;
      const expanded = expandedSpreads.has(key);
      result.push({ kind: "spread_header", legs, spreadKey: key, expanded });
      if (expanded) {
        for (const leg of legs) result.push({ kind: "spread_leg", pos: leg, spreadKey: key });
      }
    }
  }
  return result;
}

function spreadLabel(legs: Position[]): string {
  const sorted = [...legs].sort((a, b) => (a.strike_price ?? 0) - (b.strike_price ?? 0));
  const parts = sorted.map(l => `${l.option_type} $${l.strike_price}`);
  const expiry = legs[0].expiry_date?.slice(0, 10) ?? "";
  const dte = legs[0].days_to_expiry;
  return `${parts.join(" / ")}  ${expiry}${dte != null ? ` (${dte}d)` : ""}`;
}

function SpreadRow({
  legs, spreadKey, expanded, onToggle, col, totalValue: portfolioTotal = 0,
}: {
  legs: Position[];
  spreadKey: string;
  expanded: boolean;
  onToggle: (key: string) => void;
  col: (k: ColKey) => boolean;
  totalValue?: number;
}) {
  const { hide } = useHideAmounts();
  const totalValue  = legs.reduce((s, l) => s + l.market_value, 0);

  // P&L: only meaningful if at least one leg has a known cost basis
  const hasCostBasis = legs.some(l => l.average_purchase_price && l.average_purchase_price > 0);
  const totalPnl    = hasCostBasis ? legs.reduce((s, l) => s + l.unrealized_pnl, 0) : null;
  const totalCost   = totalPnl != null ? totalValue - totalPnl : null;
  const pnlPct      = (totalPnl != null && totalCost && totalCost !== 0)
    ? totalPnl / Math.abs(totalCost) * 100 : null;

  // Day change: only meaningful if at least one leg has prev_close
  const legsWithPrevClose = legs.filter(l => l.prev_close != null && l.prev_close > 0);
  const dayDollar = legsWithPrevClose.length > 0
    ? legsWithPrevClose.reduce((s, l) => s + (l.price - l.prev_close!) * l.units, 0)
    : null;
  const dayPctLegs = legs.filter(l => l.day_change_pct != null);
  const dayPct = dayPctLegs.length > 0
    ? dayPctLegs.reduce((s, l) => s + l.day_change_pct!, 0) / dayPctLegs.length
    : null;

  const ticker = legs[0].ticker;

  return (
    <tr
      className="cursor-pointer hover:bg-gray-900/50 transition-colors bg-gray-900/20"
      onClick={() => onToggle(spreadKey)}
    >
      <td className="px-3 py-2">
        <div className="flex items-center gap-1.5 font-medium">
          <span className="text-gray-400 text-xs">{expanded ? "▼" : "▶"}</span>
          <Link
            href={`/analysis/${ticker}`}
            className="hover:text-indigo-400 transition-colors"
            onClick={e => e.stopPropagation()}
          >
            {ticker}
          </Link>
        </div>
        <div className="max-w-[200px] truncate text-xs text-gray-400">{spreadLabel(legs)}</div>
      </td>
      {col("asset_type")   && <td className="px-3 py-2"><TypeBadge type="spread" /></td>}
      {col("broker_name")  && <td className="px-3 py-2"><BrokerBadge broker={legs[0].broker_name} compact /></td>}
      {col("account_name") && <td className="px-3 py-2 text-xs text-gray-400">{legs[0].account_name}</td>}
      {col("units")        && <td className="px-3 py-2 tabular-nums text-gray-500">—</td>}
      {col("price")        && <td className="px-3 py-2 tabular-nums text-gray-500">—</td>}
      {col("day_change_pct") && (
        <td className="px-3 py-2">
          {dayDollar != null
            ? <div className={dayDollar >= 0 ? "text-emerald-400" : "text-red-400"}>
                <div className="tabular-nums">{hide ? HIDDEN : usd(dayDollar)}</div>
                <div className="text-xs opacity-70">{hide ? HIDDEN : pct(dayPct)}</div>
              </div>
            : <span className="text-gray-600">—</span>}
        </td>
      )}
      {col("average_purchase_price") && <td className="px-3 py-2 tabular-nums text-gray-500">—</td>}
      {col("market_value") && (
        <td className="px-3 py-2">
          <div className="tabular-nums font-medium">{hide ? HIDDEN : usd(totalValue)}</div>
          {portfolioTotal > 0 && <div className="text-xs opacity-60 tabular-nums">{(totalValue / portfolioTotal * 100).toFixed(1)}%</div>}
        </td>
      )}
      {col("unrealized_pnl") && (
        <td className="px-3 py-2">
          {totalPnl != null
            ? <div className={totalPnl >= 0 ? "text-emerald-400" : "text-red-400"}>
                <div className="tabular-nums">{hide ? HIDDEN : usd(totalPnl)}</div>
                <div className="text-xs opacity-70">{hide ? HIDDEN : pct(pnlPct)}</div>
              </div>
            : <span className="text-gray-600">—</span>}
        </td>
      )}
      {col("rsi")              && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("week_52")          && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("sector")           && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("one_week_change")  && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("one_month_change") && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("one_year_change")  && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("pe_ratio")         && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("ps_ratio")         && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("revenue_growth")   && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("last_n_buys")      && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("last_n_sells")     && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("group_name")       && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("note")             && <td className="px-3 py-2 text-gray-500">—</td>}
      {col("trade")            && <td className="px-3 py-2 text-gray-500">—</td>}
    </tr>
  );
}

// ── Grouped rows renderer ─────────────────────────────────────────────────────

function GroupedRows({
  sorted, groups, totalValue, collapsed, onToggle, col, invalidate, tradeStats, tradeN = 5,
  expandedSpreads, onToggleSpread, onTrade,
}: {
  sorted: Position[];
  groups: Group[];
  totalValue: number;
  collapsed: Set<string>;
  onToggle: (id: string) => void;
  col: (k: ColKey) => boolean;
  invalidate: () => void;
  tradeStats?: Record<string, TickerTradeStats>;
  tradeN?: number;
  expandedSpreads: Set<string>;
  onToggleSpread: (key: string) => void;
  onTrade?: (preset: TradePreset) => void;
}) {
  const { hide } = useHideAmounts();
  // Build map: group_id → positions (preserves sorted order)
  const buckets = new Map<string, Position[]>();
  const ungrouped: Position[] = [];

  for (const pos of sorted) {
    if (pos.group_id) {
      if (!buckets.has(pos.group_id)) buckets.set(pos.group_id, []);
      buckets.get(pos.group_id)!.push(pos);
    } else {
      ungrouped.push(pos);
    }
  }

  // Column span count (for empty cells in group header)
  const colCount = 1
    + (col("asset_type") ? 1 : 0)
    + (col("broker_name") ? 1 : 0)
    + (col("account_name") ? 1 : 0)
    + (col("units") ? 1 : 0)
    + (col("price") ? 1 : 0)
    + (col("day_change_pct") ? 1 : 0)
    + (col("average_purchase_price") ? 1 : 0)
    + (col("market_value") ? 1 : 0)
    + (col("unrealized_pnl") ? 1 : 0)
    + (col("rsi") ? 1 : 0)
    + (col("week_52") ? 1 : 0)
    + (col("sector") ? 1 : 0)
    + (col("one_week_change") ? 1 : 0)
    + (col("one_month_change") ? 1 : 0)
    + (col("one_year_change") ? 1 : 0)
    + (col("pe_ratio") ? 1 : 0)
    + (col("ps_ratio") ? 1 : 0)
    + (col("revenue_growth") ? 1 : 0)
    + (col("last_n_buys") ? 1 : 0)
    + (col("last_n_sells") ? 1 : 0)
    + (col("group_name") ? 1 : 0)
    + (col("note") ? 1 : 0)
    + (col("trade") ? 1 : 0);

  const rows: React.ReactNode[] = [];

  // Render each group
  for (const [groupId, groupPositions] of buckets.entries()) {
    const group = groups.find(g => g.id === groupId);
    const name  = group?.name ?? "Unknown Group";
    const color = group?.color ?? "#6366f1";
    const isCollapsed = collapsed.has(groupId);

    const grpValue = groupPositions.reduce((s, p) => s + p.market_value, 0);
    const grpPnl   = groupPositions.reduce((s, p) => s + p.unrealized_pnl, 0);
    const grpCost  = grpValue - grpPnl;
    const retPct   = grpCost !== 0 ? grpPnl / grpCost * 100 : 0;
    const portPct  = totalValue > 0 ? grpValue / totalValue * 100 : 0;

    rows.push(
      <tr
        key={`grp-${groupId}`}
        className="cursor-pointer select-none border-t-2 border-gray-700 bg-gray-800/70 hover:bg-gray-800"
        onClick={() => onToggle(groupId)}
      >
        {/* Name + chevron */}
        <td className="px-3 py-2.5" colSpan={
          1
          + (col("asset_type") ? 1 : 0)
          + (col("broker_name") ? 1 : 0)
          + (col("account_name") ? 1 : 0)
          + (col("units") ? 1 : 0)
          + (col("price") ? 1 : 0)
          + (col("day_change_pct") ? 1 : 0)
          + (col("average_purchase_price") ? 1 : 0)
        }>
          <div className="flex items-center gap-2">
            <span className="text-gray-400">{isCollapsed ? "▶" : "▼"}</span>
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: color }} />
            <span className="font-semibold text-white">{name}</span>
            <span className="text-xs text-gray-400">({groupPositions.length})</span>
          </div>
        </td>
        {/* Value */}
        {col("market_value") && (
          <td className="px-3 py-2.5 tabular-nums font-semibold text-white">{hide ? HIDDEN : usd(grpValue, 0)}</td>
        )}
        {/* P&L */}
        {col("unrealized_pnl") && (
          <td className="px-3 py-2.5">
            <div className={grpPnl >= 0 ? "text-emerald-400" : "text-red-400"}>
              <div className="tabular-nums font-semibold">{hide ? HIDDEN : usd(grpPnl, 0)}</div>
              <div className="text-xs opacity-70">{hide ? HIDDEN : `${retPct >= 0 ? "+" : ""}${retPct.toFixed(2)}%`}</div>
            </div>
          </td>
        )}
        {/* Remaining columns — show portfolio % in the last slot, rest empty */}
        <td
          className="px-3 py-2.5 text-xs text-gray-400 tabular-nums"
          colSpan={colCount - 1
            - (col("market_value") ? 1 : 0)
            - (col("unrealized_pnl") ? 1 : 0)
            - (col("asset_type") ? 1 : 0)
            - (col("broker_name") ? 1 : 0)
            - (col("account_name") ? 1 : 0)
            - (col("units") ? 1 : 0)
            - (col("price") ? 1 : 0)
            - (col("day_change_pct") ? 1 : 0)
            - (col("average_purchase_price") ? 1 : 0)
          }
        >
          {portPct.toFixed(1)}% of portfolio
        </td>
      </tr>
    );

    if (!isCollapsed) {
      const groupDisplay = buildDisplayList(groupPositions, expandedSpreads);
      groupDisplay.forEach((item, i) => {
        if (item.kind === "spread_header") {
          rows.push(<SpreadRow key={item.spreadKey} legs={item.legs} spreadKey={item.spreadKey} expanded={item.expanded} onToggle={onToggleSpread} col={col} totalValue={totalValue} />);
        } else if (item.kind === "spread_leg") {
          rows.push(<PositionRow key={`leg-${item.pos.ticker}-${item.pos.strike_price}-${i}`} pos={item.pos} col={col} groups={groups} invalidate={invalidate} indent tradeStats={tradeStats} tradeN={tradeN} totalValue={totalValue} onTrade={onTrade} />);
        } else {
          rows.push(<PositionRow key={`${groupId}-${item.pos.ticker}-${item.pos.account_id}-${i}`} pos={item.pos} col={col} groups={groups} invalidate={invalidate} indent tradeStats={tradeStats} tradeN={tradeN} totalValue={totalValue} onTrade={onTrade} />);
        }
      });
    }
  }

  // Ungrouped section
  if (ungrouped.length > 0) {
    const ugId = "__ungrouped__";
    const isCollapsed = collapsed.has(ugId);
    const ugValue = ungrouped.reduce((s, p) => s + p.market_value, 0);
    const ugPnl   = ungrouped.reduce((s, p) => s + p.unrealized_pnl, 0);
    const ugCost  = ugValue - ugPnl;
    const retPct  = ugCost !== 0 ? ugPnl / ugCost * 100 : 0;
    const portPct = totalValue > 0 ? ugValue / totalValue * 100 : 0;

    rows.push(
      <tr
        key="grp-ungrouped"
        className="cursor-pointer select-none border-t-2 border-gray-700 bg-gray-800/40 hover:bg-gray-800"
        onClick={() => onToggle(ugId)}
      >
        <td className="px-3 py-2.5" colSpan={
          1
          + (col("asset_type") ? 1 : 0)
          + (col("broker_name") ? 1 : 0)
          + (col("account_name") ? 1 : 0)
          + (col("units") ? 1 : 0)
          + (col("price") ? 1 : 0)
          + (col("day_change_pct") ? 1 : 0)
          + (col("average_purchase_price") ? 1 : 0)
        }>
          <div className="flex items-center gap-2">
            <span className="text-gray-400">{isCollapsed ? "▶" : "▼"}</span>
            <span className="font-semibold text-gray-300">Ungrouped</span>
            <span className="text-xs text-gray-500">({ungrouped.length})</span>
          </div>
        </td>
        {col("market_value") && <td className="px-3 py-2.5 tabular-nums font-semibold text-white">{hide ? HIDDEN : usd(ugValue, 0)}</td>}
        {col("unrealized_pnl") && (
          <td className="px-3 py-2.5">
            <div className={ugPnl >= 0 ? "text-emerald-400" : "text-red-400"}>
              <div className="tabular-nums font-semibold">{hide ? HIDDEN : usd(ugPnl, 0)}</div>
              <div className="text-xs opacity-70">{hide ? HIDDEN : `${retPct >= 0 ? "+" : ""}${retPct.toFixed(2)}%`}</div>
            </div>
          </td>
        )}
        <td
          className="px-3 py-2.5 text-xs text-gray-400 tabular-nums"
          colSpan={colCount - 1
            - (col("market_value") ? 1 : 0)
            - (col("unrealized_pnl") ? 1 : 0)
            - (col("asset_type") ? 1 : 0)
            - (col("broker_name") ? 1 : 0)
            - (col("account_name") ? 1 : 0)
            - (col("units") ? 1 : 0)
            - (col("price") ? 1 : 0)
            - (col("day_change_pct") ? 1 : 0)
            - (col("average_purchase_price") ? 1 : 0)
          }
        >
          {portPct.toFixed(1)}% of portfolio
        </td>
      </tr>
    );

    if (!isCollapsed) {
      const ugDisplay = buildDisplayList(ungrouped, expandedSpreads);
      ugDisplay.forEach((item, i) => {
        if (item.kind === "spread_header") {
          rows.push(<SpreadRow key={item.spreadKey} legs={item.legs} spreadKey={item.spreadKey} expanded={item.expanded} onToggle={onToggleSpread} col={col} totalValue={totalValue} />);
        } else if (item.kind === "spread_leg") {
          rows.push(<PositionRow key={`leg-${item.pos.ticker}-${item.pos.strike_price}-${i}`} pos={item.pos} col={col} groups={groups} invalidate={invalidate} indent tradeStats={tradeStats} tradeN={tradeN} totalValue={totalValue} onTrade={onTrade} />);
        } else {
          rows.push(<PositionRow key={`ungrouped-${item.pos.ticker}-${item.pos.account_id}-${i}`} pos={item.pos} col={col} groups={groups} invalidate={invalidate} indent tradeStats={tradeStats} tradeN={tradeN} totalValue={totalValue} onTrade={onTrade} />);
        }
      });
    }
  }

  if (rows.length === 0) {
    return <tr><td colSpan={20} className="px-3 py-10 text-center text-gray-500">No positions found</td></tr>;
  }

  return <>{rows}</>;
}

// ── Main component ───────────────────────────────────────────────────────────

export function PortfolioTable({ positions, showAccount = false, groups = [], tradeStats, tradeN = 5, onTrade }: Props) {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: ["portfolio"] });
  const { hide } = useHideAmounts();

  const [sortKey, setSortKey]   = useState<SortKey>(() => {
    try { return (localStorage.getItem("portfolio_sort_key") as SortKey) || "market_value"; } catch { return "market_value"; }
  });
  const [sortDir, setSortDir]   = useState<"asc" | "desc">(() => {
    try { return (localStorage.getItem("portfolio_sort_dir") as "asc" | "desc") || "desc"; } catch { return "desc"; }
  });
  const [pnlMode, setPnlMode]       = useState<CycleSortMode>(() => {
    try { return (localStorage.getItem("portfolio_pnl_mode") as CycleSortMode) || "abs_desc"; } catch { return "abs_desc"; }
  });
  const [dayChgMode, setDayChgMode] = useState<CycleSortMode>(() => {
    try { return (localStorage.getItem("portfolio_daychg_mode") as CycleSortMode) || "abs_desc"; } catch { return "abs_desc"; }
  });
  const [filter, setFilter]     = useState("");
  const [showColPicker, setShowColPicker] = useState(false);
  const [groupedView, setGroupedView] = useState<boolean>(() => {
    try { return localStorage.getItem("portfolio_grouped") === "1"; } catch { return false; }
  });
  const [collapsed, setCollapsed] = useState<Set<string>>(() => {
    try { return new Set(JSON.parse(localStorage.getItem("portfolio_collapsed") || "[]")); } catch { return new Set(); }
  });
  const [expandedSpreads, setExpandedSpreads] = useState<Set<string>>(new Set());
  const [visibleCols, setVisibleCols]     = useState<Set<ColKey>>(() => {
    try {
      const saved = localStorage.getItem("portfolio_cols");
      if (saved) return new Set(JSON.parse(saved) as ColKey[]);
    } catch {}
    return new Set(ALL_COLUMNS.filter(c => c.default).map(c => c.key));
  });

  // Force-show account column when showAccount=true
  const effectiveCols = showAccount
    ? new Set([...visibleCols, "account_name" as ColKey])
    : visibleCols;

  function toggleCol(key: ColKey) {
    setVisibleCols(prev => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      try { localStorage.setItem("portfolio_cols", JSON.stringify([...next])); } catch {}
      return next;
    });
  }

  function toggleGroupedView() {
    setGroupedView(v => {
      try { localStorage.setItem("portfolio_grouped", v ? "0" : "1"); } catch {}
      return !v;
    });
  }

  function toggleCollapse(groupId: string) {
    setCollapsed(prev => {
      const next = new Set(prev);
      if (next.has(groupId)) next.delete(groupId); else next.add(groupId);
      try { localStorage.setItem("portfolio_collapsed", JSON.stringify([...next])); } catch {}
      return next;
    });
  }

  function handleSort(key: SortKey) {
    try { localStorage.setItem("portfolio_sort_key", key); } catch {}
    if (key === "unrealized_pnl") {
      setPnlMode(prev => {
        const next = CYCLE[(CYCLE.indexOf(prev) + 1) % CYCLE.length];
        try { localStorage.setItem("portfolio_pnl_mode", next); } catch {}
        return next;
      });
      setSortKey("unrealized_pnl");
      return;
    }
    if (key === "day_change_pct") {
      setDayChgMode(prev => {
        const next = CYCLE[(CYCLE.indexOf(prev) + 1) % CYCLE.length];
        try { localStorage.setItem("portfolio_daychg_mode", next); } catch {}
        return next;
      });
      setSortKey("day_change_pct");
      return;
    }
    setSortKey(prev => {
      const nextDir = prev === key ? (sortDir === "asc" ? "desc" : "asc") : "desc";
      try { localStorage.setItem("portfolio_sort_dir", nextDir); } catch {}
      setSortDir(nextDir);
      return key;
    });
  }

  const filtered = positions.filter(p => {
    if (!filter) return true;
    const q = filter.toLowerCase();
    return p.ticker.toLowerCase().includes(q) || p.description.toLowerCase().includes(q);
  });

  const sorted = [...filtered].sort((a, b) => {
    if (sortKey === "unrealized_pnl") {
      const useAbs = pnlMode === "abs_desc" || pnlMode === "abs_asc";
      const asc    = pnlMode === "abs_asc"  || pnlMode === "pct_asc";
      const av = useAbs ? (a.unrealized_pnl ?? -Infinity) : (a.unrealized_pnl_pct ?? -Infinity);
      const bv = useAbs ? (b.unrealized_pnl ?? -Infinity) : (b.unrealized_pnl_pct ?? -Infinity);
      const cmp = av < bv ? -1 : av > bv ? 1 : 0;
      return asc ? cmp : -cmp;
    }
    if (sortKey === "day_change_pct") {
      const useAbs = dayChgMode === "abs_desc" || dayChgMode === "abs_asc";
      const asc    = dayChgMode === "abs_asc"  || dayChgMode === "pct_asc";
      const dayChangeAbs = (p: Position) =>
        p.prev_close != null ? (p.price - p.prev_close) * p.units : -Infinity;
      const av = useAbs ? dayChangeAbs(a) : (a.day_change_pct ?? -Infinity);
      const bv = useAbs ? dayChangeAbs(b) : (b.day_change_pct ?? -Infinity);
      const cmp = av < bv ? -1 : av > bv ? 1 : 0;
      return asc ? cmp : -cmp;
    }
    const av = a[sortKey] ?? (typeof a[sortKey] === "number" ? -Infinity : "");
    const bv = b[sortKey] ?? (typeof b[sortKey] === "number" ? -Infinity : "");
    const cmp = av < bv ? -1 : av > bv ? 1 : 0;
    return sortDir === "asc" ? cmp : -cmp;
  });

  function toggleSpread(key: string) {
    setExpandedSpreads(prev => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  }

  const displayList = buildDisplayList(sorted, expandedSpreads);

  const totalValue = positions.reduce((s, p) => s + p.market_value, 0);
  const totalPnl   = positions.reduce((s, p) => s + p.unrealized_pnl, 0);

  function Th({ label, k }: { label: string; k: SortKey }) {
    const active = sortKey === k;
    const indicator = active
      ? k === "unrealized_pnl"
        ? <span className="ml-1 opacity-60">{CYCLE_LABELS[pnlMode]}</span>
        : k === "day_change_pct"
          ? <span className="ml-1 opacity-60">{CYCLE_LABELS[dayChgMode]}</span>
          : <span className="ml-1 opacity-60">{sortDir === "asc" ? "↑" : "↓"}</span>
      : null;
    return (
      <th className="cursor-pointer select-none whitespace-nowrap px-3 py-2 text-left text-xs font-medium text-gray-400 hover:text-gray-200"
        onClick={() => handleSort(k)}>
        {label}{indicator}
      </th>
    );
  }

  const col = (k: ColKey) => effectiveCols.has(k);

  return (
    <div className="space-y-3">
      {/* Summary bar */}
      <div className="flex flex-wrap gap-6 rounded-lg border border-gray-800 bg-gray-900 px-4 py-3">
        <div><div className="text-xs text-gray-400">Positions</div><div className="text-lg font-semibold">{positions.length}</div></div>
        <div><div className="text-xs text-gray-400">Market Value</div><div className="text-lg font-semibold">{hide ? HIDDEN : usd(totalValue, 0)}</div></div>
        <div>
          <div className="text-xs text-gray-400">Unrealized P&amp;L</div>
          <div className={`text-lg font-semibold ${totalPnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>{hide ? HIDDEN : usd(totalPnl, 0)}</div>
        </div>
      </div>

      {/* Controls */}
      <div className="flex flex-wrap items-center gap-3">
        <input
          type="text" placeholder="Filter by ticker or name…" value={filter}
          onChange={e => setFilter(e.target.value)}
          className="w-52 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
        />
        <div className="relative">
          <button
            onClick={() => setShowColPicker(v => !v)}
            className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm text-gray-300 hover:bg-gray-700"
          >
            Columns ▾
          </button>
          {showColPicker && (
            <div className="absolute left-0 top-full z-10 mt-1 w-48 rounded-lg border border-gray-700 bg-gray-900 p-2 shadow-xl">
              {ALL_COLUMNS.filter(c => !c.always).map(c => (
                <label key={c.key} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-sm hover:bg-gray-800">
                  <input
                    type="checkbox"
                    checked={effectiveCols.has(c.key)}
                    onChange={() => toggleCol(c.key)}
                    className="accent-indigo-500"
                  />
                  {c.label}
                </label>
              ))}
            </div>
          )}
        </div>
        <button
          onClick={toggleGroupedView}
          className={`rounded-lg border px-3 py-1.5 text-sm transition-colors ${
            groupedView
              ? "border-indigo-600 bg-indigo-600/20 text-indigo-300"
              : "border-gray-700 bg-gray-800 text-gray-300 hover:bg-gray-700"
          }`}
        >
          Group view
        </button>
        <span className="text-xs text-gray-500">{sorted.length} of {positions.length} shown</span>
      </div>

      {/* Table */}
      <div className="overflow-x-auto overflow-y-auto max-h-[calc(100vh-180px)] rounded-lg border border-gray-800">
        <table className="w-full text-sm">
          <thead className="sticky top-0 z-10 border-b border-gray-800 bg-gray-900">
            <tr>
              <Th label="Ticker" k="ticker" />
              {col("asset_type")   && <Th label="Type" k="asset_type" />}
              {col("broker_name")  && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Broker</th>}
              {col("account_name") && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Account</th>}
              {col("units")        && <Th label="Units" k="units" />}
              {col("price")        && <Th label="Price" k="price" />}
              {col("day_change_pct") && <Th label="Day Change" k="day_change_pct" />}
              {col("average_purchase_price") && <Th label="Avg Cost" k="average_purchase_price" />}
              {col("market_value") && <Th label="Value" k="market_value" />}
              {col("unrealized_pnl") && <Th label="P&L" k="unrealized_pnl" />}
              {col("rsi")          && <Th label="RSI" k="rsi" />}
              {col("week_52")      && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">52-Wk</th>}
              {col("sector")       && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Sector</th>}
              {col("one_week_change")  && <Th label="1W" k="one_week_change" />}
              {col("one_month_change") && <Th label="1M" k="one_month_change" />}
              {col("one_year_change")  && <Th label="1Y" k="one_year_change" />}
              {col("pe_ratio")       && <Th label="P/E" k="pe_ratio" />}
              {col("ps_ratio")       && <Th label="P/S" k="ps_ratio" />}
              {col("revenue_growth") && <Th label="Rev Growth" k="revenue_growth" />}
              {col("last_n_buys")  && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Last {tradeN} Buys</th>}
              {col("last_n_sells") && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Last {tradeN} Sells</th>}
              {col("group_name") && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Group</th>}
              {col("note")       && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400 min-w-[140px]">Note</th>}
              {col("trade")      && <th className="px-3 py-2 text-left text-xs font-medium text-gray-400">Trade</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-800">
            {groupedView
              ? <GroupedRows
                  sorted={sorted}
                  groups={groups}
                  totalValue={totalValue}
                  collapsed={collapsed}
                  onToggle={toggleCollapse}
                  col={col}
                  invalidate={invalidate}
                  tradeStats={tradeStats}
                  tradeN={tradeN}
                  expandedSpreads={expandedSpreads}
                  onToggleSpread={toggleSpread}
                  onTrade={onTrade}
                />
              : <>
                  {displayList.map((item, i) => {
                    if (item.kind === "spread_header") {
                      return <SpreadRow key={item.spreadKey} legs={item.legs} spreadKey={item.spreadKey} expanded={item.expanded} onToggle={toggleSpread} col={col} totalValue={totalValue} />;
                    }
                    if (item.kind === "spread_leg") {
                      return <PositionRow key={`leg-${item.pos.ticker}-${item.pos.strike_price}-${i}`} pos={item.pos} col={col} groups={groups} invalidate={invalidate} indent tradeStats={tradeStats} tradeN={tradeN} totalValue={totalValue} onTrade={onTrade} />;
                    }
                    return <PositionRow key={`${item.pos.ticker}-${item.pos.account_id}-${i}`} pos={item.pos} col={col} groups={groups} invalidate={invalidate} indent={false} tradeStats={tradeStats} tradeN={tradeN} totalValue={totalValue} onTrade={onTrade} />;
                  })}
                  {displayList.length === 0 && (
                    <tr><td colSpan={22} className="px-3 py-10 text-center text-gray-500">No positions found</td></tr>
                  )}
                </>
            }
          </tbody>
        </table>
      </div>
    </div>
  );
}

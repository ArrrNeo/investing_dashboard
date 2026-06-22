"use client";

import {
  ResponsiveContainer, ComposedChart, AreaChart, LineChart, BarChart,
  Area, Line, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ReferenceLine, Cell,
} from "recharts";
import type { HistoricalBar, PositionSnapshot, ValuationBar, GrowthBar, NetWorthBar } from "@/lib/types";
import { useHideAmounts, HIDDEN } from "@/lib/hideAmounts";

// ── Tooltip ──────────────────────────────────────────────────────────────────

function PriceTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload as HistoricalBar;
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-gray-200">{label}</p>
      <p>O <span className="text-gray-300">${d.open.toFixed(2)}</span></p>
      <p>H <span className="text-emerald-400">${d.high.toFixed(2)}</span></p>
      <p>L <span className="text-red-400">${d.low.toFixed(2)}</span></p>
      <p>C <span className="font-semibold text-white">${d.close.toFixed(2)}</span></p>
      <p className="text-gray-500">{Intl.NumberFormat("en", { notation: "compact" }).format(d.volume)} vol</p>
    </div>
  );
}

function RsiTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const rsi = payload[0]?.value as number;
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl">
      <p className="text-gray-400">{label}</p>
      <p className="font-semibold text-amber-400">RSI {rsi?.toFixed(1)}</p>
    </div>
  );
}

function PnlTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload as PositionSnapshot;
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 text-gray-400">{label}</p>
      <p>Value <span className="font-semibold text-white">${d.market_value.toLocaleString()}</span></p>
      <p>P&amp;L <span className={`font-semibold ${d.unrealized_pnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>
        {d.unrealized_pnl >= 0 ? "+" : ""}${d.unrealized_pnl.toLocaleString()}
      </span></p>
    </div>
  );
}

// ── Axis tick formatter ───────────────────────────────────────────────────────

function shortDate(d: string) {
  const [, m, day] = d.split("-");
  return `${["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][+m-1]} ${+day}`;
}

// ── Price chart ───────────────────────────────────────────────────────────────

interface PriceChartProps { data: HistoricalBar[]; hoveredDate?: string | null }

export function PriceChart({ data, hoveredDate }: PriceChartProps) {
  if (!data.length) return <Empty text="Price data loading…" />;

  const minClose = Math.min(...data.map(d => d.low))  * 0.995;
  const maxClose = Math.max(...data.map(d => d.high)) * 1.005;
  const maxVol   = Math.max(...data.map(d => d.volume));

  // Tick every ~30 points
  const tickInterval = Math.max(1, Math.floor(data.length / 8));

  return (
    <div className="space-y-1">
      {/* Price + volume */}
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart syncId="price-rsi" data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id="priceGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%"  stopColor="#6366f1" stopOpacity={0.25} />
              <stop offset="95%" stopColor="#6366f1" stopOpacity={0}    />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
          <XAxis
            dataKey="date" tickFormatter={shortDate}
            interval={tickInterval} tick={{ fontSize: 10, fill: "#6b7280" }}
            axisLine={false} tickLine={false}
          />
          <YAxis
            yAxisId="price" domain={[minClose, maxClose]}
            tickFormatter={v => `$${v.toFixed(0)}`}
            tick={{ fontSize: 10, fill: "#6b7280" }} width={52}
            axisLine={false} tickLine={false}
          />
          <YAxis yAxisId="vol" orientation="right" hide domain={[0, maxVol * 5]} />
          <Tooltip content={<PriceTooltip />} />
          {hoveredDate && <ReferenceLine x={hoveredDate} yAxisId="price" stroke="#f59e0b" strokeWidth={1} strokeDasharray="4 2" strokeOpacity={0.8} />}
          <Bar yAxisId="vol" dataKey="volume" fill="#374151" opacity={0.5} />
          <Area
            yAxisId="price" type="monotone" dataKey="close"
            stroke="#6366f1" strokeWidth={2}
            fill="url(#priceGrad)" dot={false} activeDot={{ r: 3 }}
          />
        </ComposedChart>
      </ResponsiveContainer>

      {/* RSI */}
      <ResponsiveContainer width="100%" height={100}>
        <LineChart syncId="price-rsi" data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
          <XAxis dataKey="date" hide />
          <YAxis domain={[0, 100]} ticks={[30, 50, 70]}
            tick={{ fontSize: 10, fill: "#6b7280" }} width={52}
            axisLine={false} tickLine={false}
          />
          <Tooltip content={<RsiTooltip />} />
          <ReferenceLine y={70} stroke="#ef4444" strokeDasharray="4 2" strokeOpacity={0.6} />
          <ReferenceLine y={30} stroke="#10b981" strokeDasharray="4 2" strokeOpacity={0.6} />
          <ReferenceLine y={50} stroke="#374151" strokeDasharray="2 4" strokeOpacity={0.5} />
          {hoveredDate && <ReferenceLine x={hoveredDate} stroke="#f59e0b" strokeWidth={1} strokeDasharray="4 2" strokeOpacity={0.8} />}
          <Line
            type="monotone" dataKey="rsi" stroke="#f59e0b" strokeWidth={1.5}
            dot={false} activeDot={{ r: 2 }} connectNulls
          />
        </LineChart>
      </ResponsiveContainer>
      <div className="flex gap-4 px-1 text-[10px] text-gray-500">
        <span className="flex items-center gap-1"><span className="inline-block h-px w-4 bg-red-500 opacity-60" />Overbought (70)</span>
        <span className="flex items-center gap-1"><span className="inline-block h-px w-4 bg-emerald-500 opacity-60" />Oversold (30)</span>
      </div>
    </div>
  );
}

// ── P&L trend chart ───────────────────────────────────────────────────────────

interface PnlChartProps { data: PositionSnapshot[] }

export function PnlChart({ data }: PnlChartProps) {
  if (!data.length) {
    return (
      <div className="flex h-32 items-center justify-center rounded-lg border border-dashed border-gray-700 text-sm text-gray-500">
        Position P&amp;L history accumulates after each market close
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={160}>
      <AreaChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id="pnlGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%"  stopColor="#10b981" stopOpacity={0.3} />
            <stop offset="95%" stopColor="#10b981" stopOpacity={0}   />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
        <XAxis dataKey="date" tickFormatter={shortDate}
          tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false}
          interval={Math.max(1, Math.floor(data.length / 6))}
        />
        <YAxis tickFormatter={v => `$${(v/1000).toFixed(0)}k`}
          tick={{ fontSize: 10, fill: "#6b7280" }} width={52}
          axisLine={false} tickLine={false}
        />
        <Tooltip content={<PnlTooltip />} />
        <ReferenceLine y={0} stroke="#374151" />
        <Area type="monotone" dataKey="market_value"
          stroke="#10b981" strokeWidth={2} fill="url(#pnlGrad)" dot={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

// ── Valuation chart (P/E and P/S history) ────────────────────────────────────

interface ValuationChartProps { data: ValuationBar[]; hoveredDate?: string | null }

function ValuationTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const pe = payload.find((p: any) => p.dataKey === "pe")?.value as number | null;
  const ps = payload.find((p: any) => p.dataKey === "ps")?.value as number | null;
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-gray-200">{label}</p>
      {pe != null && <p>P/E <span className="font-semibold text-indigo-400">{pe.toFixed(1)}x</span></p>}
      {ps != null && <p>P/S <span className="font-semibold text-emerald-400">{ps.toFixed(1)}x</span></p>}
    </div>
  );
}

function stat(vals: number[]) {
  if (!vals.length) return null;
  return {
    min: Math.min(...vals),
    max: Math.max(...vals),
    avg: vals.reduce((a, b) => a + b, 0) / vals.length,
    current: vals[vals.length - 1],
    pct: Math.round(((vals[vals.length - 1] - Math.min(...vals)) / (Math.max(...vals) - Math.min(...vals))) * 100),
  };
}

export function ValuationChart({ data, hoveredDate }: ValuationChartProps) {
  if (!data.length) return <Empty text="Valuation history loading…" />;

  const peVals = data.map(d => d.pe).filter((v): v is number => v != null);
  const psVals = data.map(d => d.ps).filter((v): v is number => v != null);
  const peStat = stat(peVals);
  const psStat = stat(psVals);

  const tickInterval = Math.max(1, Math.floor(data.length / 8));
  const hasPe = peVals.length > 0;
  const hasPs = psVals.length > 0;

  const allVals = [...(hasPe ? peVals : []), ...(hasPs ? psVals : [])];
  const domainMin = Math.max(0, Math.min(...allVals) * 0.9);
  const domainMax = Math.max(...allVals) * 1.1;

  return (
    <div className="space-y-4">
      {/* Stats row */}
      <div className="flex flex-wrap gap-6">
        {peStat && (
          <div>
            <p className="text-xs font-medium text-gray-400 mb-1">P/E ratio</p>
            <div className="flex items-baseline gap-3 text-sm">
              <span className="font-semibold text-indigo-400">{peStat.current.toFixed(1)}x <span className="text-xs text-gray-500">now</span></span>
              <span className="text-gray-500">{peStat.avg.toFixed(1)}x avg</span>
              <span className="text-gray-500">{peStat.min.toFixed(1)}–{peStat.max.toFixed(1)}x range</span>
            </div>
            <div className="mt-1 h-1.5 w-48 rounded-full bg-gray-700">
              <div className="h-1.5 rounded-full bg-indigo-500" style={{ width: `${peStat.pct}%` }} />
            </div>
            <p className="mt-0.5 text-[10px] text-gray-500">{peStat.pct}th percentile of shown range</p>
          </div>
        )}
        {psStat && (
          <div>
            <p className="text-xs font-medium text-gray-400 mb-1">P/S ratio</p>
            <div className="flex items-baseline gap-3 text-sm">
              <span className="font-semibold text-emerald-400">{psStat.current.toFixed(1)}x <span className="text-xs text-gray-500">now</span></span>
              <span className="text-gray-500">{psStat.avg.toFixed(1)}x avg</span>
              <span className="text-gray-500">{psStat.min.toFixed(1)}–{psStat.max.toFixed(1)}x range</span>
            </div>
            <div className="mt-1 h-1.5 w-48 rounded-full bg-gray-700">
              <div className="h-1.5 rounded-full bg-emerald-500" style={{ width: `${psStat.pct}%` }} />
            </div>
            <p className="mt-0.5 text-[10px] text-gray-500">{psStat.pct}th percentile of shown range</p>
          </div>
        )}
        {!hasPe && !hasPs && (
          <p className="text-sm text-gray-500">No valuation data available (negative earnings or missing financials)</p>
        )}
      </div>

      {/* Chart */}
      {(hasPe || hasPs) && (
        <ResponsiveContainer width="100%" height={160}>
          <LineChart syncId="price-rsi" data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
            <XAxis
              dataKey="date" tickFormatter={shortDate}
              interval={tickInterval} tick={{ fontSize: 10, fill: "#6b7280" }}
              axisLine={false} tickLine={false}
            />
            <YAxis
              domain={[domainMin, domainMax]}
              tickFormatter={v => `${v.toFixed(0)}x`}
              tick={{ fontSize: 10, fill: "#6b7280" }} width={40}
              axisLine={false} tickLine={false}
            />
            <Tooltip content={<ValuationTooltip />} />
            {hoveredDate && <ReferenceLine x={hoveredDate} stroke="#f59e0b" strokeWidth={1} strokeDasharray="4 2" strokeOpacity={0.8} />}
            {hasPe && (
              <Line type="monotone" dataKey="pe" stroke="#6366f1" strokeWidth={1.5}
                dot={false} connectNulls name="P/E" />
            )}
            {hasPs && (
              <Line type="monotone" dataKey="ps" stroke="#10b981" strokeWidth={1.5}
                dot={false} connectNulls name="P/S" />
            )}
            {hasPe && peStat && (
              <ReferenceLine y={peStat.avg} stroke="#6366f1" strokeDasharray="4 2" strokeOpacity={0.4} />
            )}
            {hasPs && psStat && (
              <ReferenceLine y={psStat.avg} stroke="#10b981" strokeDasharray="4 2" strokeOpacity={0.4} />
            )}
          </LineChart>
        </ResponsiveContainer>
      )}
      <div className="flex gap-4 px-1 text-[10px] text-gray-500">
        {hasPe && <span className="flex items-center gap-1"><span className="inline-block h-px w-4 bg-indigo-500" />P/E</span>}
        {hasPs && <span className="flex items-center gap-1"><span className="inline-block h-px w-4 bg-emerald-500" />P/S</span>}
        <span className="text-gray-600">— dashed lines = 2yr average</span>
      </div>
    </div>
  );
}

// ── Growth chart (revenue + earnings, quarterly YoY %) ───────────────────────

function fmt(n: number) {
  if (Math.abs(n) >= 1e9) return `$${(n / 1e9).toFixed(1)}B`;
  if (Math.abs(n) >= 1e6) return `$${(n / 1e6).toFixed(0)}M`;
  return `$${n.toFixed(0)}`;
}

function GrowthTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload as GrowthBar;
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl min-w-[160px]">
      <p className="mb-1 font-medium text-gray-200">{label}</p>
      <p>Revenue <span className="font-semibold text-white">{fmt(d.revenue)}</span>
        {d.revenue_growth != null && (
          <span className={`ml-2 ${d.revenue_growth >= 0 ? "text-emerald-400" : "text-red-400"}`}>
            {d.revenue_growth >= 0 ? "+" : ""}{d.revenue_growth}% YoY
          </span>
        )}
      </p>
      <p>Net Income <span className="font-semibold text-white">{fmt(d.ni)}</span>
        {d.ni_growth != null && (
          <span className={`ml-2 ${d.ni_growth >= 0 ? "text-emerald-400" : "text-red-400"}`}>
            {d.ni_growth >= 0 ? "+" : ""}{d.ni_growth}% YoY
          </span>
        )}
      </p>
    </div>
  );
}

const SIGNALS: { pattern: string; interpretation: string; action: string; color: string }[] = [
  {
    pattern:        "Revenue decelerating 3+ quarters",
    interpretation: "Growth story weakening; multiple will compress",
    action:         "Trim candidate",
    color:          "text-red-400",
  },
  {
    pattern:        "Earnings growing faster than revenue",
    interpretation: "Margin expansion — operating leverage kicking in",
    action:         "Hold / add",
    color:          "text-emerald-400",
  },
  {
    pattern:        "Revenue ↑, net income ↓",
    interpretation: "Cost structure deteriorating; margins under pressure",
    action:         "Watch closely",
    color:          "text-amber-400",
  },
  {
    pattern:        "Revenue flat + P/E near 2yr high",
    interpretation: "Pure multiple expansion with no fundamental support",
    action:         "Strong trim signal",
    color:          "text-red-400",
  },
  {
    pattern:        "Revenue re-accelerating after dip",
    interpretation: "Possible turnaround in progress",
    action:         "Hold, watch next Q",
    color:          "text-amber-400",
  },
  {
    pattern:        "20%+ revenue + 30%+ earnings growth",
    interpretation: "Growth compounding — premium valuation justified",
    action:         "Hold / add",
    color:          "text-emerald-400",
  },
];

interface GrowthChartProps { data: GrowthBar[]; onHover?: (date: string | null) => void }

export function GrowthChart({ data, onHover }: GrowthChartProps) {
  if (!data.length) return <Empty text="Growth data loading…" />;

  // Only show quarters that have YoY data (need 4 prior quarters)
  const withGrowth = data.filter(d => d.revenue_growth != null || d.ni_growth != null);

  return (
    <div className="space-y-6">

      {/* Revenue bars */}
      <div>
        <p className="mb-2 text-xs font-medium text-gray-400">TTM Revenue — quarterly (YoY % change)</p>
        <ResponsiveContainer width="100%" height={160}>
          <BarChart data={withGrowth} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
            onMouseMove={(s: any) => onHover?.(s?.activePayload?.[0]?.payload?.end_date ?? null)}
            onMouseLeave={() => onHover?.(null)}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
            <XAxis dataKey="end_date" tickFormatter={d => withGrowth.find(q => q.end_date === d)?.quarter ?? d}
              tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false} />
            <YAxis
              tickFormatter={v => `${v > 0 ? "+" : ""}${v}%`}
              tick={{ fontSize: 10, fill: "#6b7280" }} width={44}
              axisLine={false} tickLine={false}
            />
            <Tooltip content={<GrowthTooltip />} />
            <ReferenceLine y={0} stroke="#374151" />
            <Bar dataKey="revenue_growth" radius={[3, 3, 0, 0]} name="Revenue YoY %">
              {withGrowth.map((d, i) => (
                <Cell key={i} fill={(d.revenue_growth ?? 0) >= 0 ? "#6366f1" : "#ef4444"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Earnings bars */}
      <div>
        <p className="mb-2 text-xs font-medium text-gray-400">TTM Net Income — quarterly (YoY % change)</p>
        <ResponsiveContainer width="100%" height={160}>
          <BarChart data={withGrowth} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
            onMouseMove={(s: any) => onHover?.(s?.activePayload?.[0]?.payload?.end_date ?? null)}
            onMouseLeave={() => onHover?.(null)}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
            <XAxis dataKey="end_date" tickFormatter={d => withGrowth.find(q => q.end_date === d)?.quarter ?? d}
              tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false} />
            <YAxis
              tickFormatter={v => `${v > 0 ? "+" : ""}${v}%`}
              tick={{ fontSize: 10, fill: "#6b7280" }} width={44}
              axisLine={false} tickLine={false}
            />
            <Tooltip content={<GrowthTooltip />} />
            <ReferenceLine y={0} stroke="#374151" />
            <Bar dataKey="ni_growth" radius={[3, 3, 0, 0]} name="Net Income YoY %">
              {withGrowth.map((d, i) => (
                <Cell key={i} fill={(d.ni_growth ?? 0) >= 0 ? "#10b981" : "#ef4444"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Signal interpretation table */}
      <div>
        <p className="mb-2 text-xs font-medium text-gray-400">How to read this chart</p>
        <div className="overflow-x-auto rounded-lg border border-gray-800">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-gray-800 bg-gray-800/50">
                <th className="px-3 py-2 text-left font-medium text-gray-400">Pattern</th>
                <th className="px-3 py-2 text-left font-medium text-gray-400">Interpretation</th>
                <th className="px-3 py-2 text-left font-medium text-gray-400">Signal</th>
              </tr>
            </thead>
            <tbody>
              {SIGNALS.map((s, i) => (
                <tr key={i} className="border-b border-gray-800/50 hover:bg-gray-800/30 transition-colors">
                  <td className="px-3 py-2 text-gray-300 font-mono text-[11px]">{s.pattern}</td>
                  <td className="px-3 py-2 text-gray-400">{s.interpretation}</td>
                  <td className={`px-3 py-2 font-semibold ${s.color}`}>{s.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

    </div>
  );
}

// ── Absolute revenue / net-income chart ──────────────────────────────────────

function AbsoluteTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const rev = payload.find((p: any) => p.dataKey === "revenue")?.value as number | null;
  const ni  = payload.find((p: any) => p.dataKey === "ni")?.value as number | null;
  const fmt = (v: number) => v >= 1e9 ? `$${(v / 1e9).toFixed(1)}B` : `$${(v / 1e6).toFixed(0)}M`;
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-gray-200">{label}</p>
      {rev != null && <p>Revenue <span className="font-semibold text-indigo-400">{fmt(rev)}</span></p>}
      {ni  != null && <p>Net Income <span className={`font-semibold ${ni >= 0 ? "text-emerald-400" : "text-red-400"}`}>{fmt(ni)}</span></p>}
    </div>
  );
}

export function AbsoluteGrowthChart({ data, onHover }: { data: GrowthBar[]; onHover?: (date: string | null) => void }) {
  if (!data.length) return <Empty text="Revenue data loading…" />;

  const fmt = (v: number) => v >= 1e9 ? `$${(v / 1e9).toFixed(0)}B` : `$${(v / 1e6).toFixed(0)}M`;

  return (
    <div className="space-y-6">
      <div>
        <p className="mb-2 text-xs font-medium text-gray-400">TTM Revenue (absolute)</p>
        <ResponsiveContainer width="100%" height={160}>
          <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
            onMouseMove={(s: any) => onHover?.(s?.activePayload?.[0]?.payload?.end_date ?? null)}
            onMouseLeave={() => onHover?.(null)}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
            <XAxis dataKey="end_date" tickFormatter={d => data.find(q => q.end_date === d)?.quarter ?? d}
              tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false} />
            <YAxis tickFormatter={fmt} tick={{ fontSize: 10, fill: "#6b7280" }} width={52} axisLine={false} tickLine={false} />
            <Tooltip content={<AbsoluteTooltip />} />
            <Bar dataKey="revenue" radius={[3, 3, 0, 0]} fill="#6366f1" name="Revenue" />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div>
        <p className="mb-2 text-xs font-medium text-gray-400">TTM Net Income (absolute)</p>
        <ResponsiveContainer width="100%" height={160}>
          <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}
            onMouseMove={(s: any) => onHover?.(s?.activePayload?.[0]?.payload?.end_date ?? null)}
            onMouseLeave={() => onHover?.(null)}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
            <XAxis dataKey="end_date" tickFormatter={d => data.find(q => q.end_date === d)?.quarter ?? d}
              tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false} />
            <YAxis tickFormatter={fmt} tick={{ fontSize: 10, fill: "#6b7280" }} width={52} axisLine={false} tickLine={false} />
            <Tooltip content={<AbsoluteTooltip />} />
            <Bar dataKey="ni" radius={[3, 3, 0, 0]} name="Net Income">
              {data.map((d, i) => (
                <Cell key={i} fill={d.ni >= 0 ? "#10b981" : "#ef4444"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

// ── Empty state ───────────────────────────────────────────────────────────────

function Empty({ text }: { text: string }) {
  return (
    <div className="flex h-48 items-center justify-center rounded-lg border border-dashed border-gray-700 text-sm text-gray-500">
      {text}
    </div>
  );
}

// ── Net Worth chart ───────────────────────────────────────────────────────────

function NetWorthTooltip({ active, payload, label }: any) {
  const { hide } = useHideAmounts();
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload as NetWorthBar;
  const fmt = (v: number) =>
    new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0 }).format(v);
  return (
    <div className="rounded-lg border border-gray-700 bg-gray-900 px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-gray-200">{label}</p>
      <p>Value <span className="text-indigo-400">{hide ? HIDDEN : fmt(d.total_value)}</span></p>
      <p>P&amp;L <span className={d.total_pnl >= 0 ? "text-emerald-400" : "text-red-400"}>{hide ? HIDDEN : fmt(d.total_pnl)}</span></p>
    </div>
  );
}

export function NetWorthChart({ data }: { data: NetWorthBar[] }) {
  const { hide } = useHideAmounts();
  if (!data.length) return <Empty text="No portfolio snapshots yet — check back after market close today." />;

  const fmt = (v: number) =>
    v >= 1_000_000 ? `$${(v / 1_000_000).toFixed(2)}M` : `$${(v / 1_000).toFixed(0)}K`;

  const minVal = Math.min(...data.map(d => d.total_value)) * 0.995;
  const maxVal = Math.max(...data.map(d => d.total_value)) * 1.005;
  const first  = data[0].total_value;
  const last   = data[data.length - 1].total_value;
  const overallChg = ((last - first) / first) * 100;
  const color  = last >= first ? "#6366f1" : "#ef4444";

  return (
    <div className="space-y-3">
      {/* Summary */}
      <div className="flex gap-6 text-sm">
        <div>
          <div className="text-xs text-gray-400">Current</div>
          <div className="text-lg font-semibold">{hide ? HIDDEN : fmt(last)}</div>
        </div>
        <div>
          <div className="text-xs text-gray-400">Change</div>
          <div className={`text-lg font-semibold ${overallChg >= 0 ? "text-emerald-400" : "text-red-400"}`}>
            {overallChg >= 0 ? "+" : ""}{overallChg.toFixed(2)}%
          </div>
        </div>
        <div>
          <div className="text-xs text-gray-400">Unrealized P&amp;L</div>
          <div className={`text-lg font-semibold ${data[data.length-1].total_pnl >= 0 ? "text-emerald-400" : "text-red-400"}`}>
            {hide ? HIDDEN : fmt(data[data.length-1].total_pnl)}
          </div>
        </div>
      </div>

      {/* Portfolio value area chart */}
      <ResponsiveContainer width="100%" height={200}>
        <AreaChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id="nwGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%"  stopColor={color} stopOpacity={0.25} />
              <stop offset="95%" stopColor={color} stopOpacity={0}    />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
          <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false}
            tickFormatter={d => d.slice(5)} />
          <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} width={52} axisLine={false} tickLine={false}
            domain={[minVal, maxVal]} tickFormatter={v => hide ? "••" : fmt(v)} />
          <Tooltip content={<NetWorthTooltip />} />
          <Area type="monotone" dataKey="total_value" stroke={color} strokeWidth={2}
            fill="url(#nwGrad)" dot={false} activeDot={{ r: 3 }} />
        </AreaChart>
      </ResponsiveContainer>

      {/* P&L bar chart */}
      <ResponsiveContainer width="100%" height={100}>
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" vertical={false} />
          <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#6b7280" }} axisLine={false} tickLine={false}
            tickFormatter={d => d.slice(5)} />
          <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} width={52} axisLine={false} tickLine={false}
            tickFormatter={v => hide ? "••" : fmt(v)} />
          <Tooltip content={<NetWorthTooltip />} />
          <Bar dataKey="total_pnl" radius={[3, 3, 0, 0]} name="Unrealized P&L">
            {data.map((d, i) => (
              <Cell key={i} fill={d.total_pnl >= 0 ? "#10b981" : "#ef4444"} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

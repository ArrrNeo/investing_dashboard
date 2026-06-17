"use client";

import {
  ResponsiveContainer, ComposedChart, AreaChart, LineChart,
  Area, Line, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ReferenceLine, Legend,
} from "recharts";
import type { HistoricalBar, PositionSnapshot } from "@/lib/types";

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

interface PriceChartProps { data: HistoricalBar[] }

export function PriceChart({ data }: PriceChartProps) {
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

// ── Empty state ───────────────────────────────────────────────────────────────

function Empty({ text }: { text: string }) {
  return (
    <div className="flex h-48 items-center justify-center rounded-lg border border-dashed border-gray-700 text-sm text-gray-500">
      {text}
    </div>
  );
}

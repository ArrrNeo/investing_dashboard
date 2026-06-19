"use client";

import { useState, useEffect, use } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Nav } from "@/components/Nav";
import { PriceChart, PnlChart, ValuationChart, GrowthChart, AbsoluteGrowthChart } from "@/components/Charts";
import { api } from "@/lib/api";

const TIMEFRAMES = [
  { label: "1W",  days: 7   },
  { label: "1M",  days: 30  },
  { label: "3M",  days: 90  },
  { label: "6M",  days: 180 },
  { label: "1Y",  days: 365 },
  { label: "2Y",  days: 730  },
];

export default function ChartPage({ params }: { params: Promise<{ ticker: string }> }) {
  const { ticker } = use(params);
  const router     = useRouter();
  const [days, setDays] = useState(365);
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);

  useEffect(() => {
    if (!localStorage.getItem("token")) router.push("/login");
  }, [router]);

  const { data: bars = [], isLoading: barsLoading, refetch } = useQuery({
    queryKey: ["historical-price", ticker, days],
    queryFn: () => api.historical.price(ticker, days),
    staleTime: 5 * 60_000,
  });

  const { data: snapshots = [] } = useQuery({
    queryKey: ["historical-position", ticker],
    queryFn: () => api.historical.position(ticker, 365),
    staleTime: 60 * 60_000,
  });

  const { data: valuation = [] } = useQuery({
    queryKey: ["historical-valuation", ticker, days],
    queryFn: () => api.historical.valuation(ticker, days),
    staleTime: 60 * 60_000,
  });

  const { data: growth = [] } = useQuery({
    queryKey: ["historical-growth", ticker, days],
    queryFn: () => api.historical.growth(ticker, days),
    staleTime: 60 * 60_000,
  });

  // Subset bars to the requested timeframe (client-side trim)
  const cutoff = new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);
  const visibleBars = bars.filter(b => b.date >= cutoff);

  const latest   = visibleBars.at(-1);
  const earliest = visibleBars[0];
  const periodChg = latest && earliest
    ? ((latest.close - earliest.close) / earliest.close * 100)
    : null;

  return (
    <div className="min-h-screen">
      <Nav />
      <main className="mx-auto max-w-4xl space-y-6 px-4 py-6">

        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Link href="/" className="text-sm text-gray-400 hover:text-gray-200">← Portfolio</Link>
            </div>
            <h1 className="mt-1 text-2xl font-bold">{ticker.toUpperCase()}</h1>
            {latest && (
              <div className="flex items-baseline gap-3 mt-1">
                <span className="text-3xl font-semibold">${latest.close.toFixed(2)}</span>
                {periodChg !== null && (
                  <span className={`text-sm font-medium ${periodChg >= 0 ? "text-emerald-400" : "text-red-400"}`}>
                    {periodChg >= 0 ? "+" : ""}{periodChg.toFixed(2)}% ({TIMEFRAMES.find(t => t.days === days)?.label})
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Stats */}
          {latest && (
            <div className="flex gap-4 text-sm">
              {[
                ["High", `$${Math.max(...visibleBars.map(b => b.high)).toFixed(2)}`],
                ["Low",  `$${Math.min(...visibleBars.map(b => b.low)).toFixed(2)}`],
                ["RSI",  latest.rsi?.toFixed(1) ?? "—"],
              ].map(([k, v]) => (
                <div key={k} className="text-center">
                  <div className="text-xs text-gray-400">{k}</div>
                  <div className="font-semibold">{v}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Timeframe selector */}
        <div className="flex gap-1">
          {TIMEFRAMES.map(tf => (
            <button
              key={tf.label}
              onClick={() => setDays(tf.days)}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                days === tf.days
                  ? "bg-indigo-600 text-white"
                  : "bg-gray-800 text-gray-400 hover:bg-gray-700"
              }`}
            >
              {tf.label}
            </button>
          ))}
        </div>

        {/* Price chart */}
        <div className="rounded-xl border border-gray-800 bg-gray-900 p-4">
          <h2 className="mb-4 text-sm font-medium text-gray-300">Price &amp; RSI</h2>
          {barsLoading ? (
            <div className="flex h-48 items-center justify-center text-gray-400">
              <svg className="mr-2 h-5 w-5 animate-spin" viewBox="0 0 24 24" fill="none">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/>
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"/>
              </svg>
              Loading chart data…
            </div>
          ) : visibleBars.length === 0 ? (
            <div className="flex h-48 flex-col items-center justify-center gap-2 text-gray-400">
              <p className="text-sm">No data cached yet for {ticker}</p>
              <button
                onClick={() => refetch()}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm hover:bg-indigo-500"
              >
                Fetch now
              </button>
            </div>
          ) : (
            <PriceChart data={visibleBars} hoveredDate={hoveredDate} />
          )}
        </div>

        {/* Valuation history chart */}
        <div className="rounded-xl border border-gray-800 bg-gray-900 p-4">
          <h2 className="mb-4 text-sm font-medium text-gray-300">
            Valuation History
            <span className="ml-2 text-xs text-gray-500">P/E and P/S — {TIMEFRAMES.find(t => t.days === days)?.label ?? "custom"}</span>
          </h2>
          <ValuationChart data={valuation} hoveredDate={hoveredDate} />
        </div>

        {/* Revenue & Earnings Growth chart */}
        <div className="rounded-xl border border-gray-800 bg-gray-900 p-4">
          <h2 className="mb-4 text-sm font-medium text-gray-300">
            Revenue &amp; Earnings Growth
            <span className="ml-2 text-xs text-gray-500">quarterly TTM, YoY % change</span>
          </h2>
          <GrowthChart data={growth} onHover={setHoveredDate} />
        </div>

        {/* Absolute Revenue & Net Income chart */}
        <div className="rounded-xl border border-gray-800 bg-gray-900 p-4">
          <h2 className="mb-4 text-sm font-medium text-gray-300">
            Revenue &amp; Net Income
            <span className="ml-2 text-xs text-gray-500">quarterly TTM, absolute values</span>
          </h2>
          <AbsoluteGrowthChart data={growth} onHover={setHoveredDate} />
        </div>

        {/* Position P&L chart */}
        <div className="rounded-xl border border-gray-800 bg-gray-900 p-4">
          <h2 className="mb-4 text-sm font-medium text-gray-300">
            Position Value
            <span className="ml-2 text-xs text-gray-500">daily snapshots since tracking started</span>
          </h2>
          <PnlChart data={snapshots} />
        </div>

      </main>
    </div>
  );
}

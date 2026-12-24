/**
 * Deterministic synthetic multi-broker portfolio dataset for the static demo showcase.
 * Zero real credentials, zero personal data, internally consistent across every view.
 */
import type {
  Account,
  AuditLogEntry,
  BrokerConnection,
  DirectBrokersStatus,
  Group,
  GrowthBar,
  HistoricalBar,
  NetWorthBar,
  Note,
  OpportunityItem,
  Order,
  PortfolioResponse,
  Position,
  PositionSnapshot,
  Quote,
  RecurringSchedule,
  SignalsResponse,
  TickerTradeStats,
  TradeStatsResponse,
  TradingSettings,
  ValuationBar,
  WorkingOrder,
} from "./types";
import { DEMO_TICKERS } from "./demoTickers";

// ── Seeded PRNG & date helpers ──────────────────────────────────────────────

function hashSeed(str: string): number {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function isoDaysAgo(daysAgo: number): string {
  const d = new Date(Date.now() - daysAgo * 86_400_000);
  return d.toISOString().slice(0, 10);
}

function isoTimestampHoursAgo(hoursAgo: number): string {
  return new Date(Date.now() - hoursAgo * 3_600_000).toISOString();
}

function tradingDates(calendarDays: number): string[] {
  const dates: string[] = [];
  const today = new Date();
  for (let i = calendarDays; i >= 0; i--) {
    const d = new Date(today.getTime() - i * 86_400_000);
    const dow = d.getUTCDay();
    if (dow === 0 || dow === 6) continue;
    dates.push(d.toISOString().slice(0, 10));
  }
  return dates;
}

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

// ── Groups ──────────────────────────────────────────────────────────────────

const CREATED_ISO = isoDaysAgo(180) + "T14:00:00Z";

export const DEMO_GROUPS: Group[] = [
  {
    id: "grp-ai-semis",
    name: "AI & Semis",
    color: "#6366f1",
    description: "Core AI compute, networking, and hyperscaler infrastructure",
    created_at: CREATED_ISO,
    tickers: ["NVDA", "AVGO", "MSFT"],
  },
  {
    id: "grp-megacap",
    name: "Mega-Cap Tech",
    color: "#3b82f6",
    description: "Cash-generative platform leaders with durable moats",
    created_at: CREATED_ISO,
    tickers: ["AAPL", "GOOGL", "AMZN", "META"],
  },
  {
    id: "grp-software",
    name: "High-Growth Software",
    color: "#ec4899",
    description: "Mission-critical cybersecurity and enterprise AI software",
    created_at: CREATED_ISO,
    tickers: ["CRWD", "PLTR"],
  },
  {
    id: "grp-core",
    name: "Core & Defensive",
    color: "#10b981",
    description: "Broad market ETFs, healthcare innovation, and compounders",
    created_at: CREATED_ISO,
    tickers: ["VOO", "QQQ", "LLY", "JPM", "COST"],
  },
];

const GROUP_BY_TICKER = new Map<string, Group>();
for (const g of DEMO_GROUPS) {
  for (const t of g.tickers) GROUP_BY_TICKER.set(t, g);
}

// ── Ticker Master Profiles ──────────────────────────────────────────────────

interface TickerProfile {
  ticker: string;
  description: string;
  asset_type: "stock" | "etf";
  price: number;
  day_change_pct: number;
  one_week_change: number;
  one_month_change: number;
  one_year_change: number;
  week_52_low: number;
  week_52_high: number;
  rsi: number;
  pe_ratio: number | null;
  ps_ratio: number | null;
  pe_median: number | null;
  pe_min: number | null;
  pe_max: number | null;
  pe_percentile: number | null;
  ps_median: number | null;
  ps_min: number | null;
  ps_max: number | null;
  ps_percentile: number | null;
  revenue_growth: number | null;
  ni_growth: number | null;
  ttm_revenue_b: number | null; // billions
  ttm_ni_b: number | null; // billions
  sector: string;
  industry: string;
  market_cap: number; // USD
  signal: "dislocation" | "accumulate" | "trim" | "hold";
  dislocation_flag: boolean;
  accumulate_score: number;
  trim_score: number;
  reasons: string[];
  thesis_title: string;
  thesis_body: string;
}

const TICKER_PROFILES: Record<string, TickerProfile> = {
  NVDA: {
    ticker: "NVDA",
    description: "NVIDIA Corporation",
    asset_type: "stock",
    price: 146.8,
    day_change_pct: 2.35,
    one_week_change: 5.8,
    one_month_change: 14.2,
    one_year_change: 68.4,
    week_52_low: 86.2,
    week_52_high: 151.4,
    rsi: 73.4,
    pe_ratio: 52.4,
    ps_ratio: 28.6,
    pe_median: 42.0,
    pe_min: 31.2,
    pe_max: 56.8,
    pe_percentile: 89.2,
    ps_median: 21.5,
    ps_min: 14.8,
    ps_max: 30.9,
    ps_percentile: 91.4,
    revenue_growth: 78.2,
    ni_growth: 92.5,
    ttm_revenue_b: 126.4,
    ttm_ni_b: 68.9,
    sector: "Technology",
    industry: "Semiconductors",
    market_cap: 3_590_000_000_000,
    signal: "trim",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 4,
    reasons: [
      "P/E at 89th percentile of 2Y range (52.4x vs 42.0x median)",
      "RSI overbought at 73.4 near 52W high ($151.40)",
      "Large portfolio weight (>14%) with +108% unrealized gain — consider trimming into strength",
    ],
    thesis_title: "Full-stack AI compute standard; trim above 15% weight",
    thesis_body:
      "CUDA ecosystem + annual Blackwell/Rubin cadence keep data-center gross margins above 70%. Core long-term holding, but discipline requires trimming 10-15% whenever weight exceeds 15% and RSI breaks above 72.",
  },
  AVGO: {
    ticker: "AVGO",
    description: "Broadcom Inc.",
    asset_type: "stock",
    price: 218.4,
    day_change_pct: 1.12,
    one_week_change: 2.4,
    one_month_change: 6.1,
    one_year_change: 44.8,
    week_52_low: 138.5,
    week_52_high: 234.0,
    rsi: 56.2,
    pe_ratio: 36.8,
    ps_ratio: 18.2,
    pe_median: 35.1,
    pe_min: 24.5,
    pe_max: 46.2,
    pe_percentile: 58.0,
    ps_median: 16.9,
    ps_min: 11.4,
    ps_max: 21.8,
    ps_percentile: 61.5,
    revenue_growth: 31.4,
    ni_growth: 28.6,
    ttm_revenue_b: 54.8,
    ttm_ni_b: 24.1,
    sector: "Technology",
    industry: "Semiconductors",
    market_cap: 1_020_000_000_000,
    signal: "hold",
    dislocation_flag: false,
    accumulate_score: 1,
    trim_score: 0,
    reasons: [
      "Valuation near 2Y median (58th percentile)",
      "Healthy custom XPU + VMware cash flow compounding",
    ],
    thesis_title: "Custom AI ASICs + VMware recurring FCF engine",
    thesis_body:
      "Hyperscaler custom silicon (XPUs) plus Ethernet AI fabric give Broadcom a durable second pillar alongside high-margin infrastructure software.",
  },
  MSFT: {
    ticker: "MSFT",
    description: "Microsoft Corporation",
    asset_type: "stock",
    price: 416.2,
    day_change_pct: -0.64,
    one_week_change: -2.1,
    one_month_change: -5.4,
    one_year_change: 11.2,
    week_52_low: 382.4,
    week_52_high: 468.3,
    rsi: 38.6,
    pe_ratio: 31.2,
    ps_ratio: 11.8,
    pe_median: 34.8,
    pe_min: 28.9,
    pe_max: 39.4,
    pe_percentile: 26.4,
    ps_median: 13.1,
    ps_min: 10.7,
    ps_max: 14.9,
    ps_percentile: 24.8,
    revenue_growth: 15.8,
    ni_growth: 17.4,
    ttm_revenue_b: 261.2,
    ttm_ni_b: 94.8,
    sector: "Technology",
    industry: "Infrastructure Software",
    market_cap: 3_095_000_000_000,
    signal: "accumulate",
    dislocation_flag: false,
    accumulate_score: 3,
    trim_score: 0,
    reasons: [
      "Trading at 25th percentile of 2Y valuation (31.2x P/E vs 34.8x median)",
      "Down 11.1% from 52W high with RSI at 38.6",
      "Fundamentals expanding: Revenue +15.8% YoY, Net Income +17.4% YoY",
    ],
    thesis_title: "Azure + M365 Copilot — accumulate below 32x P/E",
    thesis_body:
      "Enterprise switching costs and Azure AI consumption create high visibility. Add opportunistically whenever multiple compresses into the bottom quartile of its 2Y range.",
  },
  AAPL: {
    ticker: "AAPL",
    description: "Apple Inc.",
    asset_type: "stock",
    price: 229.5,
    day_change_pct: 0.42,
    one_week_change: 1.1,
    one_month_change: 2.3,
    one_year_change: 18.6,
    week_52_low: 174.1,
    week_52_high: 242.8,
    rsi: 54.1,
    pe_ratio: 33.4,
    ps_ratio: 8.6,
    pe_median: 31.8,
    pe_min: 26.2,
    pe_max: 36.9,
    pe_percentile: 63.2,
    ps_median: 8.2,
    ps_min: 6.8,
    ps_max: 9.4,
    ps_percentile: 64.0,
    revenue_growth: 6.4,
    ni_growth: 9.1,
    ttm_revenue_b: 396.5,
    ttm_ni_b: 103.8,
    sector: "Technology",
    industry: "Consumer Electronics",
    market_cap: 3_460_000_000_000,
    signal: "hold",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 1,
    reasons: [
      "Services margin mix supports multiple; fairly valued near 63rd percentile",
    ],
    thesis_title: "Services flywheel & buyback anchor",
    thesis_body:
      "2.2B+ active installed base drives high-margin recurring Services revenue and consistent share count reduction. Hold as low-beta core anchor.",
  },
  GOOGL: {
    ticker: "GOOGL",
    description: "Alphabet Inc.",
    asset_type: "stock",
    price: 164.3,
    day_change_pct: -1.45,
    one_week_change: -4.2,
    one_month_change: -9.8,
    one_year_change: 12.4,
    week_52_low: 148.2,
    week_52_high: 196.8,
    rsi: 31.8,
    pe_ratio: 19.6,
    ps_ratio: 5.7,
    pe_median: 24.4,
    pe_min: 18.4,
    pe_max: 29.1,
    pe_percentile: 11.5,
    ps_median: 6.8,
    ps_min: 5.3,
    ps_max: 7.9,
    ps_percentile: 14.2,
    revenue_growth: 14.6,
    ni_growth: 24.8,
    ttm_revenue_b: 348.2,
    ttm_ni_b: 98.4,
    sector: "Communication Services",
    industry: "Internet Content & Information",
    market_cap: 2_010_000_000_000,
    signal: "dislocation",
    dislocation_flag: true,
    accumulate_score: 5,
    trim_score: 0,
    reasons: [
      "Valuation Dislocation: 12th percentile P/E (19.6x vs 24.4x 2Y median) while Net Income +24.8% YoY",
      "RSI oversold at 31.8 (-16.5% off 52W high)",
      "Trading 6.4% below recent average buy price ($175.50)",
    ],
    thesis_title: "Dislocated multiple despite Cloud & YouTube acceleration",
    thesis_body:
      "Search monetization remains resilient while Google Cloud operating margins inflect higher and Waymo scales commercially. Market is pricing regulatory overhang at a steep discount to earnings growth.",
  },
  AMZN: {
    ticker: "AMZN",
    description: "Amazon.com, Inc.",
    asset_type: "stock",
    price: 194.6,
    day_change_pct: -0.82,
    one_week_change: -1.9,
    one_month_change: -4.6,
    one_year_change: 24.1,
    week_52_low: 151.6,
    week_52_high: 218.9,
    rsi: 41.2,
    pe_ratio: 36.2,
    ps_ratio: 3.1,
    pe_median: 44.5,
    pe_min: 32.8,
    pe_max: 58.2,
    pe_percentile: 22.0,
    ps_median: 3.4,
    ps_min: 2.6,
    ps_max: 3.9,
    ps_percentile: 31.0,
    revenue_growth: 11.4,
    ni_growth: 38.2,
    ttm_revenue_b: 632.0,
    ttm_ni_b: 56.4,
    sector: "Consumer Cyclical",
    industry: "Internet Retail",
    market_cap: 2_045_000_000_000,
    signal: "accumulate",
    dislocation_flag: false,
    accumulate_score: 4,
    trim_score: 0,
    reasons: [
      "P/E compressed to 22nd percentile (36.2x vs 44.5x median) on rapid margin expansion",
      "AWS + Retail Ads driving +38.2% YoY net income growth",
      "11.1% pullback from 52W high ($218.90)",
    ],
    thesis_title: "AWS + high-margin Ads expanding operating leverage",
    thesis_body:
      "Regionalized fulfillment plus $55B+ high-margin advertising run-rate continue expanding North America margins while AWS re-accelerates on AI workloads.",
  },
  META: {
    ticker: "META",
    description: "Meta Platforms, Inc.",
    asset_type: "stock",
    price: 572.4,
    day_change_pct: 0.78,
    one_week_change: -0.9,
    one_month_change: -3.2,
    one_year_change: 34.5,
    week_52_low: 432.0,
    week_52_high: 638.4,
    rsi: 43.8,
    pe_ratio: 24.1,
    ps_ratio: 8.9,
    pe_median: 27.6,
    pe_min: 20.8,
    pe_max: 33.4,
    pe_percentile: 28.5,
    ps_median: 9.4,
    ps_min: 6.9,
    ps_max: 11.2,
    ps_percentile: 36.2,
    revenue_growth: 19.2,
    ni_growth: 26.4,
    ttm_revenue_b: 162.4,
    ttm_ni_b: 58.6,
    sector: "Communication Services",
    industry: "Internet Content & Information",
    market_cap: 1_448_000_000_000,
    signal: "accumulate",
    dislocation_flag: false,
    accumulate_score: 3,
    trim_score: 0,
    reasons: [
      "P/E at 28th percentile (24.1x) with +19.2% YoY revenue growth",
      "Down 10.3% from 52W high — attractive risk/reward",
    ],
    thesis_title: "AI-driven ad ranking & Reels monetization",
    thesis_body:
      "Advantage+ AI targeting continues improving ROAS across 3.3B daily active people, funding AI infrastructure capex organically out of FCF.",
  },
  CRWD: {
    ticker: "CRWD",
    description: "CrowdStrike Holdings, Inc.",
    asset_type: "stock",
    price: 312.5,
    day_change_pct: -1.92,
    one_week_change: -5.6,
    one_month_change: -12.4,
    one_year_change: 4.8,
    week_52_low: 217.9,
    week_52_high: 398.3,
    rsi: 33.4,
    pe_ratio: 68.4,
    ps_ratio: 19.2,
    pe_median: 88.0,
    pe_min: 62.5,
    pe_max: 118.0,
    pe_percentile: 16.8,
    ps_median: 24.6,
    ps_min: 17.1,
    ps_max: 31.4,
    ps_percentile: 15.4,
    revenue_growth: 26.8,
    ni_growth: 34.2,
    ttm_revenue_b: 3.98,
    ttm_ni_b: 0.92,
    sector: "Technology",
    industry: "Cybersecurity",
    market_cap: 76_800_000_000,
    signal: "dislocation",
    dislocation_flag: true,
    accumulate_score: 5,
    trim_score: 0,
    reasons: [
      "Valuation Dislocation: 15th percentile P/S (19.2x vs 24.6x 2Y median) while revenue +26.8% YoY",
      "21.5% drawdown from 52W high with RSI at 33.4",
      "Trading 9.2% below recent average buy price ($344.20)",
    ],
    thesis_title: "Platform consolidation leader at bottom-quintile P/S",
    thesis_body:
      "Falcon module adoption (LogScale, Cloud Security, Identity) drives net retention and durable FCF margins >30%. Pullback offers asymmetric entry.",
  },
  PLTR: {
    ticker: "PLTR",
    description: "Palantir Technologies Inc.",
    asset_type: "stock",
    price: 78.4,
    day_change_pct: 3.84,
    one_week_change: 9.2,
    one_month_change: 24.6,
    one_year_change: 195.2,
    week_52_low: 20.5,
    week_52_high: 81.2,
    rsi: 77.8,
    pe_ratio: 184.0,
    ps_ratio: 61.5,
    pe_median: 84.0,
    pe_min: 52.0,
    pe_max: 192.0,
    pe_percentile: 96.4,
    ps_median: 24.0,
    ps_min: 14.5,
    ps_max: 64.0,
    ps_percentile: 97.2,
    revenue_growth: 30.2,
    ni_growth: 64.5,
    ttm_revenue_b: 2.86,
    ttm_ni_b: 0.68,
    sector: "Technology",
    industry: "Enterprise Software",
    market_cap: 178_000_000_000,
    signal: "trim",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 5,
    reasons: [
      "P/S at 97th percentile of 2Y range (61.5x vs 24.0x median)",
      "RSI stretched at 77.8 within 3.4% of 52W high",
      "Up +165% over cost basis — harvest partial gains while letting house money run",
    ],
    thesis_title: "AIP commercial breakout — trim stretched multiple",
    thesis_body:
      "US Commercial AIP bootcamps are converting rapidly with Rule-of-40 > 65. Exceptional business, but 60x+ sales warrants disciplined staged trimming.",
  },
  VOO: {
    ticker: "VOO",
    description: "Vanguard S&P 500 ETF",
    asset_type: "etf",
    price: 544.2,
    day_change_pct: 0.38,
    one_week_change: 0.9,
    one_month_change: 2.4,
    one_year_change: 21.8,
    week_52_low: 448.0,
    week_52_high: 556.8,
    rsi: 55.4,
    pe_ratio: 24.8,
    ps_ratio: null,
    pe_median: 23.2,
    pe_min: 19.6,
    pe_max: 26.1,
    pe_percentile: 64.0,
    ps_median: null,
    ps_min: null,
    ps_max: null,
    ps_percentile: null,
    revenue_growth: null,
    ni_growth: null,
    ttm_revenue_b: null,
    ttm_ni_b: null,
    sector: "Broad Market ETF",
    industry: "Large Blend",
    market_cap: 580_000_000_000,
    signal: "hold",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 0,
    reasons: ["Core automated DCA index anchor — hold & auto-compound"],
    thesis_title: "Automated daily DCA index foundation",
    thesis_body:
      "Ultra-low 0.03% expense ratio S&P 500 core allocation funded via automated recurring buys.",
  },
  QQQ: {
    ticker: "QQQ",
    description: "Invesco QQQ Trust",
    asset_type: "etf",
    price: 512.6,
    day_change_pct: 0.62,
    one_week_change: 1.4,
    one_month_change: 3.1,
    one_year_change: 25.4,
    week_52_low: 416.2,
    week_52_high: 528.4,
    rsi: 57.2,
    pe_ratio: 31.4,
    ps_ratio: null,
    pe_median: 30.1,
    pe_min: 25.4,
    pe_max: 34.8,
    pe_percentile: 60.5,
    ps_median: null,
    ps_min: null,
    ps_max: null,
    ps_percentile: null,
    revenue_growth: null,
    ni_growth: null,
    ttm_revenue_b: null,
    ttm_ni_b: null,
    sector: "Broad Market ETF",
    industry: "Large Growth",
    market_cap: 310_000_000_000,
    signal: "hold",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 0,
    reasons: ["Nasdaq-100 growth core — balanced technicals (RSI 57.2)"],
    thesis_title: "Nasdaq-100 innovation sleeve",
    thesis_body:
      "Diversified growth index exposure complementing single-stock convictions.",
  },
  LLY: {
    ticker: "LLY",
    description: "Eli Lilly and Company",
    asset_type: "stock",
    price: 786.5,
    day_change_pct: -0.95,
    one_week_change: -2.8,
    one_month_change: -8.1,
    one_year_change: 26.2,
    week_52_low: 695.0,
    week_52_high: 972.5,
    rsi: 37.9,
    pe_ratio: 58.2,
    ps_ratio: 17.8,
    pe_median: 74.0,
    pe_min: 54.0,
    pe_max: 96.5,
    pe_percentile: 21.4,
    ps_median: 20.4,
    ps_min: 15.2,
    ps_max: 24.8,
    ps_percentile: 26.8,
    revenue_growth: 36.4,
    ni_growth: 48.2,
    ttm_revenue_b: 43.2,
    ttm_ni_b: 12.6,
    sector: "Healthcare",
    industry: "Pharmaceuticals",
    market_cap: 746_000_000_000,
    signal: "accumulate",
    dislocation_flag: false,
    accumulate_score: 4,
    trim_score: 0,
    reasons: [
      "19.1% off 52W high ($972.50) with RSI at 37.9",
      "P/E at 21st percentile (58.2x vs 74.0x median) as GLP-1 volume scales (+36.4% YoY rev)",
    ],
    thesis_title: "GLP-1 / tirzepatide supply ramp & pipeline moat",
    thesis_body:
      "Multi-year patent runway across diabetes, obesity, sleep apnea, and cardiovascular indications with oral GLP-1 (orforglipron) catalyst ahead.",
  },
  JPM: {
    ticker: "JPM",
    description: "JPMorgan Chase & Co.",
    asset_type: "stock",
    price: 242.8,
    day_change_pct: 0.54,
    one_week_change: 1.6,
    one_month_change: 4.1,
    one_year_change: 39.2,
    week_52_low: 168.4,
    week_52_high: 254.2,
    rsi: 59.6,
    pe_ratio: 13.4,
    ps_ratio: 3.9,
    pe_median: 12.2,
    pe_min: 9.8,
    pe_max: 14.5,
    pe_percentile: 71.0,
    ps_median: 3.5,
    ps_min: 2.8,
    ps_max: 4.2,
    ps_percentile: 69.5,
    revenue_growth: 9.2,
    ni_growth: 11.8,
    ttm_revenue_b: 174.5,
    ttm_ni_b: 54.2,
    sector: "Financial Services",
    industry: "Diversified Banks",
    market_cap: 688_000_000_000,
    signal: "hold",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 1,
    reasons: ["Fortress balance sheet with 18% ROTCE — steady compounder"],
    thesis_title: "Best-in-class money-center bank & rate hedge",
    thesis_body:
      "Diversified NII, investment banking recovery, and wealth management flows provide uncorrelated earnings stability.",
  },
  COST: {
    ticker: "COST",
    description: "Costco Wholesale Corporation",
    asset_type: "stock",
    price: 948.2,
    day_change_pct: 0.91,
    one_week_change: 2.7,
    one_month_change: 6.8,
    one_year_change: 36.4,
    week_52_low: 692.0,
    week_52_high: 966.4,
    rsi: 71.2,
    pe_ratio: 55.8,
    ps_ratio: 1.62,
    pe_median: 46.2,
    pe_min: 37.5,
    pe_max: 58.1,
    pe_percentile: 91.5,
    ps_median: 1.32,
    ps_min: 1.04,
    ps_max: 1.68,
    ps_percentile: 92.0,
    revenue_growth: 7.4,
    ni_growth: 11.2,
    ttm_revenue_b: 258.4,
    ttm_ni_b: 7.5,
    sector: "Consumer Defensive",
    industry: "Discount Stores",
    market_cap: 421_000_000_000,
    signal: "trim",
    dislocation_flag: false,
    accumulate_score: 0,
    trim_score: 3,
    reasons: [
      "P/E at 92nd percentile (55.8x vs 46.2x median) for ~7% revenue growth",
      "RSI elevated at 71.2 near 52W high ($966.40)",
    ],
    thesis_title: "Elite membership moat — trim when P/E > 55x",
    thesis_body:
      "93% renewal rates and Kirkland Signature loyalty make Costco a forever business, though valuation above 55x earnings limits near-term upside.",
  },
};

// ── Account Definitions & Holdings Allocation ───────────────────────────────

interface HoldingSpec {
  account_id: string;
  account_name: string;
  broker_name: string;
  ticker: string;
  units: number;
  avg_cost: number;
  account_note?: string;
}

const HOLDING_SPECS: HoldingSpec[] = [
  // Robinhood Individual ($35,000.00 exact with option + cash)
  { account_id: "RH_INDIVIDUAL", account_name: "Robinhood Individual", broker_name: "Robinhood", ticker: "NVDA", units: 55, avg_cost: 70.5 },
  { account_id: "RH_INDIVIDUAL", account_name: "Robinhood Individual", broker_name: "Robinhood", ticker: "GOOGL", units: 38, avg_cost: 158.2 },
  { account_id: "RH_INDIVIDUAL", account_name: "Robinhood Individual", broker_name: "Robinhood", ticker: "AMZN", units: 26, avg_cost: 154.0 },
  { account_id: "RH_INDIVIDUAL", account_name: "Robinhood Individual", broker_name: "Robinhood", ticker: "CRWD", units: 12, avg_cost: 298.5 },
  { account_id: "RH_INDIVIDUAL", account_name: "Robinhood Individual", broker_name: "Robinhood", ticker: "PLTR", units: 60, avg_cost: 29.6 },
  { account_id: "RH_INDIVIDUAL", account_name: "Robinhood Individual", broker_name: "Robinhood", ticker: "QQQ", units: 7, avg_cost: 438.0 },

  // Robinhood Roth IRA ($20,000.00 exact with cash)
  { account_id: "RH_IRA", account_name: "Robinhood Roth IRA", broker_name: "Robinhood", ticker: "VOO", units: 16, avg_cost: 442.5 },
  { account_id: "RH_IRA", account_name: "Robinhood Roth IRA", broker_name: "Robinhood", ticker: "MSFT", units: 12, avg_cost: 368.0 },
  { account_id: "RH_IRA", account_name: "Robinhood Roth IRA", broker_name: "Robinhood", ticker: "AVGO", units: 20, avg_cost: 156.4 },

  // Schwab Brokerage ($45,000.00 exact with option + cash)
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "NVDA", units: 45, avg_cost: 68.2 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "MSFT", units: 14, avg_cost: 344.5 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "AAPL", units: 28, avg_cost: 178.4 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "META", units: 10, avg_cost: 418.0 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "LLY", units: 6, avg_cost: 712.0 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "JPM", units: 18, avg_cost: 184.5 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "COST", units: 4, avg_cost: 745.0 },
  { account_id: "SCHWAB_BROKERAGE", account_name: "Schwab Brokerage (...4821)", broker_name: "Schwab", ticker: "VOO", units: 8, avg_cost: 451.2 },
];

const ACCOUNT_CASH: Record<string, { name: string; broker: string; number: string; cash: number }> = {
  RH_INDIVIDUAL: {
    name: "Robinhood Individual",
    broker: "Robinhood",
    number: "RH-849201",
    cash: 2895.8,
  },
  RH_IRA: {
    name: "Robinhood Roth IRA",
    broker: "Robinhood",
    number: "RH-IRA-3104",
    cash: 1930.4,
  },
  SCHWAB_BROKERAGE: {
    name: "Schwab Brokerage (...4821)",
    broker: "Schwab",
    number: "...4821",
    cash: 2641.4,
  },
};

function buildOptionPositions(): Position[] {
  const exp1 = isoDaysAgo(-48); // 48 days in future
  const exp2 = isoDaysAgo(-76); // 76 days in future
  return [
    {
      ticker: "NVDA",
      description: `NVDA ${exp1} $155.00 Call`,
      asset_type: "option",
      units: 1,
      price: 685.0,
      market_value: 685.0,
      average_purchase_price: 520.0,
      unrealized_pnl: 165.0,
      unrealized_pnl_pct: 31.73,
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      broker_name: "Robinhood",
      option_type: "CALL",
      strike_price: 155,
      expiry_date: exp1,
      days_to_expiry: 48,
      pe_ratio: null,
      ps_ratio: null,
      revenue_growth: null,
      week_52_high: null,
      week_52_low: null,
      rsi: null,
      sector: "Technology",
      industry: "Semiconductors",
      market_cap: null,
      prev_close: null,
      day_change_pct: null,
      one_week_change: null,
      one_month_change: null,
      one_year_change: null,
      group_id: "grp-ai-semis",
      group_name: "AI & Semis",
      group_color: "#6366f1",
      note: "Earnings run-up swing call",
      comment: null,
      earned_premium: null,
    },
    {
      ticker: "AAPL",
      description: `AAPL ${exp2} $240.00 Call`,
      asset_type: "option",
      units: 1,
      price: 540.0,
      market_value: 540.0,
      average_purchase_price: 495.0,
      unrealized_pnl: 45.0,
      unrealized_pnl_pct: 9.09,
      account_id: "SCHWAB_BROKERAGE",
      account_name: "Schwab Brokerage (...4821)",
      broker_name: "Schwab",
      option_type: "CALL",
      strike_price: 240,
      expiry_date: exp2,
      days_to_expiry: 76,
      pe_ratio: null,
      ps_ratio: null,
      revenue_growth: null,
      week_52_high: null,
      week_52_low: null,
      rsi: null,
      sector: "Technology",
      industry: "Consumer Electronics",
      market_cap: null,
      prev_close: null,
      day_change_pct: null,
      one_week_change: null,
      one_month_change: null,
      one_year_change: null,
      group_id: "grp-megacap",
      group_name: "Mega-Cap Tech",
      group_color: "#3b82f6",
      note: "LEAP stock-replacement tranche",
      comment: null,
      earned_premium: null,
    },
  ];
}

function buildAllPositions(): Position[] {
  const positions: Position[] = [];

  for (const spec of HOLDING_SPECS) {
    const prof = TICKER_PROFILES[spec.ticker];
    const grp = GROUP_BY_TICKER.get(spec.ticker);
    const mv = round2(spec.units * prof.price);
    const pnl = round2((prof.price - spec.avg_cost) * spec.units);
    const pnlPct = round2(((prof.price - spec.avg_cost) / spec.avg_cost) * 100);
    const prevClose = round2(prof.price / (1 + prof.day_change_pct / 100));

    positions.push({
      ticker: prof.ticker,
      description: prof.description,
      asset_type: prof.asset_type,
      units: spec.units,
      price: prof.price,
      market_value: mv,
      average_purchase_price: spec.avg_cost,
      unrealized_pnl: pnl,
      unrealized_pnl_pct: pnlPct,
      account_id: spec.account_id,
      account_name: spec.account_name,
      broker_name: spec.broker_name,
      option_type: null,
      strike_price: null,
      expiry_date: null,
      days_to_expiry: null,
      pe_ratio: prof.pe_ratio,
      ps_ratio: prof.ps_ratio,
      revenue_growth: prof.revenue_growth,
      week_52_high: prof.week_52_high,
      week_52_low: prof.week_52_low,
      rsi: prof.rsi,
      sector: prof.sector,
      industry: prof.industry,
      market_cap: prof.market_cap,
      prev_close: prevClose,
      day_change_pct: prof.day_change_pct,
      one_week_change: prof.one_week_change,
      one_month_change: prof.one_month_change,
      one_year_change: prof.one_year_change,
      group_id: grp?.id ?? null,
      group_name: grp?.name ?? null,
      group_color: grp?.color ?? null,
      note: spec.account_note ?? prof.thesis_title,
      comment: prof.thesis_body,
      earned_premium: null,
    });
  }

  positions.push(...buildOptionPositions());

  for (const [acctId, meta] of Object.entries(ACCOUNT_CASH)) {
    positions.push({
      ticker: "CASH",
      description: "Cash & Cash Equivalents",
      asset_type: "cash",
      units: 1,
      price: meta.cash,
      market_value: meta.cash,
      average_purchase_price: meta.cash,
      unrealized_pnl: 0,
      unrealized_pnl_pct: 0,
      account_id: acctId,
      account_name: meta.name,
      broker_name: meta.broker,
      option_type: null,
      strike_price: null,
      expiry_date: null,
      days_to_expiry: null,
      pe_ratio: null,
      ps_ratio: null,
      revenue_growth: null,
      week_52_high: null,
      week_52_low: null,
      rsi: null,
      sector: null,
      industry: null,
      market_cap: null,
      prev_close: null,
      day_change_pct: null,
      one_week_change: null,
      one_month_change: null,
      one_year_change: null,
      group_id: null,
      group_name: null,
      group_color: null,
      note: null,
      comment: null,
      earned_premium: null,
    });
  }

  return positions;
}

const ALL_POSITIONS = buildAllPositions();

export function getDemoAccounts(): Account[] {
  return Object.entries(ACCOUNT_CASH).map(([id, meta]) => {
    const acctPositions = ALL_POSITIONS.filter((p) => p.account_id === id);
    const totalValue = round2(acctPositions.reduce((s, p) => s + p.market_value, 0));
    return {
      id,
      name: meta.name,
      number: meta.number,
      institution_name: meta.broker,
      broker_name: meta.broker,
      total_value: totalValue,
      cash_value: meta.cash,
      authorization_id: `direct_${meta.broker.toLowerCase()}`,
      connection_type: "trade",
      tradable: true,
      disabled: false,
    };
  });
}

export function getDemoPortfolio(accountId: string): PortfolioResponse {
  const isAll = accountId === "ALL";
  const positions = isAll
    ? ALL_POSITIONS
    : ALL_POSITIONS.filter((p) => p.account_id === accountId);
  const meta = ACCOUNT_CASH[accountId];
  return {
    account_id: accountId,
    account_name: isAll ? "All Accounts" : meta?.name ?? accountId,
    broker_name: isAll ? null : meta?.broker ?? null,
    positions,
    total_market_value: round2(positions.reduce((s, p) => s + p.market_value, 0)),
    total_unrealized_pnl: round2(positions.reduce((s, p) => s + p.unrealized_pnl, 0)),
    position_count: positions.length,
    last_updated: new Date().toISOString(),
  };
}

// ── Notes & Theses ──────────────────────────────────────────────────────────

export function getDemoNotes(): Note[] {
  const updated = isoTimestampHoursAgo(14);
  return DEMO_TICKERS.map((ticker) => {
    const prof = TICKER_PROFILES[ticker];
    return {
      id: `note-${ticker}`,
      ticker,
      account_id: null,
      note_text: prof.thesis_title,
      comment: prof.thesis_body,
      updated_at: updated,
    };
  });
}

// ── Historical Orders & Trade Stats ─────────────────────────────────────────

interface OrderSeed {
  daysAgo: number;
  ticker: string;
  account_id: string;
  action: "BUY" | "SELL";
  qty: number;
  price: number;
  order_type?: string;
}

const ORDER_SEEDS: OrderSeed[] = [
  { daysAgo: 3, ticker: "GOOGL", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 25, price: 171.8, order_type: "Limit" },
  { daysAgo: 6, ticker: "CRWD", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 10, price: 338.5, order_type: "Limit" },
  { daysAgo: 9, ticker: "VOO", account_id: "RH_IRA", action: "BUY", qty: 2, price: 541.2, order_type: "Market" },
  { daysAgo: 12, ticker: "PLTR", account_id: "RH_INDIVIDUAL", action: "SELL", qty: 40, price: 74.6, order_type: "Limit" },
  { daysAgo: 15, ticker: "MSFT", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 10, price: 428.4, order_type: "Limit" },
  { daysAgo: 19, ticker: "AMZN", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 18, price: 201.5, order_type: "Limit" },
  { daysAgo: 22, ticker: "NVDA", account_id: "SCHWAB_BROKERAGE", action: "SELL", qty: 25, price: 144.2, order_type: "Limit" },
  { daysAgo: 26, ticker: "LLY", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 6, price: 822.0, order_type: "Limit" },
  { daysAgo: 31, ticker: "GOOGL", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 30, price: 178.6, order_type: "Market" },
  { daysAgo: 35, ticker: "CRWD", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 12, price: 348.9, order_type: "Limit" },
  { daysAgo: 40, ticker: "QQQ", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 5, price: 504.2, order_type: "Market" },
  { daysAgo: 44, ticker: "META", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 8, price: 589.0, order_type: "Limit" },
  { daysAgo: 49, ticker: "COST", account_id: "SCHWAB_BROKERAGE", action: "SELL", qty: 4, price: 936.5, order_type: "Limit" },
  { daysAgo: 55, ticker: "AVGO", account_id: "RH_IRA", action: "BUY", qty: 14, price: 198.2, order_type: "Limit" },
  { daysAgo: 62, ticker: "AAPL", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 20, price: 221.4, order_type: "Market" },
  { daysAgo: 68, ticker: "JPM", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 16, price: 226.8, order_type: "Limit" },
  { daysAgo: 74, ticker: "NVDA", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 40, price: 118.4, order_type: "Limit" },
  { daysAgo: 82, ticker: "MSFT", account_id: "RH_IRA", action: "BUY", qty: 12, price: 412.6, order_type: "Market" },
  { daysAgo: 90, ticker: "VOO", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 12, price: 518.4, order_type: "Market" },
  { daysAgo: 98, ticker: "AMZN", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 25, price: 186.2, order_type: "Limit" },
  { daysAgo: 108, ticker: "PLTR", account_id: "RH_INDIVIDUAL", action: "SELL", qty: 50, price: 58.2, order_type: "Limit" },
  { daysAgo: 118, ticker: "GOOGL", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 40, price: 164.5, order_type: "Limit" },
  { daysAgo: 126, ticker: "LLY", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 8, price: 764.0, order_type: "Limit" },
  { daysAgo: 138, ticker: "CRWD", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 15, price: 274.2, order_type: "Limit" },
  { daysAgo: 150, ticker: "META", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 12, price: 508.5, order_type: "Market" },
  { daysAgo: 164, ticker: "AVGO", account_id: "RH_IRA", action: "BUY", qty: 18, price: 162.8, order_type: "Limit" },
  { daysAgo: 178, ticker: "NVDA", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 60, price: 96.4, order_type: "Limit" },
  { daysAgo: 192, ticker: "PLTR", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 150, price: 28.4, order_type: "Market" },
  { daysAgo: 210, ticker: "AAPL", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 35, price: 189.2, order_type: "Limit" },
  { daysAgo: 228, ticker: "JPM", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 28, price: 194.6, order_type: "Market" },
  { daysAgo: 245, ticker: "COST", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 10, price: 762.0, order_type: "Limit" },
  { daysAgo: 265, ticker: "QQQ", account_id: "RH_INDIVIDUAL", action: "BUY", qty: 12, price: 446.5, order_type: "Market" },
  { daysAgo: 288, ticker: "VOO", account_id: "RH_IRA", action: "BUY", qty: 24, price: 468.2, order_type: "Market" },
  { daysAgo: 312, ticker: "MSFT", account_id: "SCHWAB_BROKERAGE", action: "BUY", qty: 20, price: 378.0, order_type: "Limit" },
];

export function getDemoOrders(accountId?: string): Order[] {
  const list = ORDER_SEEDS.map((o, idx) => {
    const prof = TICKER_PROFILES[o.ticker];
    const acct = ACCOUNT_CASH[o.account_id];
    const ts = `${isoDaysAgo(o.daysAgo)}T15:${String(10 + (idx % 45)).padStart(2, "0")}:00Z`;
    return {
      id: `demo-ord-${idx + 1}`,
      ticker: o.ticker,
      description: prof?.description ?? o.ticker,
      asset_type: prof?.asset_type ?? "stock",
      action: o.action,
      order_type: o.order_type ?? "Market",
      status: "EXECUTED",
      total_quantity: o.qty,
      filled_quantity: o.qty,
      execution_price: o.price,
      limit_price: o.order_type === "Limit" ? o.price : null,
      total_value: round2(o.qty * o.price),
      time_placed: ts,
      time_executed: ts,
      account_id: o.account_id,
      account_name: acct?.name ?? o.account_id,
      broker_name: acct?.broker ?? null,
      option_type: null,
      strike_price: null,
      expiry_date: null,
    } satisfies Order;
  });
  return accountId && accountId !== "ALL"
    ? list.filter((o) => o.account_id === accountId)
    : list;
}

export function getDemoTradeStats(n = 5): TradeStatsResponse {
  const orders = getDemoOrders();
  const byTicker = new Map<string, { buys: Order[]; sells: Order[] }>();
  for (const o of orders) {
    const entry = byTicker.get(o.ticker) ?? { buys: [], sells: [] };
    if (o.action === "BUY") entry.buys.push(o);
    if (o.action === "SELL") entry.sells.push(o);
    byTicker.set(o.ticker, entry);
  }

  const stats: Record<string, TickerTradeStats> = {};
  for (const [ticker, { buys, sells }] of byTicker.entries()) {
    const recentBuys = buys.slice(0, n);
    const recentSells = sells.slice(0, n);
    const agg = (arr: Order[]) => {
      if (arr.length === 0) return null;
      const totalQty = arr.reduce((s, o) => s + o.filled_quantity, 0);
      const totalVal = arr.reduce((s, o) => s + (o.total_value ?? 0), 0);
      return {
        count: arr.length,
        avg_price: totalQty > 0 ? round2(totalVal / totalQty) : 0,
        total_qty: round2(totalQty),
      };
    };
    stats[ticker] = {
      buys: agg(recentBuys),
      sells: agg(recentSells),
    };
  }
  return { n, stats };
}

// ── Deterministic Time-Series Generators ────────────────────────────────────

function computeRsiSeries(closes: number[], period = 14): (number | null)[] {
  const out: (number | null)[] = new Array(closes.length).fill(null);
  if (closes.length <= period) return out;
  let gainSum = 0;
  let lossSum = 0;
  for (let i = 1; i <= period; i++) {
    const diff = closes[i] - closes[i - 1];
    if (diff >= 0) gainSum += diff;
    else lossSum -= diff;
  }
  let avgGain = gainSum / period;
  let avgLoss = lossSum / period;
  out[period] = avgLoss === 0 ? 100 : round2(100 - 100 / (1 + avgGain / avgLoss));
  for (let i = period + 1; i < closes.length; i++) {
    const diff = closes[i] - closes[i - 1];
    const gain = diff > 0 ? diff : 0;
    const loss = diff < 0 ? -diff : 0;
    avgGain = (avgGain * (period - 1) + gain) / period;
    avgLoss = (avgLoss * (period - 1) + loss) / period;
    out[i] = avgLoss === 0 ? 100 : round2(100 - 100 / (1 + avgGain / avgLoss));
  }
  return out;
}

const priceHistoryCache = new Map<string, HistoricalBar[]>();

export function getDemoPriceHistory(ticker: string, days = 730): HistoricalBar[] {
  const key = ticker.toUpperCase();
  let full = priceHistoryCache.get(key);
  if (!full) {
    const prof = TICKER_PROFILES[key];
    const targetPrice = prof?.price ?? 150;
    const yrRet = (prof?.one_year_change ?? 18) / 100;
    const dates = tradingDates(760);
    const rng = mulberry32(hashSeed(`price-${key}`));

    // Walk backward/forward so the series starts naturally and lands on targetPrice
    const startPrice = targetPrice / Math.max(0.4, 1 + yrRet * 1.45);
    const n = dates.length;
    const raw: number[] = [startPrice];
    const drift = Math.log(targetPrice / startPrice) / Math.max(1, n - 1);
    for (let i = 1; i < n; i++) {
      const shock = (rng() - 0.5) * 0.032;
      raw.push(Math.max(5, raw[i - 1] * Math.exp(drift + shock)));
    }
    // Smoothly anchor final close to targetPrice
    const endRatio = targetPrice / raw[n - 1];
    const closes = raw.map((v, i) => {
      const w = i / (n - 1);
      return round2(v * (1 + (endRatio - 1) * w));
    });
    closes[n - 1] = targetPrice;

    const rsis = computeRsiSeries(closes, 14);
    if (prof) {
      rsis[n - 1] = prof.rsi;
    }

    full = dates.map((date, i) => {
      const c = closes[i];
      const prev = i > 0 ? closes[i - 1] : c;
      const spread = Math.max(0.25, c * (0.006 + rng() * 0.014));
      const o = round2(prev + (c - prev) * (0.3 + rng() * 0.4));
      const h = round2(Math.max(o, c) + spread * rng());
      const l = round2(Math.max(1, Math.min(o, c) - spread * rng()));
      const vol = Math.round((12 + rng() * 26) * 1_000_000);
      return {
        date,
        open: o,
        high: h,
        low: l,
        close: c,
        volume: vol,
        rsi: rsis[i],
      };
    });
    priceHistoryCache.set(key, full);
  }

  const cutoff = isoDaysAgo(days);
  return full.filter((b) => b.date >= cutoff);
}

export function getDemoValuationHistory(ticker: string, days = 730): ValuationBar[] {
  const key = ticker.toUpperCase();
  const prof = TICKER_PROFILES[key];
  if (!prof || (prof.pe_ratio == null && prof.ps_ratio == null)) return [];

  const bars = getDemoPriceHistory(key, days);
  if (bars.length === 0) return [];

  const revBase = (prof.ttm_revenue_b ?? 50) * 1e9;
  const niBase = (prof.ttm_ni_b ?? 12) * 1e9;
  const revGrowthAnnual = (prof.revenue_growth ?? 12) / 100;
  const niGrowthAnnual = (prof.ni_growth ?? 14) / 100;
  const n = bars.length;

  return bars.map((b, i) => {
    const yearsBack = ((n - 1 - i) / Math.max(1, n - 1)) * (days / 365);
    const revFactor = Math.pow(1 + revGrowthAnnual, -yearsBack);
    const niFactor = Math.pow(1 + niGrowthAnnual, -yearsBack);
    const priceRatio = b.close / prof.price;

    const pe = prof.pe_ratio != null ? round2(prof.pe_ratio * (priceRatio / Math.max(0.35, niFactor))) : null;
    const ps = prof.ps_ratio != null ? round2(prof.ps_ratio * (priceRatio / Math.max(0.35, revFactor))) : null;
    return {
      date: b.date,
      price: b.close,
      pe,
      ps,
      ttm_revenue: Math.round(revBase * revFactor),
      ttm_ni: Math.round(niBase * niFactor),
    };
  });
}

export function getDemoGrowthHistory(ticker: string, days = 9999): GrowthBar[] {
  const key = ticker.toUpperCase();
  const prof = TICKER_PROFILES[key];
  if (!prof || prof.ttm_revenue_b == null || prof.ttm_ni_b == null) return [];

  const rng = mulberry32(hashSeed(`growth-${key}`));
  const revGrowthBase = prof.revenue_growth ?? 12;
  const niGrowthBase = prof.ni_growth ?? 15;
  const totalQuarters = 12;
  const now = new Date();
  const curQuarter = Math.floor(now.getUTCMonth() / 3); // 0..3
  const curYear = now.getUTCFullYear();

  const list: GrowthBar[] = [];
  for (let back = totalQuarters - 1; back >= 0; back--) {
    const qIndex = curYear * 4 + curQuarter - back - 1;
    const yr = Math.floor(qIndex / 4);
    const q = ((qIndex % 4) + 4) % 4; // 0..3
    const endMonth = (q + 1) * 3;
    const endDay = [31, 30, 30, 31][q];
    const endDate = `${yr}-${String(endMonth).padStart(2, "0")}-${endDay}`;
    const yearsBack = back / 4;

    const rev = Math.round((prof.ttm_revenue_b * 1e9) / Math.pow(1 + revGrowthBase / 100, yearsBack));
    const ni = Math.round((prof.ttm_ni_b * 1e9) / Math.pow(1 + niGrowthBase / 100, yearsBack));
    const revG = round2(revGrowthBase + (rng() - 0.5) * 6.5);
    const niG = round2(niGrowthBase + (rng() - 0.5) * 11.0);

    list.push({
      quarter: `Q${q + 1} ${yr}`,
      end_date: endDate,
      revenue: rev,
      ni,
      revenue_growth: back === 0 ? prof.revenue_growth : revG,
      ni_growth: back === 0 ? prof.ni_growth : niG,
    });
  }

  if (days >= 9999) return list;
  const cutoff = isoDaysAgo(days);
  return list.filter((g) => g.end_date >= cutoff);
}

export function getDemoPositionHistory(ticker: string, days = 365): PositionSnapshot[] {
  const key = ticker.toUpperCase();
  const held = ALL_POSITIONS.filter((p) => p.ticker === key && p.asset_type !== "option");
  const totalUnits = held.reduce((s, p) => s + p.units, 0);
  const totalCost = held.reduce((s, p) => s + p.average_purchase_price * p.units, 0);
  if (totalUnits <= 0) return [];

  const bars = getDemoPriceHistory(key, days);
  return bars.map((b) => {
    const mv = round2(b.close * totalUnits);
    return {
      date: b.date,
      market_value: mv,
      unrealized_pnl: round2(mv - totalCost),
      close: b.close,
    };
  });
}

export function getDemoNetWorth(days = 365): NetWorthBar[] {
  const currentPortfolio = getDemoPortfolio("ALL");
  const currentTotal = currentPortfolio.total_market_value;
  const currentPnl = currentPortfolio.total_unrealized_pnl;
  const totalCost = currentTotal - currentPnl;

  const dates = tradingDates(days);
  const rng = mulberry32(hashSeed("net-worth-demo"));
  const n = dates.length;
  const startTotal = currentTotal * 0.78;
  const drift = Math.log(currentTotal / startTotal) / Math.max(1, n - 1);

  const raw: number[] = [startTotal];
  for (let i = 1; i < n; i++) {
    const shock = (rng() - 0.49) * 0.012;
    raw.push(raw[i - 1] * Math.exp(drift + shock));
  }
  const endRatio = currentTotal / raw[n - 1];

  return dates.map((date, i) => {
    const w = i / Math.max(1, n - 1);
    const val = i === n - 1 ? currentTotal : round2(raw[i] * (1 + (endRatio - 1) * w));
    // Cost basis ramps gently over the year due to recurring buys
    const costAtDate = totalCost * (0.91 + 0.09 * w);
    return {
      date,
      total_value: val,
      total_pnl: round2(val - costAtDate),
    };
  });
}

// ── Opportunities & Signals ─────────────────────────────────────────────────

export function getDemoSignals(accountId = "ALL", lookbackDays = 730): SignalsResponse {
  const port = getDemoPortfolio(accountId);
  const totalValue = port.total_market_value;
  const tradeStats = getDemoTradeStats(5).stats;

  // Consolidate equity/ETF positions by ticker
  const grouped = new Map<
    string,
    {
      units: number;
      costTotal: number;
      mv: number;
      accounts: string[];
      primaryAccountId: string;
      primaryMv: number;
    }
  >();

  for (const p of port.positions) {
    if (p.asset_type === "cash" || p.asset_type === "option" || p.asset_type === "crypto") {
      continue;
    }
    const existing = grouped.get(p.ticker) ?? {
      units: 0,
      costTotal: 0,
      mv: 0,
      accounts: [],
      primaryAccountId: p.account_id,
      primaryMv: -1,
    };
    existing.units += p.units;
    existing.costTotal += p.average_purchase_price * p.units;
    existing.mv += p.market_value;
    if (!existing.accounts.includes(p.account_name)) {
      existing.accounts.push(p.account_name);
    }
    if (p.market_value > existing.primaryMv) {
      existing.primaryMv = p.market_value;
      existing.primaryAccountId = p.account_id;
    }
    grouped.set(p.ticker, existing);
  }

  const items: OpportunityItem[] = [];
  for (const [ticker, g] of grouped.entries()) {
    const prof = TICKER_PROFILES[ticker];
    if (!prof) continue;

    const avgCost = g.units > 0 ? round2(g.costTotal / g.units) : 0;
    const upnl = round2(g.mv - g.costTotal);
    const upnlPct = g.costTotal > 0 ? round2((upnl / g.costTotal) * 100) : 0;
    const weight = totalValue > 0 ? round2((g.mv / totalValue) * 100) : 0;
    const drawdown = round2(((prof.price - prof.week_52_high) / prof.week_52_high) * 100);
    const range52w = round2(
      ((prof.price - prof.week_52_low) / Math.max(0.01, prof.week_52_high - prof.week_52_low)) * 100
    );
    const recentBuy = tradeStats[ticker]?.buys?.avg_price ?? null;
    const vsRecentBuy = recentBuy ? round2(((prof.price - recentBuy) / recentBuy) * 100) : null;
    const valPct = prof.pe_percentile ?? prof.ps_percentile;

    items.push({
      ticker: prof.ticker,
      description: prof.description,
      asset_type: prof.asset_type,
      primary_account_id: g.primaryAccountId,
      accounts: g.accounts,
      units: round2(g.units),
      price: prof.price,
      market_value: round2(g.mv),
      portfolio_weight_pct: weight,
      average_cost: avgCost,
      unrealized_pnl: upnl,
      unrealized_pnl_pct: upnlPct,
      rsi: prof.rsi,
      week_52_low: prof.week_52_low,
      week_52_high: prof.week_52_high,
      drawdown_pct: drawdown,
      range_52w_pct: range52w,
      one_month_change: prof.one_month_change,
      one_year_change: prof.one_year_change,
      pe_current: prof.pe_ratio,
      pe_median: prof.pe_median,
      pe_min: prof.pe_min,
      pe_max: prof.pe_max,
      pe_percentile: prof.pe_percentile,
      ps_current: prof.ps_ratio,
      ps_median: prof.ps_median,
      ps_min: prof.ps_min,
      ps_max: prof.ps_max,
      ps_percentile: prof.ps_percentile,
      val_percentile: valPct,
      valuation_days: Math.min(lookbackDays, 504),
      revenue_growth_pct: prof.revenue_growth,
      ni_growth_pct: prof.ni_growth,
      financials_improving:
        (prof.revenue_growth ?? 0) > 8 && (prof.ni_growth ?? 0) > 10,
      avg_recent_buy: recentBuy,
      vs_recent_buy_pct: vsRecentBuy,
      signal: prof.signal,
      dislocation_flag: prof.dislocation_flag,
      accumulate_score: prof.accumulate_score,
      trim_score: prof.trim_score,
      reasons: prof.reasons,
    });
  }

  const orderRank: Record<string, number> = {
    dislocation: 0,
    accumulate: 1,
    trim: 2,
    hold: 3,
  };
  items.sort((a, b) => {
    const r = (orderRank[a.signal] ?? 9) - (orderRank[b.signal] ?? 9);
    if (r !== 0) return r;
    return b.market_value - a.market_value;
  });

  return {
    lookback_days: lookbackDays,
    total_portfolio_value: totalValue,
    analyzed_count: items.length,
    dislocation_count: items.filter((i) => i.signal === "dislocation").length,
    accumulate_count: items.filter((i) => i.signal === "accumulate").length,
    trim_count: items.filter((i) => i.signal === "trim").length,
    hold_count: items.filter((i) => i.signal === "hold").length,
    items,
  };
}

// ── Trading Desk (Settings, Quotes, Open Orders, Recurring, Audit) ──────────

export function getDemoTradingSettings(): TradingSettings {
  return {
    dry_run_mode: true,
    max_order_notional: 10000,
    require_confirmation: true,
    allow_extended_hours: false,
    updated_at: isoTimestampHoursAgo(48),
  };
}

export function getDemoQuote(symbol: string): Quote | null {
  const key = symbol.trim().toUpperCase();
  const prof = TICKER_PROFILES[key];
  if (!prof) return null;
  const prevClose = round2(prof.price / (1 + prof.day_change_pct / 100));
  const change = round2(prof.price - prevClose);
  const spread = Math.max(0.02, round2(prof.price * 0.0004));
  return {
    symbol: prof.ticker,
    last_price: prof.price,
    bid: round2(prof.price - spread),
    ask: round2(prof.price + spread),
    previous_close: prevClose,
    change,
    change_pct: prof.day_change_pct,
    source: "demo-quote",
    timestamp: new Date().toISOString(),
  };
}

export function getDemoOpenOrders(accountId?: string): WorkingOrder[] {
  const all: WorkingOrder[] = [
    {
      id: "dry-ord-101",
      order_id: "DRY-2026-0101",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      ticker: "GOOGL",
      asset_type: "stock",
      side: "BUY",
      order_type: "limit",
      quantity: 20,
      filled_quantity: 0,
      limit_price: 160.0,
      stop_price: null,
      average_price: null,
      net_amount: 3200.0,
      time_in_force: "gtc",
      extended_hours: false,
      state: "working",
      raw_state: "WORKING",
      dry_run: true,
      created_at: isoTimestampHoursAgo(6),
      updated_at: isoTimestampHoursAgo(6),
      cancelable: true,
      replaceable: true,
    },
    {
      id: "dry-ord-102",
      order_id: "DRY-2026-0102",
      broker_name: "Schwab",
      account_id: "SCHWAB_BROKERAGE",
      account_name: "Schwab Brokerage (...4821)",
      ticker: "NVDA",
      asset_type: "stock",
      side: "SELL",
      order_type: "limit",
      quantity: 30,
      filled_quantity: 0,
      limit_price: 152.5,
      stop_price: null,
      average_price: null,
      net_amount: 4575.0,
      time_in_force: "gtc",
      extended_hours: false,
      state: "working",
      raw_state: "WORKING",
      dry_run: true,
      created_at: isoTimestampHoursAgo(18),
      updated_at: isoTimestampHoursAgo(12),
      cancelable: true,
      replaceable: true,
    },
    {
      id: "dry-ord-103",
      order_id: "DRY-2026-0103",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      ticker: "CRWD",
      asset_type: "stock",
      side: "BUY",
      order_type: "stop_limit",
      quantity: 12,
      filled_quantity: 0,
      limit_price: 305.0,
      stop_price: 308.0,
      average_price: null,
      net_amount: 3660.0,
      time_in_force: "day",
      extended_hours: false,
      state: "working",
      raw_state: "WORKING",
      dry_run: true,
      created_at: isoTimestampHoursAgo(3),
      updated_at: isoTimestampHoursAgo(3),
      cancelable: true,
      replaceable: true,
    },
  ];
  return accountId && accountId !== "ALL"
    ? all.filter((o) => o.account_id === accountId)
    : all;
}

export function getDemoRecurringSchedules(accountId?: string): RecurringSchedule[] {
  const all: RecurringSchedule[] = [
    {
      id: "rec-voo-1",
      broker_name: "Robinhood",
      account_id: "RH_IRA",
      account_name: "Robinhood Roth IRA",
      ticker: "VOO",
      instrument_id: "inst-voo",
      state: "active",
      frequency: "daily",
      amount: 50,
      source_of_funds: "buying_power",
      start_date: isoDaysAgo(240),
      next_investment_date: isoDaysAgo(-1),
      total_invested: 8450,
      total_purchased_quantity: 16.42,
      paused_reason: null,
      updated_at: isoTimestampHoursAgo(24),
      dry_run: false,
    },
    {
      id: "rec-qqq-2",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      ticker: "QQQ",
      instrument_id: "inst-qqq",
      state: "active",
      frequency: "daily",
      amount: 35,
      source_of_funds: "buying_power",
      start_date: isoDaysAgo(195),
      next_investment_date: isoDaysAgo(-1),
      total_invested: 4620,
      total_purchased_quantity: 9.54,
      paused_reason: null,
      updated_at: isoTimestampHoursAgo(24),
      dry_run: false,
    },
    {
      id: "rec-msft-3",
      broker_name: "Robinhood",
      account_id: "RH_IRA",
      account_name: "Robinhood Roth IRA",
      ticker: "MSFT",
      instrument_id: "inst-msft",
      state: "active",
      frequency: "weekly",
      amount: 150,
      source_of_funds: "buying_power",
      start_date: isoDaysAgo(160),
      next_investment_date: isoDaysAgo(-4),
      total_invested: 3450,
      total_purchased_quantity: 8.35,
      paused_reason: null,
      updated_at: isoTimestampHoursAgo(48),
      dry_run: false,
    },
    {
      id: "rec-amzn-4",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      ticker: "AMZN",
      instrument_id: "inst-amzn",
      state: "paused",
      frequency: "biweekly",
      amount: 200,
      source_of_funds: "buying_power",
      start_date: isoDaysAgo(210),
      next_investment_date: null,
      total_invested: 2800,
      total_purchased_quantity: 14.9,
      paused_reason: "Paused by user",
      updated_at: isoTimestampHoursAgo(120),
      dry_run: false,
    },
  ];
  return accountId && accountId !== "ALL"
    ? all.filter((s) => s.account_id === accountId)
    : all;
}

export function getDemoAuditLog(limit = 100, accountId?: string): AuditLogEntry[] {
  const all: AuditLogEntry[] = [
    {
      id: "aud-1",
      timestamp: isoTimestampHoursAgo(3),
      action: "PLACE",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      symbol: "CRWD",
      side: "BUY",
      order_type: "stop_limit",
      quantity: 12,
      limit_price: 305.0,
      stop_price: 308.0,
      time_in_force: "day",
      estimated_notional: 3660.0,
      dry_run: true,
      broker_order_id: "DRY-2026-0103",
      status: "working",
      message: "Dry-run stop-limit order accepted",
    },
    {
      id: "aud-2",
      timestamp: isoTimestampHoursAgo(6),
      action: "PLACE",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      symbol: "GOOGL",
      side: "BUY",
      order_type: "limit",
      quantity: 20,
      limit_price: 160.0,
      stop_price: null,
      time_in_force: "gtc",
      estimated_notional: 3200.0,
      dry_run: true,
      broker_order_id: "DRY-2026-0101",
      status: "working",
      message: "Dry-run limit order accepted (Valuation Dislocation trigger)",
    },
    {
      id: "aud-3",
      timestamp: isoTimestampHoursAgo(12),
      action: "REPLACE",
      broker_name: "Schwab",
      account_id: "SCHWAB_BROKERAGE",
      account_name: "Schwab Brokerage (...4821)",
      symbol: "NVDA",
      side: "SELL",
      order_type: "limit",
      quantity: 30,
      limit_price: 152.5,
      stop_price: null,
      time_in_force: "gtc",
      estimated_notional: 4575.0,
      dry_run: true,
      broker_order_id: "DRY-2026-0102",
      status: "working",
      message: "Raised trim limit price from $150.00 to $152.50",
    },
    {
      id: "aud-4",
      timestamp: isoTimestampHoursAgo(18),
      action: "PLACE",
      broker_name: "Schwab",
      account_id: "SCHWAB_BROKERAGE",
      account_name: "Schwab Brokerage (...4821)",
      symbol: "NVDA",
      side: "SELL",
      order_type: "limit",
      quantity: 30,
      limit_price: 150.0,
      stop_price: null,
      time_in_force: "gtc",
      estimated_notional: 4500.0,
      dry_run: true,
      broker_order_id: "DRY-2026-0102",
      status: "working",
      message: "Dry-run trim order placed",
    },
    {
      id: "aud-5",
      timestamp: isoTimestampHoursAgo(26),
      action: "REJECTED",
      broker_name: "Schwab",
      account_id: "SCHWAB_BROKERAGE",
      account_name: "Schwab Brokerage (...4821)",
      symbol: "LLY",
      side: "BUY",
      order_type: "limit",
      quantity: 20,
      limit_price: 780.0,
      stop_price: null,
      time_in_force: "day",
      estimated_notional: 15600.0,
      dry_run: true,
      broker_order_id: null,
      status: "rejected",
      message: "Blocked by guardrail: estimated notional $15,600 exceeds max cap $10,000",
    },
    {
      id: "aud-6",
      timestamp: isoTimestampHoursAgo(52),
      action: "CANCEL",
      broker_name: "Robinhood",
      account_id: "RH_INDIVIDUAL",
      account_name: "Robinhood Individual",
      symbol: "AMZN",
      side: "BUY",
      order_type: "limit",
      quantity: 15,
      limit_price: 185.0,
      stop_price: null,
      time_in_force: "day",
      estimated_notional: 2775.0,
      dry_run: true,
      broker_order_id: "DRY-2026-0098",
      status: "canceled",
      message: "Dry-run order canceled by user",
    },
  ];
  const filtered =
    accountId && accountId !== "ALL"
      ? all.filter((a) => a.account_id === accountId)
      : all;
  return filtered.slice(0, limit);
}

// ── Broker Status & Connections (Settings Page) ─────────────────────────────

export function getDemoDirectBrokersStatus(): DirectBrokersStatus {
  return {
    active_providers: ["robinhood", "schwab"],
    providers: {
      robinhood: {
        provider: "robinhood",
        display_name: "Robinhood",
        enabled: true,
        configured: true,
        authenticated: true,
        tradable: true,
        account_count: 2,
        accounts: ["Robinhood Individual", "Robinhood Roth IRA"],
        last_error: null,
        api_type: "direct_api",
        cred_path: "(demo showcase — synthetic session)",
      },
      schwab: {
        provider: "schwab",
        display_name: "Charles Schwab",
        enabled: true,
        configured: true,
        authenticated: true,
        tradable: true,
        account_count: 1,
        accounts: ["Schwab Brokerage (...4821)"],
        last_error: null,
        api_type: "oauth2",
        needs_reauth: false,
        refresh_expires_in_hours: 148,
        refresh_expires_at: isoTimestampHoursAgo(-148),
        callback_url: "https://127.0.0.1:8182",
        app_key_masked: "demo****92a1",
      },
      snaptrade: {
        provider: "snaptrade",
        display_name: "SnapTrade",
        enabled: false,
        configured: false,
        authenticated: false,
        tradable: false,
        account_count: 0,
        accounts: [],
        last_error: null,
        api_type: "aggregator",
      },
    },
  };
}

export function getDemoBrokerConnections(): BrokerConnection[] {
  return [
    {
      id: "conn-demo-rh",
      authorization_id: "direct_robinhood",
      broker_slug: "ROBINHOOD",
      broker_name: "Robinhood",
      status: "active",
      connection_type: "trade",
      allows_trading: true,
      connected_at: CREATED_ISO,
    },
    {
      id: "conn-demo-schwab",
      authorization_id: "direct_schwab",
      broker_slug: "SCHWAB",
      broker_name: "Charles Schwab",
      status: "active",
      connection_type: "trade",
      allows_trading: true,
      connected_at: CREATED_ISO,
    },
  ];
}

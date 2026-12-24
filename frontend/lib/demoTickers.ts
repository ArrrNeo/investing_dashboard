/**
 * Single source of truth for demo tickers so Server Components (generateStaticParams)
 * and the in-browser mock API stay in sync during static exports.
 */
export const DEMO_TICKERS = [
  "NVDA",
  "AVGO",
  "MSFT",
  "AAPL",
  "GOOGL",
  "AMZN",
  "META",
  "CRWD",
  "PLTR",
  "VOO",
  "QQQ",
  "LLY",
  "JPM",
  "COST",
] as const;

export type DemoTicker = (typeof DEMO_TICKERS)[number];

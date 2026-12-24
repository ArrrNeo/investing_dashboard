/**
 * In-browser read-only mock implementation of `api` for the static demo showcase.
 * All read methods resolve immediately from deterministic fixtures; all write
 * methods reject with a clear read-only message.
 */
import type {
  EquityOrderRequest,
  OrderPreview,
} from "./types";
import {
  DEMO_GROUPS,
  getDemoAccounts,
  getDemoAuditLog,
  getDemoBrokerConnections,
  getDemoDirectBrokersStatus,
  getDemoGrowthHistory,
  getDemoNetWorth,
  getDemoNotes,
  getDemoOpenOrders,
  getDemoOrders,
  getDemoPortfolio,
  getDemoPositionHistory,
  getDemoPriceHistory,
  getDemoQuote,
  getDemoRecurringSchedules,
  getDemoSignals,
  getDemoTradeStats,
  getDemoTradingSettings,
  getDemoValuationHistory,
} from "./demoData";

const READONLY_ERROR = "Read-only demo showcase: modifications are disabled.";

function readOnlyReject<T = never>(): Promise<T> {
  return Promise.reject(new Error(READONLY_ERROR));
}

function buildDemoOrderPreview(body: EquityOrderRequest): OrderPreview {
  const accounts = getDemoAccounts();
  const acct = accounts.find((a) => a.id === body.account_id) ?? accounts[0];
  const settings = getDemoTradingSettings();
  const sym = body.symbol.trim().toUpperCase();
  const quote = getDemoQuote(sym);
  const refPrice =
    body.order_type === "limit" || body.order_type === "stop_limit"
      ? body.limit_price ?? quote?.last_price ?? null
      : body.order_type === "stop"
        ? body.stop_price ?? quote?.last_price ?? null
        : quote?.last_price ?? null;

  const estNotional =
    refPrice != null && body.quantity > 0
      ? Math.round(refPrice * body.quantity * 100) / 100
      : null;

  const blocking_errors: string[] = [];
  const warnings: string[] = [
    "Read-only demo showcase — order preview is live, but submitting orders is disabled.",
  ];

  if (!sym) blocking_errors.push("Symbol is required.");
  if (!body.quantity || body.quantity <= 0) blocking_errors.push("Quantity must be greater than 0.");
  if (!quote) warnings.push(`Ticker "${sym}" is outside the demo watchlist; showing simulated preview.`);
  if ((body.order_type === "limit" || body.order_type === "stop_limit") && !body.limit_price) {
    blocking_errors.push("Limit price is required for limit orders.");
  }
  if ((body.order_type === "stop" || body.order_type === "stop_limit") && !body.stop_price) {
    blocking_errors.push("Stop price is required for stop orders.");
  }
  if (body.extended_hours && !settings.allow_extended_hours) {
    blocking_errors.push("Extended hours trading is disabled in Trading Desk guardrails.");
  }
  if (estNotional != null && settings.max_order_notional > 0 && estNotional > settings.max_order_notional) {
    blocking_errors.push(
      `Estimated notional ($${estNotional.toLocaleString()}) exceeds max order cap ($${settings.max_order_notional.toLocaleString()}).`
    );
  }

  return {
    valid: blocking_errors.length === 0,
    dry_run: true,
    account_id: acct?.id ?? body.account_id,
    account_name: acct?.name ?? body.account_id,
    broker_name: acct?.broker_name ?? "Demo Broker",
    account_tradable: true,
    symbol: sym,
    side: body.side,
    order_type: body.order_type,
    quantity: body.quantity,
    limit_price: body.limit_price ?? null,
    stop_price: body.stop_price ?? null,
    time_in_force: body.time_in_force,
    extended_hours: body.extended_hours,
    reference_price: refPrice,
    estimated_notional: estNotional,
    max_order_notional: settings.max_order_notional,
    quote,
    warnings,
    blocking_errors,
  };
}

export const demoApi = {
  auth: {
    status: async () => ({
      id: "demo-user",
      username: "demo",
      snaptrade_user_id: "demo-showcase",
      broker_count: 2,
    }),
    register: async () => readOnlyReject<string>(),
  },
  accounts: {
    list: async (_opts?: { includeHidden?: boolean }) => getDemoAccounts(),
    updatePreferences: async () => readOnlyReject(),
  },
  portfolio: {
    get: async (accountId: string) => getDemoPortfolio(accountId),
    all: async () => getDemoPortfolio("ALL"),
  },
  brokers: {
    directStatus: async () => getDemoDirectBrokersStatus(),
    robinhoodLogin: async () => readOnlyReject(),
    schwabConfig: async () => readOnlyReject(),
    schwabAuthUrl: async () => readOnlyReject(),
    schwabExchange: async () => readOnlyReject(),
    schwabRefresh: async () => readOnlyReject(),
    syncPositions: async () => readOnlyReject(),
    connections: async () => getDemoBrokerConnections(),
    sync: async () => readOnlyReject(),
    connect: async () => readOnlyReject(),
    disconnect: async () => readOnlyReject(),
  },
  orders: {
    forAccount: async (accountId: string) => getDemoOrders(accountId),
    all: async () => getDemoOrders("ALL"),
    tradeStats: async (n: number) => getDemoTradeStats(n),
  },
  notes: {
    list: async () => getDemoNotes(),
    upsert: async () => readOnlyReject(),
    delete: async () => readOnlyReject(),
  },
  groups: {
    list: async () => DEMO_GROUPS,
    create: async () => readOnlyReject(),
    update: async () => readOnlyReject(),
    delete: async () => readOnlyReject(),
    assign: async () => readOnlyReject(),
  },
  historical: {
    price: async (ticker: string, days = 365) => getDemoPriceHistory(ticker, days),
    position: async (ticker: string, days = 365) => getDemoPositionHistory(ticker, days),
    valuation: async (ticker: string, days = 730) => getDemoValuationHistory(ticker, days),
    growth: async (ticker: string, days = 9999) => getDemoGrowthHistory(ticker, days),
    netWorth: async (days = 365) => getDemoNetWorth(days),
  },
  trading: {
    getSettings: async () => getDemoTradingSettings(),
    updateSettings: async () => readOnlyReject(),
    quote: async (symbol: string) => {
      const q = getDemoQuote(symbol);
      if (!q) throw new Error(`Demo quote available for watchlist tickers (${symbol.toUpperCase()} not in demo set)`);
      return q;
    },
    preview: async (body: EquityOrderRequest) => buildDemoOrderPreview(body),
    place: async () => readOnlyReject(),
    openOrders: async (accountId?: string) => getDemoOpenOrders(accountId),
    cancel: async () => readOnlyReject(),
    replace: async () => readOnlyReject(),
    audit: async (limit = 100, accountId?: string) => getDemoAuditLog(limit, accountId),
    recurring: {
      list: async (accountId?: string) => getDemoRecurringSchedules(accountId),
      create: async () => readOnlyReject(),
      update: async () => readOnlyReject(),
      remove: async () => readOnlyReject(),
    },
  },
  signals: {
    list: async (accountId = "ALL", lookbackDays = 730) =>
      getDemoSignals(accountId, lookbackDays),
  },
};

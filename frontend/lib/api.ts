import type {
  Account,
  AccountPreference,
  PortfolioResponse,
  BrokerConnection,
  DirectBrokersStatus,
  DirectProviderStatus,
  AuthStatus,
  Order,
  Note,
  Group,
  HistoricalBar,
  PositionSnapshot,
  ValuationBar,
  GrowthBar,
  NetWorthBar,
  TradeStatsResponse,
  TradingSettings,
  Quote,
  EquityOrderRequest,
  ReplaceOrderRequest,
  OrderPreview,
  WorkingOrder,
  AuditLogEntry,
  RecurringSchedule,
  RecurringCreateRequest,
  RecurringUpdateRequest,
  SignalsResponse,
} from "./types";
import { IS_DEMO } from "./demo";
import { demoApi } from "./demoApi";

// Empty base — all /api/* calls are proxied to the backend by Next.js rewrites.
// This means only port 3000 needs to be open to the browser.
const BASE_URL = "";

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers || {}),
    },
  });

  if (res.status === 401) {
    localStorage.removeItem("token");
    window.location.href = "/login";
    throw new Error("Unauthorized");
  }

  if (!res.ok) {
    const body = await res.text();
    throw new Error(body || res.statusText);
  }

  return res.json() as Promise<T>;
}

export async function login(username: string, password: string): Promise<string> {
  if (IS_DEMO) return "demo-token";
  const res = await fetch(`${BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username, password }),
  });
  if (!res.ok) throw new Error("Invalid credentials");
  const data = await res.json();
  return data.access_token;
}

const realApi = {
  auth: {
    status: () => request<AuthStatus>("/api/auth/status"),
    register: async (username: string, password: string): Promise<string> => {
      const res = await fetch(`${BASE_URL}/api/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!res.ok) {
        const body = await res.text();
        throw new Error(body || res.statusText);
      }
      const data = await res.json();
      return data.access_token;
    },
  },
  accounts: {
    list: (opts?: { includeHidden?: boolean }) =>
      request<Account[]>(
        opts?.includeHidden === true
          ? "/api/accounts?include_hidden=true"
          : "/api/accounts"
      ),
    updatePreferences: (
      accountId: string,
      body: { display_name?: string | null; is_hidden?: boolean }
    ) =>
      request<AccountPreference>(
        `/api/accounts/${encodeURIComponent(accountId)}/preferences`,
        { method: "PUT", body: JSON.stringify(body) }
      ),
  },
  portfolio: {
    get: (accountId: string) =>
      request<PortfolioResponse>(`/api/portfolio/${accountId}`),
    all: () =>
      request<PortfolioResponse>(`/api/portfolio/ALL/accounts`),
  },
  brokers: {
    directStatus: () => request<DirectBrokersStatus>("/api/brokers/direct/status"),
    robinhoodLogin: (body?: { mfa_code?: string; force?: boolean }) =>
      request<{ success: boolean; status?: DirectProviderStatus; error?: string }>(
        "/api/brokers/robinhood/login",
        { method: "POST", body: JSON.stringify(body || {}) }
      ),
    schwabConfig: (body: { app_key?: string; app_secret?: string; callback_url?: string }) =>
      request<DirectProviderStatus>("/api/brokers/schwab/config", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    schwabAuthUrl: () => request<{ authorize_url: string }>("/api/brokers/schwab/auth-url"),
    schwabExchange: (code_or_url: string) =>
      request<DirectProviderStatus>("/api/brokers/schwab/exchange", {
        method: "POST",
        body: JSON.stringify({ code_or_url }),
      }),
    schwabRefresh: () =>
      request<DirectProviderStatus>("/api/brokers/schwab/refresh", { method: "POST" }),
    syncPositions: () =>
      request<{ status: string }>("/api/brokers/sync-positions", { method: "POST" }),
    connections: () => request<BrokerConnection[]>("/api/brokers/connections"),
    sync: () => request<{ synced: number }>("/api/brokers/sync", { method: "POST" }),
    connect: (broker: string, connectionType: "read" | "trade" = "read", reconnect?: string) =>
      request<{ redirect_uri: string; session_id: string }>("/api/brokers/connect", {
        method: "POST",
        body: JSON.stringify({
          broker,
          connection_type: connectionType,
          ...(reconnect ? { reconnect } : {}),
        }),
      }),
    disconnect: (authId: string) =>
      request<{ status: string }>(`/api/brokers/connections/${authId}`, {
        method: "DELETE",
      }),
  },
  orders: {
    forAccount: (accountId: string) =>
      request<Order[]>(`/api/orders/${accountId}`),
    all: () => request<Order[]>("/api/orders/ALL/accounts"),
    tradeStats: (n: number) =>
      request<TradeStatsResponse>(`/api/orders/trade-stats?n=${n}`),
  },
  notes: {
    list: () => request<Note[]>("/api/notes"),
    upsert: (body: { ticker: string; account_id?: string | null; note_text?: string; comment?: string }) =>
      request<Note>("/api/notes", { method: "POST", body: JSON.stringify(body) }),
    delete: (id: string) => request<void>(`/api/notes/${id}`, { method: "DELETE" }),
  },
  groups: {
    list: () => request<Group[]>("/api/groups"),
    create: (body: { name: string; color: string; description?: string }) =>
      request<Group>("/api/groups", { method: "POST", body: JSON.stringify(body) }),
    update: (id: string, body: { name?: string; color?: string; description?: string }) =>
      request<Group>(`/api/groups/${id}`, { method: "PUT", body: JSON.stringify(body) }),
    delete: (id: string) => request<void>(`/api/groups/${id}`, { method: "DELETE" }),
    assign: (body: { ticker: string; group_id?: string | null }) =>
      request<{ status: string }>("/api/groups/assign", { method: "POST", body: JSON.stringify(body) }),
  },
  historical: {
    price: (ticker: string, days = 365) =>
      request<HistoricalBar[]>(`/api/historical/${ticker}/price?days=${days}`),
    position: (ticker: string, days = 365) =>
      request<PositionSnapshot[]>(`/api/historical/${ticker}/position?days=${days}`),
    valuation: (ticker: string, days = 730) =>
      request<ValuationBar[]>(`/api/historical/${ticker}/valuation?days=${days}`),
    growth: (ticker: string, days = 9999) =>
      request<GrowthBar[]>(`/api/historical/${ticker}/growth?days=${days}`),
    netWorth: (days = 365) =>
      request<NetWorthBar[]>(`/api/historical/net-worth?days=${days}`),
  },
  trading: {
    getSettings: () => request<TradingSettings>("/api/trading/settings"),
    updateSettings: (body: Partial<Omit<TradingSettings, "updated_at">>) =>
      request<TradingSettings>("/api/trading/settings", {
        method: "PUT",
        body: JSON.stringify(body),
      }),
    quote: (symbol: string, accountId?: string) => {
      const qs = accountId ? `?account_id=${encodeURIComponent(accountId)}` : "";
      return request<Quote>(`/api/trading/quote/${encodeURIComponent(symbol.toUpperCase())}${qs}`);
    },
    preview: (body: EquityOrderRequest) =>
      request<OrderPreview>("/api/trading/orders/preview", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    place: (body: EquityOrderRequest) =>
      request<WorkingOrder>("/api/trading/orders", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    openOrders: (accountId?: string) => {
      const qs = accountId && accountId !== "ALL" ? `?account_id=${encodeURIComponent(accountId)}` : "";
      return request<WorkingOrder[]>(`/api/trading/orders/open${qs}`);
    },
    cancel: (accountId: string, orderId: string) =>
      request<{ success: boolean; order_id: string; state: string; dry_run: boolean }>(
        `/api/trading/orders/${encodeURIComponent(accountId)}/${encodeURIComponent(orderId)}`,
        { method: "DELETE" }
      ),
    replace: (accountId: string, orderId: string, body: ReplaceOrderRequest) =>
      request<WorkingOrder>(
        `/api/trading/orders/${encodeURIComponent(accountId)}/${encodeURIComponent(orderId)}`,
        { method: "PUT", body: JSON.stringify(body) }
      ),
    audit: (limit = 100, accountId?: string) => {
      const params = new URLSearchParams({ limit: String(limit) });
      if (accountId && accountId !== "ALL") params.set("account_id", accountId);
      return request<AuditLogEntry[]>(`/api/trading/audit?${params.toString()}`);
    },
    recurring: {
      list: (accountId?: string) => {
        const qs = accountId && accountId !== "ALL" ? `?account_id=${encodeURIComponent(accountId)}` : "";
        return request<RecurringSchedule[]>(`/api/trading/recurring${qs}`);
      },
      create: (body: RecurringCreateRequest) =>
        request<RecurringSchedule>("/api/trading/recurring", {
          method: "POST",
          body: JSON.stringify(body),
        }),
      update: (scheduleId: string, body: RecurringUpdateRequest) =>
        request<RecurringSchedule>(`/api/trading/recurring/${encodeURIComponent(scheduleId)}`, {
          method: "PATCH",
          body: JSON.stringify(body),
        }),
      remove: (scheduleId: string, accountId?: string, symbol?: string) => {
        const params = new URLSearchParams();
        if (accountId) params.set("account_id", accountId);
        if (symbol) params.set("symbol", symbol);
        const qs = params.toString() ? `?${params.toString()}` : "";
        return request<{ success: boolean; id: string; dry_run: boolean }>(
          `/api/trading/recurring/${encodeURIComponent(scheduleId)}${qs}`,
          { method: "DELETE" }
        );
      },
    },
  },
  signals: {
    list: (accountId = "ALL", lookbackDays = 730) => {
      const params = new URLSearchParams({ lookback_days: String(lookbackDays) });
      if (accountId && accountId !== "ALL") params.set("account_id", accountId);
      return request<SignalsResponse>(`/api/signals?${params.toString()}`);
    },
  },
};

export const api: typeof realApi = IS_DEMO ? (demoApi as typeof realApi) : realApi;

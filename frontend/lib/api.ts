import type { Account, PortfolioResponse, BrokerConnection, AuthStatus, Order, Note, Group, HistoricalBar, PositionSnapshot, ValuationBar, GrowthBar, NetWorthBar, TradeStatsResponse } from "./types";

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
  const res = await fetch(`${BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username, password }),
  });
  if (!res.ok) throw new Error("Invalid credentials");
  const data = await res.json();
  return data.access_token;
}

export const api = {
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
    list: () => request<Account[]>("/api/accounts"),
  },
  portfolio: {
    get: (accountId: string) =>
      request<PortfolioResponse>(`/api/portfolio/${accountId}`),
    all: () =>
      request<PortfolioResponse>(`/api/portfolio/ALL/accounts`),
  },
  brokers: {
    connections: () => request<BrokerConnection[]>("/api/brokers/connections"),
    sync: () => request<{ synced: number }>("/api/brokers/sync", { method: "POST" }),
    connect: (broker: string) =>
      request<{ redirect_uri: string; session_id: string }>("/api/brokers/connect", {
        method: "POST",
        body: JSON.stringify({ broker }),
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
};

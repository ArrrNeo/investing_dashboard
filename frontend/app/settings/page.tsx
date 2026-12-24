"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Nav } from "@/components/Nav";
import { BrokerBadge } from "@/components/BrokerBadge";
import { api } from "@/lib/api";
import { IS_DEMO, isAuthenticated, DEMO_READONLY_TOOLTIP } from "@/lib/demo";
import type { Account, Group } from "@/lib/types";

function fmtUsd(n: number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(n);
}

const COLORS = [
  "#6366f1","#ec4899","#f59e0b","#10b981","#3b82f6","#ef4444","#8b5cf6","#06b6d4","#84cc16","#f97316",
];

export default function SettingsPage() {
  const router = useRouter();
  const qc = useQueryClient();

  useEffect(() => {
    if (!isAuthenticated()) router.push("/login");
  }, [router]);

  // ── Direct Broker Providers (Robinhood + Schwab) ──────────────────────────

  const { data: directStatus } = useQuery({
    queryKey: ["direct-brokers-status"],
    queryFn: api.brokers.directStatus,
  });

  const [rhMfa, setRhMfa] = useState("");
  const [rhMsg, setRhMsg] = useState<string | null>(null);
  const [schwabKey, setSchwabKey] = useState("");
  const [schwabSecret, setSchwabSecret] = useState("");
  const [schwabCb, setSchwabCb] = useState("");
  const [schwabCode, setSchwabCode] = useState("");
  const [schwabMsg, setSchwabMsg] = useState<string | null>(null);

  const rhStatus = directStatus?.providers?.robinhood;
  const schwabStatus = directStatus?.providers?.schwab;

  useEffect(() => {
    if (schwabStatus?.callback_url && !schwabCb) {
      setSchwabCb(schwabStatus.callback_url);
    }
  }, [schwabStatus, schwabCb]);

  const rhLoginMutation = useMutation({
    mutationFn: (force: boolean) =>
      api.brokers.robinhoodLogin({ mfa_code: rhMfa.trim() || undefined, force }),
    onSuccess: () => {
      setRhMsg("Robinhood connected and accounts synced.");
      setRhMfa("");
      qc.invalidateQueries({ queryKey: ["direct-brokers-status"] });
      qc.invalidateQueries({ queryKey: ["accounts"] });
      qc.invalidateQueries({ queryKey: ["portfolio"] });
    },
    onError: (e) => setRhMsg(`Error: ${e instanceof Error ? e.message : String(e)}`),
  });

  const schwabConfigMutation = useMutation({
    mutationFn: () =>
      api.brokers.schwabConfig({
        app_key: schwabKey.trim() || undefined,
        app_secret: schwabSecret.trim() || undefined,
        callback_url: schwabCb.trim() || undefined,
      }),
    onSuccess: () => {
      setSchwabMsg("Schwab credentials saved.");
      setSchwabKey("");
      setSchwabSecret("");
      qc.invalidateQueries({ queryKey: ["direct-brokers-status"] });
    },
    onError: (e) => setSchwabMsg(`Error: ${e instanceof Error ? e.message : String(e)}`),
  });

  const schwabOAuthOpenMutation = useMutation({
    mutationFn: api.brokers.schwabAuthUrl,
    onSuccess: (data) => {
      window.open(data.authorize_url, "_blank", "noopener,noreferrer");
      setSchwabMsg("Schwab login opened in a new tab. Paste the redirected callback URL below.");
    },
    onError: (e) => setSchwabMsg(`Error: ${e instanceof Error ? e.message : String(e)}`),
  });

  const schwabExchangeMutation = useMutation({
    mutationFn: () => api.brokers.schwabExchange(schwabCode.trim()),
    onSuccess: () => {
      setSchwabMsg("Schwab OAuth connected and positions sync queued.");
      setSchwabCode("");
      qc.invalidateQueries({ queryKey: ["direct-brokers-status"] });
      qc.invalidateQueries({ queryKey: ["accounts"] });
      qc.invalidateQueries({ queryKey: ["portfolio"] });
    },
    onError: (e) => setSchwabMsg(`Error: ${e instanceof Error ? e.message : String(e)}`),
  });

  const schwabRefreshMutation = useMutation({
    mutationFn: api.brokers.schwabRefresh,
    onSuccess: () => {
      setSchwabMsg("Schwab access token refreshed.");
      qc.invalidateQueries({ queryKey: ["direct-brokers-status"] });
    },
    onError: (e) => setSchwabMsg(`Error: ${e instanceof Error ? e.message : String(e)}`),
  });

  const syncPositionsMutation = useMutation({
    mutationFn: api.brokers.syncPositions,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["accounts"] });
      qc.invalidateQueries({ queryKey: ["portfolio"] });
    },
  });

  // ── Account Visibility & Display Names ────────────────────────────────────

  const { data: allAccounts = [], isLoading: allAccountsLoading } = useQuery({
    queryKey: ["accounts", "all"],
    queryFn: () => api.accounts.list({ includeHidden: true }),
  });

  const [nameDrafts, setNameDrafts] = useState<Record<string, string>>({});
  const [acctPrefMsg, setAcctPrefMsg] = useState<string | null>(null);
  const [acctPrefErr, setAcctPrefErr] = useState<string | null>(null);

  useEffect(() => {
    if (!allAccounts.length) return;
    setNameDrafts((prev) => {
      const next = { ...prev };
      for (const a of allAccounts) {
        if (!(a.id in next)) {
          next[a.id] = a.display_name ?? "";
        }
      }
      return next;
    });
  }, [allAccounts]);

  function invalidateAfterAccountPrefChange() {
    qc.invalidateQueries({ queryKey: ["accounts"] });
    qc.invalidateQueries({ queryKey: ["portfolio"] });
    qc.invalidateQueries({ queryKey: ["signals"] });
    qc.invalidateQueries({ queryKey: ["orders"] });
    qc.invalidateQueries({ queryKey: ["open-orders"] });
    qc.invalidateQueries({ queryKey: ["recurring-schedules"] });
    qc.invalidateQueries({ queryKey: ["trading-audit"] });
  }

  const updateAccountPrefMutation = useMutation({
    mutationFn: (vars: {
      accountId: string;
      display_name?: string | null;
      is_hidden?: boolean;
      label?: string;
    }) => {
      const body: { display_name?: string | null; is_hidden?: boolean } = {};
      if ("display_name" in vars) body.display_name = vars.display_name;
      if ("is_hidden" in vars) body.is_hidden = vars.is_hidden;
      return api.accounts.updatePreferences(vars.accountId, body);
    },
    onSuccess: (res, vars) => {
      setAcctPrefErr(null);
      if ("display_name" in vars) {
        setNameDrafts((prev) => ({ ...prev, [vars.accountId]: res.display_name ?? "" }));
      }
      setAcctPrefMsg(
        vars.label
          ? `${vars.label} — updated on webpage and queued for Google Sheet sync.`
          : "Account settings saved — updated on webpage and queued for Google Sheet sync."
      );
      invalidateAfterAccountPrefChange();
    },
    onError: (e) => {
      setAcctPrefMsg(null);
      setAcctPrefErr(e instanceof Error ? e.message : String(e));
    },
  });

  const hideZeroAccountsMutation = useMutation({
    mutationFn: async (zeroAccounts: Account[]) => {
      await Promise.all(
        zeroAccounts.map((a) =>
          api.accounts.updatePreferences(a.id, { is_hidden: true })
        )
      );
      return zeroAccounts.length;
    },
    onSuccess: (count) => {
      setAcctPrefErr(null);
      setAcctPrefMsg(
        `Hidden ${count} zero-value account${count !== 1 ? "s" : ""} — updated on webpage and queued for Google Sheet sync.`
      );
      invalidateAfterAccountPrefChange();
    },
    onError: (e) => {
      setAcctPrefMsg(null);
      setAcctPrefErr(e instanceof Error ? e.message : String(e));
    },
  });

  const visibleZeroAccounts = allAccounts.filter(
    (a) => !a.is_hidden && Math.abs(a.total_value) < 0.01
  );
  const hiddenCount = allAccounts.filter((a) => a.is_hidden).length;
  const visibleCount = allAccounts.length - hiddenCount;

  // ── Broker connections (SnapTrade) ────────────────────────────────────────

  const { data: connections = [], isLoading: connLoading } = useQuery({
    queryKey: ["broker-connections"],
    queryFn: api.brokers.connections,
  });

  const [brokerSlug, setBrokerSlug] = useState("SCHWAB");
  const [connType, setConnType] = useState<"read" | "trade">("trade");
  const [oauthUrl, setOauthUrl] = useState("");
  const [connectError, setConnectError] = useState<string | null>(null);

  const connectMutation = useMutation({
    mutationFn: (opts?: { broker: string; type: "read" | "trade"; reconnect?: string }) =>
      api.brokers.connect(
        opts?.broker ?? brokerSlug,
        opts?.type ?? connType,
        opts?.reconnect,
      ),
    onSuccess: (data) => {
      setOauthUrl(data.redirect_uri);
      setConnectError(null);
    },
    onError: (e) => {
      setConnectError(e instanceof Error ? e.message : String(e));
    },
  });

  const syncMutation = useMutation({
    mutationFn: api.brokers.sync,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["broker-connections"] });
      qc.invalidateQueries({ queryKey: ["accounts"] });
    },
  });

  const disconnectMutation = useMutation({
    mutationFn: (authId: string) => api.brokers.disconnect(authId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["broker-connections"] }),
  });

  // ── Groups ────────────────────────────────────────────────────────────────

  const { data: groups = [] } = useQuery({
    queryKey: ["groups"],
    queryFn: api.groups.list,
  });

  const [tradeN, setTradeN] = useState<number>(() => {
    if (typeof window === "undefined") return 5;
    return parseInt(localStorage.getItem("trade_history_n") || "5", 10);
  });

  function saveTradeN(val: number) {
    const clamped = Math.max(1, Math.min(50, val));
    setTradeN(clamped);
    localStorage.setItem("trade_history_n", String(clamped));
  }

  const [newGroupName, setNewGroupName] = useState("");
  const [newGroupColor, setNewGroupColor] = useState(COLORS[0]);
  const [editingGroup, setEditingGroup] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editColor, setEditColor] = useState("");

  const createGroup = useMutation({
    mutationFn: () => api.groups.create({ name: newGroupName, color: newGroupColor }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["groups"] }); setNewGroupName(""); },
  });

  const updateGroup = useMutation({
    mutationFn: (id: string) => api.groups.update(id, { name: editName, color: editColor }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["groups"] }); setEditingGroup(null); },
  });

  const deleteGroup = useMutation({
    mutationFn: (id: string) => api.groups.delete(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["groups"] }),
  });

  function startEdit(g: Group) {
    setEditingGroup(g.id);
    setEditName(g.name);
    setEditColor(g.color);
  }

  return (
    <div className="min-h-screen">
      <Nav />
      <main className="w-full space-y-8 px-6 py-6">
        {IS_DEMO && (
          <div className="rounded-xl border border-indigo-800/70 bg-indigo-950/40 px-4 py-3 text-xs text-indigo-200">
            <span className="font-semibold text-white">Read-Only Demo Showcase:</span>{" "}
            Broker credential setup, OAuth flows, live position syncs, and group edits are disabled in this static preview. In a self-hosted instance, Robinhood, Charles Schwab, and SnapTrade connect here.
          </div>
        )}

        {/* ── Direct Broker Providers (Robinhood & Charles Schwab) ────────── */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold">Direct Broker Providers</h2>
              <p className="text-xs text-gray-400">
                Active providers: <span className="font-mono text-indigo-300">{(directStatus?.active_providers || []).join(", ") || "loading…"}</span>
                {" · "}Configurable via <span className="font-mono">BROKER_PROVIDERS</span> in <span className="font-mono">secrets.json</span>.
              </p>
            </div>
            <button
              onClick={() => syncPositionsMutation.mutate()}
              disabled={IS_DEMO || syncPositionsMutation.isPending}
              title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
              className="rounded-lg border border-indigo-700 bg-indigo-950/50 px-3 py-1.5 text-sm font-medium text-indigo-200 hover:bg-indigo-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {syncPositionsMutation.isPending ? "Queueing…" : "Sync Positions Now"}
            </button>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            {/* Robinhood Direct Card */}
            <div className="rounded-xl border border-gray-800 bg-gray-900 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <div className="flex items-center gap-2 font-semibold">
                    <span>Robinhood</span>
                    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                      rhStatus?.authenticated
                        ? "bg-emerald-900/60 text-emerald-300"
                        : "bg-amber-900/60 text-amber-300"
                    }`}>
                      {rhStatus?.authenticated ? "Connected" : "Not Connected"}
                    </span>
                  </div>
                  <div className="text-xs text-gray-400 mt-0.5">
                    Direct robin_stocks · dynamic account discovery (no account IDs needed)
                  </div>
                </div>
              </div>

              {rhStatus?.accounts && rhStatus.accounts.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {rhStatus.accounts.map((name) => (
                    <span key={name} className="rounded-md border border-gray-800 bg-gray-950/70 px-2 py-0.5 text-xs text-gray-300">
                      {name}
                    </span>
                  ))}
                </div>
              )}

              {rhStatus?.cred_path && (
                <div className="text-[11px] text-gray-500">
                  Credentials file: <span className="font-mono">{rhStatus.cred_path}</span>
                </div>
              )}

              {rhStatus?.last_error && (
                <div className="rounded border border-red-900/70 bg-red-950/40 px-2.5 py-1.5 text-xs text-red-300">
                  {rhStatus.last_error}
                </div>
              )}
              {rhMsg && (
                <div className="rounded border border-indigo-900/70 bg-indigo-950/40 px-2.5 py-1.5 text-xs text-indigo-200">
                  {rhMsg}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <input
                  value={rhMfa}
                  disabled={IS_DEMO}
                  onChange={(e) => setRhMfa(e.target.value)}
                  placeholder="Optional 6-digit MFA code"
                  className="w-44 rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
                />
                <button
                  onClick={() => rhLoginMutation.mutate(false)}
                  disabled={IS_DEMO || rhLoginMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-600 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  {rhLoginMutation.isPending ? "Logging in…" : "Connect / Refresh"}
                </button>
                <button
                  onClick={() => rhLoginMutation.mutate(true)}
                  disabled={IS_DEMO || rhLoginMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className="rounded-lg border border-gray-700 px-3 py-1.5 text-xs text-gray-300 hover:bg-gray-800 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Force Fresh Login
                </button>
              </div>
            </div>

            {/* Charles Schwab Direct Card */}
            <div className="rounded-xl border border-gray-800 bg-gray-900 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <div className="flex items-center gap-2 font-semibold">
                    <span>Charles Schwab</span>
                    <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                      schwabStatus?.authenticated
                        ? schwabStatus.needs_reauth
                          ? "bg-amber-900/60 text-amber-300"
                          : "bg-sky-900/60 text-sky-300"
                        : "bg-gray-800 text-gray-400"
                    }`}>
                      {schwabStatus?.authenticated
                        ? schwabStatus.refresh_expires_in_hours != null
                          ? `Connected (${schwabStatus.refresh_expires_in_hours}h left)`
                          : "Connected"
                        : schwabStatus?.configured
                          ? "OAuth Needed"
                          : "Not Configured"}
                    </span>
                  </div>
                  <div className="text-xs text-gray-400 mt-0.5">
                    Official Schwab Trader API v1 &amp; Market Data API v1 (OAuth 2.0)
                  </div>
                </div>
                {schwabStatus?.authenticated && (
                  <button
                    onClick={() => schwabRefreshMutation.mutate()}
                    disabled={IS_DEMO || schwabRefreshMutation.isPending}
                    title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                    className="rounded-lg border border-gray-700 px-2.5 py-1 text-xs text-gray-300 hover:bg-gray-800 disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    Refresh Token
                  </button>
                )}
              </div>

              {schwabStatus?.accounts && schwabStatus.accounts.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {schwabStatus.accounts.map((name) => (
                    <span key={name} className="rounded-md border border-gray-800 bg-gray-950/70 px-2 py-0.5 text-xs text-gray-300">
                      {name}
                    </span>
                  ))}
                </div>
              )}

              {schwabStatus?.last_error && (
                <div className="rounded border border-red-900/70 bg-red-950/40 px-2.5 py-1.5 text-xs text-red-300">
                  {schwabStatus.last_error}
                </div>
              )}
              {schwabMsg && (
                <div className="rounded border border-indigo-900/70 bg-indigo-950/40 px-2.5 py-1.5 text-xs text-indigo-200">
                  {schwabMsg}
                </div>
              )}

              {/* Step 1: App Key / Secret */}
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={schwabKey}
                  disabled={IS_DEMO}
                  onChange={(e) => setSchwabKey(e.target.value)}
                  placeholder={schwabStatus?.app_key_masked ? `App Key (${schwabStatus.app_key_masked})` : "Schwab App Key"}
                  className="rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
                />
                <input
                  type="password"
                  value={schwabSecret}
                  disabled={IS_DEMO}
                  onChange={(e) => setSchwabSecret(e.target.value)}
                  placeholder={schwabStatus?.configured ? "App Secret (saved)" : "Schwab App Secret"}
                  className="rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
                />
              </div>
              <div className="flex gap-2">
                <input
                  value={schwabCb}
                  disabled={IS_DEMO}
                  onChange={(e) => setSchwabCb(e.target.value)}
                  placeholder="Callback URL (e.g. https://127.0.0.1:8000/api/brokers/schwab/callback)"
                  className="flex-1 rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
                />
                <button
                  onClick={() => schwabConfigMutation.mutate()}
                  disabled={IS_DEMO || schwabConfigMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-xs font-medium text-gray-200 hover:bg-gray-700 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Save Keys
                </button>
              </div>

              {/* Step 2: OAuth Login + Paste Callback URL */}
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  onClick={() => schwabOAuthOpenMutation.mutate()}
                  disabled={IS_DEMO || !schwabStatus?.configured || schwabOAuthOpenMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className="rounded-lg bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-600 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  1. Open Schwab OAuth Login
                </button>
                <input
                  value={schwabCode}
                  disabled={IS_DEMO}
                  onChange={(e) => setSchwabCode(e.target.value)}
                  placeholder="2. Paste redirected callback URL or auth code"
                  className="flex-1 min-w-48 rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
                />
                <button
                  onClick={() => schwabExchangeMutation.mutate()}
                  disabled={IS_DEMO || !schwabCode.trim() || schwabExchangeMutation.isPending}
                  title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Complete OAuth
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* ── Accounts: Visibility & Display Names ───────────────────────── */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold">Accounts — Visibility &amp; Display Names</h2>
              <p className="text-xs text-gray-400">
                Hide zero-value or untracked accounts and override broker API names. Applies across the webpage (Portfolio, Signals, Orders, Trading Desk) and Google Sheets export.
                {allAccounts.length > 0 && (
                  <span className="ml-2 text-gray-300">
                    ({visibleCount} visible · {hiddenCount} hidden)
                  </span>
                )}
              </p>
            </div>
            {visibleZeroAccounts.length > 0 && (
              <button
                onClick={() => hideZeroAccountsMutation.mutate(visibleZeroAccounts)}
                disabled={IS_DEMO || hideZeroAccountsMutation.isPending}
                title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                className="rounded-lg border border-amber-700/70 bg-amber-950/40 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {hideZeroAccountsMutation.isPending
                  ? "Hiding…"
                  : `Hide All $0 Accounts (${visibleZeroAccounts.length})`}
              </button>
            )}
          </div>

          {acctPrefErr && (
            <div className="rounded-lg border border-red-900/70 bg-red-950/40 px-3 py-2 text-xs text-red-300">
              {acctPrefErr}
            </div>
          )}
          {acctPrefMsg && (
            <div className="rounded-lg border border-emerald-900/70 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
              {acctPrefMsg}
            </div>
          )}

          {allAccountsLoading ? (
            <p className="text-sm text-gray-400">Loading accounts…</p>
          ) : allAccounts.length === 0 ? (
            <p className="text-sm text-gray-400">No broker accounts discovered yet.</p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-gray-800 bg-gray-900">
              <table className="w-full text-sm">
                <thead className="border-b border-gray-800 bg-gray-950/50">
                  <tr>
                    <th className="px-4 py-2.5 text-left text-xs font-medium text-gray-400">Visible</th>
                    <th className="px-4 py-2.5 text-left text-xs font-medium text-gray-400">Broker / API Account</th>
                    <th className="px-4 py-2.5 text-right text-xs font-medium text-gray-400">Balance</th>
                    <th className="px-4 py-2.5 text-left text-xs font-medium text-gray-400">
                      Display Name <span className="font-normal text-gray-500">(Webpage &amp; Google Sheet)</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-800">
                  {allAccounts.map((acct) => {
                    const isHidden = Boolean(acct.is_hidden);
                    const rawName = acct.raw_name || acct.name;
                    const savedCustom = acct.display_name ?? "";
                    const draft = nameDrafts[acct.id] ?? savedCustom;
                    const isDirty = draft.trim() !== savedCustom.trim();
                    const isZero = Math.abs(acct.total_value) < 0.01;

                    return (
                      <tr
                        key={acct.id}
                        className={`transition-colors ${
                          isHidden ? "bg-gray-950/40 opacity-60" : "hover:bg-gray-800/30"
                        }`}
                      >
                        {/* Show / Hide toggle */}
                        <td className="px-4 py-3 whitespace-nowrap">
                          <button
                            type="button"
                            disabled={IS_DEMO || updateAccountPrefMutation.isPending}
                            title={
                              IS_DEMO
                                ? DEMO_READONLY_TOOLTIP
                                : isHidden
                                  ? "Show this account"
                                  : "Hide this account"
                            }
                            onClick={() =>
                              updateAccountPrefMutation.mutate({
                                accountId: acct.id,
                                is_hidden: !isHidden,
                                label: !isHidden
                                  ? `Hidden "${acct.name}"`
                                  : `Showing "${acct.name}"`,
                              })
                            }
                            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${
                              isHidden
                                ? "border-gray-700 bg-gray-800 text-gray-400 hover:border-gray-600 hover:text-gray-200"
                                : "border-emerald-700/70 bg-emerald-950/40 text-emerald-300 hover:bg-emerald-900/50"
                            }`}
                          >
                            <span
                              className={`h-2 w-2 rounded-full ${
                                isHidden ? "bg-gray-500" : "bg-emerald-400"
                              }`}
                            />
                            {isHidden ? "Hidden" : "Visible"}
                          </button>
                        </td>

                        {/* Broker & Provider Name */}
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <BrokerBadge broker={acct.broker_name} compact />
                            <span className="font-medium text-gray-100">{acct.name}</span>
                            {acct.number && (
                              <span className="font-mono text-[11px] text-gray-500">
                                {acct.number}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 text-[11px] text-gray-500">
                            API name: <span className="font-mono text-gray-400">{rawName}</span>
                            {" · "}ID: <span className="font-mono">{acct.id}</span>
                          </div>
                        </td>

                        {/* Balance */}
                        <td className="px-4 py-3 text-right whitespace-nowrap tabular-nums">
                          <span className={isZero ? "text-gray-500" : "font-medium text-gray-200"}>
                            {fmtUsd(acct.total_value)}
                          </span>
                          {isZero && (
                            <span className="ml-1.5 rounded bg-gray-800 px-1.5 py-0.5 text-[10px] font-medium text-gray-400">
                              $0
                            </span>
                          )}
                        </td>

                        {/* Custom Display Name Input */}
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <input
                              type="text"
                              value={draft}
                              maxLength={80}
                              disabled={IS_DEMO}
                              onChange={(e) =>
                                setNameDrafts((prev) => ({
                                  ...prev,
                                  [acct.id]: e.target.value,
                                }))
                              }
                              onKeyDown={(e) => {
                                if (e.key === "Enter" && isDirty && !IS_DEMO) {
                                  updateAccountPrefMutation.mutate({
                                    accountId: acct.id,
                                    display_name: draft.trim() || null,
                                    label: draft.trim()
                                      ? `Renamed to "${draft.trim()}"`
                                      : `Reset "${rawName}" to API name`,
                                  });
                                }
                              }}
                              placeholder={rawName}
                              className="min-w-52 flex-1 rounded-lg border border-gray-700 bg-gray-800 px-2.5 py-1.5 text-xs text-gray-100 placeholder-gray-500 outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
                            />
                            <button
                              type="button"
                              disabled={IS_DEMO || !isDirty || updateAccountPrefMutation.isPending}
                              title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                              onClick={() =>
                                updateAccountPrefMutation.mutate({
                                  accountId: acct.id,
                                  display_name: draft.trim() || null,
                                  label: draft.trim()
                                    ? `Renamed to "${draft.trim()}"`
                                    : `Reset "${rawName}" to API name`,
                                })
                              }
                              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              Save
                            </button>
                            {savedCustom && (
                              <button
                                type="button"
                                disabled={IS_DEMO || updateAccountPrefMutation.isPending}
                                title={IS_DEMO ? DEMO_READONLY_TOOLTIP : "Reset back to broker API name"}
                                onClick={() =>
                                  updateAccountPrefMutation.mutate({
                                    accountId: acct.id,
                                    display_name: null,
                                    label: `Reset "${rawName}" to API name`,
                                  })
                                }
                                className="rounded-lg border border-gray-700 px-2.5 py-1.5 text-xs text-gray-400 hover:bg-gray-800 hover:text-gray-200 disabled:opacity-40 disabled:cursor-not-allowed"
                              >
                                Reset
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* ── SnapTrade Broker Connections (Fallback) ────────────────────── */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">SnapTrade Connections <span className="text-xs font-normal text-gray-500">(optional fallback)</span></h2>
            <button
              onClick={() => syncMutation.mutate()}
              disabled={IS_DEMO || syncMutation.isPending}
              title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
              className="rounded-lg border border-gray-700 px-3 py-1.5 text-sm text-gray-300 hover:bg-gray-800 disabled:opacity-40 disabled:cursor-not-allowed"
            >
              {syncMutation.isPending ? "Syncing…" : "Sync from SnapTrade"}
            </button>
          </div>

          {connLoading ? (
            <p className="text-sm text-gray-400">Loading…</p>
          ) : connections.length === 0 ? (
            <p className="text-sm text-gray-400">No broker connections found.</p>
          ) : (
            <div className="space-y-2">
              {connections.map(c => (
                <div key={c.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-gray-800 bg-gray-900 px-4 py-3">
                  <div>
                    <div className="flex items-center gap-2 font-medium">
                      <span>{c.broker_name}</span>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        c.connection_type === "trade"
                          ? "bg-emerald-900/60 text-emerald-300"
                          : "bg-gray-800 text-gray-400"
                      }`}>
                        {c.connection_type || "read"}
                      </span>
                      {c.status === "disabled" && (
                        <span className="rounded bg-amber-900/60 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-300">
                          Reconnect Needed
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-gray-400 mt-0.5">
                      <span className={`mr-2 inline-block h-2 w-2 rounded-full ${
                        c.status === "active"
                          ? "bg-emerald-400"
                          : c.status === "disabled"
                            ? "bg-amber-400"
                            : "bg-red-400"
                      }`} />
                      {c.status} · connected {new Date(c.connected_at).toLocaleDateString()}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {c.allows_trading && c.connection_type !== "trade" && (
                      <button
                        onClick={() =>
                          connectMutation.mutate({
                            broker: c.broker_slug,
                            type: "trade",
                            reconnect: c.authorization_id,
                          })
                        }
                        disabled={IS_DEMO || connectMutation.isPending}
                        title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                        className="rounded-lg border border-emerald-700/70 bg-emerald-950/40 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-900/50 disabled:opacity-40 disabled:cursor-not-allowed"
                      >
                        Upgrade to Trade
                      </button>
                    )}
                    <button
                      onClick={() =>
                        connectMutation.mutate({
                          broker: c.broker_slug,
                          type: c.connection_type === "trade" ? "trade" : "read",
                          reconnect: c.authorization_id,
                        })
                      }
                      disabled={IS_DEMO || connectMutation.isPending}
                      title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                      className="rounded-lg border border-gray-700 px-3 py-1.5 text-xs text-gray-300 hover:bg-gray-800 disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      Reconnect
                    </button>
                    <button
                      onClick={() => { if (confirm(`Disconnect ${c.broker_name}?`)) disconnectMutation.mutate(c.authorization_id); }}
                      disabled={IS_DEMO}
                      title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                      className="rounded-lg px-3 py-1.5 text-xs text-red-400 hover:bg-red-900/20 disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      Disconnect
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Connect new broker */}
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-4 space-y-3">
            <h3 className="text-sm font-medium text-gray-300">Connect a new broker</h3>
            <div className="flex flex-wrap gap-2">
              <input
                value={brokerSlug}
                disabled={IS_DEMO}
                onChange={e => setBrokerSlug(e.target.value.toUpperCase())}
                placeholder="Broker slug e.g. SCHWAB, ROBINHOOD"
                className="flex-1 min-w-40 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
              />
              <select
                value={connType}
                disabled={IS_DEMO}
                onChange={e => setConnType(e.target.value as "read" | "trade")}
                className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <option value="trade">Trade (Read + Execute)</option>
                <option value="read">Read-Only</option>
              </select>
              <button
                onClick={() => connectMutation.mutate(undefined)}
                disabled={IS_DEMO || connectMutation.isPending || !brokerSlug}
                title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-medium hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {connectMutation.isPending ? "…" : "Generate Link"}
              </button>
            </div>
            <p className="text-xs text-gray-500">
              Note: Charles Schwab supports SnapTrade Trade OAuth. Robinhood via SnapTrade is currently Read-Only (select Read-Only for Robinhood).
            </p>
            {connectError && (
              <div className="rounded-lg border border-red-800 bg-red-950/50 px-3 py-2 text-xs text-red-300">
                {connectError}
              </div>
            )}
            {oauthUrl && (
              <div className="space-y-1">
                <p className="text-xs text-gray-400">Open this link to authorize access, then click &ldquo;Sync from SnapTrade&rdquo;:</p>
                <a
                  href={oauthUrl} target="_blank" rel="noopener noreferrer"
                  className="block truncate rounded-lg border border-indigo-800 bg-indigo-900/20 px-3 py-2 text-xs text-indigo-300 hover:text-indigo-200"
                >
                  {oauthUrl}
                </a>
              </div>
            )}
          </div>
        </section>

        {/* ── Groups ────────────────────────────────────────────────────────── */}
        <section className="space-y-4">
          <h2 className="text-lg font-semibold">Position Groups</h2>
          <p className="text-sm text-gray-400">Groups let you tag positions with a color label. Assign positions from the Portfolio table.</p>

          {/* Existing groups */}
          {groups.length > 0 && (
            <div className="space-y-2">
              {groups.map(g => (
                <div key={g.id} className="rounded-lg border border-gray-800 bg-gray-900 p-3">
                  {editingGroup === g.id ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        value={editName} onChange={e => setEditName(e.target.value)}
                        className="flex-1 rounded border border-gray-700 bg-gray-800 px-2 py-1 text-sm outline-none focus:border-indigo-500"
                      />
                      <div className="flex gap-1">
                        {COLORS.map(c => (
                          <button
                            key={c}
                            style={{ backgroundColor: c }}
                            onClick={() => setEditColor(c)}
                            className={`h-5 w-5 rounded-full ${editColor === c ? "ring-2 ring-white ring-offset-1 ring-offset-gray-900" : ""}`}
                          />
                        ))}
                      </div>
                      <button onClick={() => updateGroup.mutate(g.id)} className="rounded px-2 py-1 text-xs bg-indigo-600 hover:bg-indigo-500">Save</button>
                      <button onClick={() => setEditingGroup(null)} className="rounded px-2 py-1 text-xs text-gray-400 hover:bg-gray-800">Cancel</button>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="h-3 w-3 rounded-full flex-shrink-0" style={{ backgroundColor: g.color }} />
                        <span className="font-medium text-sm">{g.name}</span>
                        <span className="text-xs text-gray-500">{g.tickers.length} positions</span>
                      </div>
                      <div className="flex gap-2">
                        <button
                          onClick={() => startEdit(g)}
                          disabled={IS_DEMO}
                          title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                          className="text-xs text-gray-400 hover:text-gray-200 disabled:opacity-40 disabled:cursor-not-allowed"
                        >Edit</button>
                        <button
                          onClick={() => { if (confirm(`Delete group "${g.name}"?`)) deleteGroup.mutate(g.id); }}
                          disabled={IS_DEMO}
                          title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                          className="text-xs text-red-400 hover:text-red-300 disabled:opacity-40 disabled:cursor-not-allowed"
                        >Delete</button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Create new group */}
          <div className="rounded-lg border border-gray-800 bg-gray-900 p-4 space-y-3">
            <h3 className="text-sm font-medium text-gray-300">New group</h3>
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={newGroupName}
                disabled={IS_DEMO}
                onChange={e => setNewGroupName(e.target.value)}
                placeholder="Group name"
                className="flex-1 min-w-32 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
              />
              <div className="flex gap-1">
                {COLORS.map(c => (
                  <button
                    key={c}
                    disabled={IS_DEMO}
                    style={{ backgroundColor: c }}
                    onClick={() => setNewGroupColor(c)}
                    className={`h-6 w-6 rounded-full disabled:opacity-50 disabled:cursor-not-allowed ${newGroupColor === c ? "ring-2 ring-white ring-offset-1 ring-offset-gray-900" : ""}`}
                  />
                ))}
              </div>
              <button
                onClick={() => createGroup.mutate()}
                disabled={IS_DEMO || !newGroupName.trim()}
                title={IS_DEMO ? DEMO_READONLY_TOOLTIP : undefined}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-medium hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Create
              </button>
            </div>
          </div>
        </section>

        {/* ── Display Preferences ──────────────────────────────────────────── */}
        <section className="space-y-4">
          <h2 className="text-lg font-semibold">Display Preferences</h2>

          <div className="rounded-lg border border-gray-800 bg-gray-900 p-4 space-y-3">
            <div className="flex items-center gap-4">
              <div className="flex-1">
                <label className="text-sm font-medium text-gray-300">Trade history depth (N)</label>
                <p className="text-xs text-gray-500 mt-0.5">How many recent buys / sells to average in the portfolio table columns.</p>
              </div>
              <input
                type="number"
                min={1}
                max={50}
                value={tradeN}
                onChange={e => saveTradeN(parseInt(e.target.value) || 5)}
                className="w-20 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm text-center outline-none focus:border-indigo-500"
              />
            </div>
          </div>
        </section>

      </main>
    </div>
  );
}

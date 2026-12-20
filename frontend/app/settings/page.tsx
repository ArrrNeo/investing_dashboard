"use client";

import { useState, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Nav } from "@/components/Nav";
import { api } from "@/lib/api";
import type { Group } from "@/lib/types";

const COLORS = [
  "#6366f1","#ec4899","#f59e0b","#10b981","#3b82f6","#ef4444","#8b5cf6","#06b6d4","#84cc16","#f97316",
];

export default function SettingsPage() {
  const router = useRouter();
  const qc = useQueryClient();

  useEffect(() => {
    if (!localStorage.getItem("token")) router.push("/login");
  }, [router]);

  // ── Broker connections ────────────────────────────────────────────────────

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

        {/* ── Broker Connections ─────────────────────────────────────────── */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">Broker Connections</h2>
            <button
              onClick={() => syncMutation.mutate()}
              disabled={syncMutation.isPending}
              className="rounded-lg border border-gray-700 px-3 py-1.5 text-sm text-gray-300 hover:bg-gray-800 disabled:opacity-50"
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
                        disabled={connectMutation.isPending}
                        className="rounded-lg border border-emerald-700/70 bg-emerald-950/40 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-900/50"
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
                      disabled={connectMutation.isPending}
                      className="rounded-lg border border-gray-700 px-3 py-1.5 text-xs text-gray-300 hover:bg-gray-800"
                    >
                      Reconnect
                    </button>
                    <button
                      onClick={() => { if (confirm(`Disconnect ${c.broker_name}?`)) disconnectMutation.mutate(c.authorization_id); }}
                      className="rounded-lg px-3 py-1.5 text-xs text-red-400 hover:bg-red-900/20"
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
                onChange={e => setBrokerSlug(e.target.value.toUpperCase())}
                placeholder="Broker slug e.g. SCHWAB, ROBINHOOD"
                className="flex-1 min-w-40 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
              />
              <select
                value={connType}
                onChange={e => setConnType(e.target.value as "read" | "trade")}
                className="rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
              >
                <option value="trade">Trade (Read + Execute)</option>
                <option value="read">Read-Only</option>
              </select>
              <button
                onClick={() => connectMutation.mutate(undefined)}
                disabled={connectMutation.isPending || !brokerSlug}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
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
                        <button onClick={() => startEdit(g)} className="text-xs text-gray-400 hover:text-gray-200">Edit</button>
                        <button
                          onClick={() => { if (confirm(`Delete group "${g.name}"?`)) deleteGroup.mutate(g.id); }}
                          className="text-xs text-red-400 hover:text-red-300"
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
                value={newGroupName} onChange={e => setNewGroupName(e.target.value)}
                placeholder="Group name"
                className="flex-1 min-w-32 rounded-lg border border-gray-700 bg-gray-800 px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
              />
              <div className="flex gap-1">
                {COLORS.map(c => (
                  <button
                    key={c}
                    style={{ backgroundColor: c }}
                    onClick={() => setNewGroupColor(c)}
                    className={`h-6 w-6 rounded-full ${newGroupColor === c ? "ring-2 ring-white ring-offset-1 ring-offset-gray-900" : ""}`}
                  />
                ))}
              </div>
              <button
                onClick={() => createGroup.mutate()}
                disabled={!newGroupName.trim()}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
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

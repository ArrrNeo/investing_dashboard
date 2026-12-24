"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { IS_DEMO, isAuthenticated } from "@/lib/demo";
import { useHideAmounts } from "@/lib/hideAmounts";

const LINKS = [
  { href: "/",         label: "Portfolio"    },
  { href: "/signals",  label: "Signals"      },
  { href: "/trade",    label: "Trading Desk" },
  { href: "/orders",   label: "Orders"       },
  { href: "/settings", label: "Settings"     },
];

export function Nav({
  right,
  onNewTrade,
}: {
  right?: React.ReactNode;
  onNewTrade?: () => void;
}) {
  const pathname = usePathname();
  const router   = useRouter();
  const { hide, toggle } = useHideAmounts();

  const { data: tradingSettings } = useQuery({
    queryKey: ["trading-settings"],
    queryFn: api.trading.getSettings,
    enabled: isAuthenticated(),
    staleTime: 60_000,
  });

  const dryRun = tradingSettings?.dry_run_mode ?? true;

  function logout() {
    localStorage.removeItem("token");
    router.push("/login");
  }

  return (
    <header className="border-b border-gray-800 bg-gray-900">
      {IS_DEMO && (
        <div className="flex flex-wrap items-center justify-center gap-2 border-b border-indigo-800/60 bg-indigo-950/70 px-4 py-1.5 text-xs text-indigo-200">
          <span className="rounded bg-indigo-600/80 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white">
            Demo Showcase
          </span>
          <span>
            Viewing synthetic multi-broker portfolio data · Read-only mode (no credentials or login required)
          </span>
        </div>
      )}
      <div className="flex items-center gap-6 px-6 py-3">
        <span className="text-base font-semibold">Portfolio Tracker</span>

        <nav className="flex gap-1">
          {LINKS.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname === href || (href !== "/" && pathname?.startsWith(href))
                  ? "bg-gray-800 text-gray-100"
                  : "text-gray-400 hover:bg-gray-800 hover:text-gray-200"
              }`}
            >
              {label}
            </Link>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-3">
          {right}
          <Link
            href="/trade"
            title={IS_DEMO ? "Read-only demo showcase" : "Trading Mode — click to configure guardrails"}
            className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide border transition-colors ${
              IS_DEMO
                ? "border-indigo-700/70 bg-indigo-950/60 text-indigo-300 hover:bg-indigo-900/60"
                : dryRun
                  ? "border-amber-700/70 bg-amber-950/60 text-amber-300 hover:bg-amber-900/60"
                  : "border-red-700/80 bg-red-950/70 text-red-300 hover:bg-red-900/70"
            }`}
          >
            {IS_DEMO ? "Read-Only Demo" : dryRun ? "Dry Run" : "Live"}
          </Link>
          <button
            onClick={() => (onNewTrade ? onNewTrade() : router.push("/trade"))}
            title={IS_DEMO ? "Preview equity order ticket (read-only demo)" : "Open equity order ticket"}
            className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-500 transition-colors"
          >
            + Trade
          </button>
          <button
            onClick={toggle}
            title={hide ? "Show amounts" : "Hide amounts"}
            className="rounded-lg px-2 py-1.5 text-gray-400 hover:bg-gray-800 hover:text-gray-200 transition-colors"
          >
            {hide ? (
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
              </svg>
            ) : (
              <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
              </svg>
            )}
          </button>
          {!IS_DEMO && (
            <button
              onClick={logout}
              className="rounded-lg px-3 py-1.5 text-sm text-gray-400 hover:bg-gray-800 hover:text-gray-200 transition-colors"
            >
              Sign out
            </button>
          )}
        </div>
      </div>
    </header>
  );
}

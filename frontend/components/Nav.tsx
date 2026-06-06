"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

const LINKS = [
  { href: "/",         label: "Portfolio" },
  { href: "/orders",   label: "Orders"    },
  { href: "/settings", label: "Settings"  },
];

export function Nav({ right }: { right?: React.ReactNode }) {
  const pathname = usePathname();
  const router   = useRouter();

  function logout() {
    localStorage.removeItem("token");
    router.push("/login");
  }

  return (
    <header className="border-b border-gray-800 bg-gray-900">
      <div className="mx-auto flex max-w-[1600px] items-center gap-6 px-4 py-3">
        <span className="text-base font-semibold">Portfolio Tracker</span>

        <nav className="flex gap-1">
          {LINKS.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                pathname === href
                  ? "bg-gray-800 text-gray-100"
                  : "text-gray-400 hover:bg-gray-800 hover:text-gray-200"
              }`}
            >
              {label}
            </Link>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-4">
          {right}
          <button
            onClick={logout}
            className="rounded-lg px-3 py-1.5 text-sm text-gray-400 hover:bg-gray-800 hover:text-gray-200 transition-colors"
          >
            Sign out
          </button>
        </div>
      </div>
    </header>
  );
}

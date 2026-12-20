"use client";

export function normalizeBrokerLabel(brokerName?: string | null): string {
  const lower = (brokerName || "").toLowerCase();
  if (lower.includes("robinhood")) return "Robinhood";
  if (lower.includes("schwab")) return "Schwab";
  if (lower.includes("fidelity")) return "Fidelity";
  if (lower.includes("webull")) return "Webull";
  return brokerName || "Broker";
}

export function BrokerBadge({
  broker,
  compact = false,
}: {
  broker?: string | null;
  compact?: boolean;
}) {
  const norm = normalizeBrokerLabel(broker);
  const lower = norm.toLowerCase();

  let styles = "bg-indigo-900/50 text-indigo-300 border-indigo-800/70";
  let short = norm;

  if (lower.includes("robinhood")) {
    styles = "bg-emerald-950/80 text-emerald-300 border-emerald-800/70";
    short = compact ? "RH" : "Robinhood";
  } else if (lower.includes("schwab")) {
    styles = "bg-sky-950/80 text-sky-300 border-sky-800/70";
    short = compact ? "Schwab" : "Charles Schwab";
  } else if (lower.includes("fidelity")) {
    styles = "bg-lime-950/80 text-lime-300 border-lime-800/70";
    short = compact ? "Fid" : "Fidelity";
  }

  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold tracking-wide whitespace-nowrap ${styles}`}
    >
      {short}
    </span>
  );
}

import React from "react";

export interface KpiProps {
  label: string;
  value: React.ReactNode;
  unit?: string;
  subtext?: string;
  trend?: "up" | "down" | "neutral";
  className?: string;
  /** True when the value is last-known, not live: muted, labelled. */
  stale?: boolean;
  /** "Last known · 46h 0m ago · 2026-11-30 08:44:04 UTC (15:44:04 WIB)". */
  staleLabel?: string;
}

export function Kpi({
  label,
  value,
  unit,
  subtext,
  className = "",
  stale,
  staleLabel,
}: KpiProps) {
  return (
    <div
      className={`rounded-2xl border border-border-subtle bg-surface-2 p-4 shadow-sm ${className}`}
      data-stale={stale ? "true" : undefined}
    >
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-xs font-medium text-ink-400">{label}</p>
        {stale && (
          <span className="rounded-full border border-border-subtle bg-surface-2 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-ink-400">
            Last known
          </span>
        )}
      </div>
      <div className="mt-2 flex items-baseline gap-1">
        <span
          className={`text-2xl font-semibold tabular-nums font-mono ${stale ? "text-ink-400" : "text-ink-100"}`}
        >
          {value}
        </span>
        {unit && <span className="text-xs text-ink-400">{unit}</span>}
      </div>
      {stale && staleLabel && <p className="mt-1 text-xs text-ink-400">{staleLabel}</p>}
      {subtext && <p className="mt-1 text-xs text-ink-400">{subtext}</p>}
    </div>
  );
}

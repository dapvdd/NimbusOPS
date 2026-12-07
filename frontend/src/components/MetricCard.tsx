/** Metric card with optional bounded bar. Missing data renders as "—". */

import { formatBytes, formatPercent } from "../lib/format";

interface Props {
  label: string;
  percent?: number | null;
  usedBytes?: number | null;
  totalBytes?: number | null;
  hint?: string;
  /** True when the value is last-known, not live: muted, grey bar, labelled. */
  stale?: boolean;
  /** "Last known · 46h 0m ago · 2026-11-30 08:44:04 UTC (15:44:04 WIB)". */
  staleLabel?: string;
  /** Footnote for live values: when the value was recorded. */
  asOf?: string | null;
}

export function MetricCard({ label, percent, usedBytes, totalBytes, hint, stale, staleLabel, asOf }: Props) {
  const hasData = percent !== null && percent !== undefined && Number.isFinite(percent);
  const barPct = hasData ? Math.min(100, Math.max(0, percent)) : 0;
  const barColor = stale
    ? "bg-ink-700"
    : !hasData || percent < 60
      ? "bg-signal-info"
      : percent < 85
        ? "bg-signal-warn"
        : "bg-signal-bad";

  return (
    <div
      className="rounded-2xl border border-border-strong bg-surface-3/80 p-4 shadow-sm"
      data-testid="metric-card"
      data-stale={stale ? "true" : undefined}
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs uppercase tracking-wider text-ink-300">{label}</span>
        {stale ? (
          <span className="rounded-full border border-border-subtle bg-surface-2 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-ink-400">
            Last known
          </span>
        ) : (
          hint && <span className="text-[11px] text-ink-400">{hint}</span>
        )}
      </div>
      <div className="mt-2 flex items-baseline gap-2">
        <span
          className={`font-mono text-2xl font-semibold ${stale ? "text-ink-400" : "text-ink-100"}`}
          data-testid="metric-value"
        >
          {formatPercent(percent)}
        </span>
        {usedBytes !== undefined && usedBytes !== null && totalBytes ? (
          <span className="text-xs text-ink-300 font-mono">
            {formatBytes(usedBytes)} / {formatBytes(totalBytes)}
          </span>
        ) : null}
      </div>
      <div className="mt-3 h-1.5 rounded bg-sky-100 overflow-hidden">
        {hasData ? (
          <div className={`h-full rounded ${barColor} transition-all`} style={{ width: `${barPct}%` }} />
        ) : (
          <div className="h-full w-full bg-[repeating-linear-gradient(45deg,transparent,transparent_4px,rgba(2,132,199,0.10)_4px,rgba(2,132,199,0.10)_8px)]" />
        )}
      </div>
      {!hasData && <div className="mt-2 text-[11px] text-ink-400">No telemetry received</div>}
      {hasData && stale && staleLabel && (
        <div className="mt-2 text-[11px] text-ink-400">{staleLabel}</div>
      )}
      {hasData && !stale && asOf && (
        <div className="mt-2 text-[11px] text-ink-400">Updated {asOf}</div>
      )}
    </div>
  );
}

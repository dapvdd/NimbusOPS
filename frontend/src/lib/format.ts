/** Formatting helpers shared across views. Honest display of missing data. */

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(1)} ${units[unit]}`;
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (!Number.isFinite(value)) return "—";
  return `${value.toFixed(1)}%`;
}

/** Backend offsetless date-times are UTC, never the browser's local timezone. */
function backendDate(iso: string): Date {
  const offsetless = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/;
  return new Date(offsetless.test(iso) ? `${iso}Z` : iso);
}

export function formatUtcTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = backendDate(iso);
  if (Number.isNaN(d.getTime())) return "unknown";
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  const ss = String(d.getUTCSeconds()).padStart(2, "0");
  return `${d.toISOString().slice(0, 10)} ${hh}:${mm}:${ss} UTC`;
}

/** One timestamp helper for the whole console: UTC as stored, WIB in
 * parentheses (Asia/Jakarta is UTC+7). Use this for every user-visible
 * timestamp; formatUtcTime stays for tests and compact contexts. */
export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = backendDate(iso);
  if (Number.isNaN(d.getTime())) return "unknown";
  const utc = formatUtcTime(iso);
  const wib = new Date(d.getTime() + 7 * 3600_000);
  const hh = String(wib.getUTCHours()).padStart(2, "0");
  const mm = String(wib.getUTCMinutes()).padStart(2, "0");
  const ss = String(wib.getUTCSeconds()).padStart(2, "0");
  return `${utc} (${hh}:${mm}:${ss} WIB)`;
}

export function formatAge(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s ago`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m ago`;
}

export function ageSeconds(iso: string | null | undefined, now = Date.now()): number | null {
  if (!iso) return null;
  const t = backendDate(iso).getTime();
  if (Number.isNaN(t)) return null;
  return Math.max(0, (now - t) / 1000);
}

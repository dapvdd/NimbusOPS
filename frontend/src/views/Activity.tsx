import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { Operation } from "../api/types";
import { formatUtcTime } from "../lib/format";

const STATUSES = ["ALL", "QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "UNKNOWN"] as const;
type StatusFilter = (typeof STATUSES)[number];

/** RC2 F10: bounded pages read newest-first; "Load older" appends by offset. */
const PAGE_SIZE = 50;

export default function Activity({ hostId }: { hostId?: string }) {
  const [ops, setOps] = useState<Operation[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const requestVersion = useRef(0);

  const load = useCallback(
    (offset = 0) => {
      const append = offset > 0;
      const version = ++requestVersion.current;
      if (append) setLoadingMore(true);
      else { setLoading(true); setLoadingMore(false); }
      // RC2 F10: filtering and windowing are server-side, so a filter can never
      // hide matching rows that fall outside an already-fetched page.
      api
        .listOperations({
          ...(hostId ? { host_id: hostId } : {}),
          ...(statusFilter === "ALL" ? {} : { status: statusFilter }),
          limit: PAGE_SIZE,
          offset,
        })
        .then((data) => {
          if (version !== requestVersion.current) return;
          setOps((current) => (append ? [...current, ...data.operations] : data.operations));
          setTotal(data.total);
          setError("");
        })
        .catch((err) => { if (version === requestVersion.current) setError(err.message); })
        .finally(() => {
          if (version !== requestVersion.current) return;
          if (append) setLoadingMore(false);
          else setLoading(false);
        });
    },
    [hostId, statusFilter],
  );

  useEffect(() => {
    load(0);
    return () => { requestVersion.current += 1; };
  }, [load]);

  return (
    <div className="space-y-5">
      <h1 className="text-3xl font-semibold">Activity</h1>
      <p className="text-sm text-ink-300">
        Operation history from the control server, newest first.
        {hostId ? " Filtered to the selected host." : ""}
      </p>
      <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-2">
        {STATUSES.map((s) => (
          <button
            key={s}
            aria-pressed={statusFilter === s}
            onClick={() => setStatusFilter(s)}
            className={`rounded-full border px-3 py-1 text-xs ${
              statusFilter === s
                ? "border-sky-500 bg-sky-50 text-sky-700"
                : "border-sky-200 text-ink-300"
            }`}
          >
            {s}
          </button>
        ))}
      </div>
      {!loading && !error && total > 0 && (
        <p className="text-xs text-ink-400" role="status">
          Showing {ops.length} of {total} operations.
        </p>
      )}
      {loading && <p role="status">Loading activity…</p>}
      {error && (
        <div role="alert" className="text-signal-bad">
          <p>{error}</p>
          <button
            className="mt-2 rounded-lg border border-border-strong bg-white px-3 py-1 text-sm text-ink-100 hover:bg-sky-50"
            onClick={() => load(0)}
          >
            Retry
          </button>
        </div>
      )}
      {!loading && !error && !ops.length && <p>No operations recorded for this filter.</p>}
      {ops.map((o) => (
        <article key={o.id} className="rounded-2xl border border-sky-100 bg-white/90 p-4 shadow-sm">
          <h2 className="font-mono text-sm">{o.id}</h2>
          <p className="mt-2 font-mono text-sm">
            {o.op_type} ·{" "}
            <span
              className={
                o.status === "FAILED"
                  ? "text-signal-bad"
                  : o.status === "SUCCEEDED"
                    ? "text-emerald-600"
                    : "text-ink-300"
              }
            >
              {o.status}
            </span>{" "}
            · {formatUtcTime(o.updated_at)}
          </p>
          {o.error_message && (
            <p className="mt-1 text-xs text-signal-bad">
              {o.error_code}: {o.error_message}
            </p>
          )}
        </article>
      ))}
      {!loading && !error && ops.length < total && (
        <button
          className="rounded-lg border border-border-strong bg-white px-3 py-1 text-sm text-ink-100 hover:bg-sky-50"
          disabled={loadingMore}
          onClick={() => load(ops.length)}
        >
          {loadingMore ? "Loading…" : "Load older"}
        </button>
      )}
    </div>
  );
}

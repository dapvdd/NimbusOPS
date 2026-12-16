import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { Operation } from "../api/types";
import { formatTimestamp } from "../lib/format";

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
  const [statusCounts, setStatusCounts] = useState<Partial<Record<StatusFilter, number>>>({});
  const requestVersion = useRef(0);
  const loadController = useRef<AbortController | null>(null);

  const load = useCallback(
    (offset = 0) => {
      const append = offset > 0;
      const version = ++requestVersion.current;
      loadController.current?.abort();
      const controller = new AbortController();
      loadController.current = controller;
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
        }, { signal: controller.signal })
        .then((data) => {
          if (version !== requestVersion.current) return;
          setOps((current) => (append ? [...current, ...data.operations] : data.operations));
          setTotal(data.total);
          setError("");
        })
        .catch((err) => { if (version === requestVersion.current && err?.code !== "REQUEST_ABORTED") setError(err.message); })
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
    return () => { requestVersion.current += 1; loadController.current?.abort(); };
  }, [load]);

  // Pill counts come from the server (limit=1 reads only the total), one
  // parallel request per status. A failed count request leaves that pill
  // without a number; a count is never guessed or zero-filled.
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    void Promise.allSettled(
      STATUSES.map(async (s) => {
        const data = await api.listOperations({
          ...(hostId ? { host_id: hostId } : {}),
          ...(s === "ALL" ? {} : { status: s }),
          limit: 1,
        }, { signal: controller.signal });
        return [s, data.total] as const;
      }),
    ).then((results) => {
      if (!alive) return;
      const next: Partial<Record<StatusFilter, number>> = {};
      for (const r of results) {
        if (r.status === "fulfilled" && typeof r.value[1] === "number") next[r.value[0]] = r.value[1];
      }
      setStatusCounts(next);
    });
    return () => { alive = false; controller.abort(); };
  }, [hostId]);

  return (
    <div className="space-y-5">
      <h1 className="nimbus-title text-3xl font-semibold text-ink-100">Activity</h1>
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
                : "border-border-subtle text-ink-300"
            }`}
          >
            {s}
            {statusCounts[s] !== undefined && (
              <span className="ml-1 font-mono">({statusCounts[s]})</span>
            )}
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
        <div role="alert" className="text-red-700">
          <p>{error}</p>
          <button
            className="nimbus-quiet-button mt-2 rounded-lg border border-border-strong bg-surface-1 px-3 py-1 text-sm text-ink-100 hover:bg-sky-50"
            onClick={() => load(0)}
          >
            Retry
          </button>
        </div>
      )}
      {!loading && !error && !ops.length && <p>No operations recorded for this filter.</p>}
      {ops.map((o, i) => (
        <article
          key={o.id}
          data-testid={i === 0 ? "latest-operation" : undefined}
          className={
            i === 0
              ? "rounded-2xl border-2 border-sky-500 bg-surface-3 p-4 shadow-sm"
              : "rounded-2xl border border-border-strong bg-surface-3/80 p-4 shadow-sm"
          }
        >
          <h2 className="nimbus-heading font-mono text-sm">
            {o.id}
            {i === 0 && (
              <span className="ml-2 rounded-full bg-sky-100 px-2 py-0.5 font-sans text-[11px] font-semibold text-sky-800">
                Latest
              </span>
            )}
          </h2>
          <p className="mt-2 font-mono text-sm">
            {o.op_type} ·{" "}
            <span
              className={
                o.status === "FAILED"
                  ? "text-red-700"
                  : o.status === "SUCCEEDED"
                    ? "text-emerald-600"
                    : "text-ink-300"
              }
            >
              {o.status}
            </span>
            {(o.degraded || o.result?.degraded === true) && (
              <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800" role="status">
                Degraded — HTTP probe never returned 200
              </span>
            )}{" "}
            · {formatTimestamp(o.updated_at)}
          </p>
          {o.error_message && (
            <p className="mt-1 text-xs text-red-700">
              {o.error_code}: {o.error_message}
            </p>
          )}
        </article>
      ))}
      {!loading && !error && ops.length < total && (
        <button
          className="nimbus-quiet-button rounded-lg border border-border-strong bg-surface-1 px-3 py-1 text-sm text-ink-100 hover:bg-sky-50"
          disabled={loadingMore}
          onClick={() => load(ops.length)}
        >
          {loadingMore ? "Loading…" : "Load older"}
        </button>
      )}
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Host } from "../api/types";
import { STATUS_META } from "../ui/StatusBadge";

interface Item {
  id: string;
  name: string;
  status: Host["status"];
}

/** Host-aware server list inside the sidebar: real hosts from the API only. */
export function ServerList() {
  const { hostId: selectedId } = useParams();
  const [real, setReal] = useState<Host[]>([]);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let alive = true;
    let controller: AbortController | null = null;
    const load = () => {
      controller?.abort();
      controller = new AbortController();
      api
        .listHosts({ signal: controller.signal })
        .then((data) => {
          if (alive) setReal(data?.hosts ?? []);
        })
        .catch(() => {
          // Sidebar list is supplementary; Servers page reports the failure.
        });
    };
    load();
    const timer = window.setInterval(load, 30_000);
    return () => {
      alive = false;
      controller?.abort();
      window.clearInterval(timer);
    };
  }, []);

  const items = useMemo<Item[]>(
    () =>
      real.map((h) => ({
        id: h.id,
        name: h.hostname,
        status: h.is_revoked || h.enrollment_status === "REVOKED" ? "REVOKED" : h.status,
      })),
    [real],
  );

  const filtered = items.filter((i) =>
    i.name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <div className="mt-2">
      <label className="block px-3 text-[11px] uppercase tracking-widest text-ink-400">
        Servers
        <input
          aria-label="Search servers"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter…"
          className="nimbus-control mt-2 w-full rounded-lg border border-border-strong bg-surface-1 px-2 py-1.5 text-xs text-ink-100 placeholder:text-ink-400"
        />
      </label>
      <ul className="mt-3 space-y-1">
        {filtered.map((item) => (
          <li key={item.id}>
            <Link
              to={`/servers/${item.id}`}
              className={`flex items-center gap-2 rounded-lg px-3 py-2 text-xs ${
                selectedId === item.id
                  ? "bg-sky-100 text-sky-700 font-medium"
                  : "text-ink-300 hover:bg-sky-50"
              }`}
            >
              <span
                aria-hidden="true"
                className={`h-2 w-2 shrink-0 rounded-full ${
                  item.status === "ONLINE"
                    ? "bg-signal-ok"
                    : item.status === "STALE"
                      ? "bg-signal-warn"
                      : item.status === "REVOKED"
                        ? "bg-signal-revoked"
                        : "bg-signal-bad"
                }`}
              />
              <span className="truncate">{item.name}</span>
              <span className="ml-auto shrink-0 rounded-full border border-border-subtle px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-ink-400">
                {STATUS_META[item.status].label}
              </span>
            </Link>
          </li>
        ))}
        {filtered.length === 0 && (
          <li className="px-3 py-2 text-xs text-ink-400">No servers match.</li>
        )}
      </ul>
    </div>
  );
}

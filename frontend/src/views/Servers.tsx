import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiFailure } from "../api/client";
import type { Host } from "../api/types";
import { useAdmin } from "../auth/Session";
import { ErrorPanel, LoadingPanel } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";
import { MetricCard } from "../components/MetricCard";
import { useFleet } from "../hooks/useFleet";
import { describeHostState, lastKnownLabel } from "../lib/hostStatus";
import { deriveOnboardingState } from "../lib/onboarding";
import { Button } from "../ui/Button";

type FilterValue = "ALL" | "ONLINE" | "STALE" | "OFFLINE" | "REVOKED" | "AWAITING" | "PRIVATE" | "PUBLIC-CLOUD";

export default function Servers() {
  const admin = useAdmin();
  const navigate = useNavigate();
  const { hosts, tokens, loading, error, tokensError, refetch } = useFleet();

  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FilterValue>("ALL");
  const [removing, setRemoving] = useState<{ id: string; name: string } | null>(null);

  // Active tokens waiting for enrollment
  const awaitingTokens = (tokens || []).filter(
    (t) => deriveOnboardingState(t) === "WAITING"
  );

  const matches = (value: string) => value.toLowerCase().includes(query.toLowerCase());
  const hostEnv = (h: Host) => h.environment ?? "PRIVATE";

  // Filter logic
  const filteredHosts = hosts.filter((h) => {
    if (!matches(h.hostname)) return false;
    if (filter === "ALL") return true;
    if (filter === "REVOKED") return h.is_revoked || h.status === "REVOKED";
    if (filter === "AWAITING") return false;
    if (filter === "PRIVATE" || filter === "PUBLIC-CLOUD") return hostEnv(h) === filter;
    return h.status === filter && !h.is_revoked;
  });

  const filteredAwaiting = (filter === "ALL" || filter === "AWAITING")
    ? awaitingTokens.filter((t) => matches(t.hostname))
    : [];

  return (
    <div className="space-y-6">
      <header className="flex items-center justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-widest text-sky-800">Infrastructure / Fleet</p>
          <h1 className="nimbus-title mt-2 text-3xl font-semibold text-ink-50">Servers</h1>
          <p className="mt-2 text-sm text-ink-300">Your infrastructure, one host at a time.</p>
        </div>
        <div className="flex items-center gap-3">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => void refetch()}
            className="text-xs"
          >
            Refresh
          </Button>
          {admin && (
            <Button
              type="button"
              variant="primary"
              onClick={() => navigate("/servers/new")}
            >
              Add Server
            </Button>
          )}
        </div>
      </header>

      {/* Search Bar */}
      <label className="block text-sm">
        <span className="text-ink-200">Search servers</span>
        <input
          className="nimbus-control mt-2 block w-full rounded-lg border border-sky-300 bg-surface-1 p-3 text-ink-100 placeholder-ink-400 focus:border-sky-400 focus:outline-none"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by server name…"
        />
      </label>

      {/* Filter Chips */}
      <div role="group" aria-label="Filter servers" className="flex flex-wrap gap-2">
        {(["ALL", "ONLINE", "STALE", "OFFLINE", "REVOKED", "AWAITING", "PRIVATE", "PUBLIC-CLOUD"] as const).map((v) => (
          <button
            key={v}
            type="button"
            aria-pressed={filter === v}
            onClick={() => setFilter(v)}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
              filter === v
                ? "border-signal-info bg-signal-info/10 text-sky-800"
                : "nimbus-quiet-button border-sky-300 bg-surface-1 text-ink-300 hover:border-sky-300 hover:text-ink-200"
            }`}
          >
            {v}
          </button>
        ))}
      </div>

      {loading && <LoadingPanel label="Loading real servers" />}

      {tokensError && (
        <div role="alert" className="rounded-lg border border-signal-warn/40 p-3 text-sm text-amber-800">
          <p>Enrollment token feed unavailable. Awaiting enrollment status is unknown.</p>
          <Button size="sm" onClick={() => void refetch()}>Retry token feed</Button>
        </div>
      )}

      {error && (
        <ErrorPanel
          error={error}
          onRetry={() => void refetch()}
        />
      )}

      {/* Fleet Table / Grid */}
      {!loading && !error && (
        <>
          <div className="flex items-center justify-between">
            <h2 className="nimbus-heading text-xs uppercase tracking-widest text-ink-300">
              Fleet · {hosts.length} {hosts.length === 1 ? "host" : "hosts"}
              {awaitingTokens.length > 0 && ` (${awaitingTokens.length} awaiting enrollment)`}
            </h2>
          </div>

          {filteredHosts.length === 0 && filteredAwaiting.length === 0 && !(tokensError && (filter === "ALL" || filter === "AWAITING")) && (
            <p className="text-sm text-ink-400 py-8 text-center">
              {query ? "No servers match your search." : filter === "AWAITING" ? "No servers awaiting enrollment" : "No real servers registered"}
            </p>
          )}

          <div className="grid gap-4 xl:grid-cols-2">
            {/* Active Real Hosts */}
            {filteredHosts.map((h) => {
              const isRevoked = h.is_revoked || h.status === "REVOKED";
              const hostState = describeHostState(h);
              const metricsStale = !hostState.metricsLive && h.latest_metrics !== null;
              const staleLabel = metricsStale ? lastKnownLabel(h) ?? undefined : undefined;
              return (
                <article
                  key={h.id}
                  className={`rounded-2xl border p-5 shadow-sm ${
                    isRevoked
                      ? "border-signal-bad/40 bg-signal-bad/5"
                      : "border-sky-300 bg-surface-3/80"
                  }`}
                >
                  <div className="flex items-center justify-between gap-3">
                    <Link
                      className="nimbus-tag text-lg hover:underline"
                      to={`/servers/${h.id}`}
                    >
                      {h.hostname}
                    </Link>
                    <StatusBadge status={isRevoked ? "REVOKED" : h.status} />
                  </div>

                  <p className="my-4 text-xs text-ink-300">
                    <span
                      className={`mr-2 rounded-full border px-2 py-0.5 ${
                        isRevoked ? "border-signal-bad/40 text-red-700" : "border-sky-200"
                      }`}
                    >
                      {isRevoked ? "REVOKED" : "ACTIVE"}
                    </span>
                    <span className="mr-2 rounded-full border border-sky-200 px-2 py-0.5">
                      {hostEnv(h)}
                    </span>
                    REAL · {h.enrollment_status}
                    {h.docker_enabled ? " · Docker enabled" : ""}
                  </p>

                  <div className="grid grid-cols-3 gap-2">
                    <MetricCard
                      label="CPU"
                      percent={h.latest_metrics ? h.latest_metrics.cpu_percent : null}
                      stale={metricsStale}
                      staleLabel={staleLabel}
                    />
                    <MetricCard
                      label="RAM"
                      percent={h.latest_metrics ? h.latest_metrics.memory_used_percent : null}
                      stale={metricsStale}
                      staleLabel={staleLabel}
                    />
                    <MetricCard
                      label="Disk"
                      percent={h.latest_metrics ? h.latest_metrics.disk_used_percent : null}
                      stale={metricsStale}
                      staleLabel={staleLabel}
                    />
                  </div>

                  {admin && (
                    <div className="mt-4 flex items-center justify-between pt-2 border-t border-sky-300">
                      {isRevoked ? (
                        <Link
                          to={`/servers/${h.id}`}
                          className="text-xs font-semibold text-sky-800 hover:underline"
                        >
                          Re-enroll
                        </Link>
                      ) : (
                        <button
                          type="button"
                          className="text-xs text-red-700 hover:underline"
                          aria-label={`Unregister ${h.hostname}`}
                          onClick={() => setRemoving({ id: h.id, name: h.hostname })}
                        >
                          Unregister
                        </button>
                      )}
                    </div>
                  )}
                </article>
              );
            })}

            {/* Awaiting Enrollment Rows */}
            {filteredAwaiting.map((t) => (
              <article
                key={t.id}
                className="rounded-2xl border border-dashed border-sky-300 bg-surface-2/70 p-5"
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="nimbus-tag text-lg">
                    {t.hostname}
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-signal-warn/30 bg-signal-warn/10 px-2.5 py-1 text-xs font-medium text-amber-800">
                    <span className="font-mono text-xs leading-none">○</span>
                    <span>Awaiting enrollment</span>
                  </span>
                </div>
                <p className="my-4 text-xs text-ink-400">
                  Bootstrap token issued · Expires in {countdownLabel(t.expires_at)}
                </p>
                <div className="rounded-xl border border-sky-300 bg-surface-3/80 p-3 text-xs text-ink-300">
                  Not enrolled yet. Run the onboarding commands on the host to complete registration.
                </div>
              </article>
            ))}
          </div>
        </>
      )}

      {/* Safe Unregister Dialog */}
      {admin && removing && (
        <UnregisterDialog host={removing} onClose={() => setRemoving(null)} onRevoked={() => void refetch()} />
      )}
    </div>
  );
}

function countdownLabel(expiresAt: string): string {
  const ms = new Date(expiresAt).getTime() - Date.now();
  if (ms <= 0) return "expired";
  const totalSec = Math.floor(ms / 1000);
  const m = Math.floor(totalSec / 60);
  const s = totalSec % 60;
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

/** Safe Unregister: revoke-to-tombstone; requires typing the host id. */
function UnregisterDialog({
  host,
  onClose,
  onRevoked,
}: {
  host: { id: string; name: string };
  onClose: () => void;
  onRevoked: () => void;
}) {
  const [confirmText, setConfirmText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const enabled = confirmText === host.id;

  const submit = async () => {
    if (!enabled) return;
    setBusy(true);
    setError("");
    try {
      await api.revokeHost(host.id);
      onRevoked();
      onClose();
    } catch (err) {
      setError(err instanceof ApiFailure ? err.message : "Unregister failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-label={`Unregister ${host.name}`}
      className="rounded-2xl border border-signal-bad p-6 bg-surface-2 shadow-cloud-lg"
    >
      <h2 className="nimbus-heading text-xl font-semibold text-ink-50">Unregister {host.name}?</h2>
      <ul className="my-3 list-disc pl-5 text-sm text-ink-300 space-y-1">
        <li>The agent's credential is revoked: it receives 401 on its next call and stops reporting.</li>
        <li>The host becomes a tombstone: telemetry and history are retained, never deleted.</li>
        <li>Containers and files on the host are NOT removed; clean them up manually if desired.</li>
      </ul>
      <label className="block text-sm text-ink-200">
        Type the host id <span className="font-mono text-red-700">{host.id}</span> to confirm
        <input
          className="nimbus-control mt-2 block w-full max-w-sm rounded-lg border border-sky-300 bg-surface-1 p-2 font-mono text-ink-100"
          value={confirmText}
          onChange={(e) => setConfirmText(e.target.value)}
        />
      </label>
      {error && <p role="alert" className="mt-2 text-red-700 text-sm">{error}</p>}
      <div className="mt-4 flex gap-4">
        <button
          type="button"
          disabled={!enabled || busy}
          className="rounded-lg bg-signal-bad px-4 py-2 text-white font-semibold shadow-sm disabled:opacity-50"
          onClick={() => void submit()}
        >
          Unregister
        </button>
        <button
          type="button"
          className="text-sm text-ink-300 hover:text-ink-100"
          onClick={onClose}
        >
          Cancel
        </button>
      </div>
    </section>
  );
}

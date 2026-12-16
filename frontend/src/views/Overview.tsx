/**
 * Overview dashboard: KPI counts, the explicit "needs attention" queue, a
 * compact fleet table, and the last few real operations.
 *
 * Every value is the control plane's own state: host lifecycle comes from
 * `/hosts`, awaiting enrollment from live bootstrap tokens, control-plane
 * health from `/health`, and recent work from `/operations`. Nothing here is
 * simulated, and the "all clear" banner only appears when `/health` is ok AND
 * nothing needs attention.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiFailure } from "../api/client";
import type {
  BootstrapTokenInfo,
  HealthResponse,
  Host,
  HostListResponse,
  Operation,
} from "../api/types";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../components/StatePanels";
import {
  ageSeconds,
  formatAge,
  formatPercent,
  formatTimestamp,
} from "../lib/format";
import { describeHostState, heartbeatLine } from "../lib/hostStatus";

const ATTENTION_WINDOW_MS = 5 * 60_000;

interface AttentionItem {
  key: string;
  hostname: string | null;
  label: string;
  detail: string;
  nextAction?: string;
  href: string;
  tone: "bad" | "warn";
}

function effectiveStatus(host: Host): Host["status"] {
  if (host.is_revoked || host.enrollment_status === "REVOKED") return "REVOKED";
  return host.status;
}

function isLiveToken(token: BootstrapTokenInfo, now: number): boolean {
  if (token.consumed_at || token.revoked_at) return false;
  return new Date(token.expires_at).getTime() > now;
}

function attentionRank(host: Host): number {
  const status = effectiveStatus(host);
  if (status === "REVOKED") return 0;
  if (status === "OFFLINE") return 1;
  if (status === "STALE") return 2;
  if (host.docker_enabled && host.agent_mode !== "executor") return 3;
  return 4;
}

export default function Overview() {
  const [hosts, setHosts] = useState<HostListResponse | null>(null);
  const [tokens, setTokens] = useState<BootstrapTokenInfo[]>([]);
  const [operations, setOperations] = useState<Operation[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  // Availability of each feed. A feed that could not be read (e.g. the ADMIN-only
  // token list behind a VIEWER session) must render as "unknown", never as an
  // authoritative zero.
  const [availability, setAvailability] = useState({ tokens: true, operations: true, health: true });
  const [error, setError] = useState<ApiFailure | null>(null);
  const [loading, setLoading] = useState(true);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<number | null>(null);

  const loadController = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    loadController.current?.abort();
    const controller = new AbortController();
    loadController.current = controller;
    const signal = controller.signal;
    setLoading(true);
    setError(null);

    const [hostsResult, tokensResult, opsResult, healthResult] = await Promise.allSettled([
      api.listHosts({ signal }),
      api.listBootstrapTokens({ limit: 50 }, { signal }),
      api.listOperations({ limit: 5 }, { signal }),
      api.health({ signal }),
    ]);
    if (signal.aborted) return;

    if (hostsResult.status === "fulfilled") {
      setHosts(hostsResult.value);
    } else {
      setError(hostsResult.reason as ApiFailure);
    }
    if (tokensResult.status === "fulfilled") {
      setTokens(tokensResult.value?.tokens ?? []);
      setAvailability((prev) => ({ ...prev, tokens: true }));
    } else {
      setAvailability((prev) => ({ ...prev, tokens: false }));
    }
    if (opsResult.status === "fulfilled") {
      setOperations(opsResult.value?.operations ?? []);
      setAvailability((prev) => ({ ...prev, operations: true }));
    } else {
      setAvailability((prev) => ({ ...prev, operations: false }));
    }
    if (healthResult.status === "fulfilled") {
      setHealth(healthResult.value ?? null);
      setAvailability((prev) => ({ ...prev, health: true }));
    } else {
      setAvailability((prev) => ({ ...prev, health: false }));
    }

    setLastUpdatedAt(Date.now());
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
    const id = window.setInterval(load, 30_000);
    return () => {
      window.clearInterval(id);
      loadController.current?.abort();
    };
  }, [load]);

  const hostList = useMemo(() => hosts?.hosts ?? [], [hosts]);

  const attention = useMemo(() => {
    const now = Date.now();
    const items: AttentionItem[] = [];

    const sorted = [...hostList].sort((a, b) => {
      const rank = attentionRank(a) - attentionRank(b);
      return rank !== 0 ? rank : a.hostname.localeCompare(b.hostname);
    });

    for (const host of sorted) {
      const status = effectiveStatus(host);
      const state = describeHostState(host, now);
      if (status === "REVOKED") {
        items.push({
          key: `revoked-${host.id}`,
          hostname: host.hostname,
          label: "Credential revoked",
          detail: `The old credential is permanently refused. ${heartbeatLine(host, now)}`,
          nextAction: state.attentionNextAction,
          href: `/servers/${host.id}`,
          tone: "bad",
        });
      } else if (status === "OFFLINE") {
        items.push({
          key: `offline-${host.id}`,
          hostname: host.hostname,
          label: "Host unreachable",
          detail: `No heartbeat within the offline threshold. ${heartbeatLine(host, now)}`,
          nextAction: state.attentionNextAction,
          href: `/servers/${host.id}`,
          tone: "warn",
        });
      } else if (status === "STALE") {
        items.push({
          key: `stale-${host.id}`,
          hostname: host.hostname,
          label: "Reporting gap",
          detail: `The agent has not reported recently; shown values are old. ${heartbeatLine(host, now)}`,
          nextAction: state.attentionNextAction,
          href: `/servers/${host.id}`,
          tone: "warn",
        });
      } else if (host.docker_enabled && host.agent_mode !== "executor") {
        items.push({
          key: `docker-${host.id}`,
          hostname: host.hostname,
          label: "Docker unavailable",
          detail: `Docker is enabled but the agent reports ${host.agent_mode ?? "no mode"}; containers will not start. ${heartbeatLine(host, now)}`,
          nextAction: "Open the host detail and review Docker authorization",
          href: `/servers/${host.id}`,
          tone: "warn",
        });
      }
    }

    for (const token of tokens) {
      if (token.consumed_at || token.revoked_at) continue;
      const expiresAt = new Date(token.expires_at).getTime();
      if (expiresAt <= now) {
        items.push({
          key: `token-expired-${token.id}`,
          hostname: token.hostname,
          label: "Enrollment token expired",
          detail: `Expired ${formatTimestamp(token.expires_at)}; issue a new token.`,
          href: "/servers/new",
          tone: "warn",
        });
      } else if (expiresAt - now < ATTENTION_WINDOW_MS) {
        items.push({
          key: `token-expiring-${token.id}`,
          hostname: token.hostname,
          label: "Enrollment token expiring",
          detail: `Expires ${formatTimestamp(token.expires_at)}, finish enrolling before then.`,
          href: "/servers/new",
          tone: "warn",
        });
      }
    }

    if (health && (health.status !== "ok" || health.database !== "ok")) {
      items.push({
        key: "control-plane-degraded",
        hostname: null,
        label: "Control plane degraded",
        detail: `Database state: ${health.database ?? "unknown"}. Check the control-plane health details.`,
        href: "/settings",
        tone: "bad",
      });
    }

    return items;
  }, [hostList, tokens, health]);

  if (loading && !hosts) return <LoadingPanel label="Loading hosts" />;
  if (error && !hosts)
    return (
      <ErrorPanel
        title={error.kind === "network" ? "API unavailable" : "Failed to load hosts"}
        detail={error.message}
        onRetry={load}
      />
    );

  const now = Date.now();
  const counts = {
    revoked: 0,
    online: 0,
    stale: 0,
    offline: 0,
  };
  for (const host of hostList) {
    const status = effectiveStatus(host);
    if (status === "REVOKED") counts.revoked += 1;
    else if (status === "ONLINE") counts.online += 1;
    else if (status === "STALE") counts.stale += 1;
    else if (status === "OFFLINE") counts.offline += 1;
  }
  const awaiting = availability.tokens ? tokens.filter((token) => isLiveToken(token, now)).length : null;
  const allClear =
    !error && !loading &&
    hostList.length > 0 &&
    attention.length === 0 &&
    availability.tokens &&
    availability.operations &&
    availability.health &&
    health?.status === "ok" &&
    health.database === "ok";

  const fleet = [...hostList].sort((a, b) => {
    const rank = attentionRank(a) - attentionRank(b);
    return rank !== 0 ? rank : a.hostname.localeCompare(b.hostname);
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="nimbus-title text-lg font-semibold tracking-tight text-ink-100">Overview</h1>
        <p className="text-sm text-ink-400">
          Fleet state, what needs attention, and the latest real operations.
        </p>
      </div>

      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-2xl border border-border-strong bg-surface-3/80 px-4 py-3 text-sm shadow-sm" data-testid="fleet-summary">
        <span className="font-mono font-semibold text-ink-100" data-testid="count-registered">{hostList.length}</span> registered
        <span aria-hidden="true" className="text-ink-400">·</span>
        <span className="font-mono font-semibold text-emerald-700" data-testid="count-online">{counts.online}</span> online
        <span aria-hidden="true" className="text-ink-400">·</span>
        <span className="font-mono font-semibold text-amber-800" data-testid="count-stale">{counts.stale}</span> stale
        <span aria-hidden="true" className="text-ink-400">·</span>
        <span className="font-mono font-semibold text-red-700" data-testid="count-offline">{counts.offline}</span> offline
        <span aria-hidden="true" className="text-ink-400">·</span>
        <span className="font-mono font-semibold text-purple-700" data-testid="count-revoked">{counts.revoked}</span> revoked
        <span aria-hidden="true" className="text-ink-400">·</span>
        <span className="font-mono font-semibold text-sky-800" data-testid="count-awaiting" title={awaiting === null ? "token list unavailable" : undefined}>{awaiting === null ? "—" : awaiting}</span> awaiting
        {awaiting === null && <span className="text-[11px] text-ink-400">(token list unavailable)</span>}
      </p>

      {(lastUpdatedAt !== null || error) && (
        <p className="text-xs text-ink-400" data-testid="refresh-status">
          {error
            ? `Last refresh failed (${error.message}); showing data from the previous poll.`
            : lastUpdatedAt !== null
              ? `Updated ${formatTimestamp(new Date(lastUpdatedAt).toISOString())} · polls every 30s`
              : null}
        </p>
      )}

      {allClear && (
        <div
          data-testid="all-clear"
          role="status"
          className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-700"
        >
          Current fleet checks passed — the control plane is healthy and no host needs attention. Provisioning outcomes are separate; inspect setup job history before assessing an installation.
        </div>
      )}

      <section aria-labelledby="needs-attention-title" className="space-y-3">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="needs-attention-title" className="nimbus-heading text-base font-semibold uppercase tracking-wider text-ink-100">
            Needs attention
          </h2>
          <span data-testid="attention-count" className={`rounded-full px-2 py-0.5 font-mono text-xs ${attention.length > 0 ? "bg-amber-100 font-semibold text-amber-800" : "text-ink-400"}`}>
            {attention.length}
          </span>
        </div>

        {attention.length === 0 ? (
          <div className="rounded-2xl border border-border-strong bg-surface-3/80 p-4 text-sm text-ink-400 shadow-sm">
            Nothing needs attention right now.
          </div>
        ) : (
          <ul data-testid="needs-attention" className="divide-y divide-amber-200 rounded-2xl border border-amber-300 bg-amber-50/60 shadow-sm">
            {attention.map((item) => (
              <li key={item.key} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className={`h-2 w-2 rounded-full ${item.tone === "bad" ? "bg-signal-bad" : "bg-signal-warn"}`}
                    />
                    <span className="font-medium text-ink-100">{item.label}</span>
                    {item.hostname && <span className="truncate font-mono text-xs text-ink-300">{item.hostname}</span>}
                  </div>
                  <p className="mt-1 text-xs text-ink-400">{item.detail}</p>
                  {item.nextAction && (
                    <p className="mt-1 text-xs font-medium text-ink-300">Next action: {item.nextAction}</p>
                  )}
                </div>
                <Link to={item.href} className="text-xs font-medium text-sky-800 hover:underline">
                  Resolve
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="fleet-title" className="space-y-3">
        <h2 id="fleet-title" className="nimbus-heading text-sm font-semibold uppercase tracking-wider text-ink-300">
          Fleet
        </h2>

        {hostList.length === 0 ? (
          <EmptyPanel
            title="No hosts registered"
            detail="Enroll a host agent to see telemetry here. See docs/DEVELOPMENT.md for the enrollment command."
          />
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-border-strong bg-surface-3/80 shadow-sm">
            <table className="w-full min-w-[840px] text-sm" data-testid="fleet-table">
              <thead>
                <tr className="border-b border-border-strong text-left text-[11px] uppercase tracking-wider text-ink-400">
                  <th className="px-4 py-2 font-medium">Host</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 font-medium">Heartbeat age</th>
                  <th className="px-4 py-2 font-medium">Telemetry</th>
                  <th className="px-4 py-2 font-medium">CPU</th>
                  <th className="px-4 py-2 font-medium">RAM</th>
                  <th className="px-4 py-2 font-medium">Disk</th>
                </tr>
              </thead>
              <tbody>
                {fleet.map((host) => (
                  <FleetRow key={host.id} host={host} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section
        data-testid="recent-operations"
        aria-labelledby="recent-operations-title"
        className="space-y-3 rounded-2xl border border-border-strong bg-surface-3/80 p-4 shadow-sm"
      >
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="recent-operations-title" className="nimbus-heading text-sm font-semibold uppercase tracking-wider text-ink-300">
            Recent operations
          </h2>
          <Link to="/activity" className="text-xs font-medium text-sky-800 hover:underline">
            View activity
          </Link>
        </div>

        {!availability.operations ? (
          <p className="text-sm text-amber-800" role="status">
            Operation history could not be read (requires an ADMIN session); nothing is inferred.
          </p>
        ) : operations.length === 0 ? (
          <p className="text-sm text-ink-400">No operations recorded yet.</p>
        ) : (
          <ul className="divide-y divide-sky-200">
            {operations.slice(0, 5).map((op) => (
              <li key={op.id} className="flex flex-wrap items-center gap-3 py-2 text-xs">
                <span className="font-mono text-ink-400">{formatTimestamp(op.created_at)}</span>
                <span className="font-mono font-semibold text-ink-100">{op.op_type}</span>
                <span
                  className={`font-mono ${
                    op.status === "FAILED"
                      ? "text-red-700"
                      : op.status === "SUCCEEDED"
                        ? "text-emerald-700"
                        : "text-ink-300"
                  }`}
                >
                  {op.status}
                </span>
                {op.error_code && <span className="font-mono text-red-700">{op.error_code}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      {error && hosts && (
        <p className="text-xs text-amber-800" role="status">
          Last refresh failed ({error.message}); showing data from the previous poll.
        </p>
      )}
    </div>
  );
}

function FleetRow({ host }: { host: Host }) {
  const status = effectiveStatus(host);
  const age = ageSeconds(host.last_telemetry_at);
  const lm = host.latest_metrics;
  // Same derivation as the host detail (P0-1/P0-2): stale metrics are
  // last-known, never live, in this table too.
  const hostState = describeHostState(host);
  const metricsStale = !hostState.metricsLive && lm !== null;
  const staleAge = hostState.metricsAge !== null ? formatAge(hostState.metricsAge) : null;
  const heartbeatAge = ageSeconds(host.last_seen_at);

  return (
    <tr className="border-b border-border-strong last:border-0 align-top" data-testid="fleet-row">
      <td className="px-4 py-3">
        <Link to={`/servers/${host.id}`} className="font-medium text-ink-100 hover:text-sky-800">
          {host.hostname}
        </Link>
        <div className="mt-0.5 font-mono text-[11px] text-ink-400">{host.agent_version ?? "version unknown"}</div>
      </td>
      <td className="px-4 py-3">
        <StatusBadge status={status} size="sm" />
      </td>
      <td className="px-4 py-3 font-mono text-xs text-ink-300" data-testid="heartbeat-age">
        {heartbeatAge !== null ? formatAge(heartbeatAge) : "—"}
      </td>
      <td className="px-4 py-3 text-xs">
        {status === "REVOKED" ? (
          <span className="text-purple-700">Credential revoked: re-enroll required</span>
        ) : status === "STALE" ? (
          <span className="text-amber-800">
            Telemetry is stale{age !== null ? ` · last seen ${formatAge(age)}` : ""}
          </span>
        ) : status === "OFFLINE" ? (
          <span className="text-red-700">Agent offline, no heartbeat within the offline threshold</span>
        ) : age !== null ? (
          <span className="text-ink-300">telemetry {formatAge(age)}</span>
        ) : (
          <span className="text-ink-400">no telemetry yet</span>
        )}
      </td>
      <MetricCell label="CPU" percent={lm ? lm.cpu_percent : null} stale={metricsStale} staleAge={staleAge} />
      <MetricCell
        label="RAM"
        percent={lm ? lm.memory_used_percent : null}
        usedBytes={lm ? lm.memory_used_bytes : null}
        totalBytes={lm ? lm.memory_total_bytes : null}
        stale={metricsStale}
        staleAge={staleAge}
      />
      <MetricCell
        label="Disk"
        percent={lm ? lm.disk_used_percent : null}
        usedBytes={lm ? lm.disk_used_bytes : null}
        totalBytes={lm ? lm.disk_total_bytes : null}
        stale={metricsStale}
        staleAge={staleAge}
      />
    </tr>
  );
}

function MetricCell({
  label,
  percent,
  usedBytes,
  totalBytes,
  stale,
  staleAge,
}: {
  label: string;
  percent?: number | null;
  usedBytes?: number | null;
  totalBytes?: number | null;
  stale?: boolean;
  staleAge?: string | null;
}) {
  const hasData = percent !== null && percent !== undefined && Number.isFinite(percent);
  // A stale value is never shown as a live number: dash plus "last known".
  if (stale) {
    return (
      <td className="px-4 py-3" data-stale="true">
        <div className="text-[11px] uppercase tracking-wider text-ink-400">{label}</div>
        <div className="font-mono text-sm font-semibold text-ink-400" data-testid="metric-value">
          —
        </div>
        <div className="mt-0.5 text-[11px] text-ink-400">
          last known{staleAge ? ` · ${staleAge}` : ""}
        </div>
      </td>
    );
  }
  return (
    <td className="px-4 py-3">
      <div className="text-[11px] uppercase tracking-wider text-ink-400">{label}</div>
      <div className="font-mono text-sm font-semibold text-ink-100" data-testid="metric-value">
        {formatPercent(percent)}
      </div>
      {!hasData && <div className="mt-0.5 text-[11px] text-ink-400">No telemetry received</div>}
      {hasData && usedBytes !== undefined && usedBytes !== null && totalBytes ? (
        <div className="mt-0.5 font-mono text-[11px] text-ink-400">
          {formatBytesCompact(usedBytes)} / {formatBytesCompact(totalBytes)}
        </div>
      ) : null}
    </td>
  );
}

/** Local byte formatter keeps the table narrow; values stay exact below 10 GiB. */
function formatBytesCompact(bytes: number): string {
  const gb = bytes / 1024 ** 3;
  if (gb >= 10) return `${gb.toFixed(0)} GiB`;
  if (gb >= 1) return `${gb.toFixed(1)} GiB`;
  return `${Math.round(bytes / 1024 ** 2)} MiB`;
}

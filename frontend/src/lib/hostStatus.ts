/**
 * Single source of truth for host display state (DESIGN.md P0-1/P0-2).
 *
 * The backend owns the STALE/OFFLINE thresholds
 * (backend/app/core/config.py: stale 90s, offline 600s; the status on
 * `Host.status` is computed there in services/hosts.py `compute_status`).
 * This module derives everything the UI shows from that one status plus the
 * telemetry timestamps, so Overview counts, the Fleet table, Needs Attention,
 * and the host detail can never disagree with each other: one function, one
 * threshold, no per-view copy of the logic.
 *
 * Metrics are live only while the host reports ONLINE with metrics attached.
 * Anything else renders as last-known, never as live.
 */

import type { Host, HostStatus } from "../api/types";
import { ageSeconds, formatAge, formatTimestamp } from "./format";

/** Must match backend/app/core/config.py `offline_threshold_seconds`. */
export const OFFLINE_THRESHOLD_SECONDS = 600;

export function effectiveHostStatus(host: Host): HostStatus {
  if (host.is_revoked || host.enrollment_status === "REVOKED") return "REVOKED";
  return host.status;
}

export interface HostDisplayState {
  /** Effective status: REVOKED always wins over the backend status. */
  status: HostStatus;
  /** True only for an ONLINE host with metrics attached. */
  metricsLive: boolean;
  /** Seconds since the latest metrics were recorded, or null. */
  metricsAge: number | null;
  /** The one next action for the Runtime panel and attention rows. */
  nextAction: string;
  /** Plain-words reason for the Agent status line. */
  statusReason: string;
  /** Plain-words reason for a Needs Attention row. */
  attentionReason: string;
  /** Per-host next action for a Needs Attention row. */
  attentionNextAction: string;
}

/** One honest heartbeat sentence for attention rows, or a never-recorded note. */
export function heartbeatLine(host: Host, now = Date.now()): string {
  if (!host.last_seen_at) return "No heartbeat recorded.";
  const age = ageSeconds(host.last_seen_at, now);
  if (age === null) return "Heartbeat time unavailable.";
  return `Last heartbeat ${formatAge(age)} (${formatTimestamp(host.last_seen_at)}).`;
}

export function describeHostState(host: Host, now = Date.now()): HostDisplayState {
  const status = effectiveHostStatus(host);
  const lm = host.latest_metrics;
  const metricsAge = lm ? ageSeconds(lm.recorded_at, now) : null;
  const metricsLive = status === "ONLINE" && lm !== null && lm !== undefined;

  const seenAge = ageSeconds(host.last_seen_at, now);
  const teleAge = ageSeconds(host.last_telemetry_at, now);
  const lastSeen = host.last_seen_at ? formatTimestamp(host.last_seen_at) : "never";
  const lastTele = host.last_telemetry_at ? formatTimestamp(host.last_telemetry_at) : "never";

  let nextAction: string;
  let statusReason: string;
  let attentionReason: string;
  let attentionNextAction: string;

  if (status === "REVOKED") {
    nextAction = "Re-enroll required";
    statusReason = "Credential revoked: re-enroll required";
    attentionReason = "Credential revoked: the old credential is permanently refused.";
    attentionNextAction = "Re-enroll the host";
  } else if (status === "OFFLINE") {
    // A local (PRIVATE) host that stops reporting is usually a stopped VM;
    // a cloud host that stops reporting is an agent problem. Both wordings
    // come from the API facts (environment + last heartbeat), not a guess.
    const localVm = host.environment === "PRIVATE";
    nextAction = localVm
      ? "Start the VM if stopped, then check heartbeat"
      : "Check agent service";
    statusReason = "Not reporting";
    attentionReason =
      seenAge !== null
        ? `No heartbeat for ${formatAge(seenAge)} (last ${lastSeen})`
        : "No heartbeat recorded yet";
    attentionNextAction = nextAction;
  } else if (status === "STALE") {
    nextAction = "Check agent";
    statusReason = "Late: telemetry may be outdated";
    attentionReason =
      teleAge !== null
        ? `Reporting gap: telemetry is ${formatAge(teleAge)} old (last ${lastTele})`
        : "Reporting gap: telemetry is old";
    attentionNextAction = "Check agent";
  } else {
    nextAction = "Normal";
    statusReason = "Reporting";
    attentionReason = "";
    attentionNextAction = "";
  }

  return {
    status,
    metricsLive,
    metricsAge,
    nextAction,
    statusReason,
    attentionReason,
    attentionNextAction,
  };
}

/** "Last known · 46h 0m ago · 2026-11-30 08:44:04 UTC (15:44:04 WIB)" */
export function lastKnownLabel(host: Host, now = Date.now()): string | null {
  const lm = host.latest_metrics;
  if (!lm) return null;
  const age = ageSeconds(lm.recorded_at, now);
  const ageText = age !== null ? formatAge(age) : "age unknown";
  return `Last known · ${ageText} · ${formatTimestamp(lm.recorded_at)}`;
}

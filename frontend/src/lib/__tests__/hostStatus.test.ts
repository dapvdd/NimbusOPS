import { describe, expect, it } from "vitest";
import type { Host } from "../../api/types";
import { describeHostState, heartbeatLine, lastKnownLabel } from "../hostStatus";

const NOW = Date.parse("2026-12-02T07:00:00Z");

function host(over: Partial<Host> = {}): Host {
  return {
    id: "h-1",
    hostname: "nimbusops",
    status: "OFFLINE",
    agent_version: "0.1.0",
    platform: "Linux",
    platform_release: "6.8.0",
    cpu_cores: 2,
    total_memory_bytes: 4294967296,
    boot_time: null,
    enrolled_at: "2026-11-25T00:00:00Z",
    last_seen_at: "2026-11-30T08:44:04Z",
    last_telemetry_at: "2026-11-30T08:44:04Z",
    latest_metrics: {
      recorded_at: "2026-11-30T08:44:04Z",
      cpu_percent: 0,
      memory_used_bytes: 100,
      memory_total_bytes: 1000,
      memory_used_percent: 10,
      disk_used_bytes: 100,
      disk_total_bytes: 1000,
      disk_used_percent: 10,
    },
    is_revoked: false,
    enrollment_status: "ENROLLED",
    docker_enabled: false,
    environment: "PUBLIC-CLOUD",
    agent_mode: "telemetry-only",
    ...over,
  };
}

describe("describeHostState (one function, one threshold)", () => {
  it("marks an offline host's metrics as not live and never says Normal", () => {
    const state = describeHostState(host(), NOW);
    expect(state.status).toBe("OFFLINE");
    expect(state.metricsLive).toBe(false);
    expect(state.nextAction).toBe("Check agent service");
    expect(state.nextAction).not.toBe("Normal");
    expect(state.statusReason).toBe("Not reporting");
    expect(state.attentionReason).toContain("No heartbeat for");
    expect(state.attentionReason).toContain("2026-11-30 08:44:04 UTC");
  });

  it("gives a local VM the start-the-VM next action", () => {
    const state = describeHostState(host({ environment: "PRIVATE" }), NOW);
    expect(state.nextAction).toBe("Start the VM if stopped, then check heartbeat");
  });

  it("keeps an online host live with a Normal next action", () => {
    const state = describeHostState(
      host({ status: "ONLINE", last_seen_at: "2026-12-02T06:59:00Z" }),
      NOW,
    );
    expect(state.status).toBe("ONLINE");
    expect(state.metricsLive).toBe(true);
    expect(state.nextAction).toBe("Normal");
    expect(state.statusReason).toBe("Reporting");
  });

  it("marks a stale host's metrics as not live", () => {
    const state = describeHostState(host({ status: "STALE" }), NOW);
    expect(state.metricsLive).toBe(false);
    expect(state.nextAction).toBe("Check agent");
    expect(state.attentionReason).toContain("Reporting gap");
  });

  it("lets revocation win and demands re-enrollment", () => {
    const state = describeHostState(
      host({ status: "ONLINE", is_revoked: true, enrollment_status: "REVOKED" }),
      NOW,
    );
    expect(state.status).toBe("REVOKED");
    expect(state.metricsLive).toBe(false);
    expect(state.nextAction).toBe("Re-enroll required");
  });

  it("builds the last-known label with age and UTC+WIB timestamp", () => {
    expect(lastKnownLabel(host(), NOW)).toBe(
      "Last known · 46h 15m ago · 2026-11-30 08:44:04 UTC (15:44:04 WIB)",
    );
    expect(lastKnownLabel(host({ latest_metrics: null }), NOW)).toBeNull();
  });

  it("builds a heartbeat line with age and UTC+WIB timestamp", () => {
    expect(heartbeatLine(host(), NOW)).toBe(
      "Last heartbeat 46h 15m ago (2026-11-30 08:44:04 UTC (15:44:04 WIB)).",
    );
    expect(heartbeatLine(host({ last_seen_at: null }), NOW)).toBe("No heartbeat recorded.");
  });
});

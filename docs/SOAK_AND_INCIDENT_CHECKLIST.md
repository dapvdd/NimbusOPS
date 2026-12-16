# Soak, Ubuntu amd64 acceptance, and incident-closure checklist

Status: **NOT DONE.** These are the remaining release gates behind the
overall **NOT GO** verdict. This document is the runbook/checklist for
closing them with evidence; nothing here claims the gates have passed.
Record evidence (dates, hosts, commands, outputs, artifact hashes) in the
release record when each item is executed — do not tick boxes from memory.

## Gate A — Multi-host soak (≥60 minutes)

Prerequisites: control plane on the hardened Docker/compose deployment (or
systemd examples after Gate C validation), TLS reverse proxy, at least two
real agent hosts (one executor with Docker, one telemetry-only), bootstrap
enrollment, `docker_enabled` only where intended.

Run for ≥60 continuous minutes and record:

- [ ] Start/end timestamps, hostnames, agent version (`1.0.0rc2`), bundle
      SHA-256, control-plane build (`/health` version/build).
- [ ] Heartbeat/telemetry continuity per host (no unexplained STALE/OFFLINE
      flapping; note every transition with cause).
- [ ] At least one DEPLOY + START/STOP/RESTART/REMOVE cycle per template
      (ports 18080–18084) on the executor host; operation IDs and outcomes,
      including any `degraded=true` results and their explanation.
- [ ] Inventory snapshots stay managed-only and completeness flags behave
      (`incomplete`/`truncated`/`managed_only`/`total_containers`).
- [ ] Control-plane restart mid-soak: agents reconnect, no duplicate
      operations, claim fencing holds, sessions behave (idle expiry).
- [ ] Agent restart + host reboot (executor host): identity reused, no
      re-enrollment, containers reconciled honestly (UNKNOWN where
      unproven, never fabricated success).
- [ ] Resource usage: API container CPU/memory vs limits, DB size growth,
      log rotation observed.
- [ ] Backup taken during soak with `scripts/backup_sqlite.py`, restored
      into a scratch instance, integrity ok, hosts/operations present.
- [ ] Negative checks: revoked agent cannot heartbeat; VIEWER cannot
      mutate; unauthenticated read returns 401; login/enrollment rate
      limits trigger.

Pass criteria: all boxes evidenced, zero unexplained data loss or
fabricated state, every anomaly filed as an incident (Gate D).

## Gate B — Ubuntu 24.04 amd64 acceptance

The agent bundle targets Ubuntu 24.04 amd64; acceptance needs a real host
(or VM) of that platform — arm64/macOS evidence does not substitute.

- [ ] Fresh Ubuntu 24.04 amd64 host; install via the verified bundle
      (SHA-256 pin checked) and via SSH provisioning, both recorded.
- [ ] Telemetry-only and executor modes each run ≥1 h; executor deploys all
      five templates on 18080–18084 with HTTP 200 probes.
- [ ] Plain-HTTP non-loopback server URL is rejected; HTTPS with CA bundle
      works; insecure opt-in warning appears only when explicitly set.
- [ ] systemd units from `deploy/examples/` installed with real
      substitutions, `systemd-analyze verify` clean, services survive
      reboot, sandbox properties spot-checked (`systemd-analyze security`).
- [ ] Docker absent/stopped on executor host: operations fail honestly
      (FAILED/UNKNOWN with error codes), heartbeat/telemetry continue.

## Gate C — systemd example validation

- [ ] `systemd-analyze verify` on each substituted unit (API, web,
      telemetry, executor) on a Linux host; record systemd version.
- [ ] Confirm every `@TOKEN@` substitution used is documented in
      `deploy/examples/README.md` and env names match
      `docs/ENV_REFERENCE.md`.
- [ ] Until then, docs must keep stating the examples are manually audited
      only, not validated on Linux.

## Gate D — Incident closure (owner checklist)

For every open incident/finding from the audit and soak:

- [ ] Incident ID, severity, affected hosts/versions, timeline.
- [ ] Root cause stated with evidence (logs, operation IDs, hashes) — not
      a guess.
- [ ] Fix commit + regression test referenced; test run output recorded.
- [ ] Re-test on the affected platform (Gate A/B evidence), not only unit
      tests.
- [ ] Owner sign-off with date; residual risk accepted explicitly or the
      gate stays open.
- [ ] Release verdict updated only when Gates A–D all have recorded
      evidence; until then it remains NOT GO.

# Candidate finalization implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Freeze one locally tested candidate and prepare an independently installed guest for separately authorized acceptance.

**Architecture:** Normalize backend timestamps at the shared frontend parsing boundary. Keep operation outcome, reported container state and historical HTTP probe independent; do not invent probe timestamps from inventory reporting times. Preserve the historical acceptance checkpoint.

**Tech Stack:** TypeScript, React, Vitest, Chromium, VirtualBox, Ubuntu Server 24.04 amd64.

**Spec:** Operator-approved design and execution scope in the 2026-11-23 conversation.

## Global constraints
- Baseline tested SHA: c8948098825aced60f07db9be69ce1b6ed5e2950.
- Local commits and clean VM preparation only; no privileged acceptance, push, merge or deploy.
- Preserve approved layout/colors, original false probe evidence, historical guest and unrelated work.
- Verdict stays BLOCKED until fresh-host acceptance and sign-off complete.

## Review focus
- Offsetless fractional timestamps must agree with Z and explicit positive/negative offsets in UTC and Asia/Jakarta.
- Missing/invalid dates retain honest fallback; future age remains clamped at zero.
- Failed/queued operations must not hide independently reported container or probe information.
- Inventory reported_at is not automatically the HTTP probe time.
- No probe result must not imply HTTP health; manual HTTP observations stay separate.

### Task 1: Preserve baseline
- [x] Inspect branch, HEAD, status, diff and historical evidence.
- [x] Validate JSON and whitespace; commit exactly the three existing acceptance documents.

### Task 2: Timestamp regression and patch
**Files:** frontend/src/lib/format.ts; frontend/src/lib/__tests__/format.test.ts
**Interface:** Existing formatUtcTime and ageSeconds signatures remain unchanged.
- [ ] Add equivalent offsetless/Z/+07:00/-05:00 cases, missing/invalid and future-age cases.
- [ ] Run with TZ=UTC and TZ=Asia/Jakarta; observe Jakarta failure before implementation.
- [ ] Normalize only offsetless backend date-time strings as UTC through a shared parser.
- [ ] Rerun both timezone suites.

### Task 3: Independent status wording
**Files:** frontend/src/views/Applications.tsx; frontend/src/views/__tests__/applications.test.tsx
**Interface:** Existing ManagedApp fields; no API/schema change.
- [ ] Add rendering regressions for true/false/null probe, no probe time and failed/queued operations with reported state.
- [ ] Observe failure; separate operation, container and last-probe labels, preserving layout and control authorization.
- [ ] Use a probe-specific timestamp only if supplied; otherwise say probe time unavailable, not reported_at.
- [ ] Remove current-readiness implication from successful deployment feedback.

### Task 4: Verify and freeze
- [ ] Run targeted regressions, frontend suite, tsc -b, production build and changed-view Chromium checks.
- [ ] Review scoped diff and record evidence/affected gates; commit locally and record full SHA.

### Task 5: Independent guest and authorization packet
**Files:** New candidate preparation ledger under docs/; current RC status (historical checkpoint remains in Git).
- [ ] Inspect available local install media, disk/memory and VirtualBox networking without changing historical VMs.
- [ ] Create only a new VM/disk from verified clean Ubuntu 24.04 amd64 media; record VM/disk UUIDs, console-verified host key, machine ID, hostname and IP if installation is possible.
- [ ] Resolve registry manifest digest (not Engine image ID); document immutable-image enforcement compatibility.
- [ ] Prepare proposed endpoints/ports, finite budget, private-CA/telemetry/executor profile, privileged operations, cleanup and clock-offset uncertainty measurement.
- [ ] Report completed work and specific blockers; do not run acceptance before separate authorization.

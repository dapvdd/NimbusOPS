# P0 Install Recovery Implementation Plan

**Goal:** Restore narrowly scoped TLS trust for Automatic Setup and make lost installer results recoverable without replay.

**Architecture:** Keep explicit CA validation. For future admits, use a root-owned result bound to job, machine, target policy and ownership generation, read under the same remote lock. Keep legacy attempts without authoritative exit evidence held.

## Constraints and review focus

- No TLS bypass, token logging, DB edits, duplicate execution, or changes to historical resources.
- A busy lock, missing result, wrong generation or consumed token must not grant release. Job outcome and transport outcome remain distinct.

## Tasks

- [ ] Prove a namespaced explicit CA is used by both the installer and its companion helper, without touching the historical path. Exercise the generated archive adapter in a temporary workspace.
- [ ] Preserve and reproduce post-admission transport loss. Verify the admitted job is never dispatched twice and remains held without authoritative result evidence.
- [ ] Design durable remote results for future installs: create-once admission under instance lock, independent result channel, atomic terminal record, reconnect read-only, no raw output/secrets. Test disconnect, lost acknowledgment, repeated reads, crash, and mismatched binding before product activation.
- [ ] Keep the eligibility projection and write-side generation fence consistent. Verify ADMIN access, audit, token/host fencing and idempotence with the provisioning test suite.
- [ ] For the legacy job, only proceed via a separately scoped product action with independently verified evidence; do not retrofit a fake terminal record. Update the pinned helper explicitly before attempting a changed wrapper.
- [ ] Verify live enrollment, telemetry, Docker authorization, deployment, browser HTTP 200, Stop/Start and user trial; leave dashboard and forwards intact.

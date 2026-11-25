# P0 administrative cancellation and activation

The requested disposition is administrative cancellation, not an inferred exit or an override of reconciliation. The proof-of-exit route remains unchanged. A pasted transcript alone cannot authorize release.

## A — Legacy job

- [ ] Add ADMIN approval and completion on the exact job. Approval fences the worker and enrollment writer, revokes the unconsumed job token, and keeps ownership held. Completion requires fresh, server-side SSH verification from the exact target and repeats the database checks under the same fences. No arbitrary receipt or command accepted from the browser.
- [ ] Require a root-owned, scoped cleanup receipt tied to job, target and generation; obtain it under the demo lock. Retire the old helper launch pin before proof can be accepted. Fail on unexpected unit, identity, process, ownership or resource. Preserve partial data by root-only quarantine where attribution is verified; do not delete unidentified resources.
- [ ] Test authorization, no exit proof, token revocation, held ownership on failure, idempotence, stale proof and replacement ownership. Record administrative cancellation in the job and append-only history.

## B — Explicit CA and persistent results

- [ ] Prepare one reviewed privileged bundle for the exact VM: verified partial cleanup, scoped helper replacement, launcher/result reader pins and CA preflight. No global privilege change; preserve historical agent and unrelated Docker resources.
- [ ] Test generated scripts, pin mismatch, HTTPS with the packaged agent interpreter/client and persisted demo CA, and launcher loss before activation. Record script, runtime and archive hashes. No token on CA preflight.
- [ ] Activate the tested runtime and update the existing target policy in place. Complete the approved cancellation before issuing a new enrollment token. Verify Online plus fresh telemetry, separate Docker authorization, pinned Nginx deployment, Windows Chromium HTTP 200, Stop/Start, and leave the demo up.

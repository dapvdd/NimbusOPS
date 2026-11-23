# Pinned image / fresh-host RC execution ledger

Spec: operator request in current conversation; existing approved design unchanged.

## Constraints
- Local integration commits only; no privileged acceptance until consolidated approval.
- Do not touch historical Ubuntu_Server, DavidLab, Azure, production or historical state.
- Baseline evidence stays bound to c894809; timestamp/browser regressions at cbe96b8 are retained.
- Parallel task A owns backend/agent contract and tests; task B owns guest preparation;
  independent demo verification owns only the demo guide. Coordinator freezes/builds/reviews.
- Ruling: follow explicit operator request for A/B parallelism instead of inline-only
  execution-plan default; file ownership prevents shared edits.

## Checklist
- [x] Confirm clean integration branch at cbe96b8da71c0a9290a6b7816aa5c9bac73488da.
- [x] A: Verify platform digest, write RED→GREEN product-contract regressions and patch.
- [x] Review/commit patch, run backend/agent suites and relevant frontend gates on commit.
- [x] Rebuild immutable artifact, verify archive source bytes against frozen SHA and pin.
- [x] B: Finish existing clean install and verify guest identity from console.
- [x] B: Disable exposed bootstrap credential, detach media, prove strict key SSH.
- [x] B: Verify Windows/WSL/guest loopback private-CA transport and prepared profile.
- [x] Verify existing synthetic demo: 19/19 real Chromium checks, no worker/SSH/Docker.
- [ ] Fresh-context review, final evidence/status commit, frozen SHA/provenance update.
- [ ] Request consolidated acceptance approval; no privileged acceptance yet.

## Evidence / rulings
- VM/disk UUIDs match requested new resources. Installer still running; installer
  live-session identity is not installed guest identity and must not be substituted.
- Mirror HTTP HEAD timed out, but active download continued increasing; preserved
  running installer instead of restarting. Future target apt sources changed to
  official HTTPS mirror. Initial auxiliary apt-cache lookup failed due source-name
  mismatch after mirror change; no package/process replacement attempted.
- Dedicated short-lived localhost CA prepared outside Git; strict Python 3.13 TLS
  initially rejected missing AKI. Added standard certificate extensions, retained
  keys, regenerated certificates; strict Windows→WSL preflight now returns 200.
  This diagnostic is not backend/proxy acceptance.
- Demo evidence: external nimbusops-demo-verification-20261123 directory; guide
  docs/FULL_MVP_LOCAL_DEMO_2026-11-23.md. Harness stopped its servers afterward.
- Policy commit 5dbc027087662d23e4dd0e4c31541cf27f34beb7: coordinator reran 47
  contract tests, all passed. Agent reported RED 8 failures, then malformed-type
  RED 2 failures; broader 205 passed/1 skipped and integration 5 passed.
- Artifact/pins commit 915beb2: fullmvp3 SHA256
  4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e.
  Source/pin consistency 2 passed. Fresh review 82 passed, no Critical/Important.
- Initial full suite on policy-only commit exceeded 120-second harness timeout;
  superseded by unlimited-time final suite on artifact/pins commit. Frontend on
  policy commit: 241 passed, type/build exit 0; pin-related checks rerun after pins.
- Installed guest booted, console emitted its new SSH host key, but SSH service
  is not reachable (banner reset); no installed-console password access because
  bootstrap password was deliberately locked. Clean ISO rescue boot is used solely
  to finish SSH/operator preparation on this new disk, never to reinstall/restore.
- Final suite 630 passed/11 skipped; final pin-related frontend 23 passed and build
  exit 0. Foreground UTF-8 browser rerun 19/19 passed on 915beb2; earlier async Vite
  termination cause unproven. No product change or weakened assertions.
- Guest key login/locked password/empty credential drive/new state verified;
  Windows/WSL/guest CA-valid health and proxied artifact hash match. SSH package
  preparation performed from rescue only, no NimbusOPS privileged acceptance.

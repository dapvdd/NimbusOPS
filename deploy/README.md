# NimbusOps deploy

Release packaging and deployment patterns for the host agent and the
control plane. Nothing here deploys by itself: bundles are built,
hash-pinned, and installed only through the operator-confirmed flows.

## Agent release bundles

- `build_agent_release.py` — build a reproducible Ubuntu 24.04 amd64
  agent bundle from pinned wheels (download wheels first per the
  operator runbook). No credentials or checkout metadata enter the
  bundle; the printed SHA-256 pins the whole bundle.
- `rebuild_agent_release.py` — build a new immutable release reusing an
  existing archive's dependency bytes.
- `agent-install.sh` — installer inside the bundle; invoked only after
  the operator verifies the containing archive's SHA-256.
- `prepare-ca.py` — validate operator-provisioned public CA trust,
  optionally persist it for the service (root-controlled paths only;
  symlinks and group/world-writable paths are rejected).
- `releases/` — local build output area (`wheels/` and `*.tar.gz` are
  git-ignored). `dualmode1-provenance.json` records the source commit and
  digest of that published bundle.

Published bundles that the dashboard serves live in
`../frontend/public/releases/` and are **immutable**: any agent or
installer change requires a new release name and digest — never silently
overwrite a published release. Background:
[../docs/EMERGENCY_DEMO_RUNBOOK.md](../docs/EMERGENCY_DEMO_RUNBOOK.md),
[../docs/FULL_MVP_OPERATOR_RUNBOOK.md](../docs/FULL_MVP_OPERATOR_RUNBOOK.md).

## Examples

`examples/` contains inert, parameterized deployment patterns (Caddyfile,
backend env, bootstrap enroll wrapper, SSH targets, systemd units for
API/web/agent-telemetry/agent-executor). They are examples only — nothing
there is installed or enabled by NimbusOps. Start with
[examples/README.md](examples/README.md), replace every `@TOKEN@`, and
mind its invariants (secrets never in argv, one identity per host,
telemetry-only vs executor mode).

General deployment procedure: [../docs/RELEASE_RUNBOOK.md](../docs/RELEASE_RUNBOOK.md).

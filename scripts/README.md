# NimbusOps scripts

Operator and demo automation that lives outside the product code
(backend/frontend/agent). These scripts touch real hosts, tunnels, and
privilege boundaries — read the linked runbook and the script header
before running anything, and only against hosts you are authorized to
change.

## `onboarding/`

Helpers for bringing a target host into reach of the control plane:

- `install-target-ca.sh` — install a public CA PEM on a target at an
  explicit path (run once with sudo by the target operator; does not
  change system trust or sudo policy). Regression test:
  `test-install-target-ca.sh`.
- `add-ssh-profile.ps1` — register an SSH identity profile for
  provisioning (Windows/PowerShell).
- `reverse-origin.ps1` — manage the reverse SSH origin forward
  (`status`/`start`/`stop`). Test: `test-reverse-origin.ps1`.

Product-side flow: [../docs/SELF_SERVICE_ADD_SERVER.md](../docs/SELF_SERVICE_ADD_SERVER.md)
and [../docs/OPERATOR_PROVISIONING.md](../docs/OPERATOR_PROVISIONING.md).

## `p0/`

P0 demo rehearsal and the always-on operator harness:

- `README.md` — the administrative preparation file (`admin-prepare.sh`):
  verify its SHA-256, then run; success ends with
  `READY_FOR_P0_REHEARSAL`. Includes independent revoke/teardown commands.
- `TUNNELS.md` + `tunnels.ps1` — Windows SSH tunnel management.
  **Draft: use `status` only** (see the warning at the top of TUNNELS.md).
- `always_on/` — supervisor, tunnel watchdog, PKI/cert lifecycle, backup,
  drift and acceptance checks for the always-on demo host, with tests in
  `always_on/tests/`.
- `validate_admin.py` — read-only contract regression checks for the P0
  admin preparation (never runs preparation or teardown).
- `inspect-legacy-install.sh`, `complete-legacy-and-prepare-durable.sh`,
  `test-transition-ca.sh`, `test-transition-lock.sh` — rehearsal-scoped
  inspection/transition helpers; several are root-only and meant for a
  disposable environment or an explicitly approved rehearsal.

Runbooks: [../docs/P0_LIVE_REHEARSAL_RUNBOOK.md](../docs/P0_LIVE_REHEARSAL_RUNBOOK.md),
[../docs/EMERGENCY_DEMO_RUNBOOK.md](../docs/EMERGENCY_DEMO_RUNBOOK.md).

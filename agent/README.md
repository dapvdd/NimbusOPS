# NimbusOps agent

Host-side agent for NimbusOps: heartbeat, telemetry, Docker inventory, and
approved DEPLOY/START/STOP/RESTART operations.

Install from this directory:

```bash
python3 -m pip install .
```

Run with either entrypoint (identical code path):

```bash
python3 -m nimbusops_agent --help
nimbusops-agent --help
```

Enrollment uses exactly one credential: an operator-issued single-use bootstrap
token (preferred, `--bootstrap-token-file` or
`NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN`), or the legacy shared token
(`NIMBUSOPS_AGENT_ENROLLMENT_TOKEN`) when the server runs
`NIMBUSOPS_ENROLLMENT_MODE=legacy`.

## Layout

| Path | Contents |
| --- | --- |
| `nimbusops_agent/main.py`, `__main__.py` | Entrypoint and main loop |
| `nimbusops_agent/client.py` | Control-server API client (enroll, heartbeat, telemetry, command poll/result) |
| `nimbusops_agent/telemetry.py` | CPU/RAM/disk collection via psutil |
| `nimbusops_agent/docker_exec.py` | Constrained, label-scoped Docker CLI execution for approved operations |
| `nimbusops_agent/worker.py` | Command polling worker with bounded retries and outcome submission |
| `nimbusops_agent/config.py`, `tls.py` | Configuration and control-plane TLS trust |
| `tests/` | Agent test suite (run from repo root: `python -m pytest`) |
| `nimbusops-agent.service.example` | systemd unit template — review paths/user before any real install |

The agent initiates all communication outbound; it opens no inbound
listener and never exposes the Docker socket. Monitoring keeps running
even when Docker is unavailable on the host.

## See also

- Local setup: [../docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md) (section 3)
- Enrollment and trust model: [../docs/SECURITY.md](../docs/SECURITY.md),
  [../docs/OPERATOR_PROVISIONING.md](../docs/OPERATOR_PROVISIONING.md)
- Release bundles and installer: [../deploy/README.md](../deploy/README.md)
- Repository overview: [../README.md](../README.md)

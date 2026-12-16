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

## Security notes (audit fixes)

- Plain HTTP to a non-loopback server is rejected at startup; loopback
  HTTP stays available for the local stack. Dev-only opt-in:
  `NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP=true` (loud warning; credentials
  are exposed on the network path). A CA bundle combined with `http://`
  is always rejected instead of being silently ignored.
- Enrollment/bootstrap tokens are accepted only via environment or token
  file, never argv.
- Docker inventory reports managed containers only
  (`nimbusops.managed=true`), is count/byte bounded, and reports
  `incomplete=true` instead of a clean success when rows are malformed
  or truncated.
- Containers run with `--cap-drop=ALL` (minimal caps re-added for the
  approved images), `no-new-privileges`, bounded logs, cpu/mem/pids
  ceilings, loopback-only publish, and explicit `linux/amd64` platform.
  Egress is not restricted (default bridge); see the `docker_exec`
  module docstring for the reasoning.
- A container that runs but does not answer HTTP 200 after the probe
  deadline is reported `SUCCEEDED` with `result.degraded=true` and
  `http_ok=false`. `app_url` is loopback-scoped (`app_url_scope`,
  `host_port`); the backend decides any public URL.
- Heartbeat/telemetry run independently of command execution, so a long
  image pull does not block monitoring. A stale `docker_enabled`
  heartbeat verdict fails closed.

## See also

- Local setup: [../docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md) (section 3)
- Enrollment and trust model: [../docs/SECURITY.md](../docs/SECURITY.md),
  [../docs/OPERATOR_PROVISIONING.md](../docs/OPERATOR_PROVISIONING.md)
- Release bundles and installer: [../deploy/README.md](../deploy/README.md)
- Repository overview: [../README.md](../README.md)

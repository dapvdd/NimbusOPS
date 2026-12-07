"""Agent-side Docker execution: constrained, label-scoped, evidence-first.

Safety model (brief §6):
- Docker is OPTIONAL: every public method returns a typed outcome; the
  telemetry loop is unaffected when Docker is unavailable.
- Only the docker CLI is invoked, as fixed argv lists (no shell, no string
  interpolation into a shell). No docker SDK dependency.
- Only NimbusOps-managed resources are touched: container names MUST start
  with the "nimbusops-" prefix, and containers are created with labels
  nimbusops.managed=true and nimbusops.deployment=<id>.
- No privileged mode, no host mounts, no prune, no volume/network removal,
  no arbitrary image (template must be approved upstream; the agent
  double-checks the image allowlist too).
- Never reports SUCCEEDED without verification evidence: after run/start,
  `docker ps` must show the container up; an HTTP probe on the mapped port
  adds availability evidence. Unverifiable/timeout -> UNKNOWN.
"""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Callable
from typing import Any

import httpx

logger = logging.getLogger("nimbusops.agent.docker")

MANAGED_PREFIX = "nimbusops-"
LABEL_MANAGED = "nimbusops.managed=true"
LABEL_DEPLOYMENT = "nimbusops.deployment"

# Same product contract as the backend catalog: the approved linux/amd64
# platform manifest. Exact matching rejects tags, other digests and aliases.
APPROVED_IMAGES = {
    "nginx-demo": "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8",
    "traefik-whoami": "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55",
    "caddy-web": "caddy@sha256:fc9cbc100585871d18d4e451cca7021785c90a7006087427ae5ceb3e4efe6424",
    "apache-httpd": "httpd@sha256:5ddc13143f251758eb7277bdb5ec5afee3a67c5a226861ec4f12b6bcf5e62b8f",
    "http-echo": "ealen/echo-server@sha256:491b3159ed7c1cfbc23b230398f5d866f19521c83f992ca124f939438c495aa9",
}

# Deployment safety ceilings (fixed argv; never operator-tunable via payload).
CPU_LIMIT = "0.25"
MEMORY_LIMIT = "128m"
MEMORY_SWAP_LIMIT = "128m"
PIDS_LIMIT = "64"
PUBLISH_HOST = "127.0.0.1"

DEFAULT_TIMEOUT = 120.0


class DockerUnavailable(RuntimeError):
    """Docker CLI/daemon not usable; monitoring continues without Docker."""


class ManagedResourceError(RuntimeError):
    """Attempt to touch a resource outside the NimbusOps-managed scope."""


class VerifyFailed(RuntimeError):
    """Outcome could not be verified (container not up / probe failed)."""


def parse_container_state(ps_line: str) -> str | None:
    """Map `docker ps --format {{.Status}}` text to a state word."""
    line = (ps_line or "").strip()
    if not line:
        return None
    lowered = line.lower()
    # RC2 F06: "Up 3 hours (Paused)" starts with "up" but is NOT running.
    if "paused" in lowered:
        return "PAUSED"
    if lowered.startswith("up"):
        return "RUNNING"
    if lowered.startswith("created"):
        return "CREATED"
    if lowered.startswith("exited"):
        return "EXITED"
    if lowered.startswith("dead"):
        return "DEAD"
    return "UNKNOWN"


class DockerExecutor:
    """Executes approved deployment operations against the local Docker Engine.

    `runner` is injectable for tests: callable(argv: list[str], timeout: float)
    -> (returncode, stdout, stderr). In production it is subprocess.run-based.
    """

    def __init__(
        self,
        runner: Callable[[list[str], float], tuple[int, str, str]] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self._runner = runner or self._subprocess_runner
        self._timeout = timeout
        self._available: bool | None = None

    # ------------------------------------------------------------- plumbing

    @staticmethod
    def _subprocess_runner(argv: list[str], timeout: float) -> tuple[int, str, str]:
        try:
            proc = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,
                check=False,
            )
        except FileNotFoundError as exc:
            return 127, "", f"docker CLI not found: {exc}"
        return proc.returncode, proc.stdout, proc.stderr

    def _run(
        self, argv: list[str], timeout: float | None = None
    ) -> tuple[int, str, str]:
        try:
            return self._runner(argv, timeout if timeout is not None else self._timeout)
        except FileNotFoundError as exc:
            return 127, "", f"docker CLI not found: {exc}"

    def ensure_available(self) -> None:
        """Probe Docker CLI+daemon once per executor; raise DockerUnavailable."""
        if self._available:
            return
        code, out, err = self._run(
            ["docker", "version", "--format", "{{.Server.Version}}"], timeout=10.0
        )
        if code != 0:
            raise DockerUnavailable(
                f"docker version failed: code={code} {err.strip()[:200]}"
            )
        if not out.strip():
            raise DockerUnavailable("docker version returned no server version")
        self._available = True

    # ------------------------------------------------------------- ops

    def execute(self, command: dict[str, Any]) -> dict[str, Any]:
        """Dispatch one approved operation. Returns a result dict:
        {status: SUCCEEDED|FAILED|UNKNOWN, result?, error_code?, error_message?}
        """
        op_type = command.get("op_type")
        deployment_id = str(command.get("deployment_id", ""))
        template = command.get("template") or {}
        try:
            if op_type == "DEPLOY":
                return self._deploy(template, deployment_id)
            if op_type == "START":
                return self._start(
                    template.get("container_name", ""),
                    deployment_id,
                    template.get("host_port"),
                )
            if op_type == "STOP":
                return self._stop(template.get("container_name", ""), deployment_id)
            if op_type == "RESTART":
                return self._restart(
                    template.get("container_name", ""),
                    deployment_id,
                    template.get("host_port"),
                )
            if op_type == "REMOVE":
                return self._remove(template.get("container_name", ""), deployment_id)
            if op_type == "INVENTORY":
                return self._inventory()
            raise ManagedResourceError(f"op_type {op_type!r} is not approved")
        except DockerUnavailable as exc:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_UNAVAILABLE",
                "error_message": str(exc)[:512],
            }
        except ManagedResourceError as exc:
            return {
                "status": "FAILED",
                "error_code": "UNAPPROVED_OPERATION",
                "error_message": str(exc)[:512],
            }
        except VerifyFailed as exc:
            # RC2 F06: inspection/verification could not establish the truth.
            # This is UNKNOWN, never a fabricated success or stopped state.
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": str(exc)[:512],
            }
        except TimeoutError as exc:
            return {
                "status": "UNKNOWN",
                "error_code": "TIMEOUT",
                "error_message": str(exc)[:512] or "docker command timed out",
            }
        except Exception as exc:  # noqa: BLE001 - executor boundary must return UNKNOWN
            return {
                "status": "UNKNOWN",
                "error_code": "UNKNOWN",
                "error_message": f"{type(exc).__name__}: {exc}"[:512],
            }

    # ---------------------------------------------------------- ownership

    def _inspect_labels(self, name: str) -> dict[str, str] | None:
        """Read a container's labels.

        Returns the label map when the container exists, ``None`` when it is
        absent. Any other inspection failure raises :class:`VerifyFailed` so
        callers fail closed instead of guessing ownership.
        """
        code, out, err = self._run(
            ["docker", "inspect", "--format", "{{json .Config.Labels}}", name]
        )
        if code != 0:
            lowered = (err or "").lower()
            if (
                "no such object" in lowered
                or "no such container" in lowered
                or "not found" in lowered
            ):
                return None
            raise VerifyFailed(
                f"container inspection failed for {name!r} (exit={code})"
            )
        raw = (out or "").strip()
        if not raw or raw == "null":
            return {}
        try:
            labels = json.loads(raw)
        except ValueError as exc:
            raise VerifyFailed(
                f"container inspection returned unparseable metadata for {name!r}"
            ) from exc
        if not isinstance(labels, dict):
            raise VerifyFailed(
                f"container inspection returned unexpected metadata for {name!r}"
            )
        return {str(k): str(v) for k, v in labels.items()}

    def _assert_owned(self, name: str, deployment_id: str) -> None:
        """Fail closed unless the container is provably ours for this deployment.

        The deployment id is unique per (host, template), so a matching
        deployment label also proves the expected host identity.
        """
        labels = self._inspect_labels(name)
        if labels is None:
            raise ManagedResourceError(
                f"container {name!r} does not exist on this host"
            )
        if labels.get("nimbusops.managed") != "true":
            raise ManagedResourceError(
                f"container {name!r} is not managed by NimbusOps"
            )
        if labels.get("nimbusops.deployment") != deployment_id:
            raise ManagedResourceError(
                f"container {name!r} belongs to a different deployment (ownership mismatch)"
            )

    # ------------------------------------------------------------ deploy

    def _deploy(self, template: dict[str, Any], deployment_id: str) -> dict[str, Any]:
        key = template.get("key", "")
        image = template.get("image", "")
        name = template.get("container_name", "")
        if not isinstance(key, str) or APPROVED_IMAGES.get(key) != image:
            raise ManagedResourceError(
                f"template {key!r} / image {image!r} not approved"
            )
        if not name.startswith(MANAGED_PREFIX):
            raise ManagedResourceError(
                f"container name {name!r} outside managed prefix"
            )

        # Validation first: unapproved scope never touches Docker at all.
        self.ensure_available()
        host_port = int(template.get("host_port", 18080))

        # RC2 F05: a name collision must never be resolved by mutating a
        # container we cannot prove we own.
        existing = self._inspect_labels(name)
        if existing is not None:
            if (
                existing.get("nimbusops.managed") != "true"
                or existing.get("nimbusops.deployment") != deployment_id
            ):
                raise ManagedResourceError(
                    f"container name {name!r} is already used by a resource not owned "
                    "by this deployment"
                )
            return {
                "status": "FAILED",
                "error_code": "CONTAINER_EXISTS",
                "error_message": (
                    f"owned container {name!r} already exists; recreation is not an "
                    "approved operation (use START/STOP/RESTART)"
                ),
            }

        # 1. Pull the exact approved platform manifest (bounded output).
        code, _, err = self._run(["docker", "pull", image])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"pull failed: {err.strip()[:300]}",
            }

        # 2. Run: detached, deterministic name, labels, hard resource ceilings,
        #    loopback-only publish, NO privileged, NO host network, NO mounts.
        #    All values are fixed here — never interpolated from the payload
        #    beyond the validated numeric port/name/deployment id.
        run_argv = [
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "--label",
            LABEL_MANAGED,
            "--label",
            f"{LABEL_DEPLOYMENT}={deployment_id}",
            "--restart",
            "no",
            f"--cpus={CPU_LIMIT}",
            f"--memory={MEMORY_LIMIT}",
            f"--memory-swap={MEMORY_SWAP_LIMIT}",
            f"--pids-limit={PIDS_LIMIT}",
            "-p",
            f"{PUBLISH_HOST}:{host_port}:{int(template.get('container_port', 80))}",
            image,
        ]
        code, _, err = self._run(run_argv)
        if code != 0:
            msg = err.strip()[:300]
            if "port is already allocated" in msg or "address already in use" in msg:
                return {
                    "status": "FAILED",
                    "error_code": "PORT_CONFLICT",
                    "error_message": f"host port {host_port} unavailable: {msg}",
                }
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"run failed: {msg}",
            }

        # 3. Verify the container is actually running (evidence, not trust).
        return self._verify_running(name, deployment_id, host_port)

    def _verify_running(
        self, name: str, deployment_id: str, host_port: int | None
    ) -> dict[str, Any]:
        code, out, _ = self._run(
            ["docker", "ps", "--filter", f"name=^{name}$", "--format", "{{.Status}}"]
        )
        if code != 0:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"docker ps failed: code={code}",
            }
        state = parse_container_state(out)
        if state != "RUNNING":
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"container not running after deploy (state={state!r})",
            }
        status = self.probe_status(host_port) if host_port else None
        return {
            "status": "SUCCEEDED",
            "result": {
                "container_id": name,
                "container_state": state,
                "http_ok": status == 200 if host_port else None,
                "http_status": status,
                **({"app_url": f"http://localhost:{host_port}/"} if host_port else {}),
            },
        }

    # ------------------------------------------------------- start / stop

    def deploy(self, template: dict[str, Any], deployment_id: str) -> dict[str, Any]:
        """Public wrapper: run the approved DEPLOY operation."""
        return self._deploy(template, deployment_id)

    def start(
        self, name: str, deployment_id: str, host_port: int | None = None
    ) -> dict[str, Any]:
        """Public wrapper: start a managed container and verify."""
        return self._start(name, deployment_id, host_port)

    def stop(self, name: str, deployment_id: str) -> dict[str, Any]:
        """Public wrapper: stop a managed container and verify."""
        return self._stop(name, deployment_id)

    def remove(
        self, name: str, deployment_id: str
    ) -> dict[str, Any]:
        """Public wrapper: F2 REMOVE (undeploy) a managed container."""
        return self._remove(name, deployment_id)

    def _start(
        self, name: str, deployment_id: str, host_port: int | None = None
    ) -> dict[str, Any]:
        if not name.startswith(MANAGED_PREFIX):
            raise ManagedResourceError(
                f"container name {name!r} outside managed prefix"
            )
        self.ensure_available()
        self._assert_owned(name, deployment_id)
        code, _, err = self._run(["docker", "start", name])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"start failed: {err.strip()[:300]}",
            }
        return self._verify_running(name, deployment_id, host_port)

    def _stop(self, name: str, deployment_id: str) -> dict[str, Any]:
        if not name.startswith(MANAGED_PREFIX):
            raise ManagedResourceError(
                f"container name {name!r} outside managed prefix"
            )
        self.ensure_available()
        self._assert_owned(name, deployment_id)
        code, _, err = self._run(["docker", "stop", name])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"stop failed: {err.strip()[:300]}",
            }
        code, out, _ = self._run(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                f"name=^{name}$",
                "--format",
                "{{.Status}}",
            ]
        )
        # RC2 F06: an inspection failure or an absent row proves nothing. It
        # must not become SUCCEEDED/EXITED evidence.
        if code != 0:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"stop state unverified: docker ps failed (exit={code})",
            }
        state = parse_container_state(out)
        if state is None:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": "stop state unverified: docker ps returned no container row",
            }
        if state != "EXITED":
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"container did not confirm stopped (state={state!r})",
            }
        return {
            "status": "SUCCEEDED",
            "result": {"container_state": state, "http_ok": None},
        }

    def _remove(self, name: str, deployment_id: str) -> dict[str, Any]:
        """F2: undeploy a managed container (label-verified, fail-closed).

        Ownership is proven first via _assert_owned (nimbusops.managed=true +
        exact nimbusops.deployment id): a foreign or unmanaged container is
        FAILED UNAPPROVED_OPERATION and never touched. A running owned
        container is stopped before removal. An already-absent container is
        idempotent SUCCEEDED (already_absent=true). After rm, absence is
        verified — a still-present container is UNKNOWN VERIFY_FAILED, never
        a fabricated success.
        """
        if not name.startswith(MANAGED_PREFIX):
            raise ManagedResourceError(
                f"container name {name!r} outside managed prefix"
            )
        self.ensure_available()
        labels = self._inspect_labels(name)
        if labels is None:
            # Already gone: idempotent success, no Docker mutation.
            return {
                "status": "SUCCEEDED",
                "result": {"already_absent": True},
            }
        if (
            labels.get("nimbusops.managed") != "true"
            or labels.get("nimbusops.deployment") != deployment_id
        ):
            # Foreign or unmanaged resource: refuse, do not touch.
            raise ManagedResourceError(
                f"container {name!r} is not owned by this deployment"
            )

        # Running? Stop first (best effort before rm).
        code, out, _ = self._run(
            ["docker", "ps", "--filter", f"name=^{name}$", "--format", "{{.Status}}"]
        )
        if code == 0 and parse_container_state(out) == "RUNNING":
            code, _, err = self._run(["docker", "stop", name])
            if code != 0:
                return {
                    "status": "FAILED",
                    "error_code": "DOCKER_FAILURE",
                    "error_message": f"stop before remove failed: {err.strip()[:300]}",
                }

        code, _, err = self._run(["docker", "rm", name])
        if code != 0:
            msg = err.strip()[:300]
            if "no such object" in msg.lower() or "no such container" in msg.lower():
                # Raced away between inspect and rm: absence is the goal.
                return {
                    "status": "SUCCEEDED",
                    "result": {"already_absent": True},
                }
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"rm failed: {msg}",
            }

        # Verify actual absence (evidence, not trust).
        code, out, _ = self._run(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                f"name=^{name}$",
                "--format",
                "{{.Status}}",
            ]
        )
        if code != 0:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"remove state unverified: docker ps failed (exit={code})",
            }
        if parse_container_state(out) is not None:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": (
                    "container still present after docker rm "
                    f"(state={parse_container_state(out)!r})"
                ),
            }
        return {
            "status": "SUCCEEDED",
            "result": {"already_absent": False},
        }

    # ------------------------------------------------------------ probe

    def _restart(
        self, name: str, deployment_id: str, host_port: int | None = None
    ) -> dict[str, Any]:
        """Phase 5: restart a managed container and verify it comes back."""
        if not name.startswith(MANAGED_PREFIX):
            raise ManagedResourceError(
                f"container name {name!r} outside managed prefix"
            )
        self.ensure_available()
        self._assert_owned(name, deployment_id)
        code, _, err = self._run(["docker", "restart", name])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"restart failed: {err.strip()[:300]}",
            }
        return self._verify_running(name, deployment_id, host_port)

    def _inventory(self) -> dict[str, Any]:
        """Phase 5 (FR-03): read-only docker inventory snapshot.

        Fixed-argv `docker ps` with a JSON format; parse errors produce
        UNKNOWN-style typed failures, never a crash. Read-only: no mutation
        of any container.
        """
        import json as _json
        from datetime import datetime, timezone

        self.ensure_available()
        code, out, err = self._run(
            ["docker", "ps", "--all", "--format", "{{json .}}"], timeout=30.0
        )
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_UNAVAILABLE" if code == 127 else "DOCKER_FAILURE",
                "error_message": f"inventory ps failed: {err.strip()[:300]}",
            }
        containers: list[dict[str, Any]] = []
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = _json.loads(line)
            except ValueError:
                continue  # skip malformed rows; never fabricate
            labels_raw = row.get("Labels") or ""
            labels: dict[str, str] = {}
            for pair in labels_raw.split(","):
                if "=" in pair:
                    k, _, v = pair.partition("=")
                    labels[k.strip()] = v.strip()
            managed = labels.get("nimbusops.managed") == "true"
            containers.append(
                {
                    "id": str(row.get("ID", ""))[:64],
                    "names": str(row.get("Names", ""))[:255],
                    "image": str(row.get("Image", ""))[:255],
                    "state": str(row.get("State", ""))[:32],
                    "managed": managed,
                    "deployment_id": labels.get("nimbusops.deployment"),
                }
            )
        return {
            "status": "SUCCEEDED",
            "result": {
                "containers": containers,
                "observed_at": datetime.now(timezone.utc).isoformat(),
            },
        }

    def inventory(self) -> dict[str, Any]:
        """Public wrapper: read-only inventory snapshot."""
        return self._inventory()

    def probe_status(self, port: int, timeout: float = 5.0) -> int | None:
        """Exact HTTP status observed on the target's loopback port; None on error.

        F1: the probe talks to loopback only, so it must not inherit the
        host's proxy environment (``trust_env=False``): a dirty NO_PROXY such
        as ``localhost,[::1]`` makes httpx raise InvalidURL (which is NOT an
        httpx.HTTPError subclass) during client construction, turning a
        successful deploy into UNKNOWN. InvalidURL and any construction
        failure are probe failures (None), never escapes.
        """
        try:
            with httpx.Client(trust_env=False, timeout=timeout) as client:
                resp = client.get(f"http://127.0.0.1:{port}/")
                return int(resp.status_code)
        except httpx.HTTPError:
            return None
        except httpx.InvalidURL:
            return None

    def probe_http(self, port: int, timeout: float = 5.0) -> bool:
        """True only for an exact HTTP 200; False on any other status or error."""
        return self.probe_status(port, timeout) == 200

"""Agent-side Docker execution: constrained, label-scoped, evidence-first.

Safety model (brief §6):
- Docker is OPTIONAL: every public method returns a typed outcome; the
  telemetry loop is unaffected when Docker is unavailable.
- Only the docker CLI is invoked, as fixed argv lists (no shell, no string
  interpolation into a shell). No docker SDK dependency.
- Only NimbusOps-managed resources are touched: container names MUST match
  a strict ``nimbusops-`` pattern, deployment ids a strict pattern, and
  containers are created with labels nimbusops.managed=true and
  nimbusops.deployment=<id>. Ownership is proven by inspect, and every
  subsequent mutation/verification addresses the container by the ID that
  inspect returned (never by re-resolving the name, never by a name regex
  filter), closing the label-check -> action TOCTOU window.
- No privileged mode, no host mounts, no prune, no volume/network removal,
  no arbitrary image (template must be approved upstream; the agent
  double-checks the image allowlist too).
- Payload validation is strict and happens before any Docker call:
  container_name/deployment_id patterns, host_port an int (never bool) in
  1024..65535 (privileged host ports are refused), container_port an int
  in 1..65535 (inside the container namespace; the approved images listen
  on 80 and the host side is loopback-only on an unprivileged port).
- Never reports SUCCEEDED without verification evidence: after run/start,
  inspect must show the container running; an HTTP probe on the mapped
  port adds availability evidence. Container running but HTTP not 200
  after the probe deadline is SUCCEEDED with ``result.degraded=true`` and
  ``http_ok=false`` (the operation did run; the app is not healthy) --
  backend/UI must surface degraded, it is not a clean success.
  Unverifiable/timeout -> UNKNOWN.
- Inventory is managed-only by construction (label filter on docker ps,
  plus a defensive re-check per row), bounded in count/bytes, and honest:
  malformed or truncated rows yield UNKNOWN/INVENTORY_INCOMPLETE with
  ``result.incomplete=true`` and counts, never a clean SUCCEEDED.
- Container hardening: --cap-drop=ALL with only the minimal caps the
  approved images need to bind their in-container port and drop to their
  worker user (NET_BIND_SERVICE, SETUID, SETGID, CHOWN),
  --security-opt no-new-privileges, bounded json-file logs, cpu/mem/pids
  ceilings, loopback-only publish, explicit linux/amd64 platform.
  Egress: containers stay on the default bridge, so outbound egress is
  NOT restricted. ``--network none`` would break the published port, and
  an ``--internal`` network must be operator-created (creating networks is
  outside the agent's approved scope and port-publish behaviour on
  internal networks is daemon-dependent). The approved images are static
  demo servers with no egress need; operators who need egress denial
  should enforce it at the host firewall / a pre-created internal network
  in a future, separately approved change. This choice is deliberate and
  documented rather than silently claiming isolation we do not provide.
- app_url: the agent only knows the loopback publish. It returns
  ``host_port`` plus ``app_url_scope="loopback"`` / ``loopback_only=true``
  alongside the legacy ``app_url`` field (kept for compatibility); the
  backend -- not the agent -- decides any public URL.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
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
PLATFORM = "linux/amd64"

# Deployment safety ceilings (fixed argv; never operator-tunable via payload).
CPU_LIMIT = "0.25"
MEMORY_LIMIT = "128m"
MEMORY_SWAP_LIMIT = "128m"
PIDS_LIMIT = "64"
PUBLISH_HOST = "127.0.0.1"
LOG_MAX_SIZE = "10m"
LOG_MAX_FILE = "3"
# Minimal caps re-added after --cap-drop=ALL (see module docstring).
CAP_ADD = ("NET_BIND_SERVICE", "SETUID", "SETGID", "CHOWN")

DEFAULT_TIMEOUT = 120.0
# A pull must not monopolise the executor forever; heartbeat/telemetry run
# on their own thread (main.py), and the pull itself is bounded here.
PULL_TIMEOUT = 120.0
AVAILABILITY_TTL_SECONDS = 30.0

MAX_INVENTORY_CONTAINERS = 100
MAX_INVENTORY_BYTES = 262_144

_CONTAINER_NAME_RE = re.compile(r"^nimbusops-[a-z0-9][a-z0-9_.-]{0,126}$")
_DEPLOYMENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_CONTAINER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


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


def _validate_container_name(name: Any) -> str:
    if not isinstance(name, str) or not _CONTAINER_NAME_RE.match(name):
        raise ManagedResourceError(
            f"container name {name!r} is not a valid managed name "
            "(must match nimbusops-[a-z0-9][a-z0-9_.-]*)"
        )
    return name


def _validate_deployment_id(deployment_id: Any) -> str:
    if not isinstance(deployment_id, str) or not _DEPLOYMENT_ID_RE.match(deployment_id):
        raise ManagedResourceError(
            f"deployment_id {deployment_id!r} is missing or not a valid id"
        )
    return deployment_id


def _validate_port(value: Any, *, field: str, minimum: int) -> int:
    # bool is an int subclass: True must never become port 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ManagedResourceError(f"{field} must be an integer port, got {value!r}")
    if not (minimum <= value <= 65535):
        raise ManagedResourceError(
            f"{field} {value} out of range [{minimum}, 65535]"
            + (" (privileged host ports are refused)" if minimum == 1024 else "")
        )
    return value


def _validate_host_port(value: Any) -> int:
    return _validate_port(value, field="host_port", minimum=1024)


def _validate_container_port(value: Any) -> int:
    return _validate_port(value, field="container_port", minimum=1)


class DockerExecutor:
    """Executes approved deployment operations against the local Docker Engine.

    `runner` is injectable for tests: callable(argv: list[str], timeout: float)
    -> (returncode, stdout, stderr). In production it is subprocess.run-based.
    A runner may raise subprocess.TimeoutExpired; it is classified TIMEOUT.
    """

    def __init__(
        self,
        runner: Callable[[list[str], float], tuple[int, str, str]] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        probe_deadline_seconds: float | None = None,
        probe_interval_seconds: float = 1.0,
        availability_ttl_seconds: float = AVAILABILITY_TTL_SECONDS,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if isinstance(timeout, bool) or not (0 < float(timeout) <= 600):
            raise ValueError("timeout must be within (0, 600] seconds")
        self._runner = runner or self._subprocess_runner
        self._timeout = float(timeout)
        self._available: bool | None = None
        self._available_at: float | None = None
        self._availability_ttl = max(0.0, float(availability_ttl_seconds))
        self._monotonic = monotonic_fn
        # A freshly started container is "Up" before its process listens:
        # image entrypoints, slow hosts, and cross-arch emulation (approved
        # linux/amd64 images on an arm64 Mac via Colima) all widen that gap.
        # The HTTP probe therefore retries until this deadline instead of
        # reporting http_ok=false for an app that answers seconds later.
        if probe_deadline_seconds is None:
            try:
                probe_deadline_seconds = float(
                    os.environ.get("NIMBUSOPS_AGENT_PROBE_DEADLINE_SECONDS", "30")
                )
            except ValueError:
                logger.warning("invalid NIMBUSOPS_AGENT_PROBE_DEADLINE_SECONDS; using 30")
                probe_deadline_seconds = 30.0
        # Bounded: a probe deadline must not stall an operation unboundedly.
        self._probe_deadline_seconds = min(120.0, max(0.0, float(probe_deadline_seconds)))
        self._probe_interval_seconds = min(10.0, max(0.0, float(probe_interval_seconds)))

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
        # subprocess.TimeoutExpired propagates: execute() classifies it as
        # TIMEOUT/UNKNOWN. It must not be swallowed into a generic failure.
        return proc.returncode, proc.stdout, proc.stderr

    def _run(
        self, argv: list[str], timeout: float | None = None
    ) -> tuple[int, str, str]:
        try:
            code, out, err = self._runner(
                argv, timeout if timeout is not None else self._timeout
            )
        except FileNotFoundError as exc:
            self._invalidate_availability()
            return 127, "", f"docker CLI not found: {exc}"
        except subprocess.TimeoutExpired:
            # Normalise injected/production timeouts to TimeoutError so every
            # caller classifies them identically (TIMEOUT, never FAILED).
            raise TimeoutError(
                f"docker {' '.join(argv[1:2])} timed out"
            ) from None
        if code == 127 or "cannot connect to the docker daemon" in (err or "").lower():
            # Daemon went away after a successful probe: the cached
            # availability verdict is stale and must be re-probed next time.
            self._invalidate_availability()
        return code, out, err

    def _invalidate_availability(self) -> None:
        self._available = None
        self._available_at = None

    def ensure_available(self) -> None:
        """Probe Docker CLI+daemon, cached only for a short TTL.

        A cached success expires (daemon may die afterwards) and a failure
        is never cached as a permanent verdict: the next call re-probes, so
        DOCKER_UNAVAILABLE always reflects a fresh probe.
        """
        if (
            self._available
            and self._available_at is not None
            and (self._monotonic() - self._available_at) < self._availability_ttl
        ):
            return
        try:
            code, out, err = self._run(
                ["docker", "version", "--format", "{{.Server.Version}}"], timeout=10.0
            )
        except TimeoutError:
            # A timeout is UNKNOWN/TIMEOUT, not proof Docker is unavailable.
            self._invalidate_availability()
            raise
        if code != 0:
            self._invalidate_availability()
            raise DockerUnavailable(
                f"docker version failed: code={code} {err.strip()[:200]}"
            )
        if not out.strip():
            self._invalidate_availability()
            raise DockerUnavailable("docker version returned no server version")
        self._available = True
        self._available_at = self._monotonic()

    # ------------------------------------------------------------- ops

    def execute(self, command: dict[str, Any]) -> dict[str, Any]:
        """Dispatch one approved operation. Returns a result dict:
        {status: SUCCEEDED|FAILED|UNKNOWN, result?, error_code?, error_message?}
        """
        if not isinstance(command, dict):
            return {
                "status": "FAILED",
                "error_code": "UNAPPROVED_OPERATION",
                "error_message": "command must be an object",
            }
        op_type = command.get("op_type")
        template = command.get("template") or {}
        if not isinstance(template, dict):
            return {
                "status": "FAILED",
                "error_code": "UNAPPROVED_OPERATION",
                "error_message": "template must be an object",
            }
        try:
            if op_type == "INVENTORY":
                return self._inventory()
            # Every mutating op needs a strict deployment id before Docker.
            deployment_id = _validate_deployment_id(command.get("deployment_id"))
            if op_type == "DEPLOY":
                return self._deploy(template, deployment_id)
            if op_type in ("START", "STOP", "RESTART", "REMOVE"):
                name = _validate_container_name(template.get("container_name"))
                host_port = template.get("host_port")
                if host_port is not None:
                    host_port = _validate_host_port(host_port)
                if op_type == "START":
                    return self._start(name, deployment_id, host_port)
                if op_type == "STOP":
                    return self._stop(name, deployment_id)
                if op_type == "RESTART":
                    return self._restart(name, deployment_id, host_port)
                return self._remove(name, deployment_id)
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
        except (TimeoutError, subprocess.TimeoutExpired) as exc:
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

    def _inspect(self, target: str) -> dict[str, Any] | None:
        """Inspect one container by name or ID.

        Returns {id, labels, state, paused} when it exists (state may be
        None when the daemon output carries no state), ``None`` when absent.
        Any other failure raises VerifyFailed: fail closed, never guess.
        """
        code, out, err = self._run(
            [
                "docker", "inspect",
                "--format",
                "{{.Id}}\t{{json .Config.Labels}}\t{{.State.Status}}\t{{.State.Paused}}",
                target,
            ]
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
                f"container inspection failed for {target!r} (exit={code})"
            )
        raw = (out or "").strip()
        if not raw:
            raise VerifyFailed(f"container inspection returned no metadata for {target!r}")
        container_id: str = target
        state: str | None = None
        paused = False
        labels_raw = raw
        parts = raw.split("\t")
        if len(parts) >= 2:
            if _CONTAINER_ID_RE.match(parts[0].strip()):
                container_id = parts[0].strip()
            labels_raw = parts[1].strip()
            if len(parts) >= 3 and parts[2].strip():
                state = parts[2].strip().lower()
            if len(parts) >= 4:
                paused = parts[3].strip().lower() == "true"
        if labels_raw == "null":
            labels: dict[str, str] = {}
        else:
            try:
                parsed = json.loads(labels_raw)
            except ValueError as exc:
                raise VerifyFailed(
                    f"container inspection returned unparseable metadata for {target!r}"
                ) from exc
            if not isinstance(parsed, dict):
                raise VerifyFailed(
                    f"container inspection returned unexpected metadata for {target!r}"
                )
            labels = {str(k): str(v) for k, v in parsed.items()}
        if paused or state == "paused":
            state = "paused"
        return {"id": container_id, "labels": labels, "state": state, "paused": paused}

    def _inspect_labels(self, name: str) -> dict[str, str] | None:
        info = self._inspect(name)
        return None if info is None else info["labels"]

    @staticmethod
    def _check_owned(info: dict[str, Any], name: str, deployment_id: str) -> str:
        labels = info["labels"]
        if labels.get("nimbusops.managed") != "true":
            raise ManagedResourceError(
                f"container {name!r} is not managed by NimbusOps"
            )
        if labels.get("nimbusops.deployment") != deployment_id:
            raise ManagedResourceError(
                f"container {name!r} belongs to a different deployment (ownership mismatch)"
            )
        return str(info["id"])

    def _assert_owned(self, name: str, deployment_id: str) -> str:
        """Fail closed unless provably ours; return the container ID to act on."""
        info = self._inspect(name)
        if info is None:
            raise ManagedResourceError(
                f"container {name!r} does not exist on this host"
            )
        return self._check_owned(info, name, deployment_id)

    def _state_of(self, container_id: str) -> str | None:
        """State word (RUNNING/EXITED/PAUSED/...) via inspect-by-ID.

        Falls back to `docker ps --filter id=` (exact ID filter, never a
        name regex) only when inspect carries no state. Absent -> None;
        inspection failure -> VerifyFailed (UNKNOWN, never guessed).
        """
        info = self._inspect(container_id)
        if info is None:
            return None
        state = info.get("state")
        if state:
            return {
                "running": "RUNNING",
                "paused": "PAUSED",
                "created": "CREATED",
                "exited": "EXITED",
                "dead": "DEAD",
                "restarting": "UNKNOWN",
                "removing": "UNKNOWN",
            }.get(str(state), "UNKNOWN")
        code, out, _ = self._run(
            [
                "docker", "ps", "-a",
                "--filter", f"id={container_id}",
                "--filter", f"label={LABEL_MANAGED}",
                "--format", "{{.Status}}",
            ]
        )
        if code != 0:
            raise VerifyFailed(f"docker ps failed: code={code}")
        return parse_container_state(out)

    # ------------------------------------------------------------ deploy

    def _deploy(self, template: dict[str, Any], deployment_id: str) -> dict[str, Any]:
        deployment_id = _validate_deployment_id(deployment_id)
        key = template.get("key", "")
        image = template.get("image", "")
        name = _validate_container_name(template.get("container_name"))
        if not isinstance(key, str) or APPROVED_IMAGES.get(key) != image:
            raise ManagedResourceError(
                f"template {key!r} / image {image!r} not approved"
            )
        host_port = _validate_host_port(template.get("host_port", 18080))
        container_port = _validate_container_port(template.get("container_port", 80))

        # Validation first: unapproved scope never touches Docker at all.
        self.ensure_available()

        # RC2 F05: a name collision must never be resolved by mutating a
        # container we cannot prove we own.
        existing = self._inspect(name)
        if existing is not None:
            labels = existing["labels"]
            if (
                labels.get("nimbusops.managed") != "true"
                or labels.get("nimbusops.deployment") != deployment_id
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

        # 1. Pull the exact approved platform manifest (bounded time/output).
        code, _, err = self._run(
            ["docker", "pull", "--platform", PLATFORM, image],
            timeout=min(self._timeout, PULL_TIMEOUT),
        )
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"pull failed: {err.strip()[:300]}",
            }

        # 2. Run: detached, deterministic name, labels, hard resource
        #    ceilings, capability/log hardening, loopback-only publish,
        #    NO privileged, NO host network, NO mounts. All values fixed
        #    here -- never interpolated from the payload beyond the
        #    validated name/ports/deployment id.
        run_argv = [
            "docker",
            "run",
            "-d",
            "--platform", PLATFORM,
            "--name",
            name,
            "--label",
            LABEL_MANAGED,
            "--label",
            f"{LABEL_DEPLOYMENT}={deployment_id}",
            "--restart",
            "no",
            "--cap-drop=ALL",
            *[f"--cap-add={cap}" for cap in CAP_ADD],
            "--security-opt",
            "no-new-privileges",
            "--log-driver",
            "json-file",
            "--log-opt",
            f"max-size={LOG_MAX_SIZE}",
            "--log-opt",
            f"max-file={LOG_MAX_FILE}",
            f"--cpus={CPU_LIMIT}",
            f"--memory={MEMORY_LIMIT}",
            f"--memory-swap={MEMORY_SWAP_LIMIT}",
            f"--pids-limit={PIDS_LIMIT}",
            "-p",
            f"{PUBLISH_HOST}:{host_port}:{container_port}",
            image,
        ]
        code, out, err = self._run(run_argv)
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

        # 3. Verify by container ID (from `docker run` stdout; inspect by
        #    name only to recover the ID if stdout was empty).
        container_id = (out or "").strip().splitlines()[0].strip() if (out or "").strip() else ""
        if not _CONTAINER_ID_RE.match(container_id):
            info = self._inspect(name)
            if info is None:
                return {
                    "status": "UNKNOWN",
                    "error_code": "VERIFY_FAILED",
                    "error_message": "container absent immediately after docker run",
                }
            container_id = self._check_owned(info, name, deployment_id)
        return self._verify_running(container_id, host_port)

    def _verify_running(
        self, container_id: str, host_port: int | None
    ) -> dict[str, Any]:
        try:
            state = self._state_of(container_id)
        except VerifyFailed as exc:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": str(exc)[:512],
            }
        if state != "RUNNING":
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"container not running after operation (state={state!r})",
            }
        status = self._probe_until_ready(host_port) if host_port else None
        http_ok = (status == 200) if host_port else None
        # Honest degradation: container verified running, app not answering
        # 200 after the full probe deadline. SUCCEEDED + degraded=true --
        # never a clean success, never fabricated http_ok.
        degraded = bool(host_port) and http_ok is not True
        result: dict[str, Any] = {
            "container_id": container_id,
            "container_state": state,
            "http_ok": http_ok,
            "http_status": status,
            "degraded": degraded,
        }
        if degraded:
            result["degradation_reason"] = "http_probe_failed"
        if host_port:
            result.update(
                {
                    "host_port": host_port,
                    "published_host": PUBLISH_HOST,
                    "loopback_only": True,
                    "app_url_scope": "loopback",
                    # Legacy field kept for compatibility; it is a loopback
                    # URL on the agent host, NOT a public URL. The backend
                    # decides any public URL from host_port.
                    "app_url": f"http://localhost:{host_port}/",
                }
            )
        return {"status": "SUCCEEDED", "result": result}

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
        name = _validate_container_name(name)
        deployment_id = _validate_deployment_id(deployment_id)
        if host_port is not None:
            host_port = _validate_host_port(host_port)
        self.ensure_available()
        container_id = self._assert_owned(name, deployment_id)
        code, _, err = self._run(["docker", "start", container_id])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"start failed: {err.strip()[:300]}",
            }
        return self._verify_running(container_id, host_port)

    def _stop(self, name: str, deployment_id: str) -> dict[str, Any]:
        name = _validate_container_name(name)
        deployment_id = _validate_deployment_id(deployment_id)
        self.ensure_available()
        container_id = self._assert_owned(name, deployment_id)
        code, _, err = self._run(["docker", "stop", container_id])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"stop failed: {err.strip()[:300]}",
            }
        # RC2 F06: an inspection failure or an absent row proves nothing. It
        # must not become SUCCEEDED/EXITED evidence.
        try:
            state = self._state_of(container_id)
        except VerifyFailed as exc:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"stop state unverified: {exc}",
            }
        if state is None:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": "stop state unverified: container absent after stop",
            }
        if state != "EXITED":
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"container did not confirm stopped (state={state!r})",
            }
        return {
            "status": "SUCCEEDED",
            "result": {"container_id": container_id, "container_state": state, "http_ok": None, "degraded": False},
        }

    def _remove(self, name: str, deployment_id: str) -> dict[str, Any]:
        """F2: undeploy a managed container (label-verified, fail-closed).

        Ownership is proven first via inspect (nimbusops.managed=true +
        exact nimbusops.deployment id) and every mutation addresses the
        inspected container ID. A PAUSED container is unpaused, then
        stopped, then removed (docker rm refuses paused containers); a
        running container is stopped first. An already-absent container is
        idempotent SUCCEEDED (already_absent=true). After rm, absence is
        verified by inspect-by-ID -- still present is UNKNOWN
        VERIFY_FAILED, never a fabricated success.
        """
        name = _validate_container_name(name)
        deployment_id = _validate_deployment_id(deployment_id)
        self.ensure_available()
        info = self._inspect(name)
        if info is None:
            return {"status": "SUCCEEDED", "result": {"already_absent": True}}
        container_id = self._check_owned(info, name, deployment_id)

        state = info.get("state")
        state_word = (
            {"running": "RUNNING", "paused": "PAUSED", "created": "CREATED",
             "exited": "EXITED", "dead": "DEAD"}.get(str(state), "UNKNOWN")
            if state else None
        )
        if state_word is None:
            # Inspect carried no state: ask ps by exact ID filter.
            try:
                state_word = self._state_of(container_id)
            except VerifyFailed:
                state_word = None
            if state_word is None:
                return {"status": "SUCCEEDED", "result": {"already_absent": True}}

        if state_word == "PAUSED":
            code, _, err = self._run(["docker", "unpause", container_id])
            if code != 0:
                return {
                    "status": "FAILED",
                    "error_code": "DOCKER_FAILURE",
                    "error_message": f"unpause before remove failed: {err.strip()[:300]}",
                }
            state_word = "RUNNING"
        if state_word == "RUNNING":
            code, _, err = self._run(["docker", "stop", container_id])
            if code != 0:
                return {
                    "status": "FAILED",
                    "error_code": "DOCKER_FAILURE",
                    "error_message": f"stop before remove failed: {err.strip()[:300]}",
                }

        code, _, err = self._run(["docker", "rm", container_id])
        if code != 0:
            msg = err.strip()[:300]
            if "no such object" in msg.lower() or "no such container" in msg.lower():
                return {"status": "SUCCEEDED", "result": {"already_absent": True}}
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"rm failed: {msg}",
            }

        # Verify actual absence by ID (evidence, not trust).
        try:
            remaining = self._inspect(container_id)
        except VerifyFailed as exc:
            return {
                "status": "UNKNOWN",
                "error_code": "VERIFY_FAILED",
                "error_message": f"remove state unverified: {exc}",
            }
        if remaining is not None:
            # Inspect-by-ID found something: confirm via ps ID filter too,
            # so a stale label-only view cannot fabricate presence/absence.
            try:
                state_after = self._state_of(container_id)
            except VerifyFailed as exc:
                return {
                    "status": "UNKNOWN",
                    "error_code": "VERIFY_FAILED",
                    "error_message": f"remove state unverified: {exc}",
                }
            if state_after is not None:
                return {
                    "status": "UNKNOWN",
                    "error_code": "VERIFY_FAILED",
                    "error_message": (
                        "container still present after docker rm "
                        f"(state={state_after!r})"
                    ),
                }
        return {
            "status": "SUCCEEDED",
            "result": {"already_absent": False, "container_id": container_id},
        }

    def _restart(
        self, name: str, deployment_id: str, host_port: int | None = None
    ) -> dict[str, Any]:
        """Phase 5: restart a managed container and verify it comes back."""
        name = _validate_container_name(name)
        deployment_id = _validate_deployment_id(deployment_id)
        if host_port is not None:
            host_port = _validate_host_port(host_port)
        self.ensure_available()
        info = self._inspect(name)
        if info is None:
            raise ManagedResourceError(f"container {name!r} does not exist on this host")
        container_id = self._check_owned(info, name, deployment_id)
        if info.get("state") == "paused" or info.get("paused"):
            # docker restart on a paused container fails; unpause first so
            # the restart is a real, verified cycle.
            code, _, err = self._run(["docker", "unpause", container_id])
            if code != 0:
                return {
                    "status": "FAILED",
                    "error_code": "DOCKER_FAILURE",
                    "error_message": f"unpause before restart failed: {err.strip()[:300]}",
                }
        code, _, err = self._run(["docker", "restart", container_id])
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_FAILURE",
                "error_message": f"restart failed: {err.strip()[:300]}",
            }
        return self._verify_running(container_id, host_port)

    # ------------------------------------------------------------ inventory

    def _inventory(self) -> dict[str, Any]:
        """Read-only, managed-only docker inventory snapshot.

        The label filter is applied by Docker itself and re-checked per
        row, so unmanaged containers on the host are never reported.
        Count/byte bounded; malformed or truncated input is reported as
        UNKNOWN/INVENTORY_INCOMPLETE with incomplete=true and counts.
        """
        from datetime import datetime, timezone

        self.ensure_available()
        code, out, err = self._run(
            [
                "docker", "ps", "--all",
                "--filter", f"label={LABEL_MANAGED}",
                "--format", "{{json .}}",
            ],
            timeout=30.0,
        )
        if code != 0:
            return {
                "status": "FAILED",
                "error_code": "DOCKER_UNAVAILABLE" if code == 127 else "DOCKER_FAILURE",
                "error_message": f"inventory ps failed: {err.strip()[:300]}",
            }
        raw_bytes = len((out or "").encode("utf-8", errors="ignore"))
        truncated = raw_bytes > MAX_INVENTORY_BYTES
        containers: list[dict[str, Any]] = []
        malformed = 0
        filtered_unmanaged = 0
        total_seen = 0
        for line in (out or "").splitlines():
            line = line.strip()
            if not line:
                continue
            total_seen += 1
            if len(containers) >= MAX_INVENTORY_CONTAINERS:
                truncated = True
                continue
            try:
                row = json.loads(line)
            except ValueError:
                malformed += 1
                continue
            if not isinstance(row, dict) or not row.get("ID"):
                malformed += 1
                continue
            labels_raw = row.get("Labels") or ""
            labels: dict[str, str] = {}
            if isinstance(labels_raw, str):
                for pair in labels_raw.split(","):
                    if "=" in pair:
                        k, _, v = pair.partition("=")
                        labels[k.strip()] = v.strip()
            managed = labels.get("nimbusops.managed") == "true"
            if not managed:
                # Defensive: Docker's label filter should already exclude
                # these; never leak an unmanaged container if it did not.
                filtered_unmanaged += 1
                continue
            containers.append(
                {
                    "id": str(row.get("ID", ""))[:64],
                    "names": str(row.get("Names", ""))[:255],
                    "image": str(row.get("Image", ""))[:255],
                    "state": str(row.get("State", ""))[:32],
                    "managed": True,
                    "deployment_id": (
                        str(labels["nimbusops.deployment"])[:128]
                        if labels.get("nimbusops.deployment") else None
                    ),
                }
            )
        incomplete = bool(malformed or truncated)
        result: dict[str, Any] = {
            "containers": containers,
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "incomplete": incomplete,
            "malformed_count": malformed,
            "truncated": truncated,
            "filtered_unmanaged_count": filtered_unmanaged,
            "total_seen": total_seen,
            "managed_only": True,
        }
        if incomplete:
            return {
                "status": "UNKNOWN",
                "error_code": "INVENTORY_INCOMPLETE",
                "error_message": (
                    f"inventory incomplete: malformed={malformed} "
                    f"truncated={truncated} total_seen={total_seen}"
                ),
                "result": result,
            }
        return {"status": "SUCCEEDED", "result": result}

    def inventory(self) -> dict[str, Any]:
        """Public wrapper: read-only inventory snapshot."""
        return self._inventory()

    # ------------------------------------------------------------ probe

    def _probe_until_ready(self, port: int) -> int | None:
        """Probe until HTTP 200 or the deadline; return the last status seen.

        Evidence stays honest: a port that never answers still reports the
        final observed status (or None), never a fabricated success.
        """
        deadline = time.monotonic() + self._probe_deadline_seconds
        status = self.probe_status(port)
        while status != 200 and time.monotonic() < deadline:
            time.sleep(self._probe_interval_seconds)
            status = self.probe_status(port)
        return status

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

"""Tunnel watchdog with ownership-safe reconnect, backoff, and bounded SSH heartbeat.

Consumes: scripts/p0/tunnels.ps1 ownership logic; REPO, run, utc_now,
atomic_write_json from common; backoff_delay from supervise.
Produces: TunnelState, probe_status, backoff_delay, reconcile.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any, Callable

# ponytail: direct ``python tunnel_watchdog.py`` invocation needs the repo root on sys.path; pytest supplies it elsewhere.
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import scripts.p0.always_on.supervise as supervise  # noqa: E402
from scripts.p0.always_on.common import (
    REPO,
    atomic_write_json,
    run,
    state_path,
    utc_now,
)

DESIRED_ENDPOINTS: tuple[str, ...] = ("reverse-28443", "local-53077")
_DEFAULT_TUNNELS_SCRIPT: Path = REPO / "scripts" / "p0" / "tunnels.ps1"
_DYNAMIC_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")


def _tunnel_specs_path() -> Path:
    configured = os.environ.get("NIMBUSOPS_TUNNEL_SPECS_FILE")
    return Path(configured) if configured else Path(r"C:\tmp\nimbusops-p0\tunnel-specs.json")


def desired_endpoints() -> tuple[str, ...]:
    """Static endpoints plus target-registered reverse tunnels, order-stable."""
    names = list(DESIRED_ENDPOINTS)
    try:
        data = json.loads(_tunnel_specs_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DESIRED_ENDPOINTS
    if isinstance(data, dict):
        for name in data:
            if isinstance(name, str) and _DYNAMIC_NAME_RE.match(name) and name not in names:
                names.append(name)
    return tuple(names)
_STATUS_LINE_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9_-]+)=(?P<label>HEALTHY|UNHEALTHY_OR_DUPLICATE|NOT_RUNNING)(?:\s+.*)?$"
)

# R21 connectivity-only SSH heartbeat defaults (strict Global Constraints argv).
_DEFAULT_SSH_EXE = r"C:\Windows\System32\OpenSSH\ssh.exe"
_DEFAULT_SSH_KEY = r"C:\Users\user\.ssh\nimbusops-acceptance"
_DEFAULT_KNOWN_HOSTS = r"C:\Users\user\.ssh\known_hosts"
_DEFAULT_GUEST_HOST = "192.168.56.107"
_DEFAULT_GUEST_PORT = 22
_DEFAULT_GUEST_USER = "ubuntuserver"
_HEARTBEAT_CONNECT_TIMEOUT_S = 8
_HEARTBEAT_RUNNER_TIMEOUT_S = 15
_START_RUNNER_TIMEOUT_S = 90


@dataclass(frozen=True)
class TunnelState:
    name: str
    label: str
    failures: int
    next_delay_s: float
    last_success: datetime | None


def backoff_delay(failures: int) -> float:
    """Delegate exponential backoff (5..300 s) to supervise.backoff_delay (R4)."""
    return supervise.backoff_delay(failures)


def _heartbeat_ssh_argv(
    target: str = f"{_DEFAULT_GUEST_USER}@{_DEFAULT_GUEST_HOST}",
    *,
    ssh_exe: str = _DEFAULT_SSH_EXE,
    ssh_key: str = _DEFAULT_SSH_KEY,
    known_hosts: str = _DEFAULT_KNOWN_HOSTS,
    port: int = _DEFAULT_GUEST_PORT,
    connect_timeout_s: int = _HEARTBEAT_CONNECT_TIMEOUT_S,
) -> list[str]:
    """Build strict argv for a connectivity-only OpenSSH heartbeat (-N, no remote command)."""
    return [
        ssh_exe,
        "-F",
        "none",
        "-N",
        "-T",
        "-i",
        ssh_key,
        "-p",
        str(port),
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "IdentityAgent=none",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={known_hosts}",
        "-o",
        "GlobalKnownHostsFile=/dev/null",
        "-o",
        "PasswordAuthentication=no",
        "-o",
        "KbdInteractiveAuthentication=no",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=10",
        "-o",
        "ServerAliveCountMax=3",
        "-o",
        f"ConnectTimeout={int(connect_timeout_s)}",
        target,
    ]


def _probe_heartbeat(
    runner: Callable[..., CompletedProcess[str]] = run,
    target: str = f"{_DEFAULT_GUEST_USER}@{_DEFAULT_GUEST_HOST}",
    *,
    timeout: int = _HEARTBEAT_RUNNER_TIMEOUT_S,
) -> bool:
    """Run a bounded 15 s connectivity-only SSH heartbeat probe (R21). Fails closed.

    Caller contract: invoked by ``probe_status(..., check_heartbeat=True)`` or by
    scheduled watchdog runners before/alongside ``tunnels.ps1 -Action status``
    to verify guest SSH reachability without forwarding or executing remote commands.
    """
    argv = _heartbeat_ssh_argv(target)
    try:
        proc = runner(argv, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def probe_status(
    tunnels_script: Path,
    runner: Callable[..., CompletedProcess[str]] = run,
    *,
    check_heartbeat: bool = False,
) -> dict[str, str]:
    """Run ``tunnels.ps1 -Action status`` and parse exact tunnel state labels.

    When ``check_heartbeat=True``, first runs the bounded R21 SSH heartbeat probe
    via ``_probe_heartbeat(runner=runner)`` and fails closed if unreachable.
    Ignores ``local_listener=`` lines. Fails closed on nonzero exit or any
    ambiguous/missing status output without inventing ``HEALTHY``.
    """
    if check_heartbeat and not _probe_heartbeat(runner=runner):
        raise RuntimeError("SSH heartbeat probe failed")
    argv = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-File",
        str(tunnels_script),
        "-Action",
        "status",
    ]
    try:
        proc = runner(argv)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"tunnel status probe failed: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip()
        raise RuntimeError(f"tunnels status exited {proc.returncode}: {detail}")

    parsed: dict[str, str] = {}
    for raw in (proc.stdout or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("local_listener="):
            continue
        match = _STATUS_LINE_RE.match(line)
        if not match:
            raise RuntimeError(f"ambiguous tunnel status line: {line!r}")
        name = match.group("name")
        label = match.group("label")
        if name in parsed:
            raise RuntimeError(f"duplicate tunnel status entry for {name!r}")
        parsed[name] = label

    if not parsed:
        raise RuntimeError("tunnels status produced no tunnel entries")
    return parsed


def _default_start(name: str) -> CompletedProcess[str]:
    """Start tunnels only through ``tunnels.ps1 -Action start`` (never direct ssh.exe)."""
    argv = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-File",
        str(_DEFAULT_TUNNELS_SCRIPT),
        "-Action",
        "start",
    ]
    proc = run(argv, timeout=_START_RUNNER_TIMEOUT_S)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip()
        raise RuntimeError(f"tunnels start failed for {name}: {detail}")
    return proc


def _normalize_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return utc_now()
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed >= 0 else default


def _safe_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if (math.isfinite(parsed) and parsed >= 0.0) else default


def _load_tunnel_records(sf: Path) -> dict[str, dict[str, Any]]:
    if not sf.exists():
        return {}
    try:
        raw = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    tunnels = raw.get("tunnels", {})
    if not isinstance(tunnels, dict):
        return {}
    records: dict[str, dict[str, Any]] = {}
    for name, entry in tunnels.items():
        if isinstance(entry, dict):
            label_raw = entry.get("label", "UNKNOWN")
            records[str(name)] = {
                "name": str(name),
                "label": label_raw if isinstance(label_raw, str) else "UNKNOWN",
                "failures": _safe_int(entry.get("failures"), 0),
                "consecutive_healthy": _safe_int(entry.get("consecutive_healthy"), 0),
                "next_delay_s": _safe_float(entry.get("next_delay_s"), 0.0),
                "last_success": _parse_iso(entry.get("last_success_utc")),
            }
    return records


def _apply_prior(records: dict[str, dict[str, Any]], prior: list[TunnelState]) -> None:
    grouped: dict[str, list[TunnelState]] = {}
    for item in prior:
        grouped.setdefault(item.name, []).append(item)
    for name, items in grouped.items():
        latest = items[-1]
        trailing_healthy = 0
        for item in reversed(items):
            if item.label == "HEALTHY":
                trailing_healthy += 1
            else:
                break
        records[name] = {
            "name": name,
            "label": latest.label,
            "failures": int(latest.failures),
            "consecutive_healthy": trailing_healthy,
            "next_delay_s": float(latest.next_delay_s),
            "last_success": latest.last_success,
        }


def reconcile(
    state_path: Path | str,
    status: dict[str, str],
    now: datetime | None = None,
    start_fn: Callable[[str], Any] | None = None,
    stop_fn: Callable[[str], Any] | None = None,
    prior: list[TunnelState] | None = None,
) -> list[dict[str, Any]]:
    """Reconcile probed tunnel statuses with ownership-safe reconnect and state persistence.

    Never calls ``stop_fn`` for ``UNHEALTHY_OR_DUPLICATE`` or unknown labels.
    Resets failure count only after two consecutive ``HEALTHY`` probes.
    """
    del stop_fn  # Accepted for test seam verification; watchdog never kills processes.
    starter = _default_start if start_fn is None else start_fn
    ts = _normalize_utc(now)
    sf = Path(state_path)
    records = _load_tunnel_records(sf)
    if prior:
        _apply_prior(records, prior)

    desired = desired_endpoints()
    for endpoint in desired:
        records.setdefault(
            endpoint,
            {
                "name": endpoint,
                "label": "UNKNOWN",
                "failures": 0,
                "consecutive_healthy": 0,
                "next_delay_s": 0.0,
                "last_success": None,
            },
        )

    actions: list[dict[str, Any]] = []
    for name, label in status.items():
        rec = dict(
            records.get(
                name,
                {
                    "name": name,
                    "label": "UNKNOWN",
                    "failures": 0,
                    "consecutive_healthy": 0,
                    "next_delay_s": 0.0,
                    "last_success": None,
                },
            )
        )
        failures = int(rec.get("failures", 0))
        consecutive_healthy = int(rec.get("consecutive_healthy", 0))
        next_delay_s = float(rec.get("next_delay_s", 0.0))
        last_success: datetime | None = rec.get("last_success")

        if label == "HEALTHY":
            consecutive_healthy += 1
            last_success = ts
            if consecutive_healthy >= 2:
                failures = 0
                next_delay_s = 0.0
            actions.append(
                {
                    "utc": ts.isoformat(),
                    "name": name,
                    "action": "OK",
                    "label": label,
                    "failures": failures,
                    "consecutive_healthy": consecutive_healthy,
                    "last_success_utc": last_success.isoformat(),
                }
            )
        elif label == "NOT_RUNNING":
            consecutive_healthy = 0
            delay_s = backoff_delay(failures)
            failures += 1
            next_delay_s = backoff_delay(failures)
            actions.append(
                {
                    "utc": ts.isoformat(),
                    "name": name,
                    "action": "WAIT",
                    "label": label,
                    "delay_s": delay_s,
                    "failures": failures,
                }
            )
            try:
                result = starter(name)
            except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
                actions.append(
                    {
                        "utc": ts.isoformat(),
                        "name": name,
                        "action": "ALERT",
                        "label": label,
                        "reason": str(exc),
                        "failures": failures,
                    }
                )
            else:
                if isinstance(result, CompletedProcess) and result.returncode != 0:
                    actions.append(
                        {
                            "utc": ts.isoformat(),
                            "name": name,
                            "action": "ALERT",
                            "label": label,
                            "reason": f"start_rc={result.returncode}",
                            "failures": failures,
                        }
                    )
                else:
                    actions.append(
                        {
                            "utc": ts.isoformat(),
                            "name": name,
                            "action": "START",
                            "label": label,
                            "delay_s": delay_s,
                            "failures": failures,
                        }
                    )
        elif label == "UNHEALTHY_OR_DUPLICATE":
            consecutive_healthy = 0
            failures += 1
            next_delay_s = backoff_delay(failures)
            actions.append(
                {
                    "utc": ts.isoformat(),
                    "name": name,
                    "action": "ALERT",
                    "label": label,
                    "reason": "unhealthy_or_duplicate_left_untouched",
                    "failures": failures,
                }
            )
        else:
            consecutive_healthy = 0
            failures += 1
            next_delay_s = backoff_delay(failures)
            actions.append(
                {
                    "utc": ts.isoformat(),
                    "name": name,
                    "action": "ALERT",
                    "label": str(label),
                    "reason": f"unknown_status_label:{label}",
                    "failures": failures,
                }
            )

        records[name] = {
            "name": name,
            "label": str(label),
            "failures": failures,
            "consecutive_healthy": consecutive_healthy,
            "next_delay_s": next_delay_s,
            "last_success": last_success,
        }

    payload = {
        "utc": ts.isoformat(),
        "desired_endpoints": list(desired),
        "tunnels": {
            k: {
                "name": v["name"],
                "label": v["label"],
                "failures": v["failures"],
                "consecutive_healthy": v["consecutive_healthy"],
                "next_delay_s": v["next_delay_s"],
                "last_success_utc": v["last_success"].isoformat()
                if isinstance(v["last_success"], datetime)
                else None,
            }
            for k, v in records.items()
        },
        "actions": actions,
    }
    atomic_write_json(sf, payload)
    return actions


def main(argv: list[str] | None = None) -> int:
    """One-shot scheduler entrypoint: probe status, reconcile once, print actions."""
    parser = argparse.ArgumentParser(description="Always-on tunnel watchdog (one-shot).")
    parser.add_argument("--tick", action="store_true", help="Run one probe/reconcile cycle.")
    parser.add_argument("--state", type=Path, default=None, help="Override tunnel state file.")
    parser.add_argument("--script", type=Path, default=_DEFAULT_TUNNELS_SCRIPT, help="tunnels.ps1 path.")
    args = parser.parse_args(argv)
    if not args.tick:
        parser.print_usage(sys.stderr)
        return 2
    sf = args.state if args.state is not None else state_path("tunnel-state.json")
    status = probe_status(args.script)
    actions = reconcile(sf, status)
    print(json.dumps(actions, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

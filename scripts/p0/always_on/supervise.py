"""Component supervisor with exponential backoff, ownership checks and crash-loop escalation.

Consumes: run, state_path, log_path, load_config, utc_now, atomic_write_json, append_event from common.
Produces: Component, Supervisor, backoff_delay.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any, Callable

# ponytail: direct ``python supervise.py`` invocation needs the repo root on sys.path; pytest supplies it elsewhere.
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.p0.always_on.common import (  # noqa: E402
    REPO,
    ROOT,
    append_event,
    atomic_write_json,
    load_config,
    log_path,
    run,
    state_path,
    utc_now,
)

_DEFAULT_SSH_EXE = r"C:\Windows\System32\OpenSSH\ssh.exe"
_DEFAULT_SSH_KEY = r"C:\Users\user\.ssh\nimbusops-acceptance"
_DEFAULT_KNOWN_HOSTS = r"C:\Users\user\.ssh\known_hosts"
_DEFAULT_GUEST_HOST = "192.168.56.107"
_DEFAULT_GUEST_PORT = 22
_DEFAULT_GUEST_USER = "ubuntuserver"
_MAX_LOG_BYTES = 1_048_576  # 1 MiB per-component log rotation threshold


@dataclass(frozen=True)
class Component:
    name: str
    probe: str
    start: tuple[str, ...] | None = None
    stop: tuple[str, ...] | None = None
    port: int | None = None


def backoff_delay(failures: int) -> float:
    """Return exponential backoff delay in seconds: 5, 10, 20, ... capped at 300."""
    return min(5 * (2 ** max(0, failures)), 300)


def _parse_components(config: dict[str, Any]) -> tuple[Component, ...]:
    items: list[Component] = []
    for entry in config.get("components", ()):
        if isinstance(entry, Component):
            items.append(entry)
            continue
        start_raw = entry.get("start")
        stop_raw = entry.get("stop")
        items.append(
            Component(
                name=str(entry["name"]),
                probe=str(entry["probe"]),
                start=tuple(str(x) for x in start_raw) if start_raw else None,
                stop=tuple(str(x) for x in stop_raw) if stop_raw else None,
                port=int(entry["port"]) if entry.get("port") is not None else None,
            )
        )
    return tuple(items)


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
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _extract_field_values(payload: Any, field: str) -> list[Any]:
    values: list[Any] = []
    if isinstance(payload, dict):
        if field in payload and payload[field] is not None:
            values.append(payload[field])
        for v in payload.values():
            if isinstance(v, (dict, list)):
                values.extend(_extract_field_values(v, field))
    elif isinstance(payload, list):
        for item in payload:
            values.extend(_extract_field_values(item, field))
    return values


_GENERIC_TOKENS = frozenset({"start", "stop", "run", "serve", "uvicorn"})
_VALUE_FLAGS = frozenset({"--host", "--port", "-p", "-executionpolicy"})
_SQLITE_TIME_FIELDS = frozenset({"last_seen_at", "last_telemetry_at"})


def _expected_process_tokens(comp: Component) -> tuple[set[str], list[tuple[str, str]]]:
    """Return (executable_stems, identifying_argv_token_groups) expected to own comp.port."""
    if not comp.start:
        return set(), []
    exe_stem = Path(comp.start[0]).stem.lower()
    stems = {exe_stem}
    if exe_stem == "npx":
        stems.add("node")
    joined = " ".join(comp.start).lower()
    if "tunnels.ps1" in joined:
        stems.add("ssh")

    argv_token_groups: list[tuple[str, str]] = []
    skip_next = False
    for arg in comp.start[1:]:
        if skip_next:
            skip_next = False
            continue
        low = arg.lower()
        if low in _VALUE_FLAGS:
            skip_next = True
            continue
        if arg.startswith("-") or low in _GENERIC_TOKENS:
            continue
        argv_token_groups.append((low, Path(arg).name.lower()))
    return stems, argv_token_groups


def _listener_matches(entry: dict[str, Any], comp: Component) -> bool:
    stems, argv_token_groups = _expected_process_tokens(comp)
    name_stem = Path(str(entry.get("name") or "")).stem.lower()
    cmdline = str(entry.get("cmdline") or "").lower()
    if not name_stem and not cmdline:
        return False
    if stems and name_stem not in stems:
        return False
    # For ssh tunnel processes launched via tunnels.ps1, verify ssh forward/port in cmdline.
    if name_stem == "ssh" and "tunnels.ps1" in " ".join(comp.start or ()).lower():
        return comp.port is None or str(comp.port) in cmdline
    if argv_token_groups:
        return all(full in cmdline or base in cmdline for full, base in argv_token_groups)
    return True


def _append_rotating_log(path: Path, event: dict[str, Any], max_bytes: int | None = None) -> None:
    limit = _MAX_LOG_BYTES if max_bytes is None else max_bytes
    if path.exists() and path.stat().st_size >= limit:
        rotated = path.with_name(path.name + ".1")
        os.replace(path, rotated)
    append_event(path, event)


class Supervisor:
    """Monitors configured components, restarts unhealthy ones with backoff, and escalates crash loops."""

    def __init__(
        self,
        config: dict[str, Any],
        state_file: Path | None = None,
        runner: Callable[..., CompletedProcess[str]] = run,
    ) -> None:
        self._config = dict(config)
        self._state_file = Path(state_file) if state_file is not None else None
        self._runner = runner
        self.components: tuple[Component, ...] = _parse_components(self._config)
        thresholds = self._config.get("thresholds", {})
        self._crash_loop_restarts = int(thresholds.get("crash_loop_restarts", 5))
        self._crash_loop_window_s = int(thresholds.get("crash_loop_window_s", 600))
        self._telemetry_stale_s = int(thresholds.get("telemetry_stale_s", 120))
        self._detached_start = bool(self._config.get("detached_start", False))
        self._start_env = {str(k): str(v) for k, v in self._config.get("start_env", {}).items()}
        self._state: dict[str, dict[str, Any]] = {}

    def _resolve_state_file(self) -> Path:
        return self._state_file if self._state_file is not None else state_path("supervisor-state.json")

    def _load_persisted_state(self) -> dict[str, dict[str, Any]]:
        sf = self._resolve_state_file()
        if not sf.exists():
            return {}
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            comps = data.get("components", {})
            return comps if isinstance(comps, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _ssh_argv(self, target: str, cmd: str) -> list[str]:
        ssh_exe = str(self._config.get("ssh_exe", _DEFAULT_SSH_EXE))
        ssh_key = str(self._config.get("ssh_key", _DEFAULT_SSH_KEY))
        known_hosts = str(self._config.get("known_hosts", _DEFAULT_KNOWN_HOSTS))
        guest_port = str(self._config.get("guest_port", _DEFAULT_GUEST_PORT))
        return [
            ssh_exe,
            "-F", "none",
            "-T",
            "-i", ssh_key,
            "-p", guest_port,
            "-o", "BatchMode=yes",
            "-o", "IdentitiesOnly=yes",
            "-o", "IdentityAgent=none",
            "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={known_hosts}",
            "-o", "GlobalKnownHostsFile=/dev/null",
            "-o", "PasswordAuthentication=no",
            "-o", "KbdInteractiveAuthentication=no",
            "-o", "ForwardAgent=no",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=10",
            "-o", "ServerAliveCountMax=3",
            target,
            cmd,
        ]

    def _exec(self, argv: list[str]) -> CompletedProcess[str] | None:
        try:
            return self._runner(argv)
        except (OSError, subprocess.SubprocessError):
            return None

    def _curl_argv(self, url: str) -> list[str]:
        argv = ["curl", "--fail", "--silent", "--show-error", "--max-time", "5"]
        if url.lower().startswith("https://") and os.name == "nt":
            # ponytail: private issuing CA publishes no reachable CRL/OCSP, so Schannel reports
            # "revocation status is unknown". Skip only revocation lookup; chain and hostname
            # verification stay on. Re-add when a real CRL/OCSP endpoint exists.
            argv.append("--ssl-no-revoke")
            configured = self._config.get("ca_bundle")
            if isinstance(configured, str) and configured.strip():
                bundle = Path(os.path.expandvars(configured.strip()))
            else:
                bundle = self._resolve_state_file().parent.parent / "pki" / "bundles" / "current.pem"
            if bundle.is_file():
                argv.extend(["--cacert", str(bundle)])
        argv.append(url)
        return argv

    def _run_probe(self, comp: Component, now: datetime) -> tuple[str, str, int | None]:
        """Execute read-only probe for *comp*.

        Returns (outcome, reason, discovered_pid) where outcome is 'OK', 'FAIL', or 'INVALID'.
        """
        probe = comp.probe.strip()
        if not probe:
            return "INVALID", "empty probe", None

        # HTTP / HTTPS GET
        url_candidate = probe[4:].strip() if probe.startswith("GET ") else probe
        if url_candidate.startswith(("http://", "https://")) and not any(c.isspace() for c in url_candidate):
            proc = self._exec(self._curl_argv(url_candidate))
            if proc is None:
                return "FAIL", "probe_exec_error", None
            if proc.returncode == 0:
                return "OK", "http_ok", None
            return "FAIL", (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip(), None

        # Process identity via PowerShell Get-CimInstance
        if probe.startswith("process:"):
            needle = probe[len("process:"):]
            if not needle:
                return "INVALID", "empty process substring", None
            escaped = needle.replace("'", "''")
            ps = (
                f"$n = '{escaped}'; "
                "$p = Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine.Contains($n) } | Select-Object -First 1; "
                "if ($p) { $p.ProcessId; exit 0 } else { exit 1 }"
            )
            proc = self._exec(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
            if proc is None:
                return "FAIL", "probe_exec_error", None
            if proc.returncode == 0:
                pid_val = None
                out = (proc.stdout or "").strip()
                if out.isdigit():
                    pid_val = int(out)
                return "OK", "process_ok", pid_val
            return "FAIL", "process_not_found", None

        # Read-only SQLite freshness check (no bearer token needed, no product write).
        if probe.startswith("sqlite:"):
            rest = probe[len("sqlite:"):]
            if "#" not in rest:
                return "INVALID", "sqlite missing #field", None
            source, field = rest.split("#", 1)
            if field not in _SQLITE_TIME_FIELDS or not source:
                return "INVALID", f"invalid sqlite spec: {source}#{field}", None
            db_raw = self._config.get(source, source)
            db_path = Path(os.path.expandvars(str(db_raw)))
            if not db_path.is_file():
                return "FAIL", f"sqlite db missing: {db_path.name}", None
            try:
                conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=2)
                try:
                    rows = conn.execute(
                        f"SELECT {field} FROM hosts WHERE {field} IS NOT NULL "
                        f"ORDER BY {field} DESC LIMIT 1"
                    ).fetchall()
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                return "FAIL", f"sqlite read error: {exc}", None
            timestamps = [dt for dt in (_parse_iso(row[0]) for row in rows) if dt is not None]
            if not timestamps:
                return "FAIL", f"missing or invalid {field}", None
            age_s = (now - max(timestamps)).total_seconds()
            if age_s > self._telemetry_stale_s:
                return "FAIL", f"stale {field} ({age_s:.0f}s)", None
            return "OK", "sqlite_fresh", None

        # Read-API JSON freshness check
        if probe.startswith("read-api:"):
            rest = probe[len("read-api:"):]
            if "#" not in rest:
                return "INVALID", "read-api missing #field", None
            url, field = rest.split("#", 1)
            if not url.startswith(("http://", "https://")) or any(c.isspace() for c in url) or not field:
                return "INVALID", "invalid read-api spec", None
            proc = self._exec(self._curl_argv(url))
            if proc is None:
                return "FAIL", "probe_exec_error", None
            if proc.returncode != 0:
                return "FAIL", (proc.stderr or f"rc={proc.returncode}").strip(), None
            try:
                payload = json.loads(proc.stdout or "")
            except json.JSONDecodeError:
                return "FAIL", "invalid json from read-api", None
            vals = _extract_field_values(payload, field)
            timestamps = [dt for dt in (_parse_iso(v) for v in vals) if dt is not None]
            if not timestamps:
                return "FAIL", f"missing or invalid {field}", None
            newest = max(timestamps)
            age_s = (now - newest).total_seconds()
            if age_s > self._telemetry_stale_s:
                return "FAIL", f"stale {field} ({age_s:.0f}s)", None
            return "OK", "read_api_ok", None

        # Strict SSH probes: ssh-ro:<cmd> or ssh://user@host:<cmd>
        if probe.startswith("ssh-ro:"):
            cmd = probe[len("ssh-ro:"):].strip()
            if not cmd:
                return "INVALID", "empty ssh-ro command", None
            user = str(self._config.get("guest_user", _DEFAULT_GUEST_USER))
            host = str(self._config.get("guest_host", _DEFAULT_GUEST_HOST))
            proc = self._exec(self._ssh_argv(f"{user}@{host}", cmd))
            if proc is None:
                return "FAIL", "probe_exec_error", None
            if proc.returncode == 0:
                return "OK", "ssh_ok", None
            return "FAIL", (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip(), None

        if probe.startswith("ssh://"):
            rest = probe[len("ssh://"):]
            if ":" not in rest:
                return "INVALID", "ssh:// missing command", None
            target, cmd = rest.split(":", 1)
            cmd = cmd.strip()
            if "@" not in target or any(c.isspace() for c in target) or target.startswith("-") or not cmd:
                return "INVALID", "invalid ssh:// target or command", None
            proc = self._exec(self._ssh_argv(target, cmd))
            if proc is None:
                return "FAIL", "probe_exec_error", None
            if proc.returncode == 0:
                return "OK", "ssh_ok", None
            return "FAIL", (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip(), None

        return "INVALID", f"unknown probe scheme: {probe}", None

    def _check_listener_ownership(self, comp: Component) -> tuple[bool, str, int | None]:
        """Verify port listener belongs to *comp*'s expected process."""
        ps = (
            f"Get-NetTCPConnection -LocalPort {int(comp.port)} -State Listen -ErrorAction SilentlyContinue | "
            "ForEach-Object { $p = Get-CimInstance Win32_Process -Filter \"ProcessId=$($_.OwningProcess)\" "
            "-ErrorAction SilentlyContinue; [PSCustomObject]@{pid=$_.OwningProcess; name=$p.Name; cmdline=$p.CommandLine} } "
            "| ConvertTo-Json -Compress"
        )
        proc = self._exec(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
        if proc is None:
            return False, "ownership probe error", None
        stdout = (proc.stdout or "").strip()
        if proc.returncode != 0:
            return False, f"ownership probe failed (rc={proc.returncode})", None
        if "foreign listener" in stdout.lower():
            return False, "foreign listener", None
        if not stdout:
            return False, "no listener found on port", None
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            return False, "unrecognized ownership output", None
        entries = [parsed] if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
        if not entries or not all(isinstance(e, dict) for e in entries):
            return False, "no valid listener records", None
        for entry in entries:
            if not _listener_matches(entry, comp):
                return False, f"foreign listener pid={entry.get('pid')} name={entry.get('name')}", None
        pid_raw = entries[0].get("pid")
        return True, "owned", int(pid_raw) if isinstance(pid_raw, int) else None

    def _ensure_state_loaded(self) -> None:
        if not self._state:
            self._state = self._load_persisted_state()

    def _spawn_detached(self, argv: list[str]) -> None:
        """Launch a long-lived service without waiting for it to exit."""
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        subprocess.Popen(
            argv,
            cwd=str(REPO),
            env={**os.environ, **self._start_env},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )

    def _stop_and_start(self, comp: Component, pid: int | None) -> None:
        if comp.stop:
            needs_pid = any("{pid}" in arg for arg in comp.stop)
            if pid is not None:
                stop_argv = [arg.replace("{pid}", str(pid)) for arg in comp.stop]
                self._exec(stop_argv)
            elif not needs_pid:
                self._exec(list(comp.stop))
        if comp.start:
            if self._detached_start:
                self._spawn_detached(list(comp.start))
            else:
                self._exec(list(comp.start))

    def tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Run one supervision cycle across all configured components."""
        ts = now or utc_now()
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        self._ensure_state_loaded()
        actions: list[dict[str, Any]] = []
        cutoff = ts - timedelta(seconds=self._crash_loop_window_s)

        for comp in self.components:
            cstate = dict(self._state.get(comp.name, {}))
            failures = int(cstate.get("failures", 0))
            known_pid: int | None = cstate.get("pid")
            restarts_raw = cstate.get("restarts", [])
            restarts = [
                r for r in restarts_raw
                if (dt := _parse_iso(r)) is not None and dt >= cutoff
            ]

            outcome, reason, probe_pid = self._run_probe(comp, ts)
            if probe_pid is not None:
                known_pid = probe_pid

            if outcome == "INVALID":
                event = {
                    "utc": ts.isoformat(),
                    "component": comp.name,
                    "action": "ALERT",
                    "reason": reason,
                    "failures": failures,
                }
                cstate.update({"status": "ALERT", "last_probe": ts.isoformat(), "last_action": "ALERT", "reason": reason, "restarts": restarts})
            elif outcome == "OK":
                if comp.port is not None and comp.start:
                    owned, own_reason, own_pid = self._check_listener_ownership(comp)
                    if not owned:
                        event = {
                            "utc": ts.isoformat(),
                            "component": comp.name,
                            "action": "ALERT",
                            "reason": own_reason,
                            "failures": failures,
                        }
                        cstate.update({"status": "ALERT", "last_probe": ts.isoformat(), "last_action": "ALERT", "reason": own_reason, "restarts": restarts})
                    else:
                        if own_pid is not None:
                            known_pid = own_pid
                        event = {
                            "utc": ts.isoformat(),
                            "component": comp.name,
                            "action": "OK",
                            "reason": reason,
                            "failures": 0,
                        }
                        cstate.update({"status": "HEALTHY", "failures": 0, "pid": known_pid, "last_probe": ts.isoformat(), "last_action": "OK", "delay_s": 0, "restarts": restarts})
                else:
                    event = {
                        "utc": ts.isoformat(),
                        "component": comp.name,
                        "action": "OK",
                        "reason": reason,
                        "failures": 0,
                    }
                    cstate.update({"status": "HEALTHY", "failures": 0, "pid": known_pid, "last_probe": ts.isoformat(), "last_action": "OK", "delay_s": 0, "restarts": restarts})
            else:
                # Probe failed
                if not comp.start:
                    failures += 1
                    event = {
                        "utc": ts.isoformat(),
                        "component": comp.name,
                        "action": "ALERT",
                        "reason": reason,
                        "failures": failures,
                    }
                    cstate.update({"status": "ALERT", "failures": failures, "last_probe": ts.isoformat(), "last_action": "ALERT", "reason": reason, "restarts": restarts})
                elif len(restarts) >= self._crash_loop_restarts:
                    failures += 1
                    event = {
                        "utc": ts.isoformat(),
                        "component": comp.name,
                        "action": "ESCALATE",
                        "reason": f"crash_loop ({len(restarts)} restarts in {self._crash_loop_window_s}s)",
                        "failures": failures,
                        "restarts_in_window": len(restarts),
                    }
                    cstate.update({"status": "ESCALATED", "failures": failures, "last_probe": ts.isoformat(), "last_action": "ESCALATE", "restarts": restarts})
                else:
                    delay_s = backoff_delay(failures)
                    self._stop_and_start(comp, known_pid)
                    failures += 1
                    restarts.append(ts.isoformat())
                    event = {
                        "utc": ts.isoformat(),
                        "component": comp.name,
                        "action": "RESTART",
                        "reason": reason,
                        "failures": failures,
                        "delay_s": delay_s,
                    }
                    cstate.update({
                        "status": "RESTARTING",
                        "failures": failures,
                        "delay_s": delay_s,
                        "pid": None,
                        "last_probe": ts.isoformat(),
                        "last_action": "RESTART",
                        "restarts": restarts,
                    })

            self._state[comp.name] = cstate
            actions.append(event)
            _append_rotating_log(log_path(f"{comp.name}.jsonl"), event)

        atomic_write_json(
            self._resolve_state_file(),
            {"utc": ts.isoformat(), "components": self._state},
        )
        return actions

    def status(self) -> dict[str, Any]:
        """Return read-only status snapshot without invoking probes or mutating state/DB."""
        persisted = self._state if self._state else self._load_persisted_state()
        cutoff = utc_now() - timedelta(seconds=self._crash_loop_window_s)
        comps: dict[str, dict[str, Any]] = {}
        for comp in self.components:
            entry = persisted.get(comp.name, {})
            active_restarts = [
                r for r in entry.get("restarts", ())
                if (dt := _parse_iso(r)) is not None and dt >= cutoff
            ]
            comps[comp.name] = {
                "status": entry.get("status", "UNKNOWN"),
                "failures": int(entry.get("failures", 0)),
                "delay_s": entry.get("delay_s", 0),
                "restarts_in_window": len(active_restarts),
                "last_probe": entry.get("last_probe"),
                "last_action": entry.get("last_action"),
                "port": comp.port,
            }
        return {
            "mode": "read-only",
            "state_file": str(self._resolve_state_file()),
            "components": comps,
        }

    def run_forever(self, interval_s: int = 30) -> None:
        """Run tick() in a loop every *interval_s* seconds until interrupted."""
        while True:
            self.tick()
            time.sleep(interval_s)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Always-on component supervisor.")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to supervisor JSON config (defaults to operator config, then template).",
    )
    parser.add_argument("--once", action="store_true", help="Run a single tick and exit.")
    parser.add_argument("--loop", action="store_true", help="Run continuously (explicit scheduler entrypoint).")
    parser.add_argument("--status", action="store_true", help="Print read-only status JSON and exit.")
    parser.add_argument("--restart", type=str, default=None, help="Restart a single named component and exit.")
    args = parser.parse_args(argv)

    config_path = args.config
    if config_path is None:
        operator_config = ROOT / "config.json"
        config_path = operator_config if operator_config.is_file() else REPO / "scripts" / "p0" / "always_on" / "config.template.json"
    cfg = load_config(config_path)
    sup = Supervisor(cfg)
    if args.status:
        print(json.dumps(sup.status(), indent=2))
        return 0
    if args.restart:
        matches = [c for c in sup.components if c.name == args.restart]
        if not matches:
            print(f"unknown component: {args.restart}", file=sys.stderr)
            return 2
        if not matches[0].start:
            print(f"component {args.restart!r} is not restartable (start is None)", file=sys.stderr)
            return 2
        sup._stop_and_start(matches[0], sup._load_persisted_state().get(args.restart, {}).get("pid"))
        return 0
    if args.once:
        print(json.dumps(sup.tick(), indent=2))
        return 0
    interval = int(cfg.get("thresholds", {}).get("health_interval_s", 30))
    sup.run_forever(interval_s=interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

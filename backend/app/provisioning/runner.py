"""Read-only comparison of target-side runner pins with backend payloads."""

import hashlib
import re
import shlex
import subprocess

from .ssh import NO_WINDOW, Target, install_script, durable_wrapper, result_script, privileged_argv, ssh_argv

_STATUS_RE = re.compile(r"\b(install|recover|result)=([a-f0-9]{1,64})\b")


def expected_pins(target: Target, origin: str) -> dict[str, str]:
    install = install_script(target, origin)
    return {
        "install": hashlib.sha256(install.encode()).hexdigest(),
        "recover": hashlib.sha256(durable_wrapper(target, install).encode()).hexdigest(),
        "result": hashlib.sha256(result_script(target).encode()).hexdigest(),
    }


def parse_runner_status(output: str | bytes | None) -> dict[str, str] | None:
    if not output:
        return None
    text = output.decode("utf-8", errors="ignore") if isinstance(output, bytes) else output
    result = dict(_STATUS_RE.findall(text))
    return result if len(result) == 3 else None


def read_runner_status(target: Target, *, run=None, timeout: int = 20) -> dict[str, str] | None:
    runner = target.privileged_runner
    if not runner:
        return None
    argv = ssh_argv(target)
    remote = shlex.join(["bash", "-c", f"{shlex.join(privileged_argv([], runner))} status"])
    argv.append(remote)
    try:
        proc = (run or subprocess.run)(argv, capture_output=True, timeout=timeout,
                                       check=False, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode:
        return None
    return parse_runner_status(proc.stdout)


def pin_status(target: Target, origin: str, *, run=None) -> dict[str, object]:
    """Report pin drift without writing to the target or weakening the gate."""
    if not target.privileged_runner:
        return {"mode": "SUDO_N", "in_sync": None, "code": "NO_HASH_PINNED_RUNNER"}
    expected = expected_pins(target, origin)
    actual = read_runner_status(target, run=run)
    if not actual:
        return {
            "mode": "HASH_PINNED",
            "in_sync": False,
            "code": "RUNNER_STATUS_UNAVAILABLE",
            "expected": expected,
            "actual": None,
        }
    mismatches = sorted(k for k, v in expected.items() if actual.get(k) != v)
    if mismatches:
        return {
            "mode": "HASH_PINNED",
            "in_sync": False,
            "code": "RUNNER_PINS_STALE",
            "stale": mismatches,
            "expected": expected,
            "actual": actual or None,
        }
    return {
        "mode": "HASH_PINNED",
        "in_sync": True,
        "code": "RUNNER_PINS_OK",
        "expected": expected,
        "actual": actual,
    }

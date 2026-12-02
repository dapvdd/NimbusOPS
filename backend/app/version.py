"""Single source of truth for the server version/build identity.

RC2 F15: the health payload previously reported a fixed literal, so a running
server could not be traced to a release artifact. ``VERSION`` is the release
identity and ``build_id()`` is the immutable build marker: the injected
``NIMBUSOPS_BUILD_SHA`` when the deployment supplies one, else the git short
SHA of the checkout this process runs from, else "dev — unbuilt" (never a
bare "unknown", never fabricated).
"""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

VERSION = "1.0.0-rc2"

DEV_UNBUILT = "dev — unbuilt"


def _git(args: list[str]) -> str | None:
    """Run a read-only git query against the checkout holding this file."""
    try:
        repo_root = Path(__file__).resolve().parents[2]
        out = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if out.returncode != 0:
            return None
        value = out.stdout.strip()
        return value or None
    except Exception:
        return None


@lru_cache(maxsize=1)
def _git_identity() -> tuple[str | None, str | None]:
    """(short SHA, branch) of the running checkout, cached per process."""
    return _git(["rev-parse", "--short", "HEAD"]), _git(["rev-parse", "--abbrev-ref", "HEAD"])


def build_id() -> str:
    """Immutable build identifier for this server process (never fabricated)."""
    env = os.environ.get("NIMBUSOPS_BUILD_SHA", "").strip()
    if env:
        return env
    sha, _ = _git_identity()
    return sha or DEV_UNBUILT


def build_branch() -> str:
    """Branch of the running checkout ("" when unknown)."""
    env = os.environ.get("NIMBUSOPS_BUILD_BRANCH", "").strip()
    if env:
        return env
    _, branch = _git_identity()
    return branch or ""

"""Direct-script invocations must import the harness without pytest's sys.path help."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_HARNESS = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[4]


@pytest.mark.parametrize(
    "script",
    ["status.py", "supervise.py", "tunnel_watchdog.py", "rehearsal.py", "acceptance.py"],
)
def test_direct_cli_help_works(script: str) -> None:
    proc = subprocess.run(
        [sys.executable, str(_HARNESS / script), "--help"],
        capture_output=True,
        text=True,
        cwd=_REPO_ROOT,
    )
    assert proc.returncode == 0, f"{script}: {proc.stderr}"

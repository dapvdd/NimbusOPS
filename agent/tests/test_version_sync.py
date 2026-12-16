"""Release-version sync guard.

The dashboard once showed agent 0.1.0 next to backend 1.0.0-rc2 because
``nimbusops_agent.__version__`` was a stale literal nobody bumped. The
spellings legitimately differ per ecosystem (PEP 440 ``1.0.0rc2``,
backend ``1.0.0-rc2``, npm semver ``1.0.0-rc.2``), so this pins the
normalized identity across agent, backend, and frontend instead of
forcing one spelling everywhere.
"""

import json
import re
from pathlib import Path

from nimbusops_agent import __version__
from nimbusops_agent.config import collect_host_info
from nimbusops_agent.telemetry import host_info_snapshot

REPO = Path(__file__).resolve().parents[2]


def _normalize(version: str) -> str:
    return re.sub(r"[-.]", "", version.strip().lower())


def _pyproject_version() -> str:
    text = (REPO / "agent" / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    assert match, "agent/pyproject.toml has no project version"
    return match.group(1)


def _backend_version() -> str:
    text = (REPO / "backend" / "app" / "version.py").read_text(encoding="utf-8")
    match = re.search(r'(?m)^VERSION\s*=\s*"([^"]+)"', text)
    assert match, "backend/app/version.py has no VERSION"
    return match.group(1)


def _frontend_version() -> str:
    data = json.loads((REPO / "frontend" / "package.json").read_text(encoding="utf-8"))
    return data["version"]


def test_agent_version_matches_its_package_metadata():
    assert __version__ == _pyproject_version()


def test_agent_backend_frontend_versions_are_the_same_release():
    versions = {
        "agent": __version__,
        "backend": _backend_version(),
        "frontend": _frontend_version(),
    }
    normalized = {_normalize(v) for v in versions.values()}
    assert len(normalized) == 1, f"release versions drifted apart: {versions}"


def test_reported_agent_version_is_the_package_version():
    """Enrollment and heartbeat must report __version__, never a literal."""
    assert collect_host_info(None)["agent_version"] == __version__
    assert host_info_snapshot()["agent_version"] == __version__

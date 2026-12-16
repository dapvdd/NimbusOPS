"""The reviewed source and both download pins bind the new immutable release."""

import hashlib
import tarfile
from pathlib import Path

from backend.app.provisioning.ssh import AGENT_RELEASE, AGENT_SHA256


def test_release_pins_and_sources_match():
    root = Path(__file__).resolve().parents[2]
    archive = root / "frontend/public/releases" / AGENT_RELEASE
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == AGENT_SHA256
    frontend = (root / "frontend/src/lib/agentCommands.ts").read_text()
    assert AGENT_RELEASE in frontend
    assert AGENT_SHA256 in frontend
    with tarfile.open(archive) as bundle:
        for name, source in [
            ("install.sh", "deploy/agent-install.sh"),
            ("prepare-ca.py", "deploy/prepare-ca.py"),
        ]:
            assert bundle.extractfile(name).read() == (
                root / source
            ).read_bytes().replace(b"\r\n", b"\n")
        for source in (root / "agent/nimbusops_agent").glob("*.py"):
            assert bundle.extractfile(
                f"nimbusops_agent/{source.name}"
            ).read() == source.read_bytes().replace(b"\r\n", b"\n")
    # Audit cleanup: superseded historical tarballs (dualmode1/2, audit3/4
    # and older) are no longer published unauthenticated from
    # frontend/public. Only the active pinned release remains, and this
    # assertion locks that cleanup so old bundles cannot silently return.
    releases = root / "frontend/public/releases"
    assert sorted(path.name for path in releases.glob("*.tar.gz")) == [
        AGENT_RELEASE
    ]

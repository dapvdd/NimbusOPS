"""Isolated rehearsal environment for the always-on operator harness.

Creates a self-contained copy of the live DB and a rendered proxy script
bound only to 127.0.0.1 on isolated ports, with no writes to the live DB.
No network, SSH, TLS or CA operations at import time.
"""
from __future__ import annotations

import argparse
import json
import shutil
import socket
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

# ponytail: direct ``python rehearsal.py`` invocation needs the repo root on sys.path; pytest supplies it elsewhere.
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.p0.always_on.common import ROOT, atomic_write_json  # noqa: E402

# ---------------------------------------------------------------------------
# Isolated port assignments — must not overlap live ports 53075/53076/53077/28443
# ---------------------------------------------------------------------------

PORTS: dict[str, int] = {
    "backend": 54075,
    "frontend": 54076,
    "app": 54077,
    "proxy": 29443,
    "origin": 59080,
}

# Exact live DB path from Global Constraints (read-only source).
_LIVE_DB_DEFAULT = Path(
    r"C:\Users\user\AppData\Local\Temp\opencode\nimbusops-ubuntu-p0-0xk_lcve\demo.sqlite3"
)

# Approved proxy-v2.py source (read-only template).
_PROXY_SOURCE = Path(r"C:\tmp\nimbusops-p0\demo-tls-v2\proxy-v2.py")

# Marker file name written inside the isolated root.
_MARKER = ".nimbusops-isolated"


@dataclass(frozen=True)
class RehearsalEnv:
    root: Path
    db_path: Path
    config_path: Path
    proxy_path: Path
    ports: dict[str, int]
    target: str

    def assert_ports_free(self) -> None:
        """Raise RuntimeError if any isolated port has an active listener."""
        for name, port in self.ports.items():
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
                try:
                    probe.bind((self.target, port))
                except OSError:
                    raise RuntimeError(
                        f"port {port} ({name}) occupied — stop the listener before rehearsal"
                    )


def _copy_db(live_db: Path, dest: Path) -> None:
    """Copy live_db into dest using sqlite3.backup(), never by file copy."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Use URI mode with mode=ro so SQLite never creates -wal/-shm sidecars on
    # the live DB directory. Path.as_uri() percent-encodes backslashes and
    # spaces correctly on Windows; a naive f-string would leave raw backslashes
    # which are not valid in a URI and silently misparse on some SQLite builds.
    src = sqlite3.connect(Path(live_db).resolve().as_uri() + "?mode=ro", uri=True)
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _render_proxy(dest_dir: Path, ports: dict[str, int], cert_dir: Path) -> Path:
    """Render proxy-v2.py with isolated ports and paths; write to dest_dir."""
    source = _PROXY_SOURCE.read_text(encoding="utf-8")

    # Replace live backend port with isolated backend port.
    rendered = source.replace(
        f"http://127.0.0.1:53075",
        f"http://127.0.0.1:{ports['backend']}",
    )
    # Replace live proxy port with isolated proxy port.
    rendered = rendered.replace(
        "\"127.0.0.1\", 28443",
        f"\"127.0.0.1\", {ports['proxy']}",
    )
    # Replace cert paths with paths under the isolated cert_dir.
    rendered = rendered.replace(
        r"C:\tmp\nimbusops-p0\demo-tls-v2\server.pem",
        str(cert_dir / "server.pem"),
    )
    rendered = rendered.replace(
        r"C:\tmp\nimbusops-p0\demo-tls-v2\server.key",
        str(cert_dir / "server.key"),
    )
    # Replace release root to point inside isolated dir.
    rendered = rendered.replace(
        r"C:\Users\user\.local\share\opencode\worktree\2bef8e\full-mvp-integration\frontend\public\releases",
        str(dest_dir / "releases"),
    )
    # Replace HERE path.
    rendered = rendered.replace(
        r"C:\tmp\nimbusops-p0",
        str(dest_dir),
    )
    # Ensure ready message uses isolated port.
    rendered = rendered.replace(
        "HTTPS_ORIGIN_READY 127.0.0.1:28443",
        f"HTTPS_ORIGIN_READY 127.0.0.1:{ports['proxy']}",
    )

    out = dest_dir / "proxy-v2.py"
    out.write_text(rendered, encoding="utf-8")
    return out


def create_env(
    live_db: Path,
    dest: Path,
    ports: dict[str, int] | None = None,
) -> RehearsalEnv:
    """Create an isolated rehearsal environment rooted at *dest*.

    Copies *live_db* via sqlite3.backup(), writes an isolation marker,
    renders the proxy script with isolated ports, and writes a stub config.
    """
    if ports is None:
        ports = PORTS

    root = dest.resolve()
    root.mkdir(parents=True, exist_ok=True)

    # Write marker containing the absolute root path so remove_env can verify.
    marker = root / _MARKER
    marker.write_text(str(root), encoding="utf-8")

    # Copy DB (never open live_db for write).
    db_path = root / "demo-copy.sqlite3"
    _copy_db(live_db, db_path)

    # Write stub config referencing isolated ports.
    config: dict = {
        "isolated": True,
        "root": str(root),
        "ports": ports,
        "target": "127.0.0.1",
    }
    config_path = root / "config.json"
    atomic_write_json(config_path, config)

    # Render proxy script into isolated dir.
    proxy_path = _render_proxy(root, ports, cert_dir=root / "certs")

    return RehearsalEnv(
        root=root,
        db_path=db_path,
        config_path=config_path,
        proxy_path=proxy_path,
        ports=ports,
        target="127.0.0.1",
    )


def remove_env(env: RehearsalEnv) -> None:
    """Remove the isolated root created by create_env.

    Refuses if the marker is absent or its content does not match env.root.
    Removes only the isolated root tree — never touches anything outside it.
    """
    marker = env.root / _MARKER
    if not marker.exists():
        raise RuntimeError(
            f"marker {_MARKER!r} not found in {env.root} — refusing removal"
        )
    recorded = marker.read_text(encoding="utf-8").strip()
    if Path(recorded).resolve() != env.root.resolve():
        raise RuntimeError(
            f"marker content {recorded!r} does not match env.root {env.root} — refusing removal"
        )
    shutil.rmtree(env.root)


# ---------------------------------------------------------------------------
# CLI (Preflight Ruling R2)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create an isolated rehearsal environment.")
    parser.add_argument("--create", action="store_true", required=True, help="Create the environment.")
    parser.add_argument(
        "--live-db",
        type=Path,
        default=_LIVE_DB_DEFAULT,
        help="Path to the live DB (default: Global Constraints live DB path).",
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=ROOT / "rehearsal" / "runtime",
        help="Destination root for the isolated environment.",
    )
    args = parser.parse_args()

    env = create_env(args.live_db, args.dest)
    print(json.dumps({"root": str(env.root), "ports": env.ports}))

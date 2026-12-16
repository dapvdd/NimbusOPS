"""Tests for scripts/p0/always_on/rehearsal.py — Task 2 (TDD)."""
import socket
import sqlite3
import sys
from pathlib import Path

import pytest

# Mirror the import pattern from test_common.py (namespace packages, no __init__.py).
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

from scripts.p0.always_on.common import sha256_file
from scripts.p0.always_on.rehearsal import PORTS, RehearsalEnv, create_env, remove_env


def make_live_db(path):
    with sqlite3.connect(path) as db:
        db.execute("create table hosts (id text)")
        db.execute("insert into hosts values ('demo-host')")
    return path


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host paths (C:\\tmp\\nimbusops-p0); runs on the Windows P0 host, not Linux CI")
def test_create_env_copies_db_without_touching_live(tmp_path):
    live = make_live_db(tmp_path / "live.sqlite3")
    before = sha256_file(live)
    env = create_env(live, tmp_path / "iso")
    with sqlite3.connect(env.db_path) as conn:
        row = conn.execute("select id from hosts").fetchone()
    assert row == ("demo-host",)
    assert sha256_file(live) == before
    assert env.ports == PORTS and env.target == "127.0.0.1"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host paths (C:\\tmp\\nimbusops-p0); runs on the Windows P0 host, not Linux CI")
def test_foreign_listener_rejected(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", PORTS["proxy"]))
        with pytest.raises(RuntimeError, match="port.*occupied"):
            env.assert_ports_free()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host paths (C:\\tmp\\nimbusops-p0); runs on the Windows P0 host, not Linux CI")
def test_remove_env_requires_marker(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    (env.root / ".nimbusops-isolated").unlink()
    with pytest.raises(RuntimeError, match="marker"):
        remove_env(env)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host paths (C:\\tmp\\nimbusops-p0); runs on the Windows P0 host, not Linux CI")
def test_remove_env_cleans_isolated_root(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    assert env.root.exists()
    remove_env(env)
    assert not env.root.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host paths (C:\\tmp\\nimbusops-p0); runs on the Windows P0 host, not Linux CI")
def test_proxy_path_exists_and_has_isolated_ports(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    assert env.proxy_path.exists()
    text = env.proxy_path.read_text(encoding="utf-8")
    # Isolated backend port must appear; live port must not
    assert str(PORTS["backend"]) in text
    assert "53075" not in text
    assert str(PORTS["proxy"]) in text
    assert "28443" not in text


@pytest.mark.skipif(sys.platform != "win32", reason="Windows host paths (C:\\tmp\\nimbusops-p0); runs on the Windows P0 host, not Linux CI")
def test_rehearsal_env_dataclass_fields(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    assert isinstance(env, RehearsalEnv)
    assert env.root.is_dir()
    assert env.db_path.exists()
    assert env.config_path.exists()
    assert env.proxy_path.exists()
    assert env.ports == PORTS
    assert env.target == "127.0.0.1"

"""Tests for scripts/p0/always_on/common.py — Task 1 (TDD)."""
import json
import sys
from pathlib import Path

import pytest

# Allow importing common from the parent package directory.
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))

import scripts.p0.always_on.common as common
from scripts.p0.always_on.common import (
    REPO,
    append_event,
    atomic_write_json,
)


def test_atomic_write_json_is_all_or_nothing(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    atomic_write_json(target, {"a": 1})
    assert json.loads(target.read_text()) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))
    monkeypatch.setattr(common.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError, match="boom"):
        atomic_write_json(target, {"a": 2})
    assert json.loads(target.read_text()) == {"a": 1}


def test_append_event_is_jsonl_without_newline_injection(tmp_path):
    path = tmp_path / "events.jsonl"
    append_event(path, {"action": "RENEW\nBAD", "fingerprint": "aa"})
    record = json.loads(path.read_text().splitlines()[0])
    assert "\n" not in record["action"] and record["fingerprint"] == "aa"


def test_config_template_has_no_secret_keys():
    cfg = json.loads((REPO / "scripts/p0/always_on/config.template.json").read_text())
    flat = json.dumps(cfg).lower()
    assert all(word not in flat for word in ("token", "password", "pepper", "private_key"))


def test_append_event_sequential_lines_and_lock_sidecar(tmp_path):
    path = tmp_path / "events.jsonl"
    append_event(path, {"seq": 1, "action": "FIRST"})
    append_event(path, {"seq": 2, "action": "SECOND"})
    lines = path.read_text().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["seq"] == 1
    assert json.loads(lines[1])["seq"] == 2
    assert Path(str(path) + ".lock").exists()

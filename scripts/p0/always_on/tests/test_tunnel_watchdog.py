"""Tests for scripts/p0/always_on/tunnel_watchdog.py -- Task 7 (TDD)."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest

import scripts.p0.always_on.supervise as supervise
import scripts.p0.always_on.tunnel_watchdog as tunnel_watchdog
from scripts.p0.always_on.tunnel_watchdog import (
    TunnelState,
    _heartbeat_ssh_argv,
    _probe_heartbeat,
    backoff_delay,
    main,
    probe_status,
    reconcile,
)


@pytest.fixture
def watchdog_case(tmp_path):
    fail = lambda *a, **k: pytest.fail("unexpected process action")
    t0 = datetime(2026, 11, 28, tzinfo=timezone.utc)
    return SimpleNamespace(
        state=tmp_path / "tunnel-state.json",
        fail=fail,
        t0=t0,
        script=Path("scripts/p0/tunnels.ps1"),
        started=[],
    )


def test_parse_tunnel_labels(watchdog_case):
    runner = lambda *a, **k: CompletedProcess(
        a, 0, "reverse-28443=HEALTHY matched_pids=123\nlocal-53077=NOT_RUNNING\n", ""
    )
    assert probe_status(watchdog_case.script, runner=runner) == {
        "reverse-28443": "HEALTHY",
        "local-53077": "NOT_RUNNING",
    }


def test_duplicate_never_stopped(watchdog_case):
    actions = reconcile(
        watchdog_case.state,
        {"local-53077": "UNHEALTHY_OR_DUPLICATE"},
        start_fn=watchdog_case.fail,
        stop_fn=watchdog_case.fail,
    )
    assert actions and all(a["action"] == "ALERT" for a in actions)


def test_not_running_uses_backoff_then_start(watchdog_case):
    actions = reconcile(
        watchdog_case.state,
        {"local-53077": "NOT_RUNNING"},
        now=watchdog_case.t0,
        start_fn=lambda name: watchdog_case.started.append(name),
        stop_fn=watchdog_case.fail,
    )
    assert actions[0]["delay_s"] >= 5 and any(a["action"] == "START" for a in actions)


def test_two_healthy_probes_reset_backoff(watchdog_case):
    s = TunnelState("local-53077", "HEALTHY", 4, 80, None)
    assert (
        reconcile(
            watchdog_case.state,
            {"local-53077": "HEALTHY"},
            start_fn=watchdog_case.fail,
            stop_fn=watchdog_case.fail,
            prior=[s, s],
        )[0]["failures"]
        == 0
    )


def test_ownership_flags_reused_from_tunnels_ps1(watchdog_case):
    text = watchdog_case.script.read_text()
    for flag in ("StrictHostKeyChecking=yes", "UserKnownHostsFile=", "ExitOnForwardFailure=yes", "CreationDate"):
        assert flag in text


# ---------------------------------------------------------------------------
# Focused tests: R21 heartbeat, fail-closed parsing, R4 backoff, persistence
# ---------------------------------------------------------------------------


def test_heartbeat_argv_strict_flags_and_connect_timeout():
    seen: list[tuple[list[str], int | None]] = []

    def stub_runner(argv, timeout=None):
        seen.append((list(argv), timeout))
        return CompletedProcess(argv, 0, "", "")

    argv = _heartbeat_ssh_argv()
    assert argv[0] == r"C:\Windows\System32\OpenSSH\ssh.exe"
    assert "-N" in argv
    assert "-T" in argv
    assert "-F" in argv and argv[argv.index("-F") + 1] == "none"
    assert "-i" in argv and argv[argv.index("-i") + 1] == r"C:\Users\user\.ssh\nimbusops-acceptance"
    assert "-p" in argv and argv[argv.index("-p") + 1] == "22"
    assert argv[-1] == "ubuntuserver@192.168.56.107"
    for opt in (
        "BatchMode=yes",
        "IdentitiesOnly=yes",
        "IdentityAgent=none",
        "StrictHostKeyChecking=yes",
        r"UserKnownHostsFile=C:\Users\user\.ssh\known_hosts",
        "GlobalKnownHostsFile=/dev/null",
        "PasswordAuthentication=no",
        "KbdInteractiveAuthentication=no",
        "ForwardAgent=no",
        "ExitOnForwardFailure=yes",
        "ServerAliveInterval=10",
        "ServerAliveCountMax=3",
        "ConnectTimeout=8",
    ):
        assert opt in argv

    assert _probe_heartbeat(runner=stub_runner) is True
    assert seen == [(argv, 15)]


def test_probe_status_ignores_local_listener_and_fails_closed_on_nonzero_or_ambiguity(watchdog_case):
    with_listener = lambda *a, **k: CompletedProcess(
        a,
        0,
        "reverse-28443=HEALTHY matched_pids=123\n"
        "local-53077=UNHEALTHY_OR_DUPLICATE matched_pids=456,789\n"
        "local_listener=127.0.0.1:53077 owner_pid=456\n",
        "",
    )
    assert probe_status(watchdog_case.script, runner=with_listener) == {
        "reverse-28443": "HEALTHY",
        "local-53077": "UNHEALTHY_OR_DUPLICATE",
    }

    nonzero = lambda *a, **k: CompletedProcess(a, 1, "reverse-28443=HEALTHY\n", "mutex busy")
    with pytest.raises(RuntimeError):
        probe_status(watchdog_case.script, runner=nonzero)

    ambiguous = lambda *a, **k: CompletedProcess(a, 0, "reverse-28443=MAYBE matched_pids=1\n", "")
    with pytest.raises(RuntimeError):
        probe_status(watchdog_case.script, runner=ambiguous)

    empty = lambda *a, **k: CompletedProcess(a, 0, "\n", "")
    with pytest.raises(RuntimeError):
        probe_status(watchdog_case.script, runner=empty)

    duplicate_key = lambda *a, **k: CompletedProcess(
        a, 0, "reverse-28443=HEALTHY\nreverse-28443=NOT_RUNNING\n", ""
    )
    with pytest.raises(RuntimeError):
        probe_status(watchdog_case.script, runner=duplicate_key)


def test_reconcile_persists_state_with_desired_endpoints_and_two_probe_reset(watchdog_case):
    # Tick 1: both NOT_RUNNING -> starts requested, failures=1, next_delay=10
    reconcile(
        watchdog_case.state,
        {"reverse-28443": "NOT_RUNNING", "local-53077": "NOT_RUNNING"},
        now=watchdog_case.t0,
        start_fn=lambda name: watchdog_case.started.append(name),
        stop_fn=watchdog_case.fail,
    )
    assert watchdog_case.started == ["reverse-28443", "local-53077"]
    persisted = json.loads(watchdog_case.state.read_text(encoding="utf-8"))
    assert persisted["desired_endpoints"] == ["reverse-28443", "local-53077"]
    assert persisted["tunnels"]["local-53077"]["failures"] == 1
    assert persisted["tunnels"]["local-53077"]["next_delay_s"] == 10
    assert persisted["tunnels"]["local-53077"]["last_success_utc"] is None
    assert len(persisted["actions"]) >= 2
    assert "PRIVATE KEY" not in watchdog_case.state.read_text(encoding="utf-8")

    # Tick 2: first HEALTHY probe -> last_success recorded, failures NOT reset yet
    t1 = watchdog_case.t0.replace(minute=1)
    actions_1 = reconcile(
        watchdog_case.state,
        {"reverse-28443": "HEALTHY", "local-53077": "HEALTHY"},
        now=t1,
        start_fn=watchdog_case.fail,
        stop_fn=watchdog_case.fail,
    )
    assert all(a["failures"] == 1 for a in actions_1)

    # Tick 3: second consecutive HEALTHY probe -> failures reset to 0
    t2 = watchdog_case.t0.replace(minute=2)
    actions_2 = reconcile(
        watchdog_case.state,
        {"reverse-28443": "HEALTHY", "local-53077": "HEALTHY"},
        now=t2,
        start_fn=watchdog_case.fail,
        stop_fn=watchdog_case.fail,
    )
    assert all(a["failures"] == 0 for a in actions_2)
    persisted2 = json.loads(watchdog_case.state.read_text(encoding="utf-8"))
    assert persisted2["tunnels"]["reverse-28443"]["last_success_utc"] == t2.isoformat()
    assert persisted2["tunnels"]["local-53077"]["failures"] == 0
    assert persisted2["tunnels"]["local-53077"]["next_delay_s"] == 0


def test_backoff_delegates_to_supervise_and_tunnel_state_frozen(monkeypatch):
    assert [backoff_delay(n) for n in range(5)] == [5, 10, 20, 40, 80]
    assert backoff_delay(20) == 300
    monkeypatch.setattr(supervise, "backoff_delay", lambda n: 999.0)
    assert backoff_delay(0) == 999.0

    ts = TunnelState("local-53077", "HEALTHY", 0, 0.0, None)
    with pytest.raises((AttributeError, TypeError)):
        ts.failures = 1  # type: ignore[misc]


def test_default_start_uses_tunnels_ps1_never_direct_ssh(watchdog_case, monkeypatch):
    seen: list[tuple[list[str], int | None]] = []

    def stub_run(argv, timeout=30):
        seen.append((list(argv), timeout))
        return CompletedProcess(argv, 0, "local-53077=HEALTHY pid=321\n", "")

    monkeypatch.setattr(tunnel_watchdog, "run", stub_run)
    actions = reconcile(
        watchdog_case.state,
        {"local-53077": "NOT_RUNNING"},
        now=watchdog_case.t0,
        stop_fn=watchdog_case.fail,
    )
    assert any(a["action"] == "START" for a in actions)
    assert len(seen) == 1
    argv, timeout = seen[0]
    assert timeout is not None and timeout >= 90
    assert argv[0].lower() == "powershell"
    assert "-NonInteractive" in argv
    assert "-File" in argv and argv[argv.index("-File") + 1].endswith("tunnels.ps1")
    assert argv[-2:] == ["-Action", "start"]
    assert "ssh.exe" not in " ".join(argv).lower()


def test_unknown_label_and_single_healthy_after_failure_fail_safely(watchdog_case):
    unknown_actions = reconcile(
        watchdog_case.state,
        {"local-53077": "UNKNOWN_STATE"},
        now=watchdog_case.t0,
        start_fn=watchdog_case.fail,
        stop_fn=watchdog_case.fail,
    )
    assert len(unknown_actions) == 1
    assert unknown_actions[0]["action"] == "ALERT"

    prior_fail = [TunnelState("local-53077", "NOT_RUNNING", 4, 80, None)]
    first_ok = reconcile(
        watchdog_case.state,
        {"local-53077": "HEALTHY"},
        now=watchdog_case.t0,
        start_fn=watchdog_case.fail,
        stop_fn=watchdog_case.fail,
        prior=prior_fail,
    )
    assert first_ok[0]["failures"] == 4


def test_heartbeat_fails_closed_on_timeout_and_nonzero():
    def timeout_runner(*a, **k):
        raise subprocess.TimeoutExpired(cmd="ssh", timeout=15)

    assert _probe_heartbeat(runner=timeout_runner) is False
    assert _probe_heartbeat(runner=lambda *a, **k: CompletedProcess(a, 255, "", "closed")) is False


def test_probe_status_check_heartbeat_contract(watchdog_case):
    calls: list[list[str]] = []

    def ok_runner(argv, timeout=30):
        calls.append(list(argv))
        if argv[0].endswith("ssh.exe"):
            return CompletedProcess(argv, 0, "", "")
        return CompletedProcess(argv, 0, "reverse-28443=HEALTHY\nlocal-53077=HEALTHY\n", "")

    result = probe_status(watchdog_case.script, runner=ok_runner, check_heartbeat=True)
    assert result == {"reverse-28443": "HEALTHY", "local-53077": "HEALTHY"}
    assert len(calls) == 2
    assert calls[0][0] == r"C:\Windows\System32\OpenSSH\ssh.exe"
    assert "-N" in calls[0]

    def failing_hb(argv, timeout=30):
        if argv[0].endswith("ssh.exe"):
            return CompletedProcess(argv, 255, "", "unreachable")
        pytest.fail("tunnels.ps1 should not run when heartbeat fails")

    with pytest.raises(RuntimeError, match="heartbeat"):
        probe_status(watchdog_case.script, runner=failing_hb, check_heartbeat=True)


@pytest.mark.parametrize(
    "corrupt_json",
    [
        "[]",
        "null",
        '"just a string"',
        json.dumps({"tunnels": ["not", "a", "dict"]}),
        json.dumps(
            {
                "tunnels": {
                    "local-53077": {
                        "label": 123,
                        "failures": "not-an-int",
                        "consecutive_healthy": True,
                        "next_delay_s": "NaN",
                        "last_success_utc": 999,
                    }
                }
            }
        ),
    ],
)
def test_reconcile_recovers_from_non_dict_json_and_malformed_fields(watchdog_case, corrupt_json):
    watchdog_case.state.write_text(corrupt_json, encoding="utf-8")
    actions = reconcile(
        watchdog_case.state,
        {"local-53077": "HEALTHY"},
        now=watchdog_case.t0,
        start_fn=watchdog_case.fail,
        stop_fn=watchdog_case.fail,
    )
    assert len(actions) == 1
    assert actions[0]["action"] == "OK"
    assert actions[0]["failures"] == 0
    persisted = json.loads(watchdog_case.state.read_text(encoding="utf-8"))
    assert persisted["tunnels"]["local-53077"]["failures"] == 0
    assert persisted["tunnels"]["local-53077"]["next_delay_s"] == 0.0


def test_cli_tick_runs_probe_and_reconcile(tmp_path, monkeypatch):
    state = tmp_path / "tunnel-state.json"
    script = tmp_path / "tunnels.ps1"
    calls = []

    def fake_probe(script_arg, **kwargs):
        calls.append(("probe", Path(script_arg)))
        return {"reverse-28443": "HEALTHY", "local-53077": "HEALTHY"}

    def fake_reconcile(state_arg, status, **kwargs):
        calls.append(("reconcile", Path(state_arg), status))
        return [{"action": "OK"}]

    monkeypatch.setattr(tunnel_watchdog, "probe_status", fake_probe)
    monkeypatch.setattr(tunnel_watchdog, "reconcile", fake_reconcile)
    assert main(["--tick", "--state", str(state), "--script", str(script)]) == 0
    assert calls[0] == ("probe", script)
    assert calls[1][:2] == ("reconcile", state)
    assert calls[1][2] == {"reverse-28443": "HEALTHY", "local-53077": "HEALTHY"}


def test_cli_without_tick_is_nonzero_and_noop(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("no-flag CLI must not probe or reconcile")

    monkeypatch.setattr(tunnel_watchdog, "probe_status", fail)
    monkeypatch.setattr(tunnel_watchdog, "reconcile", fail)
    assert main([]) == 2


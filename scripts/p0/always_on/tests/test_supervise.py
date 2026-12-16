"""Tests for scripts/p0/always_on/supervise.py — Task 6 (TDD)."""
from __future__ import annotations

import json
import sys
import subprocess
from datetime import datetime, timedelta, timezone
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest

import scripts.p0.always_on.supervise as supervise
from scripts.p0.always_on.common import REPO, load_config
from scripts.p0.always_on.supervise import Component, Supervisor, backoff_delay


@pytest.fixture
def supervisor_case(tmp_path, monkeypatch):
    monkeypatch.setattr(supervise, "state_path", lambda name: tmp_path / "state" / name)
    monkeypatch.setattr(supervise, "log_path", lambda name: tmp_path / "logs" / name)
    config = {
        "components": [
            {
                "name": "backend",
                "probe": "GET http://127.0.0.1:54075/api/v1/health",
                "start": ("python", "-m", "uvicorn", "backend.app.main:app"),
                "stop": ("python", "-c", "graceful"),
                "port": 54075,
            }
        ]
    }
    t0 = datetime(2026, 11, 28, tzinfo=timezone.utc)
    failed = lambda *a, **k: CompletedProcess(a, 1, "", "probe failed")
    return SimpleNamespace(
        tmp=tmp_path,
        config=config,
        t0=t0,
        fake_runner=failed,
        foreign=CompletedProcess([], 0, "foreign listener", ""),
    )


def test_backoff_sequence_and_cap():
    assert [backoff_delay(n) for n in range(5)] == [5, 10, 20, 40, 80]
    assert backoff_delay(20) == 300


def test_crash_loop_escalates(supervisor_case):
    sup = Supervisor(supervisor_case.config, runner=supervisor_case.fake_runner)
    actions = [sup.tick(now=supervisor_case.t0 + timedelta(seconds=i)) for i in range(6)]
    assert actions[-1][0]["action"] == "ESCALATE"
    assert sum(a[0]["action"] == "RESTART" for a in actions) == 5


def test_supervisor_refuses_unowned_listener(supervisor_case):
    runner = lambda *a, **k: supervisor_case.foreign
    sup = Supervisor(supervisor_case.config, runner=runner)
    assert any(a["action"] == "ALERT" for a in sup.tick())


def test_status_never_mutates_db(supervisor_case):
    cfg = dict(supervisor_case.config)
    assert Supervisor(cfg).status()["mode"] == "read-only"


def test_status_makes_no_runner_calls_and_writes_no_files(supervisor_case):
    calls = []
    sup = Supervisor(
        supervisor_case.config,
        runner=lambda *a, **k: calls.append(a) or CompletedProcess(a, 0, "", ""),
    )
    report = sup.status()
    assert report["mode"] == "read-only"
    assert calls == []
    assert not (supervisor_case.tmp / "state").exists()
    assert not (supervisor_case.tmp / "logs").exists()


def test_component_is_frozen():
    comp = Component("backend", "http://127.0.0.1:54075/api/v1/health", ("python",), ("taskkill",), 54075)
    with pytest.raises((AttributeError, TypeError)):
        comp.name = "other"  # type: ignore[misc]


def test_http_and_https_probes_use_curl_without_insecure(supervisor_case):
    seen: list[list[str]] = []

    def runner(argv, *a, **k):
        seen.append(list(argv))
        return CompletedProcess(argv, 0, '{"status": "ok"}', "")

    cfg = {
        "components": [
            {"name": "proxy", "probe": "https://127.0.0.1:29443/api/v1/health", "start": None, "stop": None, "port": None},
            {"name": "fe", "probe": "GET http://127.0.0.1:54076/", "start": None, "stop": None, "port": None},
        ]
    }
    sup = Supervisor(cfg, runner=runner)
    actions = sup.tick(now=supervisor_case.t0)
    assert all(a["action"] == "OK" for a in actions)
    assert len(seen) == 2
    for argv in seen:
        assert argv[0] == "curl"
        assert "-k" not in argv and "--insecure" not in argv
    assert seen[0][-1] == "https://127.0.0.1:29443/api/v1/health"
    assert seen[1][-1] == "http://127.0.0.1:54076/"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Schannel/detached-process semantics; runs on the Windows P0 host, not Linux CI")
def test_https_curl_probe_trusts_bundle_and_skips_only_revocation(supervisor_case):
    seen: list[list[str]] = []
    bundle = supervisor_case.tmp / "pki" / "bundles" / "current.pem"
    bundle.parent.mkdir(parents=True)
    bundle.write_text("dummy bundle", encoding="utf-8")

    def runner(argv, *a, **k):
        seen.append(list(argv))
        return CompletedProcess(argv, 0, '{"status":"ok"}', "")

    cfg = {
        "components": [
            {"name": "proxy", "probe": "https://127.0.0.1:29443/api/v1/health", "start": None, "stop": None, "port": None},
            {"name": "fe", "probe": "GET http://127.0.0.1:54076/", "start": None, "stop": None, "port": None},
        ]
    }
    sup = Supervisor(
        cfg,
        state_file=supervisor_case.tmp / "state" / "supervisor-state.json",
        runner=runner,
    )
    assert all(a["action"] == "OK" for a in sup.tick(now=supervisor_case.t0))

    https_argv, http_argv = seen
    # Chain and hostname verification stay on; only Schannel CRL/OCSP lookup is skipped.
    assert "--ssl-no-revoke" in https_argv
    assert "--cacert" in https_argv and str(bundle) in https_argv
    assert "-k" not in https_argv and "--insecure" not in https_argv
    assert "--ssl-no-revoke" not in http_argv and "--cacert" not in http_argv
    assert https_argv[-1] == "https://127.0.0.1:29443/api/v1/health"
    assert http_argv[-1] == "http://127.0.0.1:54076/"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Schannel/detached-process semantics; runs on the Windows P0 host, not Linux CI")
def test_detached_start_spawns_long_running_child_from_repo_root(supervisor_case, monkeypatch):
    spawned = []

    class FakePopen:
        def __init__(self, argv, **kwargs):
            spawned.append((list(argv), kwargs))

    monkeypatch.setattr(supervise.subprocess, "Popen", FakePopen)
    cfg = dict(supervisor_case.config, detached_start=True)
    cfg["start_env"] = {"NIMBUSOPS_DATABASE_URL": "sqlite:///isolated/demo.sqlite3"}
    sup = Supervisor(cfg, runner=supervisor_case.fake_runner)
    assert sup.tick(now=supervisor_case.t0)[0]["action"] == "RESTART"
    assert spawned
    argv, kwargs = spawned[0]
    assert argv == ["python", "-m", "uvicorn", "backend.app.main:app"]
    assert kwargs["cwd"] == str(REPO)
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["creationflags"] != 0
    assert kwargs["env"]["NIMBUSOPS_DATABASE_URL"] == "sqlite:///isolated/demo.sqlite3"


def test_sqlite_probe_reads_fresh_telemetry_read_only(tmp_path, supervisor_case):
    import sqlite3

    db = tmp_path / "demo.sqlite3"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE hosts (last_telemetry_at TEXT)")
    conn.executemany(
        "INSERT INTO hosts VALUES (?)",
        [
            ((supervisor_case.t0 - timedelta(seconds=15)).isoformat(),),
            ((supervisor_case.t0 - timedelta(seconds=900)).isoformat(),),
        ],
    )
    conn.commit()
    conn.close()

    cfg = {
        "live_db": str(db),
        "components": [
            {"name": "telemetry", "probe": "sqlite:live_db#last_telemetry_at", "start": None, "stop": None, "port": None}
        ],
    }
    assert Supervisor(cfg).tick(now=supervisor_case.t0)[0]["action"] == "OK"

    before = db.stat().st_mtime_ns
    bad = dict(cfg, components=[{"name": "telemetry", "probe": "sqlite:live_db#password", "start": None, "stop": None, "port": None}])
    assert Supervisor(bad).tick(now=supervisor_case.t0)[0]["action"] == "ALERT"
    assert db.stat().st_mtime_ns == before


def test_process_probe_uses_get_ciminstance(supervisor_case):
    seen: list[list[str]] = []

    def runner(argv, *a, **k):
        seen.append(list(argv))
        return CompletedProcess(argv, 0, "4321\n", "")

    cfg = {
        "components": [
            {
                "name": "worker",
                "probe": "process:backend.app.provisioning.worker",
                "start": ("python", "-m", "backend.app.provisioning.worker"),
                "stop": ("taskkill", "/F", "/PID", "{pid}"),
                "port": None,
            }
        ]
    }
    sup = Supervisor(cfg, runner=runner)
    actions = sup.tick(now=supervisor_case.t0)
    assert actions[0]["action"] == "OK"
    assert seen[0][0].lower() == "powershell"
    joined = " ".join(seen[0])
    assert "Get-CimInstance" in joined
    assert "$_.ProcessId -ne $PID" in joined
    assert "backend.app.provisioning.worker" in joined


def test_read_api_probe_checks_json_field_freshness(supervisor_case):
    fresh_ts = (supervisor_case.t0 - timedelta(seconds=15)).isoformat()
    stale_ts = (supervisor_case.t0 - timedelta(seconds=900)).isoformat()

    def runner_fresh(argv, *a, **k):
        assert "-k" not in argv and "--insecure" not in argv
        return CompletedProcess(argv, 0, json.dumps([{"id": "demo", "last_telemetry_at": fresh_ts}]), "")

    def runner_stale(argv, *a, **k):
        return CompletedProcess(argv, 0, json.dumps([{"id": "demo", "last_telemetry_at": stale_ts}]), "")

    cfg = {
        "components": [
            {
                "name": "telemetry",
                "probe": "read-api:http://127.0.0.1:54075/api/v1/hosts#last_telemetry_at",
                "start": None,
                "stop": None,
                "port": None,
            }
        ]
    }
    assert Supervisor(cfg, runner=runner_fresh).tick(now=supervisor_case.t0)[0]["action"] == "OK"
    assert Supervisor(cfg, runner=runner_stale).tick(now=supervisor_case.t0)[0]["action"] == "ALERT"


@pytest.mark.parametrize(
    "probe",
    [
        "ssh-ro:systemctl is-active nimbusops-agent-demo.service",
        "ssh://ubuntuserver@192.168.56.107:systemctl is-active nimbusops-agent-demo.service",
    ],
)
def test_ssh_probe_strict_flags_and_no_dash_n(supervisor_case, probe):
    seen: list[list[str]] = []

    def runner(argv, *a, **k):
        seen.append(list(argv))
        return CompletedProcess(argv, 0, "active\n", "")

    cfg = {
        "ssh_exe": r"C:\Windows\System32\OpenSSH\ssh.exe",
        "ssh_key": r"C:\Users\user\.ssh\nimbusops-acceptance",
        "known_hosts": r"C:\Users\user\.ssh\known_hosts",
        "guest_host": "192.168.56.107",
        "guest_port": 22,
        "guest_user": "ubuntuserver",
        "components": [{"name": "agent", "probe": probe, "start": None, "stop": None, "port": None}],
    }
    actions = Supervisor(cfg, runner=runner).tick(now=supervisor_case.t0)
    assert actions[0]["action"] == "OK"
    argv = seen[0]
    assert argv[0] == r"C:\Windows\System32\OpenSSH\ssh.exe"
    assert "-N" not in argv
    for flag in (
        "-F",
        "none",
        "-T",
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
    ):
        assert flag in argv
    assert "ubuntuserver@192.168.56.107" in argv
    assert "systemctl is-active nimbusops-agent-demo.service" in argv


@pytest.mark.parametrize("bad_probe", ["ftp://127.0.0.1/x", "exec:rm -rf", "unknown:foo", ""])
def test_unknown_probe_scheme_fails_closed_with_alert(supervisor_case, bad_probe):
    called = []
    cfg = {
        "components": [
            {
                "name": "backend",
                "probe": bad_probe,
                "start": ("python", "-m", "uvicorn", "backend.app.main:app"),
                "stop": ("taskkill", "/F", "/PID", "{pid}"),
                "port": 54075,
            }
        ]
    }
    sup = Supervisor(cfg, runner=lambda *a, **k: called.append(a) or CompletedProcess(a, 0, "", ""))
    actions = sup.tick(now=supervisor_case.t0)
    assert actions[0]["action"] == "ALERT"
    assert called == []


def test_owned_listener_allows_ok_and_mismatch_alerts_without_restart(supervisor_case):
    seen: list[list[str]] = []

    def owned_runner(argv, *a, **k):
        seen.append(list(argv))
        if argv[0] == "curl":
            return CompletedProcess(argv, 0, '{"status":"ok"}', "")
        payload = [{"pid": 9876, "name": "python.exe", "cmdline": "python -m uvicorn backend.app.main:app --port 54075"}]
        return CompletedProcess(argv, 0, json.dumps(payload), "")

    sup = Supervisor(supervisor_case.config, runner=owned_runner)
    actions = sup.tick(now=supervisor_case.t0)
    assert actions[0]["action"] == "OK"
    assert any("Get-NetTCPConnection" in " ".join(c) for c in seen)

    mismatch_calls: list[list[str]] = []

    def mismatch_runner(argv, *a, **k):
        mismatch_calls.append(list(argv))
        if argv[0] == "curl":
            return CompletedProcess(argv, 0, '{"status":"ok"}', "")
        payload = [{"pid": 1111, "name": "nginx.exe", "cmdline": "nginx -g daemon off"}]
        return CompletedProcess(argv, 0, json.dumps(payload), "")

    sup2 = Supervisor(supervisor_case.config, runner=mismatch_runner)
    actions2 = sup2.tick(now=supervisor_case.t0)
    assert actions2[0]["action"] == "ALERT"
    assert not any("uvicorn" in " ".join(c) for c in mismatch_calls)


def test_graceful_stop_substitutes_known_pid_before_start(supervisor_case):
    calls: list[list[str]] = []
    healthy = True

    def runner(argv, *a, **k):
        calls.append(list(argv))
        if argv[0] == "curl":
            return CompletedProcess(argv, 0 if healthy else 1, '{"status":"ok"}' if healthy else "", "")
        if "Get-NetTCPConnection" in " ".join(argv):
            return CompletedProcess(
                argv,
                0,
                json.dumps([{"pid": 5555, "name": "python.exe", "cmdline": "python -m uvicorn backend.app.main:app"}]),
                "",
            )
        return CompletedProcess(argv, 0, "", "")

    cfg = {
        "components": [
            {
                "name": "backend",
                "probe": "GET http://127.0.0.1:54075/api/v1/health",
                "start": ("python", "-m", "uvicorn", "backend.app.main:app"),
                "stop": ("taskkill", "/F", "/PID", "{pid}"),
                "port": 54075,
            }
        ]
    }
    sup = Supervisor(cfg, runner=runner)
    assert sup.tick(now=supervisor_case.t0)[0]["action"] == "OK"
    healthy = False
    calls.clear()
    res = sup.tick(now=supervisor_case.t0 + timedelta(seconds=30))
    assert res[0]["action"] == "RESTART"
    assert ["taskkill", "/F", "/PID", "5555"] in calls
    stop_idx = calls.index(["taskkill", "/F", "/PID", "5555"])
    start_idx = calls.index(["python", "-m", "uvicorn", "backend.app.main:app"])
    assert stop_idx < start_idx


def test_template_config_seven_components_and_state_persistence(tmp_path, monkeypatch):
    monkeypatch.setattr(supervise, "state_path", lambda name: tmp_path / "state" / name)
    monkeypatch.setattr(supervise, "log_path", lambda name: tmp_path / "logs" / name)
    cfg = load_config(REPO / "scripts/p0/always_on/config.template.json")
    # Keep this test independent of live processes and live telemetry freshness.
    cfg["live_db"] = str(tmp_path / "missing.sqlite3")
    cfg["detached_start"] = False
    sup = Supervisor(cfg, runner=lambda argv, *a, **k: CompletedProcess(argv, 1, "", "down"))
    assert set(sup.status()["components"]) == {
        "backend",
        "worker",
        "frontend",
        "proxy",
        "tunnel",
        "agent",
        "telemetry",
    }
    actions = sup.tick(now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    by_name = {a["component"]: a for a in actions}
    assert by_name["agent"]["action"] == "ALERT"
    assert by_name["telemetry"]["action"] == "ALERT"
    assert by_name["backend"]["action"] == "RESTART"
    state_file = tmp_path / "state" / "supervisor-state.json"
    assert state_file.exists()
    persisted = json.loads(state_file.read_text(encoding="utf-8"))
    assert set(persisted["components"]) == set(sup.status()["components"])
    assert (tmp_path / "logs" / "backend.jsonl").exists()


def test_crash_loop_window_expires_after_600s(supervisor_case):
    sup = Supervisor(supervisor_case.config, runner=supervisor_case.fake_runner)
    for i in range(5):
        assert sup.tick(now=supervisor_case.t0 + timedelta(seconds=i))[0]["action"] == "RESTART"
    assert sup.tick(now=supervisor_case.t0 + timedelta(seconds=10))[0]["action"] == "ESCALATE"
    later = sup.tick(now=supervisor_case.t0 + timedelta(seconds=601))
    assert later[0]["action"] == "RESTART"


def test_per_component_log_rotation(supervisor_case, monkeypatch):
    monkeypatch.setattr(supervise, "_MAX_LOG_BYTES", 200)
    sup = Supervisor(supervisor_case.config, runner=supervisor_case.fake_runner)
    for i in range(5):
        sup.tick(now=supervisor_case.t0 + timedelta(seconds=i))
    assert (supervisor_case.tmp / "logs" / "backend.jsonl").exists()
    assert (supervisor_case.tmp / "logs" / "backend.jsonl.1").exists()


def test_probe_timeout_triggers_restart_not_crash(supervisor_case):
    import subprocess

    def timeout_runner(argv, *a, **k):
        raise subprocess.TimeoutExpired(argv, 5)

    sup = Supervisor(supervisor_case.config, runner=timeout_runner)
    actions = sup.tick(now=supervisor_case.t0)
    assert actions[0]["action"] == "RESTART"
    assert actions[0]["reason"] == "probe_exec_error"


def test_strict_ownership_rejects_rogue_uvicorn_loose_start_and_stem_prefix(supervisor_case):
    def make_runner(proc_name: str, cmdline: str):
        def _runner(argv, *a, **k):
            if argv[0] == "curl":
                return CompletedProcess(argv, 0, '{"status":"ok"}', "")
            return CompletedProcess(argv, 0, json.dumps([{"pid": 2222, "name": proc_name, "cmdline": cmdline}]), "")
        return _runner

    # Rogue uvicorn module on backend port 54075
    sup_rogue = Supervisor(
        supervisor_case.config,
        runner=make_runner("python.exe", "python -m uvicorn rogue:app --port 54075"),
    )
    assert sup_rogue.tick(now=supervisor_case.t0)[0]["action"] == "ALERT"

    # Executable stem prefix spoofing (python_other.exe instead of python.exe)
    sup_prefix = Supervisor(
        supervisor_case.config,
        runner=make_runner("python_other.exe", "python_other -m uvicorn backend.app.main:app"),
    )
    assert sup_prefix.tick(now=supervisor_case.t0)[0]["action"] == "ALERT"

    # Loose 'start' arg on powershell for tunnel without tunnels.ps1
    tunnel_cfg = {
        "components": [
            {
                "name": "tunnel",
                "probe": "https://127.0.0.1:28443/api/v1/health",
                "start": ("powershell", "-NonInteractive", "-File", r"scripts\p0\tunnels.ps1", "start"),
                "stop": ("powershell", "-NonInteractive", "-File", r"scripts\p0\tunnels.ps1", "stop"),
                "port": 53077,
            }
        ]
    }
    sup_tunnel_loose = Supervisor(
        tunnel_cfg,
        runner=make_runner("powershell.exe", "powershell -Command start"),
    )
    assert sup_tunnel_loose.tick(now=supervisor_case.t0)[0]["action"] == "ALERT"


def test_read_api_accepts_naive_now(supervisor_case):
    naive_now = datetime(2026, 11, 28, 12, 0, 0)
    fresh_ts = "2026-11-28T11:59:45Z"
    cfg = {
        "components": [
            {
                "name": "telemetry",
                "probe": "read-api:http://127.0.0.1:54075/api/v1/hosts#last_telemetry_at",
                "start": None,
                "stop": None,
                "port": None,
            }
        ]
    }
    runner = lambda argv, *a, **k: CompletedProcess(
        argv, 0, json.dumps([{"id": "demo", "last_telemetry_at": fresh_ts}]), ""
    )
    actions = Supervisor(cfg, runner=runner).tick(now=naive_now)
    assert actions[0]["action"] == "OK"


def test_status_prunes_expired_restarts_after_600s(supervisor_case, monkeypatch):
    sup = Supervisor(supervisor_case.config, runner=supervisor_case.fake_runner)
    for i in range(5):
        sup.tick(now=supervisor_case.t0 + timedelta(seconds=i))
    monkeypatch.setattr(supervise, "utc_now", lambda: supervisor_case.t0 + timedelta(seconds=605))
    report = sup.status()
    assert report["components"]["backend"]["restarts_in_window"] == 0


def test_cli_restart_non_restartable_returns_nonzero(tmp_path, capsys):
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(
        json.dumps(
            {
                "components": [
                    {"name": "agent", "probe": "ssh-ro:true", "start": None, "stop": None, "port": None}
                ]
            }
        ),
        encoding="utf-8",
    )
    rc = supervise.main(["--config", str(cfg_path), "--restart", "agent"])
    err = capsys.readouterr().err
    assert rc != 0
    assert "not restartable" in err


def test_cli_loop_runs_forever_with_config_interval(tmp_path, monkeypatch):
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(
        json.dumps(
            {
                "components": [],
                "thresholds": {"health_interval_s": 7},
            }
        ),
        encoding="utf-8",
    )
    calls = []
    monkeypatch.setattr(
        supervise.Supervisor,
        "run_forever",
        lambda self, interval_s=30: calls.append(interval_s),
    )
    assert supervise.main(["--config", str(cfg_path), "--loop"]) == 0
    assert calls == [7]



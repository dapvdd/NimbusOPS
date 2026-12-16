"""Audit regression tests: agent + executor findings.

Covers: plain-HTTP rejection, managed-only/bounded/honest inventory,
journal-before-execution + corrupt-journal quarantine, executor timeout
classification, strict payload validation, availability cache TTL, PAUSED
remove, container hardening argv, ID-based TOCTOU, degraded HTTP result,
stale docker_enabled fail-closed, heartbeat/execution thread separation,
explicit platform pull, no token argv, loopback app_url marking, and
config range validation.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time

import pytest

from agent.nimbusops_agent.config import Config, ConfigError
from agent.nimbusops_agent.docker_exec import DockerExecutor
from agent.nimbusops_agent.worker import (
    CommandWorker,
    FileOutcomeStore,
    SenderCommandAdapter,
    WorkerOutcome,
)
from agent.tests.test_docker_exec import FAKE_CONTAINER_ID, FakeRunner, NGINX_TEMPLATE

OWNED = {"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"}


# --------------------------------------------------------------- HTTP policy

@pytest.mark.parametrize("url", [
    "http://192.168.1.10:8000", "http://ops.example.com:8000",
    "http://10.0.0.5:8000", "http://[2001:db8::1]:8000",
])
def test_http_non_loopback_rejected(tmp_path, url):
    with pytest.raises(ConfigError, match="plain HTTP"):
        Config(server_url=url, enrollment_token="t", state_file=tmp_path / "a.json")


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000", "http://127.5.0.9:8000",
    "http://localhost:8000", "http://[::1]:8000", "https://ops.example.com",
])
def test_http_loopback_and_https_allowed(tmp_path, url):
    cfg = Config(server_url=url, enrollment_token="t", state_file=tmp_path / "a.json")
    assert cfg.server_url == url


def test_http_non_loopback_explicit_opt_in_warns(tmp_path, capsys):
    cfg = Config(server_url="http://192.168.1.10:8000", enrollment_token="t",
                 state_file=tmp_path / "a.json", allow_insecure_http=True)
    assert cfg.allow_insecure_http is True
    assert "WARNING" in capsys.readouterr().err


def test_ca_bundle_with_http_rejected_even_loopback(tmp_path):
    with pytest.raises(ConfigError, match="ca_bundle requires"):
        Config(server_url="http://127.0.0.1:8000", enrollment_token="t",
               state_file=tmp_path / "a.json", ca_bundle="/tmp/ca.pem")


def test_config_rejects_bad_hostname_state_and_interval(tmp_path):
    with pytest.raises(ConfigError):
        Config(server_url="https://x", enrollment_token="t", hostname="bad host!",
               state_file=tmp_path / "a.json")
    with pytest.raises(ConfigError):
        Config(server_url="https://x", enrollment_token="t", state_file=tmp_path)
    for bad in (True, float("nan"), float("inf"), "30"):
        with pytest.raises(ConfigError):
            Config(server_url="https://x", enrollment_token="t", interval=bad,
                   state_file=tmp_path / "a.json")


def test_no_token_argv_option(monkeypatch, tmp_path):
    from nimbusops_agent import main as agent_main

    monkeypatch.setenv("NIMBUSOPS_AGENT_ENROLLMENT_TOKEN", "")
    monkeypatch.delenv("NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN", raising=False)
    # Abbreviations must not resurrect a token argv option either.
    with pytest.raises(SystemExit):
        agent_main.main(["--enrollment-token", "secret",
                         "--state-file", str(tmp_path / "a.json")])
    with pytest.raises(SystemExit):
        agent_main.main(["--bootstrap-token", "secret",
                         "--state-file", str(tmp_path / "a.json")])


# --------------------------------------------------------------- inventory

def _inventory_executor(ps_out):
    def runner(argv, timeout):
        if argv[:2] == ["docker", "version"]:
            return 0, "27.0", ""
        if argv[:2] == ["docker", "ps"]:
            assert "--filter" in argv
            assert "label=nimbusops.managed=true" in argv
            return 0, ps_out, ""
        return 0, "", ""
    return DockerExecutor(runner=runner)


def test_inventory_malformed_rows_are_incomplete_not_clean_success():
    ps_out = (
        '{"ID":"a1","Names":"nimbusops-x","Image":"nginx","State":"running",'
        '"Labels":"nimbusops.managed=true,nimbusops.deployment=d1"}\n'
        "{not json\n"
        '{"Names":"missing-id"}\n'
    )
    result = _inventory_executor(ps_out).execute({"op_type": "INVENTORY"})
    assert result["status"] == "UNKNOWN"
    assert result["error_code"] == "INVENTORY_INCOMPLETE"
    assert result["result"]["incomplete"] is True
    assert result["result"]["malformed_count"] == 2
    assert len(result["result"]["containers"]) == 1


def test_inventory_bounded_count_truncates_honestly():
    rows = "\n".join(
        json.dumps({"ID": f"id{i}", "Names": f"nimbusops-{i}", "Image": "nginx",
                    "State": "running",
                    "Labels": "nimbusops.managed=true,nimbusops.deployment=d1"})
        for i in range(150)
    )
    result = _inventory_executor(rows).execute({"op_type": "INVENTORY"})
    assert result["result"]["truncated"] is True
    assert result["result"]["incomplete"] is True
    assert len(result["result"]["containers"]) == 100
    assert result["status"] == "UNKNOWN"


# --------------------------------------------------------------- worker journal

class _Http:
    def __init__(self, commands):
        self.docker_enabled = True
        self._commands = list(commands)
        self.results = []

    def poll(self):
        cmds, self._commands = self._commands, []
        return {"commands": cmds}

    def submit_result(self, op_id, payload):
        self.results.append((op_id, payload))
        return True, "ok"


class _Executor:
    def __init__(self):
        self.executed = []

    def execute(self, cmd):
        self.executed.append(cmd["id"])
        return {"status": "SUCCEEDED", "result": {"container_state": "RUNNING"}}


_CMD = {"id": "op-1", "op_type": "DEPLOY", "deployment_id": "dep-1",
        "claim_generation": 1, "template": dict(NGINX_TEMPLATE)}


def test_store_put_failure_blocks_execution_and_seen():
    """Journal unwritable -> no execution, not marked seen, TRANSIENT_ERROR;
    once the journal recovers the same op executes exactly once."""
    class FlakyStore:
        healthy = True

        def __init__(self):
            self.data = {}
            self.fail = True

        def pending(self):
            return dict(self.data)

        def put(self, op_id, result):
            if self.fail:
                self.healthy = False
                raise OSError("disk full")
            self.healthy = True
            self.data[op_id] = result

        def remove(self, op_id):
            self.data.pop(op_id, None)

    store = FlakyStore()
    http = _Http([dict(_CMD)])
    ex = _Executor()
    worker = CommandWorker(http=http, executor=ex, outcome_store=store,
                           sleep_fn=lambda _: None)
    assert worker.poll_once() == WorkerOutcome.TRANSIENT_ERROR
    assert ex.executed == [], "must not execute without a journal"
    assert "op-1" not in worker._seen
    assert http.results == []

    store.fail = False
    http._commands = [dict(_CMD)]
    assert worker.poll_once() == WorkerOutcome.EXECUTED
    assert ex.executed == ["op-1"]
    assert http.results[0][1]["status"] == "SUCCEEDED"


def test_corrupt_journal_quarantine_keeps_worker_functional(tmp_path):
    path = tmp_path / "pending-results.json"
    path.write_text("{corrupt", encoding="utf-8")
    store = FileOutcomeStore(path)
    assert store.quarantined_path is not None and store.quarantined_path.exists()
    http = _Http([dict(_CMD)])
    ex = _Executor()
    worker = CommandWorker(http=http, executor=ex, outcome_store=store,
                           sleep_fn=lambda _: None)
    assert worker.poll_once() == WorkerOutcome.EXECUTED
    assert ex.executed == ["op-1"]


def test_intent_only_journal_reconciles_unknown_without_reexecuting(tmp_path):
    path = tmp_path / "pending-results.json"
    store = FileOutcomeStore(path)
    store.put("op-1", {"status": "UNKNOWN", "error_code": "EXECUTION_IN_PROGRESS",
                       "_intent": True, "claim_generation": 1})
    http = _Http([dict(_CMD, claim_generation=2)])
    ex = _Executor()
    worker = CommandWorker(http=http, executor=ex,
                           outcome_store=FileOutcomeStore(path),
                           sleep_fn=lambda _: None)
    worker.poll_once()
    assert ex.executed == []
    assert http.results[0][1]["status"] == "UNKNOWN"
    assert http.results[0][1]["error_code"] == "OUTCOME_JOURNAL_INCOMPLETE"
    assert http.results[0][1]["claim_generation"] == 2


def test_pending_dead_letter_and_backoff():
    class FailHttp(_Http):
        def submit_result(self, op_id, payload):
            self.results.append((op_id, payload))
            return False, "down"

    now = [1000.0]
    http = FailHttp([dict(_CMD)])
    worker = CommandWorker(http=http, executor=_Executor(), sleep_fn=lambda _: None,
                           max_delivery_cycles=4, retry_delay=1.0,
                           monotonic_fn=lambda: now[0])
    worker.poll_once()  # execute + delivery fails (3 attempts)
    attempts = len(http.results)
    for _ in range(6):
        now[0] += 1000.0  # jump past any backoff
        http._commands = []
        worker.poll_once()
    assert worker.dead_letter_ids == ["op-1"]
    final_attempts = len(http.results)
    now[0] += 1000.0
    worker.poll_once()
    assert len(http.results) == final_attempts, "dead-letter must not retry forever"
    assert final_attempts > attempts


def test_seen_is_bounded():
    http = _Http([])
    worker = CommandWorker(http=http, executor=_Executor(), sleep_fn=lambda _: None,
                           max_seen=16)
    for i in range(40):
        http._commands = [dict(_CMD, id=f"op-{i}")]
        worker.poll_once()
    assert len(worker._seen) <= 16


def test_stale_docker_enabled_fails_closed():
    class Sender:
        docker_enabled = True
        docker_enabled_at = 0.0
        docker_enabled_ttl = 90.0

        def poll_commands(self):
            return {"commands": [dict(_CMD)]}

        def submit_command_result(self, op_id, payload):
            self.payload = payload
            return True, "ok"

    sender = Sender()
    adapter = SenderCommandAdapter(sender, monotonic_fn=lambda: 10_000.0)
    assert adapter.docker_enabled is None  # stale verdict -> unknown
    ex = _Executor()
    worker = CommandWorker(http=adapter, executor=ex, sleep_fn=lambda _: None)
    worker.poll_once()
    assert ex.executed == []
    assert sender.payload["error_code"] == "DOCKER_DISABLED"
    # Fresh verdict executes.
    fresh = SenderCommandAdapter(sender, monotonic_fn=lambda: 10.0)
    assert fresh.docker_enabled is True


# --------------------------------------------------------------- executor

def test_real_timeout_expired_classified_timeout():
    def runner(argv, timeout):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=timeout)

    outcome = DockerExecutor(runner=runner).execute(
        {"op_type": "DEPLOY", "deployment_id": "dep-1", "template": dict(NGINX_TEMPLATE)})
    assert outcome["status"] == "UNKNOWN"
    assert outcome["error_code"] == "TIMEOUT"


def test_subprocess_runner_propagates_timeout_expired(monkeypatch):
    import agent.nimbusops_agent.docker_exec as de

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="docker", timeout=1)

    monkeypatch.setattr(de.subprocess, "run", boom)
    with pytest.raises(subprocess.TimeoutExpired):
        DockerExecutor._subprocess_runner(["docker", "pull", "x"], 1.0)


@pytest.mark.parametrize("patch", [
    {"host_port": 80}, {"host_port": 1023}, {"host_port": 65536},
    {"host_port": 0}, {"host_port": True}, {"host_port": "18080"},
    {"host_port": 18080.5}, {"container_port": 0}, {"container_port": 65536},
    {"container_port": False}, {"container_name": "evil"},
    {"container_name": "nimbusops-X"}, {"container_name": 123},
    {"container_name": "nimbusops-x;id"},
])
def test_deploy_payload_validation_before_docker(patch):
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        return 0, "27.0", ""

    template = dict(NGINX_TEMPLATE, **patch)
    outcome = DockerExecutor(runner=runner).execute(
        {"op_type": "DEPLOY", "deployment_id": "dep-1", "template": template})
    assert outcome["status"] == "FAILED", patch
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"
    assert calls == [], f"validation must precede Docker: {patch}"


@pytest.mark.parametrize("dep", ["", None, 123, "dep 1", "-dep", "dep;id", "d" * 200])
def test_deployment_id_validation(dep):
    outcome = DockerExecutor(runner=FakeRunner()).execute(
        {"op_type": "START", "deployment_id": dep,
         "template": {"container_name": "nimbusops-x"}})
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"


def test_availability_cache_ttl_and_failure_not_cached():
    now = [0.0]
    state = {"daemon": True}
    probes = []

    def runner(argv, timeout):
        probes.append(argv)
        if not state["daemon"]:
            return 1, "", "Cannot connect to the Docker daemon"
        return 0, "27.0", ""

    ex = DockerExecutor(runner=runner, availability_ttl_seconds=30,
                        monotonic_fn=lambda: now[0])
    ex.ensure_available()
    ex.ensure_available()
    assert len(probes) == 1, "fresh cache must not re-probe"
    now[0] = 31.0
    state["daemon"] = False
    with pytest.raises(Exception, match="docker version failed"):
        ex.ensure_available()  # stale cache re-probed, accurate error
    state["daemon"] = True
    ex.ensure_available()  # failure was not cached permanently


def test_remove_paused_container_unpauses_stops_removes_by_id():
    runner = FakeRunner(inspect_labels=dict(OWNED), inspect_state="paused",
                        results=[(0, "27.0", "")])
    outcome = DockerExecutor(runner=runner).execute(
        {"op_type": "REMOVE", "deployment_id": "dep-1",
         "template": {"container_name": NGINX_TEMPLATE["container_name"]}})
    assert outcome["status"] == "SUCCEEDED", outcome
    verbs = [c[1] for c in runner.calls]
    assert verbs.index("unpause") < verbs.index("stop") < verbs.index("rm")
    for call in runner.calls:
        if call[1] in ("unpause", "stop", "rm"):
            assert call[2] == FAKE_CONTAINER_ID


def test_deploy_hardening_platform_and_loopback_marking(monkeypatch):
    runner = FakeRunner(results=[(0, "27.0", ""), (0, "", ""), (0, "", "")])
    ex = DockerExecutor(runner=runner, probe_deadline_seconds=0)
    monkeypatch.setattr(ex, "probe_status", lambda port, timeout=5.0: 200)
    outcome = ex.deploy(dict(NGINX_TEMPLATE), deployment_id="dep-1")
    assert outcome["status"] == "SUCCEEDED", outcome
    pull = next(c for c in runner.calls if c[:2] == ["docker", "pull"])
    assert pull[2:4] == ["--platform", "linux/amd64"]
    run = next(c for c in runner.calls if c[:2] == ["docker", "run"])
    assert "--cap-drop=ALL" in run
    assert run[run.index("--security-opt") + 1] == "no-new-privileges"
    assert "max-size=10m" in run and "max-file=3" in run
    assert "--cpus=0.25" in run and "--memory=128m" in run and "--pids-limit=64" in run
    assert run[run.index("-p") + 1].startswith("127.0.0.1:")
    result = outcome["result"]
    assert result["degraded"] is False
    assert result["host_port"] == NGINX_TEMPLATE["host_port"]
    assert result["loopback_only"] is True
    assert result["app_url_scope"] == "loopback"


def test_http_not_ok_is_degraded_not_clean_success(monkeypatch):
    runner = FakeRunner(results=[(0, "27.0", ""), (0, "", ""), (0, "", "")])
    ex = DockerExecutor(runner=runner, probe_deadline_seconds=0)
    monkeypatch.setattr(ex, "probe_status", lambda port, timeout=5.0: 503)
    outcome = ex.deploy(dict(NGINX_TEMPLATE), deployment_id="dep-1")
    assert outcome["status"] == "SUCCEEDED"
    assert outcome["result"]["http_ok"] is False
    assert outcome["result"]["http_status"] == 503
    assert outcome["result"]["degraded"] is True
    assert outcome["result"]["degradation_reason"] == "http_probe_failed"


def test_mutations_use_inspected_id_not_name():
    calls = []

    def runner(argv, timeout):
        calls.append(list(argv))
        if argv[:2] == ["docker", "version"]:
            return 0, "27.0", ""
        if argv[:2] == ["docker", "inspect"]:
            return 0, f'deadbeefcafe\t{json.dumps(OWNED)}\trunning\tfalse', ""
        return 0, "", ""

    outcome = DockerExecutor(runner=runner).execute(
        {"op_type": "STOP", "deployment_id": "dep-1",
         "template": {"container_name": "nimbusops-nginx-demo-abc12345"}})
    # Stop verify: inspect still says running -> UNKNOWN, but the mutation
    # itself must have addressed the ID.
    stop = next(c for c in calls if c[:2] == ["docker", "stop"])
    assert stop[2] == "deadbeefcafe"
    assert not any("name=" in arg for c in calls for arg in c), "no name-regex filter"
    assert outcome["status"] == "UNKNOWN"


# --------------------------------------------------------------- threading

def test_heartbeat_not_blocked_by_long_operation(tmp_path, monkeypatch):
    """A slow executor (pull) runs on the worker thread; heartbeat cycles
    keep completing on the main thread meanwhile."""
    import httpx

    import nimbusops_agent.main as agent_main
    from nimbusops_agent.client import Sender
    from nimbusops_agent.config import Identity, save_identity

    heartbeats = []
    release = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/heartbeat"):
            heartbeats.append(time.monotonic())
            return httpx.Response(200, json={"docker_enabled": True})
        if request.url.path.endswith("/commands/poll"):
            return httpx.Response(200, json={"commands": [dict(_CMD)]})
        return httpx.Response(200, json={"retained": True, "accepted": True})

    def factory(**kw):
        s = Sender(server_url="https://test", host_id=kw.get("host_id", ""),
                   agent_token=kw.get("agent_token", ""), sleep_fn=lambda _: None)
        s._client = httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)
        return s

    class SlowExecutor:
        def execute(self, cmd):
            release.wait(timeout=10)
            return {"status": "SUCCEEDED", "result": {"container_state": "RUNNING"}}

        def inventory(self):
            return {"status": "FAILED", "error_code": "DOCKER_UNAVAILABLE"}

    monkeypatch.setattr(agent_main, "Sender", factory)
    monkeypatch.setattr(agent_main, "install_signal_handlers", lambda: None)
    monkeypatch.setattr("nimbusops_agent.docker_exec.DockerExecutor", SlowExecutor)
    cfg = Config(server_url="https://test", enrollment_token="t", interval=5.0,
                 state_file=tmp_path / "a.json")
    cfg.interval = 0.2  # test cadence only; Config enforces >=5s in production
    save_identity(cfg.state_file, Identity(host_id="h1", agent_token="tok"))
    agent_main._stop["requested"] = False

    # Shorten the main-loop wait so several heartbeats fit in the test.
    real_sleep = time.sleep
    monkeypatch.setattr(agent_main.time, "sleep", lambda s: real_sleep(min(s, 0.05)))

    thread = threading.Thread(target=agent_main.run, args=(cfg,), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and len(heartbeats) < 3:
            real_sleep(0.05)
        assert len(heartbeats) >= 3, f"heartbeats blocked by operation: {len(heartbeats)}"
    finally:
        release.set()
        agent_main._stop["requested"] = True
        thread.join(timeout=5)
        agent_main._stop["requested"] = False

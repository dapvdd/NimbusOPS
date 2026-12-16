"""Phase 2 agent tests: Docker executor (MOCKED subprocess), poll loop, results.

All Docker interaction here is MOCKED — no real Docker Engine is required or
used. Real-Docker verification is a separate live gate (see
docs/archive/PHASE2_VERIFICATION.md; BLOCKED on this machine).
"""

import pytest

from agent.nimbusops_agent.docker_exec import (
    DockerExecutor,
    DockerUnavailable,
    ManagedResourceError,
    parse_container_state,
)


NGINX_TEMPLATE = {
    "key": "nginx-demo",
    "image": "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8",
    "container_port": 80,
    "host_port": 8080,
    "container_name": "nimbusops-nginx-demo-abc12345",
}


FAKE_CONTAINER_ID = "abc123containerid"


class FakeRunner:
    """Records argv, returns canned (returncode, stdout, stderr).

    Inspect is realistic: ``<id>\t<labels-json>\t<state>\t<paused>`` so the
    executor's ID-based mutations/verification are exercised. ``docker run``
    establishes the owned container (labels parsed from argv, state
    running); start/stop/restart/unpause transition the tracked state.
    """

    def __init__(self, results=None, inspect_labels=None, inspect_state="running", remove_clears=True):
        self.calls: list[list[str]] = []
        self.results = results or []
        # RC2 F05: lifecycle ops inspect first. Default: container absent.
        # Tests that mutate a container pass its owned label set.
        self.inspect_labels = inspect_labels
        self.inspect_state = inspect_state
        self.container_id = FAKE_CONTAINER_ID
        self.remove_clears = remove_clears

    def __call__(self, argv, timeout):
        if argv[:2] == ["docker", "inspect"]:
            import json as _json

            if self.inspect_labels is None:
                return 1, "", f"Error: No such object: {argv[-1]}"
            paused = "true" if self.inspect_state == "paused" else "false"
            return 0, f"{self.container_id}\t{_json.dumps(self.inspect_labels)}\t{self.inspect_state}\t{paused}", ""
        self.calls.append(list(argv))
        if callable(self.results):
            code, out, err = self.results(len(self.calls), argv)
        elif self.results:
            code, out, err = self.results.pop(0)
        else:
            code, out, err = 0, "", ""
        if code == 0 and argv[:2] == ["docker", "run"]:
            labels = {}
            for i, arg in enumerate(argv):
                if arg == "--label" and i + 1 < len(argv) and "=" in argv[i + 1]:
                    k, _, v = argv[i + 1].partition("=")
                    labels[k] = v
            if labels:
                self.inspect_labels = labels
            self.inspect_state = "running"
            if not out.strip():
                out = self.container_id
            else:
                self.container_id = out.strip()
        elif code == 0 and argv[:2] in (["docker", "start"], ["docker", "restart"], ["docker", "unpause"]):
            self.inspect_state = "running"
        elif code == 0 and argv[:2] == ["docker", "stop"]:
            self.inspect_state = "exited"
        elif code == 0 and argv[:2] == ["docker", "rm"] and self.remove_clears:
            self.inspect_labels = None  # gone: inspect now reports absent
        return code, out, err


OWNED_LABELS = {"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"}


# ------------------------------------------------------------ availability


def test_default_host_port_matches_template_catalog():
    """Agent's fallback port must match the seeded template (Stage B: 18080)."""
    results = [
        (0, "29.9.2", ""),          # docker version
        (0, "", ""),                # docker pull
        (0, "c0ffee123456", ""),    # docker run -d
        (0, "Up 2 seconds", ""),    # docker ps (verify running)
    ]
    ex = DockerExecutor(runner=FakeRunner(results))
    # No host_port in the command template -> executor falls back to default.
    result = ex.execute(
        {
            "op_type": "DEPLOY",
            "deployment_id": "dep-1",
            "template": {
                "key": "nginx-demo",
                "image": "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8",
                "container_port": 80,
                "container_name": "nimbusops-nginx-demo-abc12345",
            },
        }
    )
    assert result["status"] == "SUCCEEDED", result
    run_call = next(c for c in ex._runner.calls if c[:2] == ["docker", "run"])  # type: ignore[attr-defined]
    assert "-p" in run_call
    assert run_call[run_call.index("-p") + 1] == "127.0.0.1:18080:80"


def test_docker_unavailable_raises(monkeypatch):
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        raise FileNotFoundError("docker not found")

    ex = DockerExecutor(runner=runner)
    with pytest.raises(DockerUnavailable):
        ex.ensure_available()
    assert calls, "availability probe should invoke docker CLI"


def test_docker_unavailable_error_is_typed(monkeypatch):
    def runner(argv, timeout):
        return 1, "", "Cannot connect to the Docker daemon"

    ex = DockerExecutor(runner=runner)
    with pytest.raises(DockerUnavailable):
        ex.ensure_available()


# ---------------------------------------------------------------- deploy


def test_deploy_uses_constrained_argv_with_labels():
    runner = FakeRunner(
        results=[
            (0, "24.0.7", ""),  # ensure_available
            (0, "", ""),  # pull
            (0, "", ""),  # run
            (0, "Up 2 minutes", ""),  # ps filter (state verify)
        ]
    )
    recorded = []
    ex = DockerExecutor(runner=lambda argv, timeout: (recorded.append(argv), runner(argv, timeout))[1])

    outcome = ex.deploy(NGINX_TEMPLATE, deployment_id="dep-1")
    assert outcome["status"] == "SUCCEEDED"
    # run argv: no shell string, explicit label, no privileged, no mounts
    run_argv = next(a for a in recorded if "run" in a)
    assert "-d" in run_argv
    assert "--label" in run_argv
    assert "nimbusops.managed=true" in run_argv
    assert "nimbusops.deployment=dep-1" in run_argv
    assert "--name" in run_argv
    assert not any(arg.startswith("--privileged") for arg in run_argv)
    assert "-v" not in run_argv  # no host mounts in Phase 2 nginx template


def test_deploy_failure_maps_to_DOCKER_FAILURE():
    runner = FakeRunner(
        results=[
            (0, "available", ""),
            (0, "", ""),
            (1, "", "OCI runtime create failed: something broke"),  # run fails
        ]
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.deploy(NGINX_TEMPLATE, deployment_id="dep-1")
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "DOCKER_FAILURE"
    assert "OCI runtime create failed" in outcome["error_message"]


def test_deploy_verifies_container_actually_running():
    """SUCCEEDED requires ps output showing the container running."""

    runner = FakeRunner(results=[(0, "24.0.7", ""), (0, "", ""), (0, "", "")])
    ex = DockerExecutor(runner=runner)
    real_run = runner.__call__

    def exited_after_run(argv, timeout):
        code, out, err = real_run(argv, timeout)
        if argv[:2] == ["docker", "run"]:
            runner.inspect_state = "exited"  # container died immediately
        return code, out, err

    ex._runner = exited_after_run
    outcome = ex.deploy(NGINX_TEMPLATE, deployment_id="dep-1")
    assert outcome["status"] == "UNKNOWN"
    assert outcome["error_code"] == "VERIFY_FAILED"


def test_deploy_timeout_maps_to_TIMEOUT():
    def runner(argv, timeout):
        raise TimeoutError()

    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(
        {"op_type": "DEPLOY", "template": NGINX_TEMPLATE, "deployment_id": "dep-1", "operation_id": "op-1"}
    )
    assert outcome["status"] == "UNKNOWN"
    assert outcome["error_code"] == "TIMEOUT"


# ---------------------------------------------------------- state parsing


def test_parse_container_state_from_ps_format():
    assert parse_container_state("Up 2 minutes") == "RUNNING"
    assert parse_container_state("Exited (0) 5 seconds ago") == "EXITED"
    assert parse_container_state("") is None


# ---------------------------------------------------------- start / stop


def test_start_stop_only_touches_labeled_managed_container():
    recorded = []
    runner = FakeRunner(
        results=[
            (0, "24.0.7", ""),  # ensure_available (start)
            (0, "", ""),  # start
            (0, "Up 1 second", ""),  # verify
        ],
        inspect_labels=OWNED_LABELS,
    )
    ex = DockerExecutor(runner=lambda argv, timeout: (recorded.append(argv), runner(argv, timeout))[1])

    outcome = ex.start("nimbusops-nginx-demo-abc12345", deployment_id="dep-1", host_port=None)
    assert outcome["status"] == "SUCCEEDED"
    start_argv = next(a for a in recorded if "start" in a)
    # TOCTOU: mutation addresses the inspected container ID, not the name.
    assert start_argv[-1] == FAKE_CONTAINER_ID


def test_start_rejects_non_nimbusops_container_name():
    ex = DockerExecutor(runner=FakeRunner())
    with pytest.raises(ManagedResourceError):
        ex.start("evil-container", deployment_id="dep-1")


def test_stop_rejects_non_nimbusops_container_name():
    ex = DockerExecutor(runner=FakeRunner())
    with pytest.raises(ManagedResourceError):
        ex.stop("my-important-db", deployment_id="dep-1")


def test_stop_succeeds_and_verifies():
    runner = FakeRunner(
        results=[
            (0, "available", ""),
            (0, "", ""),  # stop
            (0, "Exited (0)", ""),  # verify
        ],
        inspect_labels=OWNED_LABELS,
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.stop("nimbusops-nginx-demo-abc12345", deployment_id="dep-1")
    assert outcome["status"] == "SUCCEEDED"
    assert outcome["result"]["container_state"] == "EXITED"


# ------------------------------------------------------------ HTTP probe


@pytest.mark.parametrize("status,expected", [(200, True), (204, False), (302, False)])
def test_http_probe_requires_exact_200(monkeypatch, status, expected):
    from agent.nimbusops_agent import docker_exec

    class FakeResp:
        status_code = status

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def get(self, url, **kwargs):
            return FakeResp()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(docker_exec.httpx, "Client", FakeClient)
    assert DockerExecutor(runner=FakeRunner()).probe_http(8080) is expected


def test_deploy_result_reports_exact_http_status(monkeypatch):
    runner = FakeRunner(
        results=[
            (0, "24.0.7", ""),
            (0, "", ""),
            (0, "", ""),
            (0, "Up 2 minutes", ""),
        ]
    )
    monkeypatch.setattr(
        DockerExecutor, "probe_status", lambda self, port, timeout=5.0: 200
    )
    outcome = DockerExecutor(runner=runner).deploy(NGINX_TEMPLATE, deployment_id="dep-1")
    assert outcome["status"] == "SUCCEEDED"
    assert outcome["result"]["http_ok"] is True
    assert outcome["result"]["http_status"] == 200


def test_http_probe_reports_ok(monkeypatch):
    from agent.nimbusops_agent import docker_exec

    class FakeResp:
        status_code = 200

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def get(self, url, **kwargs):
            return FakeResp()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(docker_exec.httpx, "Client", FakeClient)
    ex = DockerExecutor(runner=FakeRunner())
    ok = ex.probe_http(8080)
    assert ok is True


def test_http_probe_failure_is_false_not_error():
    ex = DockerExecutor(runner=FakeRunner())
    # Port 1 should be closed; probe must return False (explicit, no raise).
    ok = ex.probe_http(1, timeout=0.3)
    assert ok is False


# --------------------------------------- F1: host proxy env must not break


def test_probe_ignores_dirty_host_proxy_env(monkeypatch):
    """F1 regression: bracketed IPv6 NO_PROXY entries must not break probes.

    Host env like NO_PROXY="localhost,[::1]" made httpx.Client(trust_env=True)
    raise InvalidURL during construction, turning a successful deploy into
    UNKNOWN. The loopback probe must not inherit the host proxy environment.
    """
    monkeypatch.setenv("NO_PROXY", "localhost,[::1]")
    monkeypatch.setenv("no_proxy", "localhost,[::1]")
    ex = DockerExecutor(runner=FakeRunner())
    # Closed port: probe must report failure (None/False), never raise.
    assert ex.probe_status(1, timeout=0.3) is None
    assert ex.probe_http(1, timeout=0.3) is False


def test_probe_invalid_url_is_probe_failure_not_error(monkeypatch):
    """F1 regression: InvalidURL is not an httpx.HTTPError subclass, so it
    escaped the probe's except clause. It must be contained as a probe
    failure (None/False), never escape the probe boundary."""
    from agent.nimbusops_agent import docker_exec

    def broken_client(*args, **kwargs):
        raise docker_exec.httpx.InvalidURL("Invalid port: ':1]'")

    monkeypatch.setattr(docker_exec.httpx, "Client", broken_client)
    ex = DockerExecutor(runner=FakeRunner())
    assert ex.probe_status(8080) is None
    assert ex.probe_http(8080) is False


def test_deploy_stays_succeeded_with_dirty_proxy_env(monkeypatch):
    """F1 regression: a fully successful docker deploy must not become UNKNOWN
    just because the host env carries a bracketed IPv6 proxy variable."""
    monkeypatch.setenv("NO_PROXY", "localhost,[::1]")
    monkeypatch.setenv("no_proxy", "localhost,[::1]")
    runner = FakeRunner(
        results=[
            (0, "24.0.7", ""),
            (0, "", ""),
            (0, "", ""),
            (0, "Up 2 minutes", ""),
        ]
    )
    outcome = DockerExecutor(runner=runner).deploy(NGINX_TEMPLATE, deployment_id="dep-1")
    assert outcome["status"] == "SUCCEEDED", outcome


def test_probe_client_uses_trust_env_false(monkeypatch):
    """F1 pin: the loopback probe client must never trust the host
    environment (no proxy inheritance)."""
    from agent.nimbusops_agent import docker_exec

    captured: dict = {}

    class FakeResp:
        status_code = 200

    class FakeClient:
        def __init__(self, *args, **kwargs):
            captured.update(kwargs)

        def get(self, url, **kwargs):
            return FakeResp()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(docker_exec.httpx, "Client", FakeClient)
    assert DockerExecutor(runner=FakeRunner()).probe_status(8080) == 200
    assert captured.get("trust_env") is False


# ------------------------------------------------- invalid command rejection


def test_unknown_template_rejected():
    ex = DockerExecutor(runner=FakeRunner())
    with pytest.raises(ManagedResourceError):
        ex.deploy({"key": "crypto-miner", "image": "bad/image"}, deployment_id="dep-9")


def test_unknown_op_type_rejected():
    ex = DockerExecutor(runner=FakeRunner())
    outcome = ex.execute(
        {"op_type": "EXEC", "template": NGINX_TEMPLATE, "deployment_id": "dep-1", "operation_id": "op-1"}
    )
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"


# ------------------------------------------------------- F2: REMOVE op


def _remove_command():
    return {
        "op_type": "REMOVE",
        "deployment_id": "dep-1",
        "template": NGINX_TEMPLATE,
    }


def test_remove_owned_stopped_container_succeeds():
    """F2: REMOVE of an owned EXITED container stops-then-rms only if running;
    here it is already stopped, so rm runs directly and success is verified."""
    runner = FakeRunner(
        inspect_labels={"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"},
        inspect_state="exited",
        results=[(0, "24.0.7", "")],  # ensure_available
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "SUCCEEDED", outcome
    argvs = runner.calls
    # Only rm after inspect said exited: no docker stop.
    assert not any(c[:2] == ["docker", "stop"] for c in argvs)
    rm = next(c for c in argvs if c[:2] == ["docker", "rm"])
    assert rm[2] == FAKE_CONTAINER_ID  # ID from inspect, not the name


def test_remove_owned_running_container_stops_first():
    """F2: a running owned container is stopped first, then removed."""
    runner = FakeRunner(
        inspect_labels={"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"},
        inspect_state="running",
        results=[(0, "24.0.7", "")],  # ensure_available
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "SUCCEEDED", outcome
    argvs = runner.calls
    stop = next(c for c in argvs if c[:2] == ["docker", "stop"])
    rm = next(c for c in argvs if c[:2] == ["docker", "rm"])
    assert stop[2] == FAKE_CONTAINER_ID
    assert rm[2] == FAKE_CONTAINER_ID
    # Order matters: stop precedes rm.
    assert argvs.index(stop) < argvs.index(rm)


def test_remove_absent_container_is_idempotent_success():
    """F2: container already gone -> SUCCEEDED with already_absent=true; no
    docker stop/rm argv is ever issued."""
    runner = FakeRunner(
        inspect_labels=None,  # inspect: No such object
        results=[(0, "24.0.7", "")],
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "SUCCEEDED", outcome
    assert outcome["result"]["already_absent"] is True
    assert not any(c[:2] in (["docker", "stop"], ["docker", "rm"]) for c in runner.calls)


def test_remove_foreign_container_refused():
    """F2: a container owned by another deployment is never touched:
    FAILED UNAPPROVED_OPERATION, no stop/rm argv."""
    runner = FakeRunner(
        inspect_labels={"nimbusops.managed": "true", "nimbusops.deployment": "someone-else"},
        results=[(0, "24.0.7", "")],
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "FAILED", outcome
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"
    assert not any(c[:2] in (["docker", "stop"], ["docker", "rm"]) for c in runner.calls)


def test_remove_unmanaged_label_refused():
    """F2: no nimbusops.managed=true label -> not ours; refused, untouched."""
    runner = FakeRunner(
        inspect_labels={"other": "label"},
        results=[(0, "24.0.7", "")],
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"
    assert not any(c[:2] in (["docker", "stop"], ["docker", "rm"]) for c in runner.calls)


def test_remove_outside_prefix_rejected():
    """F2: a container name outside the nimbusops- prefix is rejected before
    any Docker call."""
    runner = FakeRunner(
        inspect_labels={"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"},
        results=[(0, "24.0.7", "")],
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(
        {
            "op_type": "REMOVE",
            "deployment_id": "dep-1",
            "template": {**NGINX_TEMPLATE, "container_name": "foreign-container"},
        }
    )
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"


def test_remove_rm_failure_is_typed_failure():
    """F2: docker rm failing maps to FAILED DOCKER_FAILURE, not UNKNOWN."""
    runner = FakeRunner(
        inspect_labels={"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"},
        inspect_state="exited",
        results=[
            (0, "24.0.7", ""),
            (1, "", "cannot remove: device or resource busy"),  # docker rm
        ],
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "DOCKER_FAILURE"
    assert "rm failed" in outcome["error_message"]


def test_remove_verify_absence_after_rm():
    """F2: after rm, the agent verifies the container is actually gone.
    A still-present container is UNKNOWN VERIFY_FAILED, never SUCCEEDED."""
    runner = FakeRunner(
        inspect_labels={"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"},
        inspect_state="exited",
        remove_clears=False,  # container stubbornly still present after rm
        results=[
            (0, "24.0.7", ""),   # ensure_available
            (0, "", ""),         # docker rm
        ],
    )
    ex = DockerExecutor(runner=runner)
    outcome = ex.execute(_remove_command())
    assert outcome["status"] == "UNKNOWN", outcome
    assert outcome["error_code"] == "VERIFY_FAILED"


# --------------------------------------- probe retry (slow container start)


def test_probe_retries_until_app_answers(monkeypatch):
    """A container is Up before it listens (entrypoint, cross-arch
    emulation); the deploy probe must wait instead of reporting
    http_ok=false for an app that answers seconds later."""
    answers = iter([None, None, 200])
    monkeypatch.setattr(
        DockerExecutor, "probe_status", lambda self, port, timeout=5.0: next(answers)
    )
    ex = DockerExecutor(
        runner=FakeRunner(), probe_deadline_seconds=10, probe_interval_seconds=0
    )
    assert ex._probe_until_ready(18080) == 200


def test_probe_retry_deadline_reports_last_status(monkeypatch):
    monkeypatch.setattr(
        DockerExecutor, "probe_status", lambda self, port, timeout=5.0: None
    )
    ex = DockerExecutor(
        runner=FakeRunner(), probe_deadline_seconds=0, probe_interval_seconds=0
    )
    assert ex._probe_until_ready(18080) is None

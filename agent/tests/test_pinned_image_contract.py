"""Pinned new deployments; legacy inventory/lifecycle remain label-scoped.

Only the Docker process and HTTP boundary are replaced; executor is real.
"""

import json

import pytest

from agent.nimbusops_agent.docker_exec import DockerExecutor
from agent.tests.test_docker_exec import FakeRunner


PINNED_IMAGE = "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8"
WHOAMI_IMAGE = "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55"
CADDY_IMAGE = "caddy@sha256:fc9cbc100585871d18d4e451cca7021785c90a7006087427ae5ceb3e4efe6424"
APACHE_IMAGE = "httpd@sha256:5ddc13143f251758eb7277bdb5ec5afee3a67c5a226861ec4f12b6bcf5e62b8f"
ECHO_IMAGE = "ealen/echo-server@sha256:491b3159ed7c1cfbc23b230398f5d866f19521c83f992ca124f939438c495aa9"
NAME = "nimbusops-nginx-demo-abc12345"
WHOAMI_NAME = "nimbusops-traefik-whoami-abc12345"


@pytest.mark.parametrize("image", [
    "nginx:1.27-alpine", "nginx:latest", "nginx",
    "nginx@sha256:" + "0" * 64,
    "nginx@sha256:broken", PINNED_IMAGE + " ",
    PINNED_IMAGE.replace("sha256:", "sha512:"),
    PINNED_IMAGE.replace("nginx@", "busybox@"),
    PINNED_IMAGE.replace("nginx@", "nginx:1.27-alpine@"),
    "", None, [], {}, 123,
])
def test_unapproved_image_rejected_before_any_docker_call(image):
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        return 0, "29.0", ""

    outcome = DockerExecutor(runner=runner).execute({
        "op_type": "DEPLOY", "deployment_id": "dep-1",
        "template": {"key": "nginx-demo", "image": image, "container_name": NAME},
    })
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"
    assert calls == []


def test_pinned_whoami_image_accepted_before_docker_run(monkeypatch):
    runner = FakeRunner([
        (0, "29.0", ""),
        (0, "", ""),
        (0, "container", ""),
        (0, "Up 1 second", ""),
    ])
    executor = DockerExecutor(runner=runner)
    monkeypatch.setattr(executor, "probe_status", lambda port, timeout=5.0: 200)

    outcome = executor.execute({
        "op_type": "DEPLOY", "deployment_id": "dep-2",
        "template": {
            "key": "traefik-whoami", "image": WHOAMI_IMAGE,
            "container_name": WHOAMI_NAME, "container_port": 80, "host_port": 18081,
        },
    })

    assert outcome["status"] == "SUCCEEDED"
    assert outcome["result"]["http_ok"] is True
    assert ["docker", "pull", "--platform", "linux/amd64", WHOAMI_IMAGE] in runner.calls
    assert next(argv for argv in runner.calls if argv[:2] == ["docker", "run"])[-1] == WHOAMI_IMAGE


@pytest.mark.parametrize(("key", "image"), [
    ("traefik-whoami", "traefik/whoami:latest"),
    ("unknown-demo", WHOAMI_IMAGE),
])
def test_unapproved_whoami_key_or_image_rejected_before_any_docker_call(key, image):
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        return 0, "29.0", ""

    outcome = DockerExecutor(runner=runner).execute({
        "op_type": "DEPLOY", "deployment_id": "dep-2",
        "template": {"key": key, "image": image, "container_name": WHOAMI_NAME},
    })
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"
    assert calls == []


@pytest.mark.parametrize(("key", "image", "host_port"), [
    ("caddy-web", CADDY_IMAGE, 18082),
    ("apache-httpd", APACHE_IMAGE, 18083),
    ("http-echo", ECHO_IMAGE, 18084),
])
def test_new_catalog_digest_accepted_before_docker_run(monkeypatch, key, image, host_port):
    runner = FakeRunner([
        (0, "29.0", ""),
        (0, "", ""),
        (0, "container", ""),
        (0, "Up 1 second", ""),
    ])
    executor = DockerExecutor(runner=runner)
    monkeypatch.setattr(executor, "probe_status", lambda port, timeout=5.0: 200)

    outcome = executor.execute({
        "op_type": "DEPLOY", "deployment_id": "dep-" + key,
        "template": {
            "key": key, "image": image, "container_name": f"nimbusops-{key}-abc12345",
            "container_port": 80, "host_port": host_port,
        },
    })

    assert outcome["status"] == "SUCCEEDED"
    assert outcome["result"]["http_ok"] is True
    assert ["docker", "pull", "--platform", "linux/amd64", image] in runner.calls
    assert next(argv for argv in runner.calls if argv[:2] == ["docker", "run"])[-1] == image


@pytest.mark.parametrize(("key", "image"), [
    ("caddy-web", "caddy:alpine"),
    ("apache-httpd", "httpd:alpine"),
    ("http-echo", "ealen/echo-server:latest"),
    ("caddy-web", APACHE_IMAGE),
    ("caddy-web", "caddy@sha256:" + "0" * 64),
])
def test_new_catalog_key_or_substituted_image_rejected_before_docker_call(key, image):
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        return 0, "29.0", ""

    outcome = DockerExecutor(runner=runner).execute({
        "op_type": "DEPLOY", "deployment_id": "dep-new",
        "template": {"key": key, "image": image, "container_name": f"nimbusops-{key}-abc12345"},
    })
    assert outcome["status"] == "FAILED"
    assert outcome["error_code"] == "UNAPPROVED_OPERATION"
    assert calls == []


@pytest.mark.parametrize("operation", ["START", "STOP", "RESTART"])
def test_legacy_tracked_container_lifecycle_does_not_redeploy(operation):
    calls = []

    def runner(argv, timeout):
        calls.append(argv)
        if argv[1] == "version":
            return 0, "29.0", ""
        if argv[1] == "inspect":
            return 0, json.dumps({"nimbusops.managed": "true", "nimbusops.deployment": "dep-1"}), ""
        if argv[1] == "ps":
            return 0, "Exited (0) 1 second ago" if operation == "STOP" else "Up 1 second", ""
        return 0, "", ""

    result = DockerExecutor(runner=runner).execute({
        "op_type": operation, "deployment_id": "dep-1",
        "template": {"key": "nginx-demo", "image": "nginx:1.27-alpine", "container_name": NAME},
    })
    assert result["status"] == "SUCCEEDED"
    assert ["docker", operation.lower(), NAME] in calls
    assert all(argv[1] not in {"pull", "run", "tag"} for argv in calls)


def test_inventory_retains_legacy_image_evidence():
    def runner(argv, timeout):
        if argv[1] == "version":
            return 0, "29.0", ""
        return 0, json.dumps({"ID": "old-container", "Names": NAME,
                              "Image": "nginx:1.27-alpine", "State": "exited",
                              "Labels": "nimbusops.managed=true,nimbusops.deployment=dep-1"}), ""

    result = DockerExecutor(runner=runner).execute({"op_type": "INVENTORY"})
    assert result["status"] == "SUCCEEDED"
    assert result["result"]["containers"][0]["image"] == "nginx:1.27-alpine"
    assert result["result"]["containers"][0]["managed"] is True

"""Pinned new deployments; legacy inventory/lifecycle remain label-scoped.

Only the Docker process and HTTP boundary are replaced; executor is real.
"""

import json

import pytest

from agent.nimbusops_agent.docker_exec import DockerExecutor


PINNED_IMAGE = "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8"
NAME = "nimbusops-nginx-demo-abc12345"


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

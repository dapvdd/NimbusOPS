"""Phase 2 backend tests: templates, deployments, operations, command delivery.

All Docker-touching behavior is at the agent boundary; these tests cover the
control plane only (contracts, duplicate protection, auth, persistence).
"""

import pytest

from backend.tests.conftest import auth_headers

# `online_host` fixture now lives in conftest.py (shared with test_recovery.py).


def deploy(client, host_id, template_key="nginx-demo"):
    """Deploy helper.

    Phase 3B: mutations require an operator session and docker_enabled=true.
    The helper logs in (get-or-create admin), enables Docker, and sends the
    authenticated request so Phase 2 tests keep exercising deploy semantics.
    """
    from backend.tests.test_docker_authz import _login_admin, _patch_docker

    admin = _login_admin(client)
    _patch_docker(client, admin, host_id, True)
    return client.post(
        "/api/v1/applications/deploy",
        json={"host_id": host_id, "template_key": template_key},
        headers={"Authorization": f"Bearer {admin}"},
    )


# ----------------------------------------------------------------- templates


def test_list_templates_lists_approved_nginx(client):
    resp = client.get("/api/v1/templates")
    assert resp.status_code == 200
    body = resp.json()
    keys = [t["key"] for t in body["templates"]]
    assert "nginx-demo" in keys
    tmpl = next(t for t in body["templates"] if t["key"] == "nginx-demo")
    assert tmpl["image"] == "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8"
    assert tmpl["is_approved"] is True


EXPECTED_CATALOG = {
    "nginx-demo": (
        "Nginx Web Server",
        "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8",
        18080,
    ),
    "traefik-whoami": (
        "Traefik Whoami",
        "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55",
        18081,
    ),
    "caddy-web": (
        "Caddy Web Server",
        "caddy@sha256:fc9cbc100585871d18d4e451cca7021785c90a7006087427ae5ceb3e4efe6424",
        18082,
    ),
    "apache-httpd": (
        "Apache HTTP Server",
        "httpd@sha256:5ddc13143f251758eb7277bdb5ec5afee3a67c5a226861ec4f12b6bcf5e62b8f",
        18083,
    ),
    "http-echo": (
        "HTTP Echo Service",
        "ealen/echo-server@sha256:491b3159ed7c1cfbc23b230398f5d866f19521c83f992ca124f939438c495aa9",
        18084,
    ),
}


def test_catalog_has_five_production_labels_and_pinned_amd64_digests(client):
    resp = client.get("/api/v1/templates")
    assert resp.status_code == 200
    templates = resp.json()["templates"]
    assert [t["key"] for t in templates] == sorted(EXPECTED_CATALOG)
    assert all("demo" not in t["name"].lower() for t in templates)
    for tmpl in templates:
        name, image, host_port = EXPECTED_CATALOG[tmpl["key"]]
        assert tmpl["name"] == name
        assert tmpl["image"] == image
        assert tmpl["container_port"] == 80
        assert tmpl["host_port"] == host_port
        assert tmpl["is_approved"] is True


def test_approved_templates_allowlist_is_immutable():
    from copy import deepcopy

    from backend.app.services.deployments import APPROVED_TEMPLATES

    original = deepcopy({key: dict(value) for key, value in APPROVED_TEMPLATES.items()})
    probe = "__immutability_probe__"
    try:
        with pytest.raises(TypeError):
            APPROVED_TEMPLATES[probe] = {"image": "nginx:latest"}
        with pytest.raises(TypeError):
            APPROVED_TEMPLATES["nginx-demo"]["image"] = "nginx:latest"
    finally:
        if type(APPROVED_TEMPLATES) is dict:  # RED-only cleanup; mappingproxy needs none.
            APPROVED_TEMPLATES.clear()
            APPROVED_TEMPLATES.update(original)


def test_approved_images_allowlist_is_immutable():
    from backend.app.services.deployments import APPROVED_IMAGES

    with pytest.raises(TypeError):
        APPROVED_IMAGES["nginx-demo"] = "nginx:latest"
    with pytest.raises(TypeError):
        APPROVED_IMAGES["whoami-demo"] = EXPECTED_CATALOG["traefik-whoami"][1]
    with pytest.raises(TypeError):
        del APPROVED_IMAGES["nginx-demo"]


def test_legacy_whoami_demo_key_rejected_even_with_valid_whoami_digest(client, online_host, db_session):
    from backend.app.models import DeploymentTemplate

    db_session.add(DeploymentTemplate(
        key="whoami-demo", name="Legacy Whoami", description="legacy",
        image=EXPECTED_CATALOG["traefik-whoami"][1],
        container_port=80, host_port=18081, is_approved=True,
    ))
    db_session.commit()

    response = deploy(client, online_host[0], "whoami-demo")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_TEMPLATE"


def test_list_templates_hides_approved_rows_outside_canonical_catalog(client, db_session):
    from backend.app.models import DeploymentTemplate

    db_session.add(DeploymentTemplate(
        key="whoami-demo", name="Legacy Whoami", image=EXPECTED_CATALOG["traefik-whoami"][1],
        container_port=80, host_port=18081, is_approved=True,
    ))
    db_session.commit()

    resp = client.get("/api/v1/templates")
    assert resp.status_code == 200
    keys = [t["key"] for t in resp.json()["templates"]]
    assert keys == sorted(EXPECTED_CATALOG)


def test_seed_renames_legacy_whoami_and_updates_display_names(client, db_session, online_host):
    from backend.app.models import DeploymentTemplate, Host, ManagedDeployment
    from backend.app.services.deployments import seed_templates

    db_session.add(DeploymentTemplate(
        key="whoami-demo", name="Whoami Demo", image=EXPECTED_CATALOG["traefik-whoami"][1],
        container_port=80, host_port=18081, is_approved=True,
    ))
    legacy_nginx = db_session.get(DeploymentTemplate, "nginx-demo")
    legacy_nginx.name = "Nginx Demo"
    db_session.commit()
    host = db_session.query(Host).first()
    assert host is not None
    tracked = ManagedDeployment(
        host_id=host.id, template_key="whoami-demo", container_name="nimbusops-legacy-whoami",
    )
    db_session.add(tracked)
    db_session.commit()

    seed_templates(db_session)
    seed_templates(db_session)

    assert db_session.get(DeploymentTemplate, "whoami-demo") is None
    assert db_session.get(DeploymentTemplate, "traefik-whoami").name == "Traefik Whoami"
    assert db_session.get(DeploymentTemplate, "nginx-demo").name == "Nginx Web Server"
    db_session.refresh(tracked)
    assert tracked.template_key == "traefik-whoami"


def test_seed_preserves_disapproved_template(client, db_session):
    from backend.app.models import DeploymentTemplate
    from backend.app.services.deployments import seed_templates

    template = db_session.get(DeploymentTemplate, "caddy-web")
    template.is_approved = False
    db_session.commit()

    seed_templates(db_session)

    db_session.refresh(template)
    assert template.is_approved is False
    assert template.name == "Caddy Web Server"


def test_seed_keeps_conflicting_legacy_deployment_without_losing_it(client, db_session, online_host):
    from backend.app.models import DeploymentTemplate, Host, ManagedDeployment
    from backend.app.services.deployments import seed_templates

    host = db_session.get(Host, online_host[0])
    db_session.add(DeploymentTemplate(
        key="whoami-demo", name="Whoami Demo", image=EXPECTED_CATALOG["traefik-whoami"][1],
        container_port=80, host_port=18081, is_approved=True,
    ))
    tracked = ManagedDeployment(
        host_id=host.id, template_key="traefik-whoami", container_name="nimbusops-existing-whoami",
    )
    legacy = ManagedDeployment(
        host_id=host.id, template_key="whoami-demo", container_name="nimbusops-legacy-whoami",
    )
    db_session.add_all([tracked, legacy])
    db_session.commit()

    seed_templates(db_session)
    seed_templates(db_session)

    db_session.refresh(tracked)
    db_session.refresh(legacy)
    assert tracked.template_key == "traefik-whoami"
    assert legacy.template_key == "whoami-demo"
    assert db_session.get(DeploymentTemplate, "whoami-demo").is_approved is False
    assert db_session.get(DeploymentTemplate, "traefik-whoami") is not None


@pytest.mark.parametrize(("key", "image", "host_port"), [
    (key, image, port) for key, (_, image, port) in EXPECTED_CATALOG.items()
    if key not in ("nginx-demo", "traefik-whoami")
])
def test_new_catalog_template_deploys_pinned_digest(client, online_host, key, image, host_port):
    host_id, token = online_host
    assert deploy(client, host_id, key).status_code == 202
    command = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]
    assert command["template"]["key"] == key
    assert command["template"]["image"] == image
    assert command["template"]["host_port"] == host_port


def test_seed_upgrades_legacy_catalog_image_idempotently(client, db_session):
    from backend.app.models import DeploymentTemplate
    from backend.app.services.deployments import seed_templates

    template = db_session.get(DeploymentTemplate, "nginx-demo")
    template.image = "nginx:1.27-alpine"
    db_session.commit()
    seed_templates(db_session)
    seed_templates(db_session)
    db_session.refresh(template)
    assert template.image == "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8"


@pytest.mark.parametrize("image", [
    "nginx:1.27-alpine",
    "nginx@sha256:" + "0" * 64,
    "nginx@sha256:broken",
    "busybox:latest",
])
def test_deploy_rejects_catalog_image_outside_pinned_contract(client, online_host, db_session, image):
    from backend.app.models import DeploymentTemplate

    template = db_session.get(DeploymentTemplate, "nginx-demo")
    template.image = image
    db_session.commit()
    response = deploy(client, online_host[0])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_TEMPLATE"


def test_normal_deploy_delivers_pinned_image_accepted_by_agent(client, online_host, monkeypatch):
    from agent.nimbusops_agent.docker_exec import DockerExecutor
    from agent.tests.test_docker_exec import FakeRunner

    host_id, token = online_host
    assert deploy(client, host_id).status_code == 202
    response = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    command = response.json()["commands"][0]
    image = "nginx@sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8"
    assert command["template"]["image"] == image
    runner = FakeRunner([(0, "29.0", ""), (0, "", ""), (0, "container", ""), (0, "Up 1 second", "")])
    executor = DockerExecutor(runner=runner)
    monkeypatch.setattr(executor, "probe_http", lambda port: True)
    assert executor.execute(command)["status"] == "SUCCEEDED"
    assert ["docker", "pull", "--platform", "linux/amd64", image] in runner.calls
    assert next(argv for argv in runner.calls if argv[:2] == ["docker", "run"])[-1] == image


def test_whoami_deploy_delivers_pinned_image_to_agent(client, online_host):
    host_id, token = online_host
    assert deploy(client, host_id, "traefik-whoami").status_code == 202
    response = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    command = response.json()["commands"][0]
    assert command["template"]["key"] == "traefik-whoami"
    assert command["template"]["image"] == "traefik/whoami@sha256:80f8bb74f634d45d55967820a702c5fddf01cf92968bb29ed7a3573dd16b0e55"
    assert command["template"]["host_port"] == 18081


@pytest.mark.parametrize("operation", ["start", "stop", "restart"])
def test_legacy_tracked_deployment_lifecycle_still_queues_and_claims(client, online_host, db_session, operation):
    from backend.app.models import DeploymentTemplate, ManagedDeployment
    from backend.tests.test_docker_authz import _login_admin, _patch_docker

    host_id, token = online_host
    admin = _login_admin(client)
    _patch_docker(client, admin, host_id, True)
    template = db_session.get(DeploymentTemplate, "nginx-demo")
    template.image = "nginx:1.27-alpine"
    deployment = ManagedDeployment(host_id=host_id, template_key="nginx-demo",
                                   container_name="nimbusops-legacy-tracked")
    db_session.add(deployment)
    db_session.commit()
    deployment_id = deployment.id
    response = client.post(f"/api/v1/applications/{deployment_id}/{operation}",
                           headers={"Authorization": f"Bearer {admin}"})
    assert response.status_code == 202, response.text
    command = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]
    assert command["op_type"] == operation.upper()
    assert command["deployment_id"] == deployment_id
    assert command["template"]["container_name"] == "nimbusops-legacy-tracked"
    assert command["template"]["image"] == "nginx:1.27-alpine"


def test_nginx_demo_template_uses_stageb_host_port(client):
    """Stage B: DavidLab hosts SPECTRA on 8080; the demo must publish 18080."""
    resp = client.get("/api/v1/templates")
    assert resp.status_code == 200
    tmpl = next(t for t in resp.json()["templates"] if t["key"] == "nginx-demo")
    assert tmpl["host_port"] == 18080


# ------------------------------------------------------------ deploy happy path


def test_deploy_returns_operation_and_persists(client, online_host):
    host_id, _ = online_host
    resp = deploy(client, host_id)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "QUEUED"
    assert body["operation_id"]
    assert body["deployment_id"]
    assert body["template_key"] == "nginx-demo"
    # Durable: readable back from the operations endpoint.
    op = client.get(f"/api/v1/operations/{body['operation_id']}")
    assert op.status_code == 200
    assert op.json()["status"] == "QUEUED"


def test_deploy_unknown_host_404(client):
    resp = deploy(client, "no-such-host-id")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "HOST_NOT_FOUND"


def test_deploy_unknown_template_422(client, online_host):
    host_id, _ = online_host
    resp = deploy(client, host_id, template_key="not-a-template")
    assert resp.status_code == 422


def test_deploy_to_offline_host_still_allowed(client, enroll_token):
    """Offline hosts may receive queued ops; agent picks them up on reconnect."""
    resp = client.post(
        "/api/v1/agents/enroll",
        json={"hostname": "offline-host", "enrollment_token": enroll_token},
    )
    host_id = resp.json()["host_id"]
    resp = deploy(client, host_id)
    assert resp.status_code == 202


# --------------------------------------------------------- duplicate protection


def test_duplicate_deploy_while_queued_returns_same_operation(client, online_host):
    host_id, _ = online_host
    first = deploy(client, host_id)
    assert first.status_code == 202
    second = deploy(client, host_id)
    assert second.status_code == 202
    # Same deployment + operation: no uncontrolled duplicates.
    assert second.json()["operation_id"] == first.json()["operation_id"]
    assert second.json()["deployment_id"] == first.json()["deployment_id"]


def test_redeploy_after_terminal_operation_creates_new_operation(client, online_host):
    host_id, token = online_host
    first = deploy(client, host_id)
    op_id = first.json()["operation_id"]
    dep_id = first.json()["deployment_id"]
    # Agent completes the first operation.
    poll = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    cmd = next(c for c in poll.json()["commands"] if c["id"] == op_id)
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_id": "abc123"}},
        headers=auth_headers(host_id, token),
    )
    # Second deploy now creates a NEW operation for the SAME deployment.
    second = deploy(client, host_id)
    assert second.status_code == 202
    assert second.json()["deployment_id"] == dep_id
    assert second.json()["operation_id"] != op_id


# ------------------------------------------------------------- agent command API


def test_command_poll_requires_agent_auth(client, online_host):
    host_id, token = online_host
    deploy(client, host_id)
    resp = client.post("/api/v1/agents/commands/poll")
    assert resp.status_code == 401
    resp = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, "wrong-token"))
    assert resp.status_code == 401


def test_command_poll_claims_once_and_scopes_to_host(client, online_host):
    host_id, token = online_host
    op_id = deploy(client, host_id).json()["operation_id"]
    r1 = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    cmds = r1.json()["commands"]
    assert len(cmds) == 1
    assert cmds[0]["id"] == op_id
    assert cmds[0]["op_type"] == "DEPLOY"
    assert cmds[0]["template"]["key"] == "nginx-demo"
    # Claimed: second poll does NOT re-deliver.
    r2 = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    assert r2.json()["commands"] == []


def test_other_host_cannot_poll_foreign_commands(client, enroll_token):
    r1 = client.post(
        "/api/v1/agents/enroll",
        json={"hostname": "host-a", "enrollment_token": enroll_token},
    )
    r2 = client.post(
        "/api/v1/agents/enroll",
        json={"hostname": "host-b", "enrollment_token": enroll_token},
    )
    a_id, a_tok = r1.json()["host_id"], r1.json()["agent_token"]
    b_id, b_tok = r2.json()["host_id"], r2.json()["agent_token"]
    deploy(client, a_id)
    # Host B polls: must not see host A's commands.
    rb = client.post("/api/v1/agents/commands/poll", headers=auth_headers(b_id, b_tok))
    assert rb.json()["commands"] == []
    ra = client.post("/api/v1/agents/commands/poll", headers=auth_headers(a_id, a_tok))
    assert len(ra.json()["commands"]) == 1


def test_result_validation_rejects_bad_status(client, online_host):
    host_id, token = online_host
    op_id = deploy(client, host_id).json()["operation_id"]
    client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    resp = client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "TOTALLY_BOGUS"},
        headers=auth_headers(host_id, token),
    )
    assert resp.status_code == 422


def test_result_unknown_command_404(client, online_host):
    host_id, token = online_host
    resp = client.post(
        "/api/v1/agents/commands/does-not-exist/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {}},
        headers=auth_headers(host_id, token),
    )
    assert resp.status_code == 404


def test_result_wrong_host_403(client, enroll_token):
    r1 = client.post(
        "/api/v1/agents/enroll",
        json={"hostname": "host-a", "enrollment_token": enroll_token},
    )
    r2 = client.post(
        "/api/v1/agents/enroll",
        json={"hostname": "host-b", "enrollment_token": enroll_token},
    )
    a_id, a_tok = r1.json()["host_id"], r1.json()["agent_token"]
    b_id, b_tok = r2.json()["host_id"], r2.json()["agent_token"]
    op_id = deploy(client, a_id).json()["operation_id"]
    client.post("/api/v1/agents/commands/poll", headers=auth_headers(a_id, a_tok))
    resp = client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {}},
        headers=auth_headers(b_id, b_tok),
    )
    assert resp.status_code == 403


# ------------------------------------------------------- lifecycle: start / stop


def test_stop_then_start_lifecycle(client, online_host):
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = deploy(client, host_id).json()["operation_id"]  # same op (dedup)
    # Simulate agent having deployed: poll, then report success with evidence.
    client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )
    # Stop the deployment (operator auth required in Phase 3B).
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    stop = client.post(f"/api/v1/applications/{dep_id}/stop", headers={"Authorization": f"Bearer {admin}"})
    assert stop.status_code == 202, stop.text
    stop_body = stop.json()
    assert stop_body["status"] == "QUEUED"
    assert stop_body["deployment_id"] == dep_id
    assert stop_body["template_key"] == "nginx-demo"


def test_stop_requires_existing_deployment(client):
    """Unauthenticated first (operator gate), then unknown deployment 404."""
    resp = client.post("/api/v1/applications/no-such-deployment/stop")
    assert resp.status_code == 401
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    resp = client.post(
        "/api/v1/applications/no-such-deployment/stop",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert resp.status_code == 404


def test_lifecycle_commands_carry_template_payload(client, online_host):
    """Stage B regression: START/STOP commands must include the template
    (container_name etc.) or the agent cannot name the container and the
    real run failed with UNAPPROVED_OPERATION ("container name '' outside
    managed prefix"). Mirrors the DEPLOY template attachment."""
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    # Simulate successful deploy so lifecycle ops are queueable.
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )
    for lifecycle in ("stop", "start"):
        from backend.tests.test_docker_authz import _login_admin

        admin = _login_admin(client)
        op = client.post(
            f"/api/v1/applications/{dep_id}/{lifecycle}",
            headers={"Authorization": f"Bearer {admin}"},
        ).json()
        poll = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()
        cmd = next(c for c in poll["commands"] if c["id"] == op["operation_id"])
        assert cmd["template"] is not None, f"{lifecycle} command must carry template"
        assert cmd["template"]["container_name"] == "nimbusops-nginx-demo-" + host_id[:8]
        assert cmd["template"]["key"] == "nginx-demo"
        # Complete it so the next lifecycle op is queueable.
        client.post(
            f"/api/v1/agents/commands/{cmd['id']}/result",
            json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "EXITED", "http_ok": None}},
            headers=auth_headers(host_id, token),
        )


def test_managed_apps_keep_distinct_probe_urls_despite_registered_access_url(client, online_host, monkeypatch, tmp_path):
    """A per-host app_access_url must not collapse deployments onto one address.

    The host override is one URL per host, so applying it to managed apps made
    nginx and whoami both show http://127.0.0.1:53077/. Each deployment now
    reports its own probe URL, always built from the template's host port;
    the agent-reported URL is evidence only (the agent can report the
    container port, e.g. 8080, which must never become the dashboard link).
    app_url uses the registered host (127.0.0.1) with each template's own
    host port, so deployments stay distinct and never collapse onto the
    single per-host override address.
    """
    import json
    from dataclasses import asdict

    from backend.app.provisioning.ssh import Target

    target = Target(
        "access-target", "192.168.56.107", "ubuntu", "deploy-host", "/key", "/known",
        "a" * 32, app_access_url="http://127.0.0.1:53077/",
    )
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({"access-target": {
        key: value for key, value in asdict(target).items() if key != "id"
    }}))
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(path))

    host_id, token = online_host
    nginx_id = deploy(client, host_id, "nginx-demo").json()["deployment_id"]
    whoami_id = deploy(client, host_id, "traefik-whoami").json()["deployment_id"]
    # The agent reports the URL it probed, which can carry the container
    # port (8080) instead of the host-mapped port; the dashboard link must
    # still be the template host port (18080).
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True, "http_status": 200, "app_url": "http://localhost:8080/"}},
        headers=auth_headers(host_id, token),
    )
    apps = client.get("/api/v1/applications").json()["applications"]
    nginx = next(item for item in apps if item["deployment_id"] == nginx_id)
    whoami = next(item for item in apps if item["deployment_id"] == whoami_id)
    assert nginx["probe_url"] == "http://localhost:18080/"
    assert nginx["app_url"] == "http://127.0.0.1:18080/"
    assert whoami["probe_url"] == "http://localhost:18081/"
    assert whoami["app_url"] == "http://127.0.0.1:18081/"
    assert nginx["app_url"] != whoami["app_url"]


def test_container_state_reports_exact_http_status(client, online_host):
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True, "http_status": 200}},
        headers=auth_headers(host_id, token),
    )
    body = client.get(f"/api/v1/applications/{dep_id}/container-state").json()
    assert body["http_ok"] is True
    assert body["http_status"] == 200


def test_container_state_endpoint(client, online_host):
    host_id, _ = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    resp = client.get(f"/api/v1/applications/{dep_id}/container-state")
    assert resp.status_code == 200
    body = resp.json()
    assert body["deployment_id"] == dep_id
    # No agent has reported yet: honest unknown, not fabricated.
    assert body["container_state"] in ("UNKNOWN", None, "NOT_REPORTED")
    assert body["http_ok"] is None or body["http_ok"] is False


# ------------------------------------------------------------ operation reading


def test_operation_states_transitions_visible(client, online_host):
    host_id, token = online_host
    op_id = deploy(client, host_id).json()["operation_id"]
    client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token))
    op = client.get(f"/api/v1/operations/{op_id}").json()
    assert op["status"] == "RUNNING"
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "FAILED", "error_code": "DOCKER_FAILURE", "error_message": "pull failed"},
        headers=auth_headers(host_id, token),
    )
    op = client.get(f"/api/v1/operations/{op_id}").json()
    assert op["status"] == "FAILED"
    assert op["error_code"] == "DOCKER_FAILURE"
    assert op["error_message"] == "pull failed"
    assert op["updated_at"] >= op["created_at"]


def test_unauthed_mutation_rejected(client, online_host):
    """REWRITTEN Phase 2 pin (was: unauthenticated mutation accepted 202).

    Phase 3B AC-01: application mutations require an operator session —
    401 without, 202 with (gerbang keamanan, bukan pelemahan).
    """
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    host_id, _ = online_host
    assert client.patch(
        f"/api/v1/hosts/{host_id}",
        headers={"Authorization": f"Bearer {admin}"},
        json={"docker_enabled": True},
    ).status_code == 200

    no_auth = client.post(
        "/api/v1/applications/deploy",
        json={"host_id": host_id, "template_key": "nginx-demo"},
    )
    assert no_auth.status_code == 401
    assert no_auth.json()["error"]["code"] == "OPERATOR_AUTH_REQUIRED"

    ok = client.post(
        "/api/v1/applications/deploy",
        headers={"Authorization": f"Bearer {admin}"},
        json={"host_id": host_id, "template_key": "nginx-demo"},
    )
    assert ok.status_code == 202


# ------------------------------------------------------------ F2: REMOVE op


def test_deploy_then_remove_end_to_end(client, online_host):
    """F2: deploy -> agent SUCCEEDED -> REMOVE -> agent SUCCEEDED -> row gone.

    The REMOVE operation follows the existing lifecycle pattern exactly:
    202 QUEUED for ADMIN with docker_enabled, claim via poll, first-write-wins
    result. On a SUCCEEDED REMOVE the ManagedDeployment row is deleted so the
    managed-app list becomes empty; history rows survive (FK cascade is
    explicit on delete only).
    """
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )
    # Applications list shows one app before removal.
    assert client.get("/api/v1/applications").json()["count"] == 1

    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    resp = client.post(
        f"/api/v1/applications/{dep_id}/remove",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "QUEUED"
    assert body["op_type"] == "REMOVE"
    assert body["deployment_id"] == dep_id

    # Agent claims the REMOVE and reports success (already-absent is also fine).
    poll = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()
    cmd = next(c for c in poll["commands"] if c["id"] == body["operation_id"])
    assert cmd["op_type"] == "REMOVE"
    assert cmd["template"]["container_name"].startswith("nimbusops-")
    result = client.post(
        f"/api/v1/agents/commands/{cmd['id']}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"already_absent": False}},
        headers=auth_headers(host_id, token),
    )
    assert result.status_code == 200
    assert result.json()["status"] == "SUCCEEDED"

    # The deployment row is gone: list is empty, detail 404.
    assert client.get("/api/v1/applications").json()["count"] == 0
    assert client.get(f"/api/v1/applications/{dep_id}/container-state").status_code == 404
    # The append-only host audit trail records the retirement (the operation
    # rows cascade with the deployment row by the pre-existing semantics).
    events = client.get(f"/api/v1/hosts/{host_id}/events").json()
    removal_events = [e for e in events["events"] if e["event"] == "DEPLOYMENT_REMOVED"]
    assert removal_events, f"expected DEPLOYMENT_REMOVED in host events: {events}"
    assert dep_id in (removal_events[0]["detail"] or "")


def test_remove_failed_keeps_deployment_row(client, online_host):
    """F2: a FAILED/UNKNOWN REMOVE never deletes the deployment row."""
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )

    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    resp = client.post(
        f"/api/v1/applications/{dep_id}/remove",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert resp.status_code == 202
    remove_op_id = resp.json()["operation_id"]
    poll = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()
    cmd = next(c for c in poll["commands"] if c["id"] == remove_op_id)
    # Agent reports failure: container belongs to someone else, row must stay.
    client.post(
        f"/api/v1/agents/commands/{cmd['id']}/result",
        json={
            "status": "FAILED",
            "error_code": "UNAPPROVED_OPERATION",
            "error_message": "container not owned by this deployment",
        },
        headers=auth_headers(host_id, token),
    )
    assert client.get("/api/v1/applications").json()["count"] == 1
    assert client.get(f"/api/v1/applications/{dep_id}/container-state").status_code == 200


def test_remove_requires_auth_and_existing_deployment(client, online_host):
    """F2: REMOVE follows the same gates: 401 unauthenticated, 404 unknown."""
    unauth = client.post("/api/v1/applications/no-such-deployment/remove")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "OPERATOR_AUTH_REQUIRED"

    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    unknown = client.post(
        "/api/v1/applications/no-such-deployment/remove",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert unknown.status_code == 404


def test_remove_gated_by_docker_enabled(client, online_host):
    """F2: REMOVE on a docker-disabled host is 403 DOCKER_NOT_AUTHORIZED (no op row)."""
    from backend.tests.test_docker_authz import _login_admin

    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )
    # Disable Docker again: REMOVE must be refused like other lifecycle ops.
    admin = _login_admin(client)
    from backend.tests.test_docker_authz import _patch_docker

    assert _patch_docker(client, admin, host_id, False).status_code == 200
    resp = client.post(
        f"/api/v1/applications/{dep_id}/remove",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "DOCKER_NOT_AUTHORIZED"


def test_remove_dedup_inflight(client, online_host):
    """F2: a second REMOVE while one is in-flight returns the SAME operation."""
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    first = client.post(f"/api/v1/applications/{dep_id}/remove", headers={"Authorization": f"Bearer {admin}"})
    assert first.status_code == 202
    second = client.post(f"/api/v1/applications/{dep_id}/remove", headers={"Authorization": f"Bearer {admin}"})
    assert second.status_code == 202
    assert second.json()["deduplicated"] is True
    assert second.json()["operation_id"] == first.json()["operation_id"]


def test_remove_unknown_result_keeps_row(client, online_host):
    """F2: UNKNOWN remove outcome keeps the row (only SUCCEEDED deletes)."""
    host_id, token = online_host
    dep_id = deploy(client, host_id).json()["deployment_id"]
    op_id = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()["commands"][0]["id"]
    client.post(
        f"/api/v1/agents/commands/{op_id}/result",
        json={"claim_generation": 1, "status": "SUCCEEDED", "result": {"container_state": "RUNNING", "http_ok": True}},
        headers=auth_headers(host_id, token),
    )
    from backend.tests.test_docker_authz import _login_admin

    admin = _login_admin(client)
    remove_op = client.post(f"/api/v1/applications/{dep_id}/remove", headers={"Authorization": f"Bearer {admin}"}).json()
    poll = client.post("/api/v1/agents/commands/poll", headers=auth_headers(host_id, token)).json()
    cmd = next(c for c in poll["commands"] if c["id"] == remove_op["operation_id"])
    client.post(
        f"/api/v1/agents/commands/{cmd['id']}/result",
        json={"claim_generation": 1, "status": "UNKNOWN", "error_code": "TIMEOUT"},
        headers=auth_headers(host_id, token),
    )
    assert client.get("/api/v1/applications").json()["count"] == 1
    assert client.get(f"/api/v1/applications/{dep_id}/container-state").status_code == 200

"""Zero-touch add-server transport: specs, probe trust, runner pin check."""

import hashlib
import json
import shlex
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from backend.app.provisioning import runner, transport, trust
from backend.app.provisioning.ssh import (
    Target,
    durable_wrapper,
    install_script,
    result_script,
)

ORIGIN = "https://127.0.0.1:28443"


def make_target(**changes):
    base = dict(
        id="target-1",
        address="192.0.2.10",
        username="ubuntu",
        hostname="new-vm",
        identity_file="/operator/new.key",
        known_hosts="/operator/known_hosts",
        machine_id="a" * 32,
        port=22,
        ca_bundle="/etc/nimbusops/new-ca.pem",
        instance="new",
    )
    return Target(**{**base, **changes})


def make_ca(
    tmp_path: Path,
    *,
    not_before: datetime | None = None,
    not_after: datetime | None = None,
) -> Path:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NimbusOps Test CA")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before if not_before is not None else now - timedelta(minutes=1))
        .not_valid_after(not_after if not_after is not None else now + timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = tmp_path / "ca.pem"
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return path


def test_tunnel_spec_is_derived_from_the_authorized_profile_only():
    target = make_target()
    spec = transport.build_tunnel_spec(
        target,
        {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"},
    )
    assert spec.name == "reverse-28443-new"
    assert spec.destination == "ubuntu@192.0.2.10"
    assert spec.identity_file == "/operator/new.key"
    assert spec.known_hosts == "/operator/known_hosts"
    assert spec.remote_port == 28443


@pytest.mark.parametrize("bad", ["../new", "a b", "new\n", "New"])
def test_tunnel_name_rejects_unsafe_instances(bad):
    with pytest.raises(ValueError):
        transport.build_tunnel_spec(
            make_target(instance=bad),
            {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"},
        )


def test_tunnel_name_derives_from_hostname_when_instance_blank():
    spec = transport.build_tunnel_spec(
        make_target(instance=""),
        {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"},
    )
    assert spec.name == "reverse-28443-new-vm"


def test_tunnel_spec_write_is_atomic_and_never_overrides_builtin(tmp_path, monkeypatch):
    targets = tmp_path / "targets.json"
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(targets))
    spec = transport.build_tunnel_spec(
        make_target(), {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"}
    )
    path = transport.write_tunnel_spec(spec)
    assert path == tmp_path / "tunnel-specs.json"
    assert json.loads(path.read_text())["reverse-28443-new"]["destination"] == "ubuntu@192.0.2.10"
    transport.write_tunnel_spec(spec)
    assert json.loads(path.read_text())["reverse-28443-new"]["remote_port"] == 28443
    with pytest.raises(ValueError):
        transport.write_tunnel_spec(
            transport.TunnelSpec(
                name="reverse-28443",
                destination="ubuntu@192.0.2.11",
                identity_file="/operator/new.key",
                known_hosts="/operator/known_hosts",
            )
        )


def test_prepare_transport_pushes_ca_then_starts_tunnel(monkeypatch, tmp_path):
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(tmp_path / "targets.json"))
    calls = []
    monkeypatch.setattr(
        transport, "push_probe_ca", lambda target: calls.append("ca") or {"state": "PUSHED"}
    )
    monkeypatch.setattr(
        transport, "start_tunnel", lambda name, spec_path=None: calls.append(("tunnel", name)) or "NAME=HEALTHY"
    )
    result = transport.prepare_transport(
        make_target(), {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"}, start=True
    )
    assert calls == ["ca", ("tunnel", "reverse-28443-new")]
    assert result["tunnel"]["state"] == "STARTED"
    assert result["ca"]["state"] == "PUSHED"


def test_prepare_transport_reports_failure_without_raising(monkeypatch, tmp_path):
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(tmp_path / "targets.json"))
    monkeypatch.setattr(transport, "push_probe_ca", lambda target: {"state": "SKIPPED"})
    monkeypatch.setattr(transport, "start_tunnel", lambda name, spec_path=None: (_ for _ in ()).throw(RuntimeError("x")))
    result = transport.prepare_transport(
        make_target(), {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"}, start=True
    )
    assert result["tunnel"]["state"] == "FAILED"
    assert result["tunnel"]["code"] == "TUNNEL_START_FAILED"


def test_start_tunnel_points_script_at_written_specs(tmp_path):
    seen = {}

    def run(argv, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="NAME=HEALTHY", stderr="")

    spec = tmp_path / "tunnel-specs.json"
    transport.start_tunnel("reverse-28443-new", spec, run=run)
    assert seen["env"]["NIMBUSOPS_TUNNEL_SPECS_FILE"] == str(spec)


def test_probe_ca_push_uses_strict_scp_and_verifies_hash(tmp_path, monkeypatch):
    ca = make_ca(tmp_path)
    monkeypatch.setenv("NIMBUSOPS_PROBE_CA_FILE", str(ca))
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        if argv[0] == "scp":
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        return SimpleNamespace(
            returncode=0,
            stdout=hashlib.sha256(ca.read_bytes()).hexdigest().encode() + b"\n",
            stderr=b"",
        )

    result = trust.push_probe_ca(make_target(), run=run)
    assert result["state"] == "PUSHED"
    scp = seen[0]
    assert scp[0] == "scp"
    assert "StrictHostKeyChecking=yes" in scp
    assert "-P" in scp and scp[scp.index("-P") + 1] == "22"
    assert scp[-1] == "ubuntu@192.0.2.10:.nimbusops-ca.pem"
    verify = seen[1]
    assert verify[0] == "ssh"
    assert "chmod 600" in verify[-1]


def test_probe_ca_push_skips_when_not_configured(monkeypatch):
    monkeypatch.delenv("NIMBUSOPS_PROBE_CA_FILE", raising=False)
    assert trust.push_probe_ca(make_target(), run=lambda *a, **k: None)["state"] == "SKIPPED"


def test_probe_ca_push_rejects_private_key_material(tmp_path, monkeypatch):
    path = tmp_path / "secret.pem"
    path.write_text("-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----\n")
    monkeypatch.setenv("NIMBUSOPS_PROBE_CA_FILE", str(path))
    with pytest.raises(ValueError):
        trust.read_public_ca(path)


def test_probe_ca_rejects_expired_ca(tmp_path):
    now = datetime.now(timezone.utc)
    ca = make_ca(
        tmp_path,
        not_before=now - timedelta(days=2),
        not_after=now - timedelta(hours=1),
    )
    with pytest.raises(ValueError, match="PROBE_CA_EXPIRED"):
        trust.read_public_ca(ca)


def test_probe_ca_rejects_expiring_soon_ca(tmp_path):
    now = datetime.now(timezone.utc)
    ca = make_ca(tmp_path, not_after=now + timedelta(days=10))
    with pytest.raises(ValueError, match="PROBE_CA_EXPIRING_SOON"):
        trust.read_public_ca(ca)


def test_probe_ca_rejects_not_yet_valid_ca(tmp_path):
    now = datetime.now(timezone.utc)
    ca = make_ca(
        tmp_path,
        not_before=now + timedelta(days=1),
        not_after=now + timedelta(days=90),
    )
    with pytest.raises(ValueError, match="PROBE_CA_NOT_YET_VALID"):
        trust.read_public_ca(ca)


def test_probe_ca_push_fails_for_expired_ca_without_copying(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    ca = make_ca(
        tmp_path,
        not_before=now - timedelta(days=2),
        not_after=now - timedelta(hours=1),
    )
    monkeypatch.setenv("NIMBUSOPS_PROBE_CA_FILE", str(ca))
    result = trust.push_probe_ca(make_target(), run=lambda *a, **k: None)
    assert result == {"state": "FAILED", "code": "PROBE_CA_EXPIRED"}


def test_expected_pins_match_the_scripts_the_backend_sends(monkeypatch):
    target = make_target()
    pins = runner.expected_pins(target, ORIGIN)
    script = install_script(target, ORIGIN)
    assert pins["install"] == hashlib.sha256(script.encode()).hexdigest()
    assert pins["recover"] == hashlib.sha256(durable_wrapper(target, script).encode()).hexdigest()
    assert pins["result"] == hashlib.sha256(result_script(target).encode()).hexdigest()


def test_runner_status_is_parsed_without_raw_output():
    parsed = runner.parse_runner_status(
        "NIMBUSOPS_DEMO2 status=ACTIVE install=aaa recover=bbb result=ccc state=/x unit=/y\n"
    )
    assert parsed == {"install": "aaa", "recover": "bbb", "result": "ccc"}
    assert runner.parse_runner_status("garbage") is None


def test_pin_status_reports_stale_and_missing(tmp_path, monkeypatch):
    target = make_target(privileged_runner="/usr/local/sbin/nimbusops-new")
    monkeypatch.setattr(
        runner,
        "read_runner_status",
        lambda target, **kwargs: {"install": "a" * 64, "recover": "b" * 64, "result": "c" * 64},
    )
    stale = runner.pin_status(target, ORIGIN)
    assert stale["mode"] == "HASH_PINNED"
    assert stale["in_sync"] is False
    assert stale["code"] == "RUNNER_PINS_STALE"

    monkeypatch.setattr(runner, "read_runner_status", lambda target, **kwargs: None)
    missing = runner.pin_status(target, ORIGIN)
    assert missing["in_sync"] is False
    assert missing["code"] == "RUNNER_STATUS_UNAVAILABLE"


def test_pin_status_for_plain_sudo_target_is_not_applicable():
    status = runner.pin_status(make_target(privileged_runner=""), ORIGIN)
    assert status["mode"] == "SUDO_N"
    assert status["in_sync"] is None


def test_registration_readiness_exposes_transport_and_optional_preflight(
    client, monkeypatch, tmp_path, db_session
):
    from backend.app.api import provisioning
    from backend.app.main import app
    from backend.tests.test_operator_auth import _seed_operator

    profiles = tmp_path / "profiles.json"
    profiles.write_text(
        json.dumps(
            {
                "new": {
                    "identity_file": "/operator/new.key",
                    "known_hosts": "/operator/known_hosts",
                }
            }
        )
    )
    monkeypatch.setenv("NIMBUSOPS_SSH_PROFILES_FILE", str(profiles))
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(tmp_path / "targets.json"))
    monkeypatch.setenv("NIMBUSOPS_AUTO_PREFLIGHT", "1")
    monkeypatch.setenv("NIMBUSOPS_TUNNELS_ENABLED", "0")
    operator = _seed_operator(db_session)
    app.dependency_overrides[provisioning.admin] = lambda: operator
    try:
        monkeypatch.setattr(
            provisioning,
            "prepare_transport",
            lambda target, profile, start: {
                "ca": {"state": "PUSHED"},
                "tunnel": {"name": "reverse-28443-new", "state": "STARTED"},
            },
        )
        monkeypatch.setattr(provisioning, "preflight", lambda target: {"hostname": target.hostname})
        monkeypatch.setattr(
            provisioning,
            "save_plan",
            lambda db, actor, target, facts: SimpleNamespace(
                id="validation", plan_hash="d" * 64, expires_at=1
            ),
        )
        created = client.post(
            "/api/v1/provisioning/targets",
            json=dict(
                hostname="new-vm",
                address="192.0.2.10",
                port=22,
                username="ubuntu",
                profile_id="new",
                machine_id="a" * 32,
                instance="new",
            ),
        )
        assert created.status_code == 201
        assert set(created.json()) == {"id", "hostname", "address"}
        response = client.get(
            f"/api/v1/provisioning/targets/{created.json()['id']}/readiness"
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["transport"]["tunnel"]["state"] == "STARTED"
    assert body["preflight"]["state"] == "READY"
    assert body["preflight"]["validation_id"] == "validation"
    assert "/operator" not in response.text


def test_registration_survives_transport_and_preflight_failure(client, monkeypatch, tmp_path, db_session):
    from backend.app.api import provisioning
    from backend.app.main import app
    from backend.tests.test_operator_auth import _seed_operator

    profiles = tmp_path / "profiles.json"
    profiles.write_text(
        json.dumps(
            {"new": {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"}}
        )
    )
    monkeypatch.setenv("NIMBUSOPS_SSH_PROFILES_FILE", str(profiles))
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(tmp_path / "targets.json"))
    monkeypatch.setenv("NIMBUSOPS_AUTO_PREFLIGHT", "1")
    monkeypatch.setenv("NIMBUSOPS_TUNNELS_ENABLED", "0")
    operator = _seed_operator(db_session)
    app.dependency_overrides[provisioning.admin] = lambda: operator
    try:
        monkeypatch.setattr(
            provisioning,
            "prepare_transport",
            lambda target, profile, start: (_ for _ in ()).throw(RuntimeError("down")),
        )
        monkeypatch.setattr(
            provisioning, "preflight", lambda target: (_ for _ in ()).throw(ValueError("SSH_PREFLIGHT_REJECTED"))
        )
        created = client.post(
            "/api/v1/provisioning/targets",
            json=dict(
                hostname="new-vm",
                address="192.0.2.10",
                port=22,
                username="ubuntu",
                profile_id="new",
                machine_id="a" * 32,
                instance="new",
            ),
        )
        assert created.status_code == 201
        response = client.get(
            f"/api/v1/provisioning/targets/{created.json()['id']}/readiness"
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["transport"]["state"] == "FAILED"
    assert body["preflight"] == {"state": "FAILED", "code": "PREFLIGHT_REJECTED"}


def test_runner_pin_endpoint_is_admin_only(client, monkeypatch, tmp_path, db_session):
    from backend.app.api import provisioning
    from backend.app.main import app
    from backend.tests.test_operator_auth import _seed_operator

    profiles = tmp_path / "profiles.json"
    profiles.write_text(
        json.dumps({"new": {"identity_file": "/operator/new.key", "known_hosts": "/operator/known_hosts"}})
    )
    targets = tmp_path / "targets.json"
    monkeypatch.setenv("NIMBUSOPS_SSH_PROFILES_FILE", str(profiles))
    monkeypatch.setenv("NIMBUSOPS_SSH_TARGETS_FILE", str(targets))
    monkeypatch.setenv("NIMBUSOPS_PROVISIONING_ORIGIN", ORIGIN)
    operator = _seed_operator(db_session)
    app.dependency_overrides[provisioning.admin] = lambda: operator
    try:
        created = client.post(
            "/api/v1/provisioning/targets",
            json=dict(
                hostname="new-vm",
                address="192.0.2.10",
                port=22,
                username="ubuntu",
                profile_id="new",
                machine_id="a" * 32,
                instance="new",
            ),
        ).json()
        monkeypatch.setattr(
            provisioning,
            "pin_status",
            lambda target, origin: {"mode": "HASH_PINNED", "in_sync": False, "code": "RUNNER_PINS_STALE"},
        )
        response = client.get(f"/api/v1/provisioning/targets/{created['id']}/runner")
        assert response.status_code == 200
        assert response.json()["code"] == "RUNNER_PINS_STALE"
    finally:
        app.dependency_overrides.clear()
    app.dependency_overrides.clear()
    assert client.get(f"/api/v1/provisioning/targets/{created['id']}/runner").status_code == 401

"""Integration: real agent code path against the real backend over HTTP.

NOT an Ubuntu verification: this runs on the local development OS
(Windows here). It exercises genuine psutil telemetry, genuine HTTP
transport, real persistence, and real status computation end to end.
"""

import json
import os
import pathlib
import tempfile

import pytest

os.environ.setdefault("NIMBUSOPS_ENROLLMENT_MODE", "legacy")
os.environ.setdefault("NIMBUSOPS_ENROLLMENT_TOKEN", "int-enroll-token-0123456789abcdefXYZ")
os.environ.setdefault("NIMBUSOPS_TOKEN_PEPPER", "int-pepper-0123456789abcdefXYZ-4567")
os.environ.setdefault("NIMBUSOPS_DATABASE_URL", f"sqlite:///{pathlib.Path(tempfile.mkdtemp(prefix='nops-int-')) / 'int.db'}")

import httpx  # noqa: E402

from backend.app.core.config import get_settings  # noqa: E402
from backend.app.core.db import create_all, engine  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import Telemetry  # noqa: E402

# Agent imports (real agent code, not mocks)
from nimbusops_agent.telemetry import collect_telemetry, host_info_snapshot  # noqa: E402
from nimbusops_agent import client as agent_client  # noqa: E402


def _enroll_token() -> str:
    """Use the token the loaded settings actually hold (import-order safe)."""
    from backend.app.core.config import get_settings

    return get_settings().enrollment_token


@pytest.fixture(scope="module")
def server_url():
    """Run a real uvicorn server on a loopback port for the integration tests."""
    create_all()
    import threading
    import time as _time

    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=8991, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    # Wait for readiness.
    for _ in range(50):
        try:
            import httpx as _h

            if _h.get("http://127.0.0.1:8991/api/v1/health").status_code == 200:
                break
        except Exception:
            _time.sleep(0.1)
    yield "http://127.0.0.1:8991", None
    server.should_exit = True
    thread.join(timeout=5)


def _agent_sender(server_url, transport, host_id="", token=""):
    s = agent_client.Sender(server_url=server_url, host_id=host_id, agent_token=token)
    return s


def test_bootstrap_fqdn_agent_over_real_http(server_url, tmp_path):
    """Disposable admin, scoped bootstrap and genuine collectors over loopback."""
    from backend.app.core.db import SessionLocal
    from backend.tests.test_operator_auth import _seed_operator
    from nimbusops_agent.config import Config
    from nimbusops_agent.main import ensure_enrolled, run_cycle

    server, _ = server_url
    with SessionLocal() as db:
        _seed_operator(db, username="scratch-http-admin")
    with httpx.Client(base_url=server) as operator:
        login = operator.post("/api/v1/operators/login", json={"username": "scratch-http-admin", "password": "secret-pw"})
        assert login.status_code == 200
        operator.headers["Authorization"] = f"Bearer {login.json()['session_token']}"
        issued = operator.post("/api/v1/operators/bootstrap-tokens", json={"hostname": "http-demo.example.org"})
        assert issued.status_code == 201
        cfg = Config(server_url=server, enrollment_token="", bootstrap_token=issued.json()["token"], hostname="http-demo.example.org", state_file=tmp_path / "agent.json", telemetry_only=True)
        identity, created = ensure_enrolled(cfg)
        assert created
        sender = _agent_sender(server, None, identity.host_id, identity.agent_token)
        try:
            ok, detail = run_cycle(sender, telemetry_only=True)
            assert ok, detail
        finally:
            sender.close()
        host = operator.get(f"/api/v1/hosts/{identity.host_id}").json()
        assert host["hostname"] == "http-demo.example.org"
        assert host["status"] == "ONLINE"
        assert host["last_seen_at"] and host["last_telemetry_at"] and host["latest_metrics"]


def test_full_agent_to_backend_flow(server_url):
    server, transport = server_url

    # 1. Agent enrolls with the real enrollment payload.
    sender = _agent_sender(server, transport)
    ok, result = sender.enroll(
        hostname="integration-host",
        enrollment_token=_enroll_token(),
        info=host_info_snapshot(),
    )
    assert ok, result
    host_id, agent_token = result["host_id"], result["agent_token"]

    # 2. Real psutil telemetry is collected and accepted.
    sender = _agent_sender(server, transport, host_id, agent_token)
    telemetry = collect_telemetry()
    ok, detail = sender.send_telemetry(telemetry)
    assert ok, detail

    # 3. Backend actually persisted it (DB query, not API echo).
    with engine.connect() as conn:
        rows = conn.execute(
            Telemetry.__table__.select().where(Telemetry.host_id == host_id)
        ).mappings().all()
    assert len(rows) == 1
    row = rows[0]
    assert row["cpu_percent"] == pytest.approx(telemetry["cpu_percent"])
    assert row["memory_total_bytes"] == telemetry["memory_total_bytes"]
    assert row["disk_total_bytes"] == telemetry["disk_total_bytes"]

    # 4. Human-authenticated API exposes it with honest status.
    public = httpx.Client(base_url=server)
    from backend.scripts.create_operator import create_operator
    create_operator('integration-reader', 'integration-test-password', 'VIEWER')
    session = public.post('/api/v1/operators/login', json={'username':'integration-reader','password':'integration-test-password'})
    assert session.status_code == 200
    public.headers['Authorization'] = 'Bearer ' + session.json()['session_token']
    host = public.get(f"/api/v1/hosts/{host_id}").json()
    assert host["status"] == "ONLINE"
    assert host["latest_metrics"]["cpu_percent"] == pytest.approx(telemetry["cpu_percent"])
    assert host["last_telemetry_at"] is not None

    # 5. Heartbeat keeps it online.
    ok, detail = sender.send_heartbeat(host_info_snapshot())
    assert ok, detail

    # 6. Wrong credential is rejected on the same path the real agent uses.
    bad = _agent_sender(server, transport, host_id, "not-the-token")
    with pytest.raises(agent_client.AuthError):
        bad.send_telemetry({**{k: v for k, v in telemetry.items() if not k.startswith("_")}})


def test_tampered_telemetry_rejected(server_url):
    server, transport = server_url
    sender = _agent_sender(server, transport)
    ok, result = sender.enroll("tamper-host", _enroll_token(), host_info_snapshot())
    assert ok
    host_id, token = result["host_id"], result["agent_token"]
    sender = _agent_sender(server, transport, host_id, token)
    telemetry = collect_telemetry()
    telemetry["cpu_percent"] = 150.0  # Out of physical bounds.
    ok, detail = sender.send_telemetry(telemetry)
    assert not ok
    assert "422" in detail

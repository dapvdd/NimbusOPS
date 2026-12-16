"""Integration contract: degraded + inventory completeness end to end.

Agent executor reports result.degraded=true on SUCCEEDED-but-unprobed
deploys and inventory incomplete/truncated/managed_only/total_seen.
The backend must store and re-emit those signals under the exact field
names the frontend reads (degraded; incomplete/truncated/managed_only/
total_containers) instead of dropping them.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from backend.app.models import DeploymentOperation
from backend.app.services.deployments import _op_out, _reported_state
from backend.tests.test_inventory_api import _beat, _enroll


def _op(result: dict) -> DeploymentOperation:
    now = datetime.now(timezone.utc)
    return DeploymentOperation(
        id="op-1", deployment_id="dep-1", host_id="host-1",
        op_type="DEPLOY", status="SUCCEEDED",
        created_at=now, updated_at=now, completed_at=now,
        result_json=json.dumps(result),
    )


def test_degraded_result_surfaces_on_operation_out():
    out = _op_out(_op({"container_state": "RUNNING", "http_ok": False,
                       "degraded": True}))
    assert out.status == "SUCCEEDED"
    assert out.degraded is True
    assert _reported_state(_op({"degraded": True}))[-1] is True


def test_clean_result_is_not_degraded():
    out = _op_out(_op({"container_state": "RUNNING", "http_ok": True,
                       "degraded": False}))
    assert out.degraded is False
    assert _op_out(_op({})).degraded is False


def test_inventory_completeness_contract_round_trip(client):
    host_id, token = _enroll(client)
    _beat(client, host_id, token, extra={"inventory": {
        "containers": [{"id": "abc123", "names": "nimbusops-nginx-x",
                        "image": "nginx", "state": "running",
                        "managed": True, "deployment_id": "d1"}],
        "observed_at": "2026-11-12T10:00:00Z",
        "incomplete": True, "truncated": True, "managed_only": True,
        "total_seen": 7,
    }})
    body = client.get(f"/api/v1/hosts/{host_id}/inventory").json()
    assert body["incomplete"] is True
    assert body["truncated"] is True
    assert body["managed_only"] is True
    assert body["total_containers"] == 7
    assert body["reported_count"] == 1
    assert body["stored_count"] == 1


def test_inventory_complete_snapshot_reports_contract_fields(client):
    host_id, token = _enroll(client)
    _beat(client, host_id, token, extra={"inventory": {
        "containers": [{"id": "abc123", "names": "nimbusops-nginx-x",
                        "image": "nginx", "state": "running",
                        "managed": True, "deployment_id": "d1"}],
        "observed_at": "2026-11-12T10:00:00Z",
        "managed_only": True, "total_containers": 1,
    }})
    body = client.get(f"/api/v1/hosts/{host_id}/inventory").json()
    assert body["incomplete"] is False
    assert body["truncated"] is False
    assert body["managed_only"] is True
    assert body["total_containers"] == 1

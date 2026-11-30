"""Dashboard eligibility must match the atomic reconciliation proof."""
from backend.app.services.provisioning import reconciliation_eligibility
from backend.tests.test_provisioning_reconciliation import admitted_failure  # noqa: F401


def test_admitted_failure_is_marked_for_dashboard(client, db_session, admitted_failure):
    job, target, headers = admitted_failure
    assert reconciliation_eligibility(db_session, job) is True
    result = client.get(f"/api/v1/provisioning/jobs/{job.id}", headers=headers)
    assert result.status_code == 200
    assert result.json()["reconciliation_allowed"] is True
    assert client.post(f"/api/v1/provisioning/jobs/{job.id}/reconcile",
                       headers=headers).status_code == 200
    db_session.expire_all()
    assert reconciliation_eligibility(db_session, job) is False

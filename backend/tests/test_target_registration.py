"""Registration persists authorization without accepting credential paths."""
import json
from types import SimpleNamespace

import pytest

from backend.app.api import provisioning
from backend.app.main import app


@pytest.fixture
def registration(client, monkeypatch, tmp_path):
    profiles = tmp_path / 'profiles.json'
    profiles.write_text(json.dumps({'ubuntu': {
        'identity_file': '/operator/ubuntu.key',
        'known_hosts': '/operator/known_hosts',
    }}))
    targets = tmp_path / 'targets.json'
    monkeypatch.setenv('NIMBUSOPS_SSH_PROFILES_FILE', str(profiles))
    monkeypatch.setenv('NIMBUSOPS_SSH_TARGETS_FILE', str(targets))
    app.dependency_overrides[provisioning.admin] = lambda: SimpleNamespace(id='admin')
    yield client, targets
    app.dependency_overrides.clear()


def payload(**changes):
    base = dict(hostname='ubuntu-vm', address='192.168.56.107', port=22,
                username='ubuntu', profile_id='ubuntu', machine_id='a' * 32)
    return {**base, **changes}


def test_admin_can_register_persistent_target_without_exposing_key(registration):
    client, path = registration
    response = client.post('/api/v1/provisioning/targets', json=payload())
    assert response.status_code == 201
    target = response.json()
    assert target['hostname'] == 'ubuntu-vm'
    assert '/operator' not in response.text
    assert json.loads(path.read_text())[target['id']]['machine_id'] == 'a' * 32
    assert client.get('/api/v1/provisioning/targets').json()['targets'] == [target]


def test_duplicate_registration_does_not_replace_authorization(registration):
    client, path = registration
    assert client.post('/api/v1/provisioning/targets', json=payload()).status_code == 201
    before = path.read_bytes()
    assert client.post('/api/v1/provisioning/targets', json=payload()).status_code == 409
    assert path.read_bytes() == before


def test_executor_opt_in_is_persisted_and_unknown_mode_is_rejected(registration):
    client, path = registration
    response = client.post('/api/v1/provisioning/targets', json=payload(agent_mode='executor'))
    assert response.status_code == 201
    record = json.loads(path.read_text())[response.json()['id']]
    assert record['agent_mode'] == 'executor'
    assert client.post('/api/v1/provisioning/targets', json=payload(
        hostname='other-vm', address='192.168.56.108', machine_id='b' * 32,
        agent_mode='root')).status_code == 422


def test_app_access_url_is_persisted_and_credential_urls_rejected(registration):
    client, path = registration
    response = client.post('/api/v1/provisioning/targets',
                           json=payload(app_access_url='http://127.0.0.1:53077/'))
    assert response.status_code == 201
    record = json.loads(path.read_text())[response.json()['id']]
    assert record['app_access_url'] == 'http://127.0.0.1:53077/'
    rejected = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='other-vm', address='192.168.56.108', machine_id='b' * 32,
        app_access_url='http://user:pass@127.0.0.1/'))
    assert rejected.status_code == 422


def test_access_url_resolver_is_host_scoped_and_fails_closed(registration):
    from backend.app.provisioning.registration import app_access_url_for

    client, _ = registration
    client.post('/api/v1/provisioning/targets',
                json=payload(app_access_url='http://127.0.0.1:53077/'))
    assert app_access_url_for('ubuntu-vm') == 'http://127.0.0.1:53077/'
    assert app_access_url_for('other-vm') is None


def test_preflight_discloses_docker_permission_for_executor(registration, monkeypatch, db_session):
    from backend.tests.test_operator_auth import _seed_operator

    client, _ = registration
    operator = _seed_operator(db_session)
    app.dependency_overrides[provisioning.admin] = lambda: operator
    created = client.post('/api/v1/provisioning/targets',
                          json=payload(agent_mode='executor')).json()
    monkeypatch.setattr(provisioning, 'preflight',
                        lambda target: {'hostname': target.hostname})
    response = client.post('/api/v1/provisioning/preflight',
                           json={'target_id': created['id']})
    assert response.status_code == 200
    changes = response.json()['changes']
    assert 'Install executor agent with Docker socket access' in changes
    assert 'No Docker permissions' not in changes


def test_browser_cannot_supply_private_key_path(registration):
    client, path = registration
    assert client.post('/api/v1/provisioning/targets', json=payload(identity_file='/etc/key')).status_code == 422
    assert not path.exists()


def test_unknown_profile_and_invalid_address_are_rejected(registration):
    client, path = registration
    data = payload()
    data['profile_id'] = 'unknown'
    assert client.post('/api/v1/provisioning/targets', json=data).status_code == 409
    data = payload()
    data['address'] = '-oProxyCommand=bad'
    assert client.post('/api/v1/provisioning/targets', json=data).status_code == 422
    assert not path.exists()


def test_registration_requires_login(client):
    assert client.post('/api/v1/provisioning/targets', json=payload()).status_code == 401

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


def test_windows_absolute_profile_paths_can_register_target(registration):
    import os

    client, path = registration
    profile_file = os.environ['NIMBUSOPS_SSH_PROFILES_FILE']
    with open(profile_file, 'w', encoding='utf-8') as stream:
        json.dump({'win': {
            'identity_file': r'C:\Users\user\.ssh\ssh-davidlab-azure.pem',
            'known_hosts': r'C:\Users\user\.ssh\known_hosts',
        }}, stream)
    response = client.post('/api/v1/provisioning/targets', json=payload(
        profile_id='win', hostname='vm-david-az-01', address='100.67.90.104',
        machine_id='231680d3f6714cde918a028a8f636df5', instance='az01',
        ca_bundle='/etc/nimbusops-az01-ca.pem'))
    assert response.status_code == 201
    record = json.loads(path.read_text())[response.json()['id']]
    assert record['identity_file'] == r'C:\Users\user\.ssh\ssh-davidlab-azure.pem'
    assert record['known_hosts'] == r'C:\Users\user\.ssh\known_hosts'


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


def test_admin_can_remove_mistyped_target_without_touching_others(registration):
    client, path = registration
    wrong = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='NimbusOps', address='100.68.199.76', machine_id='d' * 32)).json()
    keep = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='other-vm', address='192.0.2.11', machine_id='e' * 32)).json()
    response = client.delete(f"/api/v1/provisioning/targets/{wrong['id']}")
    assert response.status_code == 200
    assert json.loads(path.read_text()) == {
        keep['id']: {
            'address': '192.0.2.11', 'username': 'ubuntu', 'hostname': 'other-vm',
            'identity_file': '/operator/ubuntu.key', 'known_hosts': '/operator/known_hosts',
            'machine_id': 'e' * 32, 'port': 22, 'ca_bundle': None,
            'instance': '', 'privileged_runner': '',
            'agent_mode': 'telemetry-only', 'app_access_url': '',
        }
    }
    assert client.get('/api/v1/provisioning/targets').json()['targets'] == [keep]


def test_baseline_demo_targets_cannot_be_removed(registration):
    client, path = registration
    common = {
        'identity_file': '/operator/ubuntu.key', 'known_hosts': '/operator/known_hosts',
        'username': 'ubuntu', 'port': 22, 'ca_bundle': None, 'instance': '',
        'privileged_runner': '', 'agent_mode': 'telemetry-only', 'app_access_url': '',
    }
    path.write_text(json.dumps({
        'demo-local': {**common, 'address': '192.168.56.107', 'hostname': 'ubuntuserver',
                       'machine_id': 'a' * 32},
        'demo-azure': {**common, 'address': '100.67.90.104', 'hostname': 'vm-david-az-01',
                       'machine_id': 'b' * 32},
    }))
    before = path.read_bytes()
    for target_id in ('demo-local', 'demo-azure'):
        assert client.delete(f'/api/v1/provisioning/targets/{target_id}').status_code == 409
    assert path.read_bytes() == before


def test_target_bound_to_enrolled_host_cannot_be_removed(registration, db_session):
    from backend.app.models import Host
    from backend.app.models.provisioning import ProvisioningConnection, ProvisioningTarget

    client, path = registration
    created = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='bound-vm', address='192.0.2.20', machine_id='f' * 32)).json()
    connection = ProvisioningConnection(id='connection', provider='GENERIC_LINUX',
                                        display_name='test', policy_hash='0' * 64, enabled=True)
    host = Host(id='host', hostname='bound-vm', agent_token_hash='0' * 64,
                enrollment_status='ENROLLED')
    db_session.add_all([connection, host])
    db_session.flush()
    db_session.add(ProvisioningTarget(id=created['id'], connection_id=connection.id,
                                      canonical_key='ssh-machine:' + 'f' * 32,
                                      host_id=host.id, mapping_status='MAPPED'))
    db_session.commit()
    before = path.read_bytes()
    assert client.delete(f"/api/v1/provisioning/targets/{created['id']}").status_code == 409
    assert path.read_bytes() == before


def test_remove_unknown_target_returns_404_and_requires_login(client, registration):
    _, path = registration
    assert client.delete('/api/v1/provisioning/targets/missing').status_code == 404
    app.dependency_overrides.clear()
    assert client.delete('/api/v1/provisioning/targets/missing').status_code == 401


def test_explicit_ca_bundle_is_persisted_and_path_traversal_rejected(registration):
    client, path = registration
    created = client.post('/api/v1/provisioning/targets',
                          json=payload(ca_bundle='/etc/nimbusops-az01-ca.pem'))
    assert created.status_code == 201
    record = json.loads(path.read_text())[created.json()['id']]
    assert record['ca_bundle'] == '/etc/nimbusops-az01-ca.pem'
    rejected = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='other-vm', address='192.168.56.108', machine_id='b' * 32,
        ca_bundle='/etc/../outside.pem'))
    assert rejected.status_code == 422
    doubled = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='third-vm', address='192.168.56.109', machine_id='c' * 32,
        ca_bundle='/etc//outside.pem'))
    assert doubled.status_code == 422


def test_profile_ca_default_is_kept_unless_overridden(registration, monkeypatch):
    import os

    client, path = registration
    profile_file = os.environ['NIMBUSOPS_SSH_PROFILES_FILE']
    profile_data = json.loads(open(profile_file, encoding='utf-8').read())
    profile_data['ubuntu']['ca_bundle'] = '/etc/profile-ca.pem'
    with open(profile_file, 'w', encoding='utf-8') as stream:
        json.dump(profile_data, stream)
    default = client.post('/api/v1/provisioning/targets', json=payload())
    assert default.status_code == 201
    records = json.loads(path.read_text())
    assert records[default.json()['id']]['ca_bundle'] == '/etc/profile-ca.pem'
    override = client.post('/api/v1/provisioning/targets', json=payload(
        hostname='other-vm', address='192.168.56.108', machine_id='b' * 32,
        ca_bundle='/etc/explicit-ca.pem'))
    assert override.status_code == 201
    assert json.loads(path.read_text())[override.json()['id']]['ca_bundle'] == '/etc/explicit-ca.pem'


def test_host_key_endpoint_returns_all_pinned_fingerprints_without_key_material(registration):
    import base64
    import os

    client, _ = registration
    ed25519 = base64.b64encode(b'pinned-ed25519-blob').decode('ascii')
    rsa = base64.b64encode(b'pinned-rsa-blob').decode('ascii')
    known_hosts = os.path.join(os.path.dirname(os.environ['NIMBUSOPS_SSH_PROFILES_FILE']), 'known_hosts')
    with open(known_hosts, 'w', encoding='utf-8') as stream:
        stream.write(f'[192.168.56.120]:2222 ssh-ed25519 {ed25519}\n')
        stream.write(f'[192.168.56.120]:2222 ssh-rsa {rsa}\n')
    profile_file = os.environ['NIMBUSOPS_SSH_PROFILES_FILE']
    profile_data = json.loads(open(profile_file, encoding='utf-8').read())
    profile_data['ubuntu']['known_hosts'] = known_hosts
    with open(profile_file, 'w', encoding='utf-8') as stream:
        json.dump(profile_data, stream)

    response = client.get('/api/v1/provisioning/profiles/ubuntu/host-key',
                          params={'address': '192.168.56.120', 'port': 2222})
    assert response.status_code == 200
    data = response.json()
    assert data['address'] == '192.168.56.120'
    assert data['port'] == 2222
    assert [item['key_type'] for item in data['fingerprints']] == ['ssh-ed25519', 'ssh-rsa']
    assert all(item['fingerprint'].startswith('SHA256:') for item in data['fingerprints'])
    assert ed25519 not in response.text
    assert rsa not in response.text
    missing = client.get('/api/v1/provisioning/profiles/ubuntu/host-key',
                         params={'address': '192.168.56.121'})
    assert missing.status_code == 404


def test_malformed_ssh_profile_values_fail_closed(registration):
    import os

    client, _ = registration
    profile_file = os.environ['NIMBUSOPS_SSH_PROFILES_FILE']
    with open(profile_file, 'w', encoding='utf-8') as stream:
        json.dump({'ubuntu': {'identity_file': '/operator/key', 'known_hosts': 42}}, stream)

    response = client.get('/api/v1/provisioning/profiles/ubuntu/host-key',
                          params={'address': '192.168.56.120'})
    assert response.status_code == 503
    assert response.json()['detail'] == 'SSH_PROFILES_INVALID'


def test_setup_contract_exposes_origin_and_policy_without_secrets(registration, monkeypatch):
    monkeypatch.setenv('NIMBUSOPS_PROVISIONING_ORIGIN', 'https://127.0.0.1:28443')
    client, _ = registration
    response = client.get('/api/v1/provisioning/setup-contract')
    assert response.status_code == 200
    data = response.json()
    assert data['provisioning_origin'] == 'https://127.0.0.1:28443'
    assert data['ssh']['authentication'] == 'SSH key'
    assert data['ssh']['password_auth'] is False
    assert data['docker']['default_enabled'] is False
    assert 'PRIVATE KEY' not in response.text
    assert 'NOPASSWD: ALL' not in response.text

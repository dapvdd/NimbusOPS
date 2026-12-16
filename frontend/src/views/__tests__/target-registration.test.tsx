import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, it, expect, vi } from 'vitest';
import { ApiFailure } from '../../api/client';
import AutomaticSetup from '../AutomaticSetup';
vi.mock('../SetupHistory', () => ({default: () => <div />}));
afterEach(() => {vi.restoreAllMocks(); sessionStorage.clear();});

it('explains how to unblock registration when no SSH profiles are configured', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: []});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  render(<AutomaticSetup />);
  expect(await screen.findByText(/No SSH profiles configured/i)).toHaveTextContent(/operator.*controller/i);
  expect(screen.getByRole('button', {name: 'Add server'})).toBeDisabled();
});

it('registers a server from the dashboard and offers it for preflight', async () => {
  const { provisioning } = await import('../../api/provisioning');
  const target = {id: 'new-id', hostname: 'vm-ubuntu', address: '192.168.56.107'};
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  const register = vi.spyOn(provisioning, 'register').mockResolvedValue(target);
  render(<AutomaticSetup />);
  expect(await screen.findByLabelText('Hostname')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Hostname'), {target: {value: 'vm-ubuntu'}});
  fireEvent.change(screen.getByLabelText('IP address'), {target: {value: '192.168.56.107'}});
  fireEvent.change(screen.getByLabelText('SSH user'), {target: {value: 'ubuntuserver'}});
  fireEvent.change(screen.getByLabelText('Machine ID'), {target: {value: 'a'.repeat(32)}});
  fireEvent.click(screen.getByRole('button', {name: 'Add server'}));
  await waitFor(() => expect(register).toHaveBeenCalledWith(expect.objectContaining({
    hostname: 'vm-ubuntu', address: '192.168.56.107', port: 22,
    username: 'ubuntuserver', profile_id: 'ubuntu', machine_id: 'a'.repeat(32), instance: '',
    agent_mode: 'telemetry-only', app_access_url: '',
  })));
  expect(await screen.findByRole('option', {name: /vm-ubuntu/})).toBeInTheDocument();
});

it('sends an explicit executor opt-in from the registration form', async () => {
  const { provisioning } = await import('../../api/provisioning');
  const target = {id: 'executor-id', hostname: 'vm-executor', address: '192.168.56.108'};
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  const register = vi.spyOn(provisioning, 'register').mockResolvedValue(target);
  render(<AutomaticSetup />);
  fireEvent.click(await screen.findByLabelText('Executor mode'));
  fireEvent.change(screen.getByLabelText('Hostname'), {target: {value: 'vm-executor'}});
  fireEvent.change(screen.getByLabelText('IP address'), {target: {value: '192.168.56.108'}});
  fireEvent.change(screen.getByLabelText('SSH user'), {target: {value: 'ubuntuserver'}});
  fireEvent.change(screen.getByLabelText('Machine ID'), {target: {value: 'b'.repeat(32)}});
  fireEvent.click(screen.getByRole('button', {name: 'Add server'}));
  await waitFor(() => expect(register).toHaveBeenCalledWith(expect.objectContaining({agent_mode: 'executor'})));
});

it('sends an optional per-host application access URL', async () => {
  const { provisioning } = await import('../../api/provisioning');
  const target = {id: 'url-id', hostname: 'vm-url', address: '192.168.56.109'};
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  const register = vi.spyOn(provisioning, 'register').mockResolvedValue(target);
  render(<AutomaticSetup />);
  fireEvent.change(await screen.findByLabelText('Application access URL (optional)'), {
    target: {value: 'http://127.0.0.1:53077/'},
  });
  fireEvent.change(screen.getByLabelText('Hostname'), {target: {value: 'vm-url'}});
  fireEvent.change(screen.getByLabelText('IP address'), {target: {value: '192.168.56.109'}});
  fireEvent.change(screen.getByLabelText('SSH user'), {target: {value: 'ubuntuserver'}});
  fireEvent.change(screen.getByLabelText('Machine ID'), {target: {value: 'c'.repeat(32)}});
  fireEvent.click(screen.getByRole('button', {name: 'Add server'}));
  await waitFor(() => expect(register).toHaveBeenCalledWith(
    expect.objectContaining({app_access_url: 'http://127.0.0.1:53077/'})));
});

it('never renders private key paths in the registration form', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  render(<AutomaticSetup />);
  expect(await screen.findByLabelText('SSH key profile')).toBeInTheDocument();
  expect(screen.queryByLabelText(/private key path/i)).not.toBeInTheDocument();
  expect(document.body.textContent).not.toContain('/operator/');
});

it('shows the target-facing origin and sends an explicit CA path', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  vi.spyOn(provisioning, 'setupContract').mockResolvedValue({
    provisioning_origin: 'https://127.0.0.1:28443',
    agent_artifact: 'agent.tar.gz', agent_sha256: 'a'.repeat(64),
    approval_ttl_ms: 1_800_000,
    ssh: {authentication: 'SSH key', host_key_verification: 'pinned known_hosts',
      password_auth: false, keyboard_interactive: false, agent_forwarding: false},
    target_prerequisites: ['Non-interactive sudo for the pinned installer'],
    docker: {default_enabled: false, note: 'Docker is authorized later.'},
  });
  const register = vi.spyOn(provisioning, 'register').mockResolvedValue(
    {id: 'ca-id', hostname: 'vm-ca', address: '192.168.56.111'});
  render(<AutomaticSetup />);
  expect(await screen.findByText(/https:\/\/127.0.0.1:28443/)).toBeInTheDocument();
  expect(screen.getByText(/Provisioning origin:/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Hostname'), {target: {value: 'vm-ca'}});
  fireEvent.change(screen.getByLabelText('IP address'), {target: {value: '192.168.56.111'}});
  fireEvent.change(screen.getByLabelText('SSH user'), {target: {value: 'david'}});
  fireEvent.change(screen.getByLabelText('Machine ID'), {target: {value: 'd'.repeat(32)}});
  fireEvent.change(screen.getByLabelText('Target CA bundle path'), {target: {value: '/etc/nimbusops-az01-ca.pem'}});
  fireEvent.click(screen.getByRole('button', {name: 'Add server'}));
  await waitFor(() => expect(register).toHaveBeenCalledWith(expect.objectContaining({
    ca_bundle: '/etc/nimbusops-az01-ca.pem',
  })));
});

it('shows every pinned host key and warns on an unpinned address', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  vi.spyOn(provisioning, 'hostKey').mockResolvedValueOnce({
    address: '100.67.90.104', port: 22,
    fingerprints: [
      {key_type: 'ssh-ed25519', fingerprint: 'SHA256:awLG/5VNmXtC/9bdlgWyCIB7TX+sHvhuimrG7jTe1bg'},
      {key_type: 'ssh-rsa', fingerprint: 'SHA256:SECOND_PINNED_KEY'},
    ],
  }).mockRejectedValueOnce(new ApiFailure('http', 'HOST_KEY_NOT_PINNED', 404, 'HOST_KEY_NOT_PINNED'));
  render(<AutomaticSetup />);
  fireEvent.change(await screen.findByLabelText('IP address'), {target: {value: '100.67.90.104'}});
  fireEvent.click(screen.getByRole('button', {name: 'Check pinned host key'}));
  expect(await screen.findByText(/Pinned ssh-ed25519: SHA256:awLG/)).toBeInTheDocument();
  expect(screen.getByText(/Pinned ssh-rsa: SHA256:SECOND_PINNED_KEY/)).toBeInTheDocument();
  expect(screen.getByText(/any pinned key/i)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('IP address'), {target: {value: '100.67.90.105'}});
  fireEvent.click(screen.getByRole('button', {name: 'Check pinned host key'}));
  expect(await screen.findByText(/do not accept a new fingerprint automatically/i)).toBeInTheDocument();
});

it('routes non-404 host-key failures through actionable guidance', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  vi.spyOn(provisioning, 'hostKey').mockRejectedValueOnce(
    new ApiFailure('http', 'SSH_PROFILES_INVALID', 503, 'SSH_PROFILES_INVALID'));
  render(<AutomaticSetup />);
  fireEvent.change(await screen.findByLabelText('IP address'), {target: {value: '100.67.90.104'}});
  fireEvent.click(screen.getByRole('button', {name: 'Check pinned host key'}));
  expect(await screen.findByText(/SSH key profile unavailable/i)).toBeInTheDocument();
  expect(screen.queryByText(/No pinned host key for this address/i)).not.toBeInTheDocument();
});

it('offers the read-only target prep script in one-time target preparation', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  render(<AutomaticSetup />);
  const link = await screen.findByRole('link', {name: 'Download Target Prep Script (.sh)'});
  expect(link).toHaveAttribute('href', '/nimbusops-prep.sh');
  expect(link).toHaveAttribute('download', 'nimbusops-prep.sh');
  expect(screen.getByText(/chmod \+x nimbusops-prep\.sh && \.\/nimbusops-prep\.sh/)).toBeInTheDocument();
});

it('announces registration errors assertively and with a 4.5:1 contrast token (U1)', async () => {
  const { provisioning } = await import('../../api/provisioning');
  vi.spyOn(provisioning, 'profiles').mockResolvedValue({profiles: [{id: 'ubuntu', authentication: 'SSH key'}]});
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  const register = vi.spyOn(provisioning, 'register').mockRejectedValue(
    new ApiFailure('http', 'TARGET_EXISTS', 409, 'TARGET_EXISTS'));
  render(<AutomaticSetup />);
  await screen.findByLabelText('Hostname');
  fireEvent.change(screen.getByLabelText('Hostname'), {target: {value: 'vm-audit'}});
  fireEvent.change(screen.getByLabelText('IP address'), {target: {value: '192.0.2.10'}});
  fireEvent.change(screen.getByLabelText('SSH user'), {target: {value: 'ubuntuserver'}});
  fireEvent.change(screen.getByLabelText('Machine ID'), {target: {value: 'c'.repeat(32)}});
  fireEvent.click(screen.getByRole('button', {name: 'Add server'}));
  await waitFor(() => expect(register).toHaveBeenCalled());
  const error = await screen.findByText(/failed/i);
  expect(error).toHaveAttribute('role', 'alert');
  expect(error.className).toContain('registration-error');
});

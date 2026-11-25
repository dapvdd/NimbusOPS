import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, it, expect, vi } from 'vitest';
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
  await waitFor(() => expect(register).toHaveBeenCalledWith({
    hostname: 'vm-ubuntu', address: '192.168.56.107', port: 22,
    username: 'ubuntuserver', profile_id: 'ubuntu', machine_id: 'a'.repeat(32), instance: '',
    agent_mode: 'telemetry-only', app_access_url: '',
  }));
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

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, it, expect, vi } from 'vitest';
import AutomaticSetup from '../AutomaticSetup';
vi.mock('../SetupHistory', () => ({default: () => <div />}));
afterEach(() => {vi.restoreAllMocks(); sessionStorage.clear();});

it('offers authorized reconciliation only for proven eligible jobs', async () => {
  const { provisioning } = await import('../../api/provisioning');
  sessionStorage.setItem('nimbusops.setup.job.v1', 'recovery-job');
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  vi.spyOn(provisioning, 'job').mockResolvedValue({id: 'recovery-job', state: 'VERIFYING', step: 'INSTALL_ADMITTED', reason_code: 'RECONCILIATION_REQUIRED', reconciliation_required: true, reconciliation_allowed: true, retry_allowed: false, events: []});
  const reconcile = vi.spyOn(provisioning, 'reconcile').mockResolvedValue({target_id: 't', next: 'PREFLIGHT_AND_CONFIRM_REQUIRED'});
  render(<AutomaticSetup />);
  const button = await screen.findByRole('button', {name: /reconcile this failed installation/i});
  fireEvent.click(button);
  await waitFor(() => expect(reconcile).toHaveBeenCalledWith('recovery-job'));
  expect(await screen.findByText(/reconciliation complete/i)).toBeInTheDocument();
});

it('offers administrative cancellation when no exit record can prove the failure', async () => {
  const { provisioning } = await import('../../api/provisioning');
  sessionStorage.setItem('nimbusops.setup.job.v1', 'legacy-job');
  vi.spyOn(provisioning, 'targets').mockResolvedValue({targets: []});
  vi.spyOn(provisioning, 'job').mockResolvedValue({id: 'legacy-job', state: 'FAILED', step: 'INSTALL_ADMITTED', reason_code: 'RECONCILIATION_REQUIRED', reconciliation_required: true, reconciliation_allowed: false, retry_allowed: false, events: []});
  const approve = vi.spyOn(provisioning, 'approveAdminCancellation').mockResolvedValue({target_id: 't', disposition: 'AWAITING_VERIFIED_CLEANUP'});
  const complete = vi.spyOn(provisioning, 'completeAdminCancellation').mockResolvedValue({target_id: 't', disposition: 'CANCELLED'});
  render(<AutomaticSetup />);
  expect(await screen.findByText(/no installer exit record exists/i)).toBeInTheDocument();
  expect(screen.queryByRole('button', {name: /reconcile this failed installation/i})).not.toBeInTheDocument();
  fireEvent.click(await screen.findByRole('button', {name: /approve administrative cancellation/i}));
  await waitFor(() => expect(approve).toHaveBeenCalledWith('legacy-job'));
  fireEvent.click(await screen.findByRole('button', {name: /verify cleanup and complete cancellation/i}));
  await waitFor(() => expect(complete).toHaveBeenCalledWith('legacy-job'));
  expect(await screen.findByText(/administrative cancellation complete/i)).toBeInTheDocument();
});

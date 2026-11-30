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

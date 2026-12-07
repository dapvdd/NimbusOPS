import { afterEach, expect, it, vi } from 'vitest';
import { provisioning } from './provisioning';

afterEach(() => vi.unstubAllGlobals());
it('sends preflight as JSON accepted by FastAPI', async () => {
  const fetcher = vi.fn().mockResolvedValue({ok: true, json: async () => ({})});
  vi.stubGlobal('fetch', fetcher);
  await provisioning.preflight('target');
  expect(fetcher.mock.calls[0][1].headers['Content-Type']).toBe('application/json');
});

it('setup-contract surfaces the active approval TTL (F4)', async () => {
  const fetcher = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      provisioning_origin: 'https://127.0.0.1:28443',
      agent_artifact: 'nimbusops-agent-1.0.0rc2-audit1-ubuntu24.04-amd64.tar.gz',
      agent_sha256: 'f76736f4d20f86c6c834ca3375fd314432543b8869586c9e990c778d5fbd2321',
      approval_ttl_ms: 1_800_000,
      ssh: {
        authentication: 'SSH key',
        host_key_verification: 'pinned',
        password_auth: false,
        keyboard_interactive: false,
        agent_forwarding: false,
      },
      target_prerequisites: [],
      docker: { default_enabled: false, note: '' },
    }),
  });
  vi.stubGlobal('fetch', fetcher);
  const contract = await provisioning.setupContract();
  expect(fetcher.mock.calls[0][0]).toContain('/provisioning/setup-contract');
  expect(contract.approval_ttl_ms).toBe(1_800_000);
});

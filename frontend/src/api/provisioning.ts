import { request, type RequestOptions } from './client';
export interface SetupPlan {
  target_id: string; validation_id: string; approval_hash: string; expires_at: number;
  facts: Record<string, string>; changes: string[];
}
export interface SetupJob {
  id: string; state: string; step: string; reason_code: string | null;
  reconciliation_required: boolean; reconciliation_allowed?: boolean; retry_allowed: boolean;
  events: { sequence: number; code: string; at: number; safe_detail?: {installer_exit_status?: number; transport_exit_status?: number} }[];
}
export interface SetupJobSummary {
  id: string; target_id: string; method: string; operation: string;
  created_at: number; updated_at: number; state: string; step: string;
  reason_code: string | null; reconciliation_required: boolean;
}
export interface SshProfile { id: string; authentication: string }
export interface PinnedHostKey {
  address: string; port: number;
  fingerprints: {key_type: string; fingerprint: string}[];
}
export interface SetupContract {
  provisioning_origin: string; agent_artifact: string; agent_sha256: string;
  /** F4: approval-plan TTL in ms the operator can rely on (default 30 min). */
  approval_ttl_ms: number;
  ssh: {
    authentication: string; host_key_verification: string;
    password_auth: boolean; keyboard_interactive: boolean; agent_forwarding: boolean;
  };
  target_prerequisites: string[];
  docker: { default_enabled: boolean; note: string };
}
export interface RegistrationReadiness {
  transport?: {
    state: string; code?: string;
    ca?: {state: string; code?: string};
    tunnel?: {name?: string; state: string; code?: string};
  };
  preflight?: ({state: 'READY'} & SetupPlan) | {state: 'FAILED'; code: string};
}
export interface RunnerPinStatus {
  mode: 'HASH_PINNED' | 'SUDO_N'; in_sync: boolean | null; code: string;
}
export interface RegisterTargetInput {
  hostname: string; address: string; port: number; username: string;
  profile_id: string; machine_id: string; instance?: string;
  agent_mode?: 'telemetry-only' | 'executor';
  app_access_url?: string; ca_bundle?: string;
}
export const provisioning = {
  jobs: (offset = 0, options?: RequestOptions) => request<{jobs: SetupJobSummary[]; total: number}>(`/provisioning/jobs?limit=50&offset=${offset}`, {signal: options?.signal}),
  targets: (options?: RequestOptions) => request<{targets: {id: string; hostname: string; address: string}[]}>('/provisioning/targets', {signal: options?.signal}),
  profiles: () => request<{profiles: SshProfile[]}>('/provisioning/profiles'),
  setupContract: () => request<SetupContract>('/provisioning/setup-contract'),
  hostKey: (profileId: string, address: string, port: number) =>
    request<PinnedHostKey>(`/provisioning/profiles/${encodeURIComponent(profileId)}/host-key?address=${encodeURIComponent(address)}&port=${port}`),
  register: (input: RegisterTargetInput) => request<{id: string; hostname: string; address: string}>('/provisioning/targets', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(input),
  }),
  removeTarget: (id: string) => request<{id: string; hostname: string; address: string}>(
    `/provisioning/targets/${encodeURIComponent(id)}`, {method: 'DELETE'}),
  readiness: (id: string) => request<RegistrationReadiness>(
    `/provisioning/targets/${encodeURIComponent(id)}/readiness`),
  runner: (id: string) => request<RunnerPinStatus>(
    `/provisioning/targets/${encodeURIComponent(id)}/runner`),
  preflight: (target_id: string) => request<SetupPlan>('/provisioning/preflight', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({target_id}),
  }),
  recover: (key: string, options?: RequestOptions) => request<{id: string; state: string}>(`/provisioning/requests/${encodeURIComponent(key)}`, {signal: options?.signal}),
  confirm: (plan: SetupPlan, idempotency_key: string) => request<{id: string; state: string}>('/provisioning/confirm', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({idempotency_key, target_id: plan.target_id,
      validation_id: plan.validation_id, approval_hash: plan.approval_hash, confirmed: true}),
  }),
  job: (id: string, options?: RequestOptions) => request<SetupJob>(`/provisioning/jobs/${encodeURIComponent(id)}`, {signal: options?.signal}),
  retry: (id: string) => request<{target_id: string}>(`/provisioning/jobs/${encodeURIComponent(id)}/retry`, {method: 'POST'}),
  reconcile: (id: string) => request<{target_id: string; next: string}>(`/provisioning/jobs/${encodeURIComponent(id)}/reconcile`, {method: 'POST'}),
  approveAdminCancellation: (id: string) => request<{target_id: string; disposition: string}>(`/provisioning/jobs/${encodeURIComponent(id)}/administrative-cancellation`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({reason: 'EXIT_RECORD_UNAVAILABLE'})}),
  completeAdminCancellation: (id: string) => request<{target_id: string; disposition: string}>(`/provisioning/jobs/${encodeURIComponent(id)}/administrative-cancellation/completion`, {method: 'POST'}),
};

/**
 * Typed contracts mirroring backend/app/schemas. One source of truth for
 * the dashboard: if the backend changes, these change with it.
 */

export type HostStatus = "ONLINE" | "STALE" | "OFFLINE" | "REVOKED";

export interface LatestMetrics {
  recorded_at: string;
  cpu_percent: number;
  memory_used_bytes: number;
  memory_total_bytes: number;
  memory_used_percent: number;
  disk_used_bytes: number;
  disk_total_bytes: number;
  disk_used_percent: number;
}

export interface Host {
  id: string;
  hostname: string;
  status: HostStatus;
  connectivity?: "ONLINE" | "STALE" | "OFFLINE";
  agent_version: string | null;
  platform: string | null;
  platform_release: string | null;
  cpu_cores: number | null;
  total_memory_bytes: number | null;
  boot_time: string | null;
  enrolled_at: string;
  last_seen_at: string | null;
  last_telemetry_at: string | null;
  latest_metrics: LatestMetrics | null;
  is_revoked: boolean;
  /** Phase 3B lifecycle state; REVOKED is canonical over is_revoked. */
  enrollment_status: "PENDING" | "ENROLLED" | "ONLINE" | "STALE" | "OFFLINE" | "REVOKED";
  docker_enabled: boolean;
  /** Phase 4 (FR-19): environment grouping metadata. */
  environment: "PRIVATE" | "PUBLIC-CLOUD";
  agent_mode?: "executor" | "telemetry-only" | null;
  /** S4-1b: set on lifecycle endpoints' responses; absent on list reads. */
  credential_version?: number;
  credential_grace_until?: string | null;
}

export interface HostListResponse {
  hosts: Host[];
  count: number;
}

export interface HostDetail extends Host {}

export interface MetricsPoint extends LatestMetrics {}

export interface HostMetricsResponse {
  host_id: string;
  points: MetricsPoint[];
  count: number;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  build: string;
  branch?: string;
  server_time: string;
  database: "ok" | "degraded";
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
  };
}

// ---------------------------------------------------------------- Phase 2

export type OperationStatus = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "UNKNOWN";
export type OpType = "DEPLOY" | "START" | "STOP" | "RESTART" | "REMOVE";
export type ContainerState =
  | "CREATED"
  | "RUNNING"
  | "PAUSED"
  | "EXITED"
  | "DEAD"
  | "NOT_REPORTED"
  | "UNKNOWN";

export interface Template {
  key: string;
  name: string;
  description: string | null;
  image: string;
  container_port: number;
  host_port: number;
  is_approved: boolean;
}

export interface TemplateListResponse {
  templates: Template[];
}

export interface Operation {
  id: string;
  deployment_id: string;
  host_id: string;
  op_type: OpType;
  status: OperationStatus;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  result: Record<string, unknown> | null;
  /** SUCCEEDED but the agent HTTP probe never saw 200 — not a clean success. */
  degraded?: boolean;
  error_code: string | null;
  error_message: string | null;
}

/** Phase 5 (FR-08): operation history listing. */
export interface OperationListResponse {
  operations: Operation[];
  count: number;
  /** Total matching rows before the window (RC2 F10 paging). */
  total: number;
  offset: number;
}

export interface DeployResponse {
  operation_id: string;
  deployment_id: string;
  host_id: string;
  template_key: string;
  status: OperationStatus;
  container_name: string;
  app_url: string | null;
  deduplicated: boolean;
}

export interface ManagedApp {
  deployment_id: string;
  host_id: string;
  hostname: string | null;
  template_key: string;
  container_name: string;
  app_url: string;
  probe_url: string;
  last_operation: Operation | null;
  container_state: string | null;
  http_ok: boolean | null;
  http_status?: number | null;
  reported_at: string | null;
  degraded?: boolean;
}

export interface ManagedAppListResponse {
  applications: ManagedApp[];
  count: number;
}

export interface ContainerStateResponse {
  deployment_id: string;
  container_state: ContainerState;
  http_ok: boolean | null;
  http_status?: number | null;
  reported_at: string | null;
  degraded?: boolean;
  container_name: string;
  app_url: string;
  probe_url: string;
}

// ---------------------------------------------------------------- Phase 3B

export type OperatorRole = "ADMIN" | "VIEWER";

export interface LoginResponse {
  session_token: string;
  operator_id: string;
  role: OperatorRole;
  expires_at: string;
}

export interface MeResponse {
  operator_id: string;
  username: string;
  role: OperatorRole;
}

export interface BootstrapTokenIssued {
  id: string;
  hostname: string;
  /** Shown once; never stored server-side. */
  token: string;
  expires_at: string;
  created_at: string;
}

export interface BootstrapTokenInfo {
  id: string;
  hostname: string;
  created_at: string;
  expires_at: string;
  consumed_at: string | null;
  consumed_by_host_id: string | null;
  revoked_at: string | null;
}

export interface BootstrapTokenListResponse {
  tokens: BootstrapTokenInfo[];
  count: number;
}

export interface RotateCredentialResponse {
  host_id: string;
  new_agent_token: string;
  old_token_expires_at: string;
}

export interface ReenrollResponse {
  bootstrap_token: string;
  expires_at: string;
  hostname: string;
}
export interface HostInventory {
  host_id: string;
  observed_at: string;
  received_at: string;
  age_seconds: number | null;
  containers: { id: string; names: string; image: string; state: string; managed: boolean; deployment_id: string | null }[];
  /**
   * Optional completeness contract (defensive: older backends omit these).
   * When present the UI must say the list is partial instead of implying
   * it is the host's full container set.
   */
  incomplete?: boolean;
  truncated?: boolean;
  managed_only?: boolean;
  total_containers?: number | null;
}

export type OnboardingState = "WAITING" | "CONSUMED" | "EXPIRED" | "REVOKED";

export interface ReadinessResponse {
  ready: boolean;
  database: "ok" | "degraded" | string;
  version?: string;
}

export interface HostEventOut {
  id: number;
  host_id: string | null;
  event: string;
  actor: string;
  detail: string | null;
  at: string;
  created_at: string;
}

export interface HostEventListResponse {
  events: HostEventOut[];
  count: number;
}

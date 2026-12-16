/**
 * Backend API client. All fetches go through typed wrappers; network and
 * protocol failures are surfaced as ApiFailure, never swallowed.
 *
 * Same-origin contract: the console talks to `/api/v1` on its own origin
 * (in development the Vite proxy forwards it). Session + CSRF cookies are
 * `same-origin`, so serving the UI from a different origin than the API —
 * or a Secure cookie over plain HTTP on a non-loopback host — makes login
 * fail. Those failures are reported to the operator with that explanation
 * instead of failing silently; see frontend/README.md.
 *
 * Every request has a timeout and honours a caller AbortSignal, so polling
 * views can cancel in-flight work on unmount instead of leaking requests.
 * A mutating request rejected for a stale CSRF token is retried exactly
 * once after refreshing the token; a second rejection is surfaced.
 */

import type {
  ApiErrorBody,
  BootstrapTokenIssued,
  BootstrapTokenListResponse,
  ContainerStateResponse,
  DeployResponse,
  HealthResponse,
  Host,
  HostEventListResponse,
  HostListResponse,
  HostMetricsResponse,
  ManagedAppListResponse,
  MeResponse,
  Operation,
  OperationListResponse,
  ReadinessResponse,
  ReenrollResponse,
  RotateCredentialResponse,
  TemplateListResponse,
} from "./types";
import { clearOperationalSessionState } from "../lib/sessionCleanup";

export class ApiFailure extends Error {
  /** kind: "http" (server responded with an error status) | "network" */
  kind: "http" | "network";
  status?: number;
  code?: string;

  constructor(kind: "http" | "network", message: string, status?: number, code?: string) {
    super(message);
    this.kind = kind;
    this.status = status;
    this.code = code;
  }
}

const API_BASE = "/api/v1";

/** Hard ceiling for every API request, including polling reads. */
export const API_TIMEOUT_MS = 15_000;

export const SAME_ORIGIN_HINT =
  "The console and API must be served from the same origin (or proxied as one); " +
  "check that the API/reverse proxy is reachable at this origin and try again.";

export interface RequestOptions {
  signal?: AbortSignal;
}

let csrfToken: string | null = null;

function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === "AbortError";
}

/**
 * fetch with a timeout merged into the caller's signal. Distinguishes
 * caller cancellation (REQUEST_ABORTED — views ignore it) from a timeout
 * (REQUEST_TIMEOUT — surfaced) from a plain network failure.
 */
async function fetchWithTimeout(url: string, init: RequestInit): Promise<Response> {
  const callerSignal = init.signal ?? undefined;
  if (callerSignal?.aborted) {
    throw new ApiFailure("network", "Request cancelled.", undefined, "REQUEST_ABORTED");
  }
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, API_TIMEOUT_MS);
  // In Node-based tests a pending timer must not hold the process open.
  (timer as unknown as { unref?: () => void }).unref?.();
  const onCallerAbort = () => controller.abort();
  callerSignal?.addEventListener("abort", onCallerAbort, { once: true });
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err) {
    if (timedOut) {
      throw new ApiFailure(
        "network",
        `Cannot reach the NimbusOps server: request timed out after ${API_TIMEOUT_MS / 1000}s. ${SAME_ORIGIN_HINT}`,
        undefined,
        "REQUEST_TIMEOUT",
      );
    }
    if (callerSignal?.aborted || isAbortError(err)) {
      throw new ApiFailure("network", "Request cancelled.", undefined, "REQUEST_ABORTED");
    }
    throw new ApiFailure("network", `Cannot reach the NimbusOps server. ${SAME_ORIGIN_HINT}`);
  } finally {
    clearTimeout(timer);
    callerSignal?.removeEventListener("abort", onCallerAbort);
  }
}

export async function refreshCsrf(options?: RequestOptions): Promise<void> {
  const response = await fetchWithTimeout(`${API_BASE}/operators/session/csrf`, {
    credentials: 'same-origin',
    cache: 'no-store',
    signal: options?.signal,
  });
  if (!response.ok) {
    throw new ApiFailure(
      'http',
      `Unable to establish a secure session (CSRF bootstrap failed with ${response.status}). ${SAME_ORIGIN_HINT}`,
      response.status,
    );
  }
  csrfToken = (await response.json()).csrf_token;
}

/** Decode a path segment, returning null when the encoding is malformed. */
function decodeSegment(segment: string): string | null {
  try {
    return decodeURIComponent(segment);
  } catch {
    return null;
  }
}

/**
 * Simulated identities are browser-local and must never reach the backend.
 * Normalise case and percent-encoding so `sim%2D…` or `SIM-…` cannot slip
 * past the check, and refuse malformed identifiers outright.
 */
function assertNotSimulated(path: string, init?: RequestInit): void {
  const segments = path.split(/[/?]/).map(decodeSegment);
  if (segments.some((segment) => segment === null)) {
    throw new ApiFailure("http", "Invalid resource identifier.", 400);
  }
  let hostId: string | undefined;
  if (typeof init?.body === "string") {
    try {
      hostId = (JSON.parse(init.body) as { host_id?: unknown }).host_id as string | undefined;
    } catch {
      // Non-JSON bodies cannot carry a simulated host identity.
      hostId = undefined;
    }
  }
  const decodedHost = typeof hostId === "string" ? decodeSegment(hostId) : undefined;
  if (typeof hostId === "string" && decodedHost === null) {
    throw new ApiFailure("http", "Invalid resource identifier.", 400);
  }
  const simulatedHost = decodedHost?.toLowerCase().startsWith("sim-");
  if (segments.some((segment) => segment!.toLowerCase().startsWith("sim-")) || simulatedHost) {
    throw new ApiFailure("http", "Simulated resources cannot access real infrastructure endpoints.", 400);
  }
}

interface ParsedError {
  message: string;
  code?: string;
  /** True when the body carried a machine-readable code/message. */
  structured: boolean;
}

async function parseError(resp: Response): Promise<ParsedError> {
  let message = `Server returned ${resp.status}`;
  let code: string | undefined;
  let structured = false;
  try {
    const body = (await resp.json()) as ApiErrorBody | { detail?: unknown };
    if ("error" in body && body.error) {
      if (body.error.message) { message = body.error.message; structured = true; }
      if (body.error.code) { code = body.error.code; structured = true; }
    } else if ("detail" in body) {
      // FastAPI HTTPException(detail="STABLE_CODE") is the provisioning
      // contract; expose it so UI guidance can map cause to next action.
      // FastAPI validation errors use an array detail and stay generic.
      const detail = (body as { detail?: unknown }).detail;
      if (typeof detail === "string" && /^[A-Z][A-Z0-9_]{3,}$/.test(detail)) {
        code = detail;
        message = detail;
        structured = true;
      } else if (typeof detail === "string" && detail.length > 0) {
        message = detail;
        structured = true;
      } else {
        message = `Validation failed (${resp.status})`;
      }
    }
  } catch {
    // Non-JSON error body; keep generic message.
  }
  return { message, code, structured };
}

function isCsrfRejection(status: number, parsed: ParsedError): boolean {
  if (status !== 403) return false;
  if (/csrf/i.test(parsed.code ?? "") || /csrf/i.test(parsed.message)) return true;
  // A bare 403 with no structured reason on a request that carried a CSRF
  // token is most plausibly a stale-token rejection from a proxy/backend
  // that does not emit our error envelope. Structured authorization
  // failures (e.g. OPERATOR_FORBIDDEN) are never retried.
  return !parsed.structured;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  assertNotSimulated(path, init);
  const method = (init?.method ?? 'GET').toUpperCase();
  const mutating = method !== 'GET' && method !== 'HEAD';
  const attempt = () => fetchWithTimeout(`${API_BASE}${path}`, {
    ...init,
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { Accept: "application/json", ...(csrfToken && mutating ? {'X-CSRF-Token':csrfToken} : {}), ...init?.headers },
  });

  let resp = await attempt();
  if (!resp.ok && mutating && !path.includes('/operators/session/')) {
    const parsed = await parseError(resp);
    if (isCsrfRejection(resp.status, parsed)) {
      // Token went stale mid-session (rotated/expired server-side):
      // refresh once and retry the original request exactly once.
      await refreshCsrf({ signal: init?.signal ?? undefined });
      resp = await attempt();
      if (!resp.ok) {
        const retryParsed = await parseError(resp);
        if (resp.status === 401) window.dispatchEvent(new Event('nimbusops:session-expired'));
        throw new ApiFailure("http", retryParsed.message, resp.status, retryParsed.code);
      }
      return resp.json() as Promise<T>;
    }
    if (resp.status === 401 && !path.includes('/login')) window.dispatchEvent(new Event('nimbusops:session-expired'));
    throw new ApiFailure("http", parsed.message, resp.status, parsed.code);
  }
  if (!resp.ok) {
    if (resp.status === 401 && !path.includes('/login')) window.dispatchEvent(new Event('nimbusops:session-expired'));
    const parsed = await parseError(resp);
    throw new ApiFailure("http", parsed.message, resp.status, parsed.code);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  browserLogin: async (username: string, password: string) => {
    await refreshCsrf();
    const result = await request<{ role: 'ADMIN' | 'VIEWER'; csrf_token: string }>('/operators/session/login', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username,password})});
    csrfToken = result.csrf_token;
    return result;
  },
  browserLogout: async () => {
    await refreshCsrf();
    await request('/operators/session/logout', {method:'POST'});
    // Only after the server confirms logout: drop the in-memory token and
    // operational tab state. On failure the session (and its admission
    // references, which guard against duplicate writes) must stay intact
    // so the operator can retry without pretending they signed out.
    csrfToken = null;
    clearOperationalSessionState();
  },
  health: (options?: RequestOptions) => request<HealthResponse>("/health", { signal: options?.signal }),
  readiness: async (options?: RequestOptions): Promise<ReadinessResponse> => {
    const resp = await fetchWithTimeout(`${API_BASE}/ready`, {
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
      signal: options?.signal,
    });
    if (resp.status === 200 || resp.status === 503) {
      try {
        return (await resp.json()) as ReadinessResponse;
      } catch {
        // Continue to throw error below if body is not valid JSON
      }
    }
    throw new ApiFailure("http", `Readiness check failed (${resp.status})`, resp.status);
  },
  listHosts: (options?: RequestOptions) => request<HostListResponse>("/hosts", { signal: options?.signal }),
  getHost: (id: string, options?: RequestOptions) => request<Host>(`/hosts/${encodeURIComponent(id)}`, { signal: options?.signal }),
  listHostEvents: (id: string, limit?: number, options?: RequestOptions) => {
    const qs = limit !== undefined ? `?limit=${limit}` : "";
    return request<HostEventListResponse>(`/hosts/${encodeURIComponent(id)}/events${qs}`, { signal: options?.signal });
  },
  getHostInventory: (id: string, options?: RequestOptions) => request<import("./types").HostInventory>(`/hosts/${encodeURIComponent(id)}/inventory`, { signal: options?.signal }),
  getHostMetrics: (id: string, limit = 120, options?: RequestOptions) =>
    request<HostMetricsResponse>(`/hosts/${encodeURIComponent(id)}/metrics?limit=${limit}`, { signal: options?.signal }),
  // ---------------------------------------------------------------- Phase 2
  listTemplates: (options?: RequestOptions) => request<TemplateListResponse>("/templates", { signal: options?.signal }),
  listApplications: (options?: RequestOptions) => request<ManagedAppListResponse>("/applications", { signal: options?.signal }),
  deploy: (hostId: string, templateKey: string) =>
    request<DeployResponse>("/applications/deploy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ host_id: hostId, template_key: templateKey }),
    }),
  startApp: (deploymentId: string) =>
    request<DeployResponse>(`/applications/${encodeURIComponent(deploymentId)}/start`, { method: "POST" }),
  stopApp: (deploymentId: string) =>
    request<DeployResponse>(`/applications/${encodeURIComponent(deploymentId)}/stop`, { method: "POST" }),
  removeApp: (deploymentId: string) =>
    request<DeployResponse>(`/applications/${encodeURIComponent(deploymentId)}/remove`, { method: "POST" }),
  getOperation: (operationId: string, options?: RequestOptions) =>
    request<Operation>(`/operations/${encodeURIComponent(operationId)}`, { signal: options?.signal }),
  // Phase 5 (FR-08): operation history with filters.
  listOperations: (filters: { host_id?: string; status?: string; limit?: number; offset?: number } = {}, options?: RequestOptions) => {
    const params = new URLSearchParams();
    if (filters.host_id) params.set("host_id", filters.host_id);
    if (filters.status) params.set("status", filters.status);
    if (filters.limit) params.set("limit", String(filters.limit));
    if (filters.offset) params.set("offset", String(filters.offset));
    const qs = params.toString();
    return request<OperationListResponse>(`/operations${qs ? `?${qs}` : ""}`, { signal: options?.signal });
  },
  getContainerState: (deploymentId: string) =>
    request<ContainerStateResponse>(`/applications/${encodeURIComponent(deploymentId)}/container-state`),

  // ---------------------------------------------------------------- Phase 3B
  me: (options?: RequestOptions) => request<MeResponse>("/operators/me", { signal: options?.signal }),
  issueBootstrapToken: (hostname: string, expiresIn?: number) =>
    request<BootstrapTokenIssued>("/operators/bootstrap-tokens", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ hostname, ...(expiresIn !== undefined ? { expires_in_seconds: expiresIn } : {}) }),
    }),
  listBootstrapTokens: (opts?: { active?: boolean; limit?: number }, options?: RequestOptions) => {
    const params = new URLSearchParams();
    if (opts?.active !== undefined) params.set("active", String(opts.active));
    if (opts?.limit !== undefined) params.set("limit", String(opts.limit));
    const qs = params.toString();
    return request<BootstrapTokenListResponse>(`/operators/bootstrap-tokens${qs ? `?${qs}` : ""}`, { signal: options?.signal });
  },
  revokeBootstrapToken: (id: string) =>
    request<{ id: string; revoked_at: string | null }>(`/operators/bootstrap-tokens/${encodeURIComponent(id)}`, { method: "DELETE" }),
  patchHost: (id: string, patch: { docker_enabled?: boolean; environment?: "PRIVATE" | "PUBLIC-CLOUD" }) =>
    request<Record<string, unknown>>(`/hosts/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  revokeHost: (id: string) =>
    request<Record<string, unknown>>(`/hosts/${encodeURIComponent(id)}`, { method: "DELETE" }),
  rotateCredential: (id: string, gracePeriodSeconds?: number) =>
    request<RotateCredentialResponse>(`/hosts/${encodeURIComponent(id)}/rotate-credential`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(gracePeriodSeconds !== undefined ? { grace_period_seconds: gracePeriodSeconds } : {}),
    }),
  reenrollHost: (id: string) =>
    request<ReenrollResponse>(`/hosts/${encodeURIComponent(id)}/re-enroll`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ new_bootstrap_token: true }),
    }),
};

/**
 * Applications: approved templates, managed applications, deployment flow.
 *
 * States shown explicitly: Docker unavailable (agent-reported failure code),
 * host offline, deployment pending, operation running, deployment failed,
 * application stopped, application running, unknown result.
 */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiFailure } from "../api/client";
import { useAdmin, useSession } from '../auth/Session';
import type {
  ManagedApp,
  ManagedAppListResponse,
  Operation,
  TemplateListResponse,
} from "../api/types";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../components/StatePanels";
import { Button } from "../ui/Button";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { formatTimestamp } from "../lib/format";
import { safeHttpUrl } from "../lib/safeUrl";

const TERMINAL: Operation["status"][] = ["SUCCEEDED", "FAILED", "UNKNOWN"];

function isTerminal(status: Operation["status"]): boolean {
  return TERMINAL.includes(status);
}

type Admission = { id: string | null; pending: boolean; operation: Operation | null; persistenceError: string | null; readFailed: boolean };
const admissions = new Map<string, Admission>();
const admissionListeners = new Set<() => void>();
const emptyAdmission: Admission = { id: null, pending: false, operation: null, persistenceError: null, readFailed: false };
const pendingMarker = "!admission-pending";
function getAdmission(key: string | null): Admission {
  if (!key) return emptyAdmission;
  const cached = admissions.get(key);
  if (cached) return cached;
  let record = { ...emptyAdmission };
  try {
    const saved = window.sessionStorage.getItem(key);
    record = { ...record, id: saved === pendingMarker ? null : saved, pending: saved === pendingMarker };
  } catch {
    record = { ...record, readFailed: true, persistenceError: "Cannot read saved admission references. Writes are blocked; restore tab storage access and reload before attempting recovery." };
  }
  admissions.set(key, record);
  return record;
}
function updateAdmission(key: string, patch: Partial<Admission>, persist = false) {
  let record = { ...getAdmission(key), ...patch };
  if (persist) {
    try {
      if (record.id || record.pending) window.sessionStorage.setItem(key, record.id ?? pendingMarker);
      else window.sessionStorage.removeItem(key);
    } catch {
      record = { ...record, persistenceError: "Operation ID cannot be saved in this tab. Keep this page open and copy the ID before leaving; do not repeat the write." };
    }
  }
  admissions.set(key, record);
  admissionListeners.forEach(notify => notify());
}
// Logout/session-expiry drops the in-memory admission mirror as well as
// sessionStorage, so operation references never cross operators.
if (typeof window !== "undefined") {
  window.addEventListener("nimbusops:session-cleared", () => {
    admissions.clear();
    admissionListeners.forEach(notify => notify());
  });
}
function subscribeAdmissions(notify: () => void) {
  admissionListeners.add(notify);
  return () => { admissionListeners.delete(notify); };
}

// Shared tab state outlives components, including a POST still awaiting admission.
function useAdmittedOperation(scope: string, onTerminal: () => void, observeOnly = false) {
  const operatorId = useSession()?.user?.operator_id;
  const admin = useAdmin();
  const storageKey = admin && operatorId ? `nimbusops:admission:v1:${JSON.stringify([operatorId, scope])}` : null;
  const record = useSyncExternalStore(subscribeAdmissions, () => getAdmission(storageKey));
  const { id, operation, persistenceError } = record;
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    setError(null);
    setChecking(false);
  }, [storageKey]);
  const admit = (operationId: string) => {
    if (storageKey) updateAdmission(storageKey, { id: operationId, pending: false, operation: null }, true);
  };
  const begin = () => {
    if (!storageKey) return false;
    const current = getAdmission(storageKey);
    if (current.pending || current.readFailed || (current.id && !["SUCCEEDED", "FAILED"].includes(current.operation?.status ?? ""))) return false;
    updateAdmission(storageKey, { pending: true, id: null, operation: null }, true);
    return true;
  };
  const reject = () => {
    if (storageKey) updateAdmission(storageKey, { pending: false }, true);
  };
  // One-shot read-only lookup. The polling effect above skips observeOnly
  // trackings, so their Recheck button needs this; it never writes.
  const recheckOnce = useCallback(async () => {
    if (!id || !storageKey) return;
    setChecking(true);
    try {
      const next = await api.getOperation(id);
      updateAdmission(storageKey, { operation: next });
      setError(null);
      if (isTerminal(next.status)) onTerminal();
    } catch (err) {
      setError(err instanceof ApiFailure ? err.message : "Operation lookup failed");
    } finally {
      setChecking(false);
    }
  }, [id, storageKey, onTerminal]);
  useEffect(() => {
    if (!id || !storageKey || observeOnly) return;
    let alive = true;
    let timer: number | undefined;
    const controller = new AbortController();
    const check = async () => {
      setChecking(true);
      try {
        const next = await api.getOperation(id, { signal: controller.signal });
        if (!alive) return;
        updateAdmission(storageKey, { operation: next });
        setError(null);
        if (isTerminal(next.status)) {
          onTerminal();
          return;
        }
      } catch (err) {
        if (!alive || (err instanceof ApiFailure && err.code === "REQUEST_ABORTED")) return;
        setError(err instanceof ApiFailure ? err.message : "Operation lookup failed");
      } finally {
        if (alive) setChecking(false);
      }
      if (alive) timer = window.setTimeout(check, 2_000);
    };
    void check();
    return () => {
      alive = false;
      controller.abort();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [id, storageKey, revision, onTerminal, observeOnly]);
  const unresolved = record.pending || record.readFailed || (id !== null && (!operation || !["SUCCEEDED", "FAILED"].includes(operation.status)));
  return { id, operation, error: storageKey ? error : null, persistenceError, pending: record.pending, checking, unresolved, admit, begin, reject, recheck: () => setRevision(value => value + 1), recheckOnce };
}

function AdmissionNotice({ tracking }: { tracking: ReturnType<typeof useAdmittedOperation> }) {
  if (!tracking.id && !tracking.persistenceError && !tracking.pending) return null;
  return (
    <div className="mt-3 space-y-2 text-xs">
      {tracking.pending && <p>Admission pending or unverified. Do not repeat the write.</p>}
      {tracking.id && <p>Request admitted — operation <span className="font-mono break-all">{tracking.id}</span></p>}
      {(tracking.error || !tracking.operation || tracking.operation.status === "UNKNOWN") && (
        <p className="text-amber-700">Result is unverified. Do not repeat the write; inspect/recheck this operation first.</p>
      )}
      {tracking.error && <p role="alert" className="text-red-700">{tracking.error}</p>}
      {tracking.persistenceError && <p role="alert" className="text-red-700">{tracking.persistenceError}</p>}
      <button onClick={tracking.recheck} disabled={tracking.checking || !tracking.id} className="nimbus-quiet-button rounded-lg border border-border-strong bg-surface-1 px-3 py-1.5 text-ink-100 hover:bg-sky-50 disabled:opacity-40">
        {tracking.checking ? "Checking operation…" : "Recheck operation (read-only)"}
      </button>
    </div>
  );
}

/** Agent/API-supplied URL: only http(s) becomes a link; anything else is inert text. */
function SafeExternalUrl({ value, className, onBlockedClick }: { value: unknown; className?: string; onBlockedClick?: () => void }) {
  const safe = safeHttpUrl(value);
  if (!safe) {
    return (
      <span className={className} title="Blocked: unsupported or unsafe URL scheme">
        {typeof value === "string" && value ? value : "—"}
        {typeof value === "string" && value ? " (blocked: unsupported URL scheme)" : ""}
      </span>
    );
  }
  return (
    <a
      href={safe}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
      onClick={onBlockedClick ? (e) => { e.preventDefault(); onBlockedClick(); } : undefined}
    >
      {safe}
    </a>
  );
}

function OperationBadge({ app }: { app: ManagedApp }) {
  const op = app.last_operation;

  if (!op) {
    return <span className="text-xs text-ink-400">No operations yet</span>;
  }
  if (op.status === "RUNNING" || op.status === "QUEUED") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-sky-800">
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-signal-info" />
        {op.status === "QUEUED" ? "Queued" : "Running"} ({op.op_type.toLowerCase()})
      </span>
    );
  }
  if (op.status === "FAILED") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-red-700" title={op.error_message ?? ""}>
        <span className="h-1.5 w-1.5 rounded-full bg-signal-bad" />
        Failed: {op.error_code ?? "ERROR"}
      </span>
    );
  }
  if (op.status === "UNKNOWN") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-amber-700">
        <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
        Unknown result
      </span>
    );
  }
  const operationName = op.op_type.charAt(0) + op.op_type.slice(1).toLowerCase();
  return <span className="text-xs text-emerald-700">{operationName} succeeded</span>;
}

function AppStateBadge({ app }: { app: ManagedApp }) {
  const state = app.container_state;
  const container = state === "RUNNING" ? "Running" : state === "EXITED" ? "Stopped"
    : !state || state === "NOT_REPORTED" ? "State not reported yet" : state;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <OperationBadge app={app} />
      <span className="text-ink-400">·</span>
      <span className="text-ink-300">Container: {container}</span>
      <span className="text-ink-400">·</span>
      <span className="text-ink-300">
        {app.http_ok === true || app.http_ok === false ? (
          app.reported_at ? (
            <>
              Last HTTP probe: {app.http_ok ? "Passed" : "Failed"} · {formatTimestamp(app.reported_at)}
            </>
          ) : (
            "Last HTTP probe: UNVERIFIED (no probe time recorded)"
          )
        ) : (
          "Last HTTP probe: No result"
        )}
      </span>
      {typeof app.http_status === "number" && <span className="text-ink-300">HTTP status: {app.http_status}</span>}
      {(app.degraded || app.last_operation?.degraded || app.last_operation?.result?.degraded === true) && (
        <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-800" role="status">
          Degraded — HTTP probe never returned 200
        </span>
      )}
    </div>
  );
}

function AppRow({ app, onAction }: { app: ManagedApp; onAction: () => void }) {
  const admin = useAdmin();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmingRemove, setConfirmingRemove] = useState(false);
  const tracking = useAdmittedOperation(`lifecycle:${app.deployment_id}`, onAction);
  const deploymentTracking = useAdmittedOperation(`deploy:${app.host_id}:${app.template_key}`, onAction, true);
  const op = app.last_operation;
  const inFlight = (op !== null && !["SUCCEEDED", "FAILED"].includes(op.status)) || deploymentTracking.unresolved;
  const admissionBlockReason = deploymentTracking.unresolved
    ? "Blocked: deployment admission is unverified. Recheck the deployment operation first."
    : tracking.unresolved
      ? "Blocked: lifecycle admission is unverified. Recheck the operation first."
      : null;

  const act = async (kind: "start" | "stop") => {
    if (!admin || busy || tracking.unresolved || inFlight || !tracking.begin()) return;
    setBusy(kind);
    setError(null);
    try {
      const response = await (kind === "start" ? api.startApp(app.deployment_id) : api.stopApp(app.deployment_id));
      tracking.admit(response.operation_id);
    } catch (err) {
      tracking.reject();
      setError(err instanceof ApiFailure ? err.message : "Request failed");
    } finally {
      setBusy(null);
    }
  };

  const removeApp = async () => {
    if (!admin || busy || tracking.unresolved || inFlight || !tracking.begin()) return;
    setBusy("remove");
    setError(null);
    try {
      const response = await api.removeApp(app.deployment_id);
      tracking.admit(response.operation_id);
      setConfirmingRemove(false);
    } catch (err) {
      tracking.reject();
      setError(err instanceof ApiFailure ? err.message : "Remove request failed");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="rounded-2xl border border-border-strong bg-surface-3/80 p-4 shadow-sm" data-testid="app-row">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="nimbus-tag">{app.container_name}</p>
          <p className="text-xs text-ink-400">
            {app.template_key} on {app.hostname ?? app.host_id}
          </p>
        </div>
        <AppStateBadge app={app} />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
        <span className="text-ink-400">Access URL:</span>
        <SafeExternalUrl
          value={app.app_url}
          className="font-mono text-sky-800 hover:underline"
          onBlockedClick={app.container_state !== "RUNNING" || app.http_ok === false
            ? () => setError("Application is not reported running; URL may not respond.")
            : undefined}
        />
        {app.probe_url && app.probe_url !== app.app_url && (
          <>
            <span className="text-ink-400">Probe URL:</span>
            <SafeExternalUrl value={app.probe_url} className="font-mono text-sky-800 hover:underline" />
          </>
        )}
        {app.reported_at && (
          <span className="text-ink-400">reported {formatTimestamp(app.reported_at)}</span>
        )}
      </div>

      {error && <p className="mt-2 text-xs text-red-700" role="alert">{error}</p>}
      <AdmissionNotice tracking={tracking} />
      {deploymentTracking.unresolved && (
        <div className="mt-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs">
          <p className="font-medium text-amber-800">Deployment admission is unverified. Lifecycle writes are blocked.</p>
          <p className="mt-1 text-amber-700">
            Missing check: the {deploymentTracking.operation?.op_type ?? "DEPLOY"} operation for {app.template_key} on {app.hostname ?? app.host_id} has no confirmed terminal result (SUCCEEDED or FAILED) in this tab
            {deploymentTracking.id ? " (operation admitted in this tab; its ID is shown in the deployment notice above)" : " (no operation recorded in this tab)"}
            . Only the ADMIN operator who admitted it can verify it.
          </p>
          <p className="mt-1 text-amber-700">
            Next step: recheck the operation (read-only). When it reports SUCCEEDED or FAILED, Start and Stop unlock. If the operation stays unknown, inspect it in Activity.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button
              onClick={() => void deploymentTracking.recheckOnce()}
              disabled={deploymentTracking.checking || !deploymentTracking.id}
              className="nimbus-quiet-button rounded-lg border border-amber-400 bg-white px-3 py-1.5 text-xs text-ink-100 hover:bg-amber-50 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {deploymentTracking.checking ? "Checking operation…" : "Recheck deployment operation (read-only)"}
            </button>
            <a href="/activity" className="text-xs font-medium text-sky-800 hover:underline">
              View in Activity
            </a>
          </div>
          {deploymentTracking.error && <p role="alert" className="mt-2 text-red-700">{deploymentTracking.error}</p>}
        </div>
      )}
      {tracking.operation && <p className="mt-2 text-xs">Last checked operation: {tracking.operation.status}</p>}

      <div className="mt-3 flex flex-wrap items-start gap-2">
        {admin && (
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => act("start")}
              disabled={inFlight || tracking.unresolved || busy !== null || app.container_state === "RUNNING"}
              disabledReason={admissionBlockReason ?? (app.container_state === "RUNNING" ? "Already running" : undefined)}
              data-testid="start-button"
            >
              {busy === "start" ? "Starting…" : "Start"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => act("stop")}
              disabled={inFlight || tracking.unresolved || busy !== null || app.container_state !== "RUNNING"}
              disabledReason={admissionBlockReason ?? (app.container_state !== "RUNNING" ? "Not running" : undefined)}
              data-testid="stop-button"
            >
              {busy === "stop" ? "Stopping…" : "Stop"}
            </Button>
            <button
              onClick={() => setConfirmingRemove(true)}
              disabled={inFlight || tracking.unresolved || busy !== null}
              title={admissionBlockReason ?? undefined}
              data-testid="remove-button"
              className="nimbus-quiet-button rounded-lg border border-red-300 bg-surface-1 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Remove
            </button>
          </>
        )}
        <button
          onClick={onAction}
          className="nimbus-quiet-button rounded-lg border border-border-strong bg-surface-1 px-3 py-1.5 text-xs font-medium text-sky-800 hover:bg-sky-50"
        >
          Refresh state
        </button>
      </div>

      <ConfirmDialog
        isOpen={confirmingRemove}
        title={`Remove ${app.container_name}?`}
        description="This stops and deletes the managed container, then removes the application from the fleet list."
        consequences={[
          "The container is stopped first if it is running, then deleted (docker rm).",
          "The application disappears from this list when the removal is confirmed SUCCEEDED.",
          "Files or images on the host are not cleaned up; only the labeled container is removed.",
        ]}
        expectedValue={app.container_name}
        inputLabel={`Type the container name ${app.container_name} to confirm`}
        confirmLabel={busy === "remove" ? "Removing…" : "Remove application"}
        variant="danger"
        busy={busy === "remove"}
        error={error}
        onConfirm={() => void removeApp()}
        onClose={() => { if (busy !== "remove") setConfirmingRemove(false); }}
      />
    </div>
  );
}

export default function Applications({ selectedHostId }: { selectedHostId?: string } = {}) {
  const admin = useAdmin();
  const [templates, setTemplates] = useState<TemplateListResponse | null>(null);
  const [apps, setApps] = useState<ManagedAppListResponse | null>(null);
  const [hosts, setHosts] = useState<{ id: string; hostname: string; status: string }[]>([]);
  const [hostId, setHostId] = useState(selectedHostId ?? "");
  const [templateKey, setTemplateKey] = useState("nginx-demo");
  const [error, setError] = useState<ApiFailure | null>(null);
  const [loading, setLoading] = useState(true);
  const [deploying, setDeploying] = useState(false);
  const [deployError, setDeployError] = useState<string | null>(null);

  const loadController = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    loadController.current?.abort();
    const controller = new AbortController();
    loadController.current = controller;
    const signal = controller.signal;
    setError(null);
    try {
      const [t, a, h] = await Promise.all([api.listTemplates({ signal }), api.listApplications({ signal }), api.listHosts({ signal })]);
      setTemplates(t);
      const keys = t.templates.map((item) => item.key);
      setTemplateKey((current) => keys.includes(current) ? current : (keys[0] ?? ""));
      setApps(a);
      setHosts(h.hosts.map((x) => ({ id: x.id, hostname: x.hostname, status: x.status })));
      if (!hostId && h.hosts.length > 0) {
        const firstOnline = h.hosts.find((x) => x.status === "ONLINE");
        setHostId((firstOnline ?? h.hosts[0]).id);
      }
    } catch (err) {
      if (err instanceof ApiFailure && err.code === "REQUEST_ABORTED") return;
      setError(err as ApiFailure);
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [hostId]);

  const tracking = useAdmittedOperation(`deploy:${hostId}:${templateKey}`, load);
  const activeOp = tracking.operation;

  useEffect(() => {
    load();
    const id = window.setInterval(load, 15_000);
    return () => {
      window.clearInterval(id);
      loadController.current?.abort();
    };
  }, [load]);

  const deployAction = async () => {
    if (!admin || !hostId || !templateKey || deploying || tracking.unresolved || !tracking.begin()) return;
    setDeploying(true);
    setDeployError(null);
    try {
      const resp = await api.deploy(hostId, templateKey);
      tracking.admit(resp.operation_id);
    } catch (err) {
      tracking.reject();
      setDeployError(err instanceof ApiFailure ? err.message : "Deploy request failed");
    } finally {
      setDeploying(false);
    }
  };

  if (loading && !apps && !templates) return <LoadingPanel label="Loading applications" />;
  if (error && !apps && !templates)
    return (
      <ErrorPanel
        title={error.kind === "network" ? "API unavailable" : "Failed to load applications"}
        detail={error.message}
        onRetry={load}
      />
    );

  const selectedHost = hosts.find((h) => h.id === hostId);
  const selectedHostRevoked = selectedHost?.status === "REVOKED";
  const applications = (apps?.applications ?? []).filter(app => !selectedHostId || app.host_id === selectedHostId);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="nimbus-title text-lg font-semibold tracking-tight text-ink-100">Applications</h1>
        <p className="text-sm text-ink-400">Deploy and manage approved applications on connected hosts.</p>
      </div>

      {/* Deploy panel — ADMIN only; VIEWER never gets a disabled action. */}
      {admin && (
      <section className="rounded-2xl border border-border-strong bg-surface-3/80 p-4 shadow-sm">
        <h2 className="nimbus-heading text-sm font-medium text-ink-100">Deploy new application</h2>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-xs text-ink-300">
            Host
            <select
              disabled={Boolean(selectedHostId)}
              value={hostId}
              onChange={(e) => setHostId(e.target.value)}
              className="mt-1 block rounded-lg border border-border-strong bg-surface-1 px-2 py-1.5 text-sm text-ink-100"
            >
              {hosts.length === 0 && <option value="">No hosts enrolled</option>}
              {hosts.map((h) => (
                <option key={h.id} value={h.id} disabled={h.status !== "ONLINE" && h.id !== hostId}>
                  {h.hostname} ({h.status})
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs text-ink-300">
            Template
            <select
              value={templateKey}
              disabled={(templates?.templates.length ?? 0) <= 1}
              onChange={(e) => setTemplateKey(e.target.value)}
              className="mt-1 block rounded-lg border border-border-strong bg-surface-1 px-2 py-1.5 text-sm text-ink-100"
            >
              {(templates?.templates ?? []).map((t) => (
                <option key={t.key} value={t.key}>
                  {t.name} ({t.image})
                </option>
              ))}
            </select>
          </label>
          <Button
            onClick={deployAction}
            disabled={deploying || tracking.unresolved || !hostId || !templateKey || selectedHostRevoked}
            disabledReason={
              selectedHostRevoked
                ? "Credential revoked — deployments are blocked until the host is re-enrolled."
                : tracking.unresolved
                  ? "Blocked: deployment admission is unverified. Recheck the operation first."
                  : !hostId
                    ? "Select an online host first."
                    : !templateKey
                      ? "Select a template first."
                      : undefined
            }
            className="shadow-sm"
          >
            {deploying ? "Requesting…" : "Deploy"}
          </Button>
        </div>
        {selectedHostRevoked ? (
          <p className="mt-2 text-xs text-purple-700">
            Credential revoked — re-enroll required from the host page before any deployment can run.
          </p>
        ) : (
          selectedHost && selectedHost.status !== "ONLINE" && (
            <p className="mt-2 text-xs text-amber-700">
              Host is {selectedHost.status}; the operation will run when the agent reconnects.
            </p>
          )
        )}
        {deployError && <p className="mt-2 text-xs text-red-700" role="alert">{deployError}</p>}
        <AdmissionNotice tracking={tracking} />

        {activeOp && (
          <div className="mt-3 rounded-xl border border-slate-700 bg-surface-0 p-3 text-slate-100" data-testid="operation-panel">
            <p className="text-xs text-slate-300">
              Operation <span className="font-mono">{activeOp.id.slice(0, 8)}</span> — {activeOp.op_type}
            </p>
            {activeOp.status === "QUEUED" && (
              <p className="mt-1 text-xs text-slate-400" data-testid="op-progress">Queued — waiting for agent to claim…</p>
            )}
            {activeOp.status === "RUNNING" && (
              <p className="mt-1 text-xs text-sky-300" data-testid="op-progress">
                <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-sky-400 mr-1.5" />
                Running on agent…
              </p>
            )}
            {activeOp.status === "SUCCEEDED" && (
              <p className="mt-1 text-xs text-emerald-400" data-testid="op-success">
                Succeeded — see reported container state and last HTTP probe below
                {typeof activeOp.result?.app_url === "string" && (
                  <>
                    {" "}
                    <SafeExternalUrl value={activeOp.result.app_url} className="text-sky-300 hover:underline" />
                  </>
                )}
              </p>
            )}
            {(activeOp.degraded || activeOp.result?.degraded === true) && (
              <p className="mt-1 text-xs text-amber-400" role="status" data-testid="op-degraded">
                Degraded: the container started but its HTTP probe never returned 200. Do not treat this as a clean success.
              </p>
            )}
            {activeOp.status === "FAILED" && (
              <p className="mt-1 text-xs text-red-400" data-testid="op-failure">
                Failed ({activeOp.error_code}): {activeOp.error_message}
              </p>
            )}
            {activeOp.status === "UNKNOWN" && (
              <p className="mt-1 text-xs text-amber-400" data-testid="op-unknown">
                Result could not be verified — check the host directly.
              </p>
            )}
          </div>
        )}
      </section>
      )}

      {/* Managed applications */}
      <section>
        <h2 className="nimbus-heading text-sm font-medium text-ink-100">Managed applications</h2>
        {applications.length === 0 ? (
          <div className="mt-3">
            <EmptyPanel title="No applications deployed" detail="Pick an approved template (Nginx, Traefik Whoami, Caddy, Apache HTTP Server, or HTTP Echo) and an online host to deploy your first application." />
          </div>
        ) : (
          <div className="mt-3 space-y-3">
            {applications.map((app) => (
              <AppRow key={app.deployment_id} app={app} onAction={load} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

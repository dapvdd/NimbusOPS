import { useEffect, useState } from 'react';
import { provisioning, type RunnerPinStatus, type SetupJob, type SetupPlan } from '../api/provisioning';
import { Button } from '../ui/Button';
import { ApiFailure } from '../api/client';
import { formatTimestamp } from '../lib/format';
import SetupHistory from './SetupHistory';
import TargetRegistration from './TargetRegistration';

interface ConfirmationIntent { key: string; plan: SetupPlan }
const intentStorage = 'nimbusops.setup.confirm.v1';

const installMessages = new Map<string, string>([
  ['INSTALL_PHASE_LOCK_ACQUIRED', 'Installer lock acquired. This phase is not proof of enrollment.'],
  ['INSTALL_PHASE_IDENTITY_ABSENT', 'No existing identity observed at the installer check. This is not proof of enrollment.'],
  ['INSTALL_PHASE_ARCHIVE_DOWNLOADED', 'Agent archive downloaded; integrity verification is still required.'],
  ['INSTALL_PHASE_ARCHIVE_VERIFIED', 'Archive integrity verified. This is not proof of installation or enrollment.'],
  ['INSTALL_PHASE_ARCHIVE_EXTRACTED', 'Agent archive extracted. The installer has not yet been observed starting.'],
  ['INSTALL_PHASE_ADAPTER_READY', 'Installer adapter ready. This is not proof of installation or enrollment.'],
  ['INSTALL_PHASE_INSTALLER_STARTED', 'Installer started. Completion and enrollment are not yet verified.'],
  ['INSTALL_COMPLETED', 'Installation observation completed; this is not verified success. Enrollment, fresh heartbeat and telemetry must be verified separately.'],
  ['INSTALL_TIMED_OUT', 'Installation observation timed out. The remote installer may still be running; timeout is not proof of rollback. Operator reconciliation is required.'],
  ['INSTALL_CANCELLED', 'Installation observation cancelled. This does not prove the remote installer stopped or rolled back. Operator reconciliation is required.'],
  ['INSTALL_TRANSPORT_FAILED', 'Installation transport failed. The remote outcome is uncertain; operator reconciliation is required.'],
]);
const installOutcomes = new Set(['INSTALL_COMPLETED', 'INSTALL_TIMED_OUT', 'INSTALL_CANCELLED', 'INSTALL_TRANSPORT_FAILED']);

function boundedExitStatus(value: unknown, minimum = 0): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= minimum && value <= 255;
}

function InstallDiagnostic({event}: {event: SetupJob['events'][number]}) {
  const message = installMessages.get(event.code);
  const outcome = installOutcomes.has(event.code);
  const installer = event.safe_detail?.installer_exit_status;
  const transport = event.safe_detail?.transport_exit_status;
  return <>
    {message ? <p>{message}</p> : null}
    {outcome && boundedExitStatus(installer) ? <p>Installer exit status: {installer}. This is not proof of enrollment, fresh heartbeat or telemetry; zero exit alone is not verified success.</p> : null}
    {outcome && boundedExitStatus(transport, event.code === 'INSTALL_TRANSPORT_FAILED' ? -255 : 0) ? <p>Transport exit status: {transport}. This is not proof of installer completion or rollback; reconcile uncertain outcomes before retrying.</p> : null}
  </>;
}

export default function AutomaticSetup() {
  const [targets, setTargets] = useState<{id: string; hostname: string; address: string}[]>([]);
  const [selected, setSelected] = useState('');
  const [plan, setPlan] = useState<SetupPlan | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [jobId, setJobId] = useState(() => {
    try { return sessionStorage.getItem('nimbusops.setup.job.v1') ?? ''; }
    catch { return ''; }
  });
  const [job, setJob] = useState<SetupJob | null>(null);
  const [intent, setIntent] = useState<ConfirmationIntent | null>(() => {
    try { return JSON.parse(sessionStorage.getItem(intentStorage) ?? 'null'); }
    catch { return null; }
  });
  const [missing, setMissing] = useState(false);
  const [rejected, setRejected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [detailRefresh, setDetailRefresh] = useState(0);
  const [reconciled, setReconciled] = useState(false);
  const [adminApproved, setAdminApproved] = useState(false);
  const [adminCompleted, setAdminCompleted] = useState(false);
  const [runner, setRunner] = useState<RunnerPinStatus | null>(null);
  useEffect(() => {
    if (!intent || jobId) return;
    let active = true;
    const controller = new AbortController();
    provisioning.recover(intent.key, { signal: controller.signal }).then(result => {
      if (active) acceptJob(result.id);
    }).catch((err) => { if (active && !(err instanceof ApiFailure && err.code === 'REQUEST_ABORTED')) setError('Confirmation outcome unavailable. Recover or resend the same confirmation; do not start another installation.'); });
    return () => { active = false; controller.abort(); };
  }, [intent, jobId]);
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    provisioning.targets({ signal: controller.signal }).then(data => { if (active) { setTargets(data.targets); setLoaded(true); } })
      .catch((err) => { if (active && !(err instanceof ApiFailure && err.code === 'REQUEST_ABORTED')) setError('Unable to load authorized targets.'); });
    return () => { active = false; controller.abort(); };
  }, []);
  useEffect(() => {
    if (!jobId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let controller: AbortController | null = null;
    const poll = async () => {
      controller?.abort();
      controller = new AbortController();
      try {
        const next = await provisioning.job(jobId, { signal: controller.signal });
        if (!active) return;
        setJob(next); setError(''); setMissing(false);
        if (!['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(next.state)) timer = setTimeout(poll, 3000);
      } catch (error) { if (active && !(error instanceof ApiFailure && error.code === 'REQUEST_ABORTED')) {
        setJob(null);
        setError('Progress unavailable. Installation is not retried automatically.');
        if (error instanceof ApiFailure && [403, 404].includes(error.status ?? 0)) setMissing(true);
        else timer = setTimeout(poll, 5000);
      } }
    };
    void poll();
    return () => { active = false; controller?.abort(); clearTimeout(timer); };
  }, [jobId, detailRefresh]);
  async function removeSelected() {
    const target = targets.find(item => item.id === selected);
    if (!target || busy) return;
    if (!window.confirm(`Remove authorized target ${target.hostname} — ${target.address}? Enrolled servers are not affected.`)) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const removed = await provisioning.removeTarget(selected);
      setSelected(''); setPlan(null); setConfirmed(false);
      setNotice(`${removed.hostname} — ${removed.address} removed.`);
      try {
        const data = await provisioning.targets();
        setTargets(data.targets);
      } catch {
        setError('Target removed, but the list could not be refreshed. Reload the page.');
      }
    } catch (error) {
      setError(error instanceof ApiFailure && error.code
        ? `${error.code}: target was not removed.`
        : 'Target was not removed. Check server authorization and try again.');
    } finally { setBusy(false); }
  }
  async function registered(target: {id: string; hostname: string; address: string}) {
    setTargets(current => [...current, target]); setSelected(target.id);
    setPlan(null); setConfirmed(false); setRunner(null); setError(''); setNotice('');
    try {
      const readiness = await provisioning.readiness(target.id);
      if (readiness.transport?.tunnel?.state === 'FAILED') {
        setNotice(`${target.hostname} added. Tunnel did not start automatically; resolve transport before confirming installation.`);
      } else if (readiness.transport?.ca?.state === 'FAILED') {
        setNotice(`${target.hostname} added. Probe CA push failed; tunnel health probe may report unavailable.`);
      } else {
        setNotice(`${target.hostname} added. Transport prepared.`);
      }
      if (readiness.preflight?.state === 'READY') {
        const {state: _state, ...readyPlan} = readiness.preflight;
        setPlan(readyPlan);
        setNotice(`${target.hostname} added. Read-only preflight passed; review and confirm.`);
      } else if (readiness.preflight?.state === 'FAILED') {
        setNotice(`${target.hostname} added. Automatic preflight was rejected; run it manually after checking the target.`);
      }
    } catch { /* Readiness is best-effort; explicit preflight remains available. */ }
  }
  async function inspect() {
    setBusy(true); setError(''); setNotice(''); setPlan(null); setConfirmed(false); setRunner(null);
    try { setPlan(await provisioning.preflight(selected)); }
    catch { setError('Preflight rejected or unavailable. Ask the operator to check target authorization, SSH trust, non-interactive sudo privileges, OS and existing identity before running preflight again.'); }
    finally { setBusy(false); }
  }
  async function checkRunner() {
    if (!selected || busy) return;
    setBusy(true); setError('');
    try { setRunner(await provisioning.runner(selected)); }
    catch { setError('Runner pin status unavailable. Inspect the target runner manually before relying on hash pins.'); }
    finally { setBusy(false); }
  }
  async function install() {
    if (!plan || !confirmed) return;
    setBusy(true); setError('');
    try {
      const pending = intent ?? {key: crypto.randomUUID(), plan};
      sessionStorage.setItem(intentStorage, JSON.stringify(pending));
      setIntent(pending);
      const result = await provisioning.confirm(pending.plan, pending.key);
      acceptJob(result.id);
    }
    catch { setError('Confirmation outcome unavailable or recovery storage blocked. Use the same confirmation to recover; do not start another installation.'); }
    finally { setBusy(false); }
  }
  function acceptJob(id: string) {
    setJob(null); setJobId(id); setMissing(false); setError('');
    try {
      sessionStorage.setItem('nimbusops.setup.job.v1', id);
      sessionStorage.removeItem(intentStorage);
      setIntent(null);
    } catch { /* Keep durable confirmation intent if storing job reference fails. */ }
  }
  async function reconcileJob() {
    if (!job || busy) return;
    setBusy(true); setError('');
    try {
      await provisioning.reconcile(job.id);
      setReconciled(true);
      setDetailRefresh(value => value + 1);
    } catch {
      setError('Reconciliation rejected: the installer outcome is uncertain or ownership changed. Do not reinstall; ask the operator to review this job.');
    } finally { setBusy(false); }
  }
  async function approveAdminCancellation() {
    if (!job || busy) return;
    setBusy(true); setError('');
    try {
      await provisioning.approveAdminCancellation(job.id);
      setAdminApproved(true);
      setDetailRefresh(value => value + 1);
    } catch (error) {
      setError(error instanceof ApiFailure && error.status === 404
        ? 'This job is not configured for administrative cancellation. Ask the operator to set NIMBUSOPS_LEGACY_CANCEL_JOB to this job id on the backend and restart it.'
        : 'Administrative cancellation was refused. Do not reinstall; ask the operator to review this job.');
    } finally { setBusy(false); }
  }
  async function completeAdminCancellation() {
    if (!job || busy) return;
    setBusy(true); setError('');
    try {
      await provisioning.completeAdminCancellation(job.id);
      setAdminCompleted(true);
      setDetailRefresh(value => value + 1);
    } catch (error) {
      setError(error instanceof ApiFailure && error.status === 404
        ? 'This job is not configured for administrative cancellation. Ask the operator to set NIMBUSOPS_LEGACY_CANCEL_JOB to this job id on the backend and restart it.'
        : 'Verified cleanup failed or approval is missing. Do not reinstall; ask the operator to review this job.');
    } finally { setBusy(false); }
  }
  async function recover() {
    if (!intent || busy) return;
    setBusy(true);
    try { acceptJob((await provisioning.confirm(intent.plan, intent.key)).id); setError(''); }
    catch (error) {
      setError('Recovery unavailable. Keep this confirmation reference; no new installation was requested.');
      if (error instanceof ApiFailure && [404, 409, 422].includes(error.status ?? 0)) {
        try { acceptJob((await provisioning.recover(intent.key)).id); }
        catch (lookup) {
          if (lookup instanceof ApiFailure && lookup.status === 404) {
            setRejected(true);
            setError('Confirmation rejected and no committed job was found. Clear the rejected confirmation to run a new preflight.');
          }
        }
      }
    }
    finally { setBusy(false); }
  }
  function clearReference(unavailable = false) {
    try { sessionStorage.removeItem('nimbusops.setup.job.v1'); sessionStorage.removeItem(intentStorage); }
    catch { setError('Unable to clear local storage.'); return; }
    setJobId(''); setJob(null); setIntent(null); setMissing(false); setRejected(false); setPlan(null); setConfirmed(false); setSelected(''); setReconciled(false); setAdminApproved(false); setAdminCompleted(false); setNotice('');
    setError(unavailable ? 'Only the local reference was cleared; the job was not cancelled. Reconcile the prior installation before trying that target again.' : '');
  }
  const hostId = job && 'host_id' in job && typeof job.host_id === 'string' ? job.host_id.trim() : '';
  return <section className="space-y-4" aria-label="Automatic Setup">
    <h2 className="nimbus-heading text-xl font-semibold">Automatic Setup — recommended</h2>
    <p>Only operator-authorized Ubuntu 24.04 amd64 targets are available. SSH credentials and host keys are configured securely on the server, never entered in this browser.</p>
    {loaded && targets.length === 0 && <p>No authorized targets yet. Add one below, or use Manual Bootstrap.</p>}
    {error && <p role="alert">{error}</p>}
    {notice && <p aria-live="polite">{notice}</p>}
    {!jobId && !intent && <TargetRegistration onRegistered={registered} />}
    {intent && !jobId && <div><p>Confirmation reference: {intent.key}. Installation may already be running.</p>
      <Button disabled={busy} onClick={recover}>Recover same confirmation</Button>
      {rejected && <Button disabled={busy} onClick={() => clearReference()}>Clear rejected confirmation</Button>}</div>}
    {!jobId && !intent && <>
      <label>Authorized target<select value={selected} disabled={busy} onChange={e => {setSelected(e.target.value); setPlan(null); setConfirmed(false); setNotice('');}}>
        <option value="">Select target</option>{targets.map(t => <option key={t.id} value={t.id}>{t.hostname} — {t.address}</option>)}
      </select></label>
      <Button variant="secondary" disabled={!selected || busy} onClick={removeSelected}>Remove selected target</Button>
      <Button disabled={!selected || busy} onClick={inspect}>Read-only preflight</Button>
      <Button variant="secondary" disabled={!selected || busy} onClick={checkRunner}>Check runner pins</Button>
      {runner && <p aria-live="polite" className="registration-note">
        {runner.code === 'RUNNER_PINS_OK' && 'Runner hash pins match the backend payloads.'}
        {runner.code === 'RUNNER_PINS_STALE' && 'Runner hash pins are stale. Do not bypass: re-run the approved provisioning upgrade to re-pin install, recover and result payloads.'}
        {runner.code === 'RUNNER_STATUS_UNAVAILABLE' && 'Runner status unavailable. Verify the root-owned runner and its read-only status command on the target.'}
        {runner.code === 'NO_HASH_PINNED_RUNNER' && 'No hash-pinned runner is configured; installs use non-interactive sudo directly.'}
      </p>}
      {plan && <div className="space-y-3">
        <h3>Review target and proposed changes</h3>
        <dl>{Object.entries(plan.facts).map(([k,v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        <ul>{plan.changes.map(change => <li key={change}>{change}</li>)}</ul>
        <p>Approval expires at {formatTimestamp(new Date(plan.expires_at).toISOString())}. Existing identities will never be overwritten.</p>
        <label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />I authorize these changes on this target.</label>
        <Button disabled={!confirmed || busy || Date.now() >= plan.expires_at} onClick={install}>Confirm installation</Button>
      </div>}
    </>}
    {jobId && <div aria-live="polite"><p>Job: {jobId}</p><p>Status: {job?.state ?? 'Loading — outcome not yet verified'}</p>
      {job && <><p>Step: {job.step}</p>{job.reason_code && <p>Reason: {job.reason_code}</p>}</>}
      <ul>{job?.events.map(e => <li key={e.sequence}>{e.code}
        <InstallDiagnostic event={e} />
      </li>)}</ul>
      {job?.state === 'SUCCEEDED' ? <>
        <p>Enrollment, fresh heartbeat and telemetry verified.</p>
        <a className="text-sky-800 hover:underline focus-visible:outline-2 focus-visible:outline-signal-info" href={hostId ? `/servers/${encodeURIComponent(hostId)}` : '/servers'}>{hostId ? 'Open host' : 'Open Servers'}</a>
        <p>Executor installation does not authorize Docker operations. Open the enrolled host's Overview → Docker, confirm owner authorization, then select Enable Docker for this host before opening Deployments. A telemetry-only agent must first be activated as an executor.</p>
      </> : <p>Service startup alone is not proof of success.</p>}
      {job?.reconciliation_required && <p>Do not reinstall or reenroll. An uncertain outcome requires operator reconciliation; blind retry is blocked.</p>}
      {job?.reconciliation_allowed && !reconciled && <Button disabled={busy || !!intent} onClick={reconcileJob}>Reconcile this failed installation</Button>}
      {reconciled && <p aria-live="polite">Reconciliation complete. Run a fresh preflight and confirmation before retrying this target.</p>}
      {job?.reconciliation_required && !job?.reconciliation_allowed && !reconciled && <>
        <p>No installer exit record exists for this attempt, so reconciliation cannot prove the failure. Administrative cancellation is the supported path for this legacy attempt.</p>
        {job?.reason_code !== 'ADMIN_CANCELLATION_APPROVED' && !adminApproved && <Button disabled={busy || !!intent} onClick={approveAdminCancellation}>Approve administrative cancellation (no exit record)</Button>}
        {(job?.reason_code === 'ADMIN_CANCELLATION_APPROVED' || adminApproved) && !adminCompleted && <Button disabled={busy || !!intent} onClick={completeAdminCancellation}>Verify cleanup and complete cancellation</Button>}
      </>}
      {adminCompleted && <p aria-live="polite">Administrative cancellation complete. Run a fresh preflight and confirmation before retrying this target.</p>}
      <Button onClick={() => setDetailRefresh(value => value + 1)}>Refresh job status</Button>
      {!intent && job && ['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(job.state) && !job.reconciliation_required && <Button onClick={() => clearReference()}>Add another server</Button>}
      {!intent && missing && <Button onClick={() => clearReference(true)}>Clear unavailable job reference</Button>}
    </div>}
    {intent && jobId && <div role="alert">An unresolved confirmation reference is preserved separately. Do not start another installation.
      <Button onClick={() => { setJobId(''); setJob(null); }}>Return to unresolved confirmation</Button>
    </div>}
    <SetupHistory onSelect={id => { setJob(null); setJobId(id); setMissing(false); setError(''); setDetailRefresh(value => value + 1); }} />
  </section>;
}

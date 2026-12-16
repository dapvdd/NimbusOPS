import { useEffect, useRef, useState } from 'react';
import { provisioning, type SetupJobSummary } from '../api/provisioning';
import { ApiFailure } from '../api/client';
import { formatTimestamp } from '../lib/format';
import { Button } from '../ui/Button';

/** Server-backed discovery; never submits, retries or rearms a job. */
export default function SetupHistory({onSelect}: {onSelect: (id: string) => void}) {
  const [jobs, setJobs] = useState<SetupJobSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const generation = useRef(0);
  const loadController = useRef<AbortController | null>(null);
  async function load(offset = 0) {
    const version = ++generation.current;
    loadController.current?.abort();
    const controller = new AbortController();
    loadController.current = controller;
    setLoading(true); setError('');
    try {
      const result = await provisioning.jobs(offset, { signal: controller.signal });
      if (version !== generation.current) return;
      setJobs(previous => offset ? [...previous, ...result.jobs] : result.jobs);
      setTotal(result.total);
    } catch (err) {
      if (version === generation.current && !(err instanceof ApiFailure && err.code === 'REQUEST_ABORTED')) setError('Job history unavailable. Previously shown rows may be stale; refresh to recover.');
    } finally {
      if (version === generation.current) setLoading(false);
    }
  }
  useEffect(() => { void load(); return () => { generation.current++; loadController.current?.abort(); }; }, []);
  return <section aria-label="Setup job history" className="space-y-3">
    <h3 className="text-lg font-semibold">Previous setup jobs</h3>
    <p>Read-only history for your operator account. Automatic Setup is NOT ACCEPTED for real provisioning until a separate acceptance succeeds.</p>
    <Button disabled={loading} onClick={() => void load()}>Refresh job history</Button>
    {loading && <p role="status">Loading job history…</p>}
    {error && <p role="alert">{error}</p>}
    {!loading && !error && jobs.length === 0 && <p>No previous setup jobs.</p>}
    <ul className="space-y-3">{jobs.map(job => <li key={job.id} className="rounded-xl border border-border-strong bg-surface-1 p-3 break-words shadow-sm">
      <p>Job ID: {job.id}</p><p>Target: <span>{job.target_id}</span></p>
      <p>Method: {job.method} — {job.operation}</p>
      <p>Created: {formatTimestamp(new Date(job.created_at).toISOString())} · Updated: {formatTimestamp(new Date(job.updated_at).toISOString())}</p>
      <p>State: {job.state === 'SUCCEEDED' ? 'COMPLETED (SUCCEEDED)' : job.state}</p>
      {job.reason_code && <p>Reason: <span>{job.reason_code}</span></p>}
      {job.reconciliation_required && <p>Operator reconciliation required. No reinstall or retry.</p>}
      <Button onClick={() => onSelect(job.id)}>Inspect {job.id}</Button>
    </li>)}</ul>
    {jobs.length < total && !error && <Button disabled={loading} onClick={() => void load(jobs.length)}>Load older setup jobs</Button>}
  </section>;
}

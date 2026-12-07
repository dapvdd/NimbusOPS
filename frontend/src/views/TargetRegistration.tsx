import { useEffect, useState } from 'react';
import { ApiFailure } from '../api/client';
import { provisioning, SetupContract } from '../api/provisioning';
import { guidanceFor } from '../lib/errorGuidance';
import { Button } from '../ui/Button';

interface Props { onRegistered: (target: {id: string; hostname: string; address: string}) => void }

export default function TargetRegistration({onRegistered}: Props) {
  const [profiles, setProfiles] = useState<string[]>([]);
  const [contract, setContract] = useState<SetupContract | null>(null);
  const [hostname, setHostname] = useState('');
  const [address, setAddress] = useState('');
  const [port, setPort] = useState('22');
  const [username, setUsername] = useState('');
  const [profileId, setProfileId] = useState('');
  const [machineId, setMachineId] = useState('');
  const [instance, setInstance] = useState('');
  const [executor, setExecutor] = useState(false);
  const [appAccessUrl, setAppAccessUrl] = useState('');
  const [caBundle, setCaBundle] = useState('');
  const [hostKey, setHostKey] = useState('');
  const [checkingKey, setCheckingKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    provisioning.profiles().then(data => {
      setProfiles(data.profiles.map(p => p.id));
      if (data.profiles.length) setProfileId(data.profiles[0].id);
      else setError('No SSH profiles configured. Ask the operator to configure key-based access on the controller, then reload this page.');
    }).catch(() => setError('SSH profiles unavailable. Ask the operator to configure key-based access on the controller.'));
    provisioning.setupContract().then(setContract).catch(() => undefined);
  }, []);
  function resetHostKey(value: string) {
    setAddress(value);
    setHostKey('');
  }
  async function verifyHostKey() {
    setHostKey(''); setCheckingKey(true);
    try {
      const key = await provisioning.hostKey(profileId, address, Number(port));
      const lines = key.fingerprints.map(item => `Pinned ${item.key_type}: ${item.fingerprint}`);
      lines.push(key.fingerprints.length > 1
        ? 'SSH accepts any pinned key for this address; verify the one your VM presents.'
        : 'Verify this fingerprint out of band before preflight.');
      setHostKey(lines.join('\n'));
    } catch (err) {
      if (err instanceof ApiFailure && (err.status === 404 || err.code === 'HOST_KEY_NOT_PINNED')) {
        setHostKey('No pinned host key for this address and port. Add the operator-verified key to the controller known_hosts; do not accept a new fingerprint automatically.');
      } else {
        const guidance = guidanceFor(err);
        setHostKey(`${guidance.title}: ${guidance.detail}`);
      }
    } finally { setCheckingKey(false); }
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      const target = await provisioning.register({
        hostname, address, port: Number(port), username,
        profile_id: profileId, machine_id: machineId.toLowerCase(), instance,
        agent_mode: executor ? 'executor' : 'telemetry-only',
        app_access_url: appAccessUrl.trim(),
        ca_bundle: caBundle.trim() || undefined,
      });
      onRegistered(target);
      setHostname(''); resetHostKey(''); setUsername(''); setMachineId('');
      setInstance(''); setExecutor(false); setAppAccessUrl(''); setCaBundle('');
    } catch (err) {
      const guidance = guidanceFor(err);
      setError(`${guidance.title}: ${guidance.detail}`);
    } finally { setBusy(false); }
  }
  // ponytail: scoped inline styles keep the 23 pre-existing git-status entries untouched.
  // Ceiling: move this block to index.css once the working tree is clean.
  const layoutStyles = `
    section[aria-label="Automatic Setup"] > * { margin-top: 0 !important; margin-bottom: 20px; }
    section[aria-label="Automatic Setup"] > *:last-child { margin-bottom: 0; }
    section[aria-label="Automatic Setup"] > h2 { margin: 0 0 4px; font-size: 1.25rem; font-weight: 600; letter-spacing: -0.01em; }

    .registration-form {
      display: flex; flex-direction: column; gap: 16px;
      background: rgba(255, 255, 255, 0.92); border: 1px solid #7dd3fc;
      border-radius: 12px; padding: 24px;
    }
    .registration-intro { display: flex; flex-direction: column; gap: 6px; }
    .registration-intro h3 { margin: 0; font-size: 1.0625rem; font-weight: 600; letter-spacing: -0.01em; }
    .registration-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; }
    .registration-field { display: flex; flex-direction: column; gap: 6px; width: 100%; color: #334155; font-size: 0.8125rem; font-weight: 500; }
    .registration-field input:not([type="checkbox"]),
    .registration-field select,
    section[aria-label="Automatic Setup"] > label:has(> select) select {
      box-sizing: border-box; width: 100%; padding: 10px 12px;
      border: 1px solid #7dd3fc; border-radius: 8px; background: #ffffff;
      color: #1e293b; font-size: 0.875rem; line-height: 1.25rem;
    }
    .registration-field input::placeholder { color: #64748b; }
    .registration-field input:focus, .registration-field select:focus,
    section[aria-label="Automatic Setup"] > label:has(> select) select:focus {
      outline: 2px solid #38bdf8; outline-offset: 2px; border-color: #38bdf8;
    }
    .registration-note { margin: 0; max-width: 72ch; color: #475569; font-size: 0.8125rem; line-height: 1.6; }
    .registration-verification { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 12px; margin-top: 16px; }
    .registration-verification p {
      flex: 1 1 320px; margin: 0; padding: 10px 12px; border: 1px solid #0ea5e9;
      border-radius: 8px; background: #f0f9ff; color: #0c4a6e; font-size: 0.8125rem; line-height: 1.6;
    }
    .registration-executor { margin-top: 12px; padding: 12px; border: 1px solid #e0f2fe; border-radius: 8px; background: rgba(240, 249, 255, 0.8); }
    .registration-checkbox { display: flex; align-items: flex-start; gap: 10px; color: #334155; font-size: 0.8125rem; line-height: 1.5; cursor: pointer; }
    .registration-checkbox input { margin-top: 2px; accent-color: #0284c7; }
    .registration-form details { border-top: 1px solid #e0f2fe; padding-top: 16px; }
    .registration-form summary { cursor: pointer; color: #0369a1; font-size: 0.875rem; font-weight: 600; }
    .registration-prep-body {
      margin-top: 16px; padding: 16px 20px;
      background: rgba(240, 249, 255, 0.85); border: 1px solid #7dd3fc;
      border-radius: 10px; display: flex; flex-direction: column; gap: 14px;
    }
    .registration-prep-body > div:first-child { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
    .registration-prep-body > div:first-child > code {
      background: #0f172a; border: 1px solid #334155;
      padding: 8px 12px; border-radius: 6px; font-family: monospace;
      color: #e2e8f0; font-size: 0.75rem;
    }
    .registration-prep-body > p { margin: 0; color: #475569; font-size: 0.875rem; line-height: 1.55; }
    .registration-form details ol {
      display: flex; flex-direction: column; gap: 6px;
      margin: 0; padding-left: 20px; list-style-type: decimal;
      color: #334155; font-size: 0.8125rem; line-height: 1.5;
    }
    .registration-prep-info {
      display: flex; flex-direction: column; gap: 8px;
      padding-top: 12px; border-top: 1px solid #e0f2fe;
      font-size: 0.875rem; line-height: 1.55;
    }
    .registration-prep-info p { margin: 0; color: #475569; }
    .registration-prep-info code { word-break: break-all; }
    .registration-form > button[type="submit"] {
      margin-top: 20px; width: auto; min-width: 180px;
      align-self: flex-start; padding: 10px 20px;
    }
    /* DESIGN.md §8: 4.5:1 minimum. red-700 #B91C1C = 5.9:1 on white. */
    .registration-error { color: #b91c1c !important; }

    section[aria-label="Automatic Setup"] > label:has(> select) {
      display: inline-flex; flex-direction: column; gap: 6px;
      width: 320px; max-width: 100%; margin: 20px 12px 20px 0; vertical-align: middle;
      color: #334155; font-size: 0.8125rem; font-weight: 500;
    }
    section[aria-label="Automatic Setup"] > label:has(> select) ~ button { margin: 20px 0; vertical-align: middle; }
    section[aria-label="Automatic Setup"] > label:has(> select) ~ button + button { margin-left: 12px; }

    section[aria-label="Setup job history"] {
      display: flex; flex-direction: column; gap: 12px;
      background: rgba(255, 255, 255, 0.92); border: 1px solid #7dd3fc;
      border-radius: 12px; padding: 24px;
    }
    section[aria-label="Setup job history"] > * { margin-top: 0 !important; }
    section[aria-label="Setup job history"] h3 { margin: 0; font-size: 1.0625rem; font-weight: 600; letter-spacing: -0.01em; }
    section[aria-label="Setup job history"] ul { display: flex; flex-direction: column; gap: 12px; margin: 0; padding: 0; list-style: none; }
    section[aria-label="Setup job history"] ul > li {
      display: flex; flex-direction: column; gap: 6px; margin-top: 0 !important;
      padding: 16px; border: 1px solid #e0f2fe; border-radius: 12px; background: #ffffff;
    }
    section[aria-label="Setup job history"] ul > li p { margin: 0; color: #475569; font-size: 0.8125rem; line-height: 1.6; }
    section[aria-label="Setup job history"] ul > li button { align-self: flex-start; }
  `;
  return (
    <form onSubmit={submit} aria-label="Register target" className="registration-form">
      <style>{layoutStyles}</style>
      <header className="registration-intro">
        <h3>Add an Ubuntu server</h3>
        <p>Enter connection metadata and the machine ID from <code>cat /etc/machine-id</code>. Private keys stay on the controller; preflight checks host trust, sudo, OS and identity before any change.</p>
      </header>
      <div className="registration-grid">
        <label className="nimbus-control registration-field">Hostname<input aria-label="Hostname" value={hostname} onChange={e => setHostname(e.target.value)} required pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]*" /></label>
        <label className="nimbus-control registration-field">IP address<input aria-label="IP address" value={address} onChange={e => resetHostKey(e.target.value)} required type="text" /></label>
        <label className="nimbus-control registration-field">SSH port<input aria-label="SSH port" value={port} onChange={e => { setPort(e.target.value); setHostKey(''); }} required type="number" min="1" max="65535" /></label>
        <label className="nimbus-control registration-field">SSH user<input aria-label="SSH user" value={username} onChange={e => setUsername(e.target.value)} required pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]*" /></label>
        <label className="nimbus-control registration-field">SSH key profile<select aria-label="SSH key profile" value={profileId} onChange={e => { setProfileId(e.target.value); setHostKey(''); }} required>
          <option value="">Select profile</option>{profiles.map(id => <option key={id} value={id}>{id}</option>)}
        </select></label>
      </div>
      <p className="registration-note">Authentication: {contract?.ssh.authentication ?? 'SSH key'}. {contract?.ssh.host_key_verification ?? 'Host key pinned in controller known_hosts'}. Password and keyboard-interactive login, agent forwarding, and arbitrary forwarding are disabled.</p>
      <div className="registration-verification">
        <Button type="button" onClick={verifyHostKey} disabled={!profileId || !address || checkingKey}>Check pinned host key</Button>
        {hostKey && <p className="whitespace-pre-line" aria-live="polite">{hostKey}</p>}
      </div>
      <div className="registration-grid">
        <label className="nimbus-control registration-field">Machine ID<input aria-label="Machine ID" value={machineId} onChange={e => setMachineId(e.target.value)} required pattern="[a-fA-F0-9]{32}" /></label>
        <label className="nimbus-control registration-field">Installation instance (optional, isolates agent/service)<input aria-label="Installation instance" value={instance} onChange={e => setInstance(e.target.value)} pattern="[a-z0-9][a-z0-9-]{0,31}|" /></label>
        <label className="nimbus-control registration-field">Target CA bundle path (optional)<input aria-label="Target CA bundle path" value={caBundle} onChange={e => setCaBundle(e.target.value)} pattern="/[A-Za-z0-9_./-]*" placeholder="/etc/nimbusops-az01-ca.pem" /></label>
        <label className="nimbus-control registration-field">Application access URL (optional)<input aria-label="Application access URL (optional)" value={appAccessUrl} onChange={e => setAppAccessUrl(e.target.value)} type="url" placeholder="http://127.0.0.1:53077/" /></label>
      </div>
      <p className="registration-note">Use a unique instance when the target already runs a NimbusOps agent; it keeps the existing service, identity, and state untouched.</p>
      <p className="registration-note">Absolute path of the public CA PEM installed on the target. Blank uses the SSH profile default. Certificate verification stays enabled; no <code>-k</code> bypass.</p>
      <div className="registration-executor">
        <label className="nimbus-control registration-checkbox"><input type="checkbox" aria-label="Executor mode" checked={executor} onChange={e => setExecutor(e.target.checked)} />Install executor agent with Docker socket access (needed to deploy applications; grants Docker-equivalent privileges to the agent)</label>
      </div>
      <p className="registration-note">Leave blank to keep the in-guest <code>http://localhost:&lt;port&gt;/</code> link. Set a browser-reachable URL only when an approved SSH forward or private tunnel already exists.</p>
      <details>
        <summary>One-time target preparation</summary>
        <div className="registration-prep-body">
          <div className="flex flex-wrap items-center gap-3">
            <a href="/nimbusops-prep.sh" download="nimbusops-prep.sh" className="nimbus-quiet-button inline-flex items-center justify-center gap-2 rounded-lg transition-colors focus-visible:outline-2 focus-visible:outline-signal-info bg-surface-1 text-ink-100 hover:bg-sky-50 border border-border-strong px-4 py-2 text-sm min-h-[40px]">Download Target Prep Script (.sh)</a>
            <code className="text-xs text-ink-300">chmod +x nimbusops-prep.sh &amp;&amp; ./nimbusops-prep.sh</code>
          </div>
          <p>Run the downloaded script on the target VM (VirtualBox or Azure). It is read-only and prints the exact values for the fields above, in form order.</p>
          <ol>{contract?.target_prerequisites.map(item => <li key={item}>{item}</li>)}</ol>
          <div className="registration-prep-info">
            <p>Provisioning origin: <code>{contract?.provisioning_origin || 'not configured on the controller'}</code>. <code>localhost</code> in that URL is resolved on the <em>target</em> while the installer runs, not in this browser and not necessarily on the controller. A Windows loopback URL cannot be reached from an Azure VM; use a controller-owned reverse forward or a network-reachable HTTPS origin first.</p>
          </div>
          <div className="registration-prep-info">
            <p>Pinned artifact: <code>{contract?.agent_artifact ?? 'unknown'}</code> SHA-256 <code>{contract?.agent_sha256 ?? 'unknown'}</code>. {contract?.docker.note ?? 'Docker is off by default and is authorized later on the host page.'}</p>
          </div>
        </div>
      </details>
      {error && <p className="registration-note registration-error" role="alert">{error}</p>}
      <Button type="submit" disabled={busy || !profiles.length}>Add server</Button>
    </form>
  );
}

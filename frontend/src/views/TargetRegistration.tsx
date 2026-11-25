import { useEffect, useState } from 'react';
import { provisioning } from '../api/provisioning';
import { Button } from '../ui/Button';

interface Props { onRegistered: (target: {id: string; hostname: string; address: string}) => void }

export default function TargetRegistration({onRegistered}: Props) {
  const [profiles, setProfiles] = useState<string[]>([]);
  const [hostname, setHostname] = useState('');
  const [address, setAddress] = useState('');
  const [port, setPort] = useState('22');
  const [username, setUsername] = useState('');
  const [profileId, setProfileId] = useState('');
  const [machineId, setMachineId] = useState('');
  const [instance, setInstance] = useState('');
  const [executor, setExecutor] = useState(false);
  const [appAccessUrl, setAppAccessUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    provisioning.profiles().then(data => {
      setProfiles(data.profiles.map(p => p.id));
      if (data.profiles.length) setProfileId(data.profiles[0].id);
      else setError('No SSH profiles configured. Ask the operator to configure key-based access on the controller, then reload this page.');
    }).catch(() => setError('SSH profiles unavailable. Ask the operator to configure key-based access on the controller.'));
  }, []);
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      const target = await provisioning.register({
        hostname, address, port: Number(port), username,
        profile_id: profileId, machine_id: machineId.toLowerCase(), instance,
        agent_mode: executor ? 'executor' : 'telemetry-only',
        app_access_url: appAccessUrl.trim(),
      });
      onRegistered(target);
      setHostname(''); setAddress(''); setUsername(''); setMachineId(''); setInstance(''); setExecutor(false); setAppAccessUrl('');
    } catch {
      setError('Target rejected. Use an unused hostname, IP and machine ID; the SSH key profile must exist on the controller.');
    } finally { setBusy(false); }
  }
  return <form onSubmit={submit} aria-label="Register target" className="space-y-2 border rounded p-3">
    <h3>Add an Ubuntu server</h3>
    <p>Enter connection metadata and the machine ID from <code>cat /etc/machine-id</code>. Private keys stay on the controller; preflight checks host trust, sudo, OS and identity before any change.</p>
    <label>Hostname<input aria-label="Hostname" value={hostname} onChange={e => setHostname(e.target.value)} required pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]*" /></label>
    <label>IP address<input aria-label="IP address" value={address} onChange={e => setAddress(e.target.value)} required type="text" /></label>
    <label>SSH port<input aria-label="SSH port" value={port} onChange={e => setPort(e.target.value)} required type="number" min="1" max="65535" /></label>
    <label>SSH user<input aria-label="SSH user" value={username} onChange={e => setUsername(e.target.value)} required pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]*" /></label>
    <label>SSH key profile<select aria-label="SSH key profile" value={profileId} onChange={e => setProfileId(e.target.value)} required>
      <option value="">Select profile</option>{profiles.map(id => <option key={id} value={id}>{id}</option>)}
    </select></label>
    <label>Machine ID<input aria-label="Machine ID" value={machineId} onChange={e => setMachineId(e.target.value)} required pattern="[a-fA-F0-9]{32}" /></label>
    <label>Installation instance (optional, isolates agent/service)<input aria-label="Installation instance" value={instance} onChange={e => setInstance(e.target.value)} pattern="[a-z0-9][a-z0-9-]{0,31}|" /></label>
    <label><input type="checkbox" aria-label="Executor mode" checked={executor} onChange={e => setExecutor(e.target.checked)} />Install executor agent with Docker socket access (needed to deploy applications; grants Docker-equivalent privileges to the agent)</label>
    <label>Application access URL (optional)<input aria-label="Application access URL (optional)" value={appAccessUrl} onChange={e => setAppAccessUrl(e.target.value)} type="url" placeholder="http://127.0.0.1:53077/" /></label>
    <p>Leave blank to keep the in-guest <code>http://localhost:&lt;port&gt;/</code> link. Set a browser-reachable URL only when an approved SSH forward or private tunnel already exists.</p>
    {error && <p aria-live="polite">{error}</p>}
    <Button type="submit" disabled={busy || !profiles.length}>Add server</Button>
  </form>;
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiFailure } from "../api/client";
import type { Host, HostInventory } from "../api/types";
import { formatTimestamp } from "../lib/format";
import { useAdmin } from '../auth/Session';

export default function HostDocker({ host, onChanged }: { host: Host; onChanged: () => void }) {
  const admin = useAdmin();
  const [inventory, setInventory] = useState<HostInventory | null>(null);
  const [inventoryError, setInventoryError] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    let controller: AbortController | null = null;
    const load = async () => {
      controller?.abort();
      controller = new AbortController();
      try {
        const snapshot = await api.getHostInventory(host.id, { signal: controller.signal });
        if (snapshot.host_id !== host.id || !Array.isArray(snapshot.containers)) throw new Error("Invalid inventory response");
        if (alive) { setInventory(snapshot); setInventoryError(""); }
      } catch (e) {
        if (!alive || (e instanceof ApiFailure && e.code === "REQUEST_ABORTED")) return;
        setInventory(null); setInventoryError(e instanceof Error ? e.message : "Request failed");
      }
    };
    void load();
    const timer = window.setInterval(load, 15_000);
    return () => { alive = false; controller?.abort(); window.clearInterval(timer); };
  }, [host.id]);
  const enable = async () => {
    if (!confirmed || busy || host.is_revoked) return;
    setBusy(true); setError("");
    try { await api.patchHost(host.id, { docker_enabled: true }); setConfirmed(false); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : "Authorization update failed"); }
    finally { setBusy(false); }
  };
  // VIEWER is read-only and must not be shown unmanaged host workloads,
  // even if an older backend still sends them; ADMIN sees the full snapshot.
  const visibleContainers = inventory
    ? (admin ? inventory.containers : inventory.containers.filter(c => c.managed))
    : [];
  return <section className="space-y-3 rounded-lg border border-border-strong bg-surface-3/80 p-4" aria-label="Host Docker">
    <h2 className="nimbus-heading font-medium">Docker · {host.hostname}</h2>
    <p className="font-mono text-xs">Target host: {host.id}</p>
    <p>{host.docker_enabled ? "Docker operations enabled" : "Docker operations disabled"}</p>
    {!host.docker_enabled && admin && <>
      <div className="space-y-1 text-sm text-ink-300">
        <p><span className="font-medium text-ink-100">Why it is disabled:</span> Docker operations need an authenticated ADMIN session and the owner's approval for this exact host.</p>
        <p><span className="font-medium text-ink-100">What enabling does:</span> it authorizes the agent to run disposable Docker operations on this host.</p>
        <p><span className="font-medium text-ink-100">What it does not do:</span> This does not install Docker or start the agent.</p>
      </div>
      <label className="nimbus-control block text-sm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} /> Owner explicitly authorized disposable Docker operations on {host.hostname} ({host.id})</label>
      <button disabled={!confirmed || busy || host.is_revoked} onClick={() => void enable()} className="rounded border border-ink-600 px-3 py-2 disabled:opacity-40">Enable Docker for this host</button>
    </>}
    {error && <p role="alert">{error}</p>}
    <Link className="block text-sky-800" to={`/servers/${encodeURIComponent(host.id)}?tab=Deployments`}>Open this host's deployments</Link>
    <h3 className="text-sm font-medium">Docker inventory</h3>
    {inventoryError ? <p role="status">Docker inventory unavailable: {inventoryError}. Telemetry-only agents do not report Docker inventory.</p> : !inventory ? <p>Loading Docker inventory…</p> : <>
      <p className="text-xs text-ink-300">Snapshot observed {formatTimestamp(inventory.observed_at)} · {inventory.age_seconds ?? "unknown"} seconds old at fetch; not a live probe. Host status: {host.status}.</p>
      {(inventory.incomplete || inventory.truncated) && <p role="status" className="text-xs text-amber-800">Inventory incomplete: this snapshot may not list every container on the host{typeof inventory.total_containers === "number" ? ` (showing ${inventory.containers.length} of ${inventory.total_containers} reported)` : ""}. Do not treat absence here as proof a container does not exist.</p>}
      {inventory.managed_only && <p role="status" className="text-xs text-amber-800">Managed-only inventory: only NimbusOps-managed containers are included in this snapshot.</p>}
      {!admin && inventory.containers.some(c => !c.managed) && <p className="text-xs text-ink-300">Unmanaged containers are hidden for VIEWER accounts.</p>}
      {visibleContainers.length === 0 ? <p>{inventory.containers.length === 0 ? "No containers in this snapshot." : "No managed containers in this snapshot."}</p> : <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr><th scope="col">Name</th><th scope="col">Image</th><th scope="col">State</th><th scope="col">Ownership</th></tr></thead><tbody>{visibleContainers.map(c => <tr key={c.id}><td>{c.names}</td><td>{c.image}</td><td>{c.state}</td><td>{c.managed ? "NimbusOps managed" : "Unmanaged"}</td></tr>)}</tbody></table></div>}
    </>}
  </section>;
}

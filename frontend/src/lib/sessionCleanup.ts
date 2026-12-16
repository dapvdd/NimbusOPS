/**
 * Operational state kept in web storage for the signed-in operator:
 * admitted-operation references (Applications) and automatic-setup
 * job/confirmation references. All of it is namespaced `nimbusops:` /
 * `nimbusops.` and must not survive logout or session expiry, otherwise the
 * next operator on this tab inherits the previous operator's references.
 */
const OPERATIONAL_PREFIXES = ["nimbusops:", "nimbusops."];

function clearStorage(storage: Storage | undefined): void {
  if (!storage) return;
  try {
    const doomed: string[] = [];
    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i);
      if (key && OPERATIONAL_PREFIXES.some((prefix) => key.startsWith(prefix))) {
        doomed.push(key);
      }
    }
    doomed.forEach((key) => storage.removeItem(key));
  } catch {
    // Storage may be unavailable (blocked cookies/private mode); logout
    // must still proceed.
  }
}

export function clearOperationalSessionState(): void {
  if (typeof window === "undefined") return;
  clearStorage(window.sessionStorage);
  // Nothing operational is intentionally kept in localStorage today, but
  // clear the same namespace defensively so a future key cannot leak
  // across operators.
  clearStorage(window.localStorage);
  // In-memory mirrors (e.g. the Applications admission cache) listen for
  // this and drop their sensitive state too.
  window.dispatchEvent(new Event("nimbusops:session-cleared"));
}

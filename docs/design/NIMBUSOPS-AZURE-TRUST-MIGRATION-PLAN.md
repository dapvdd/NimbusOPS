# NimbusOPS Azure trust migration plan

Status: **PLAN ONLY — no Azure action authorized by this document.** Azure `vm-david-az-01` stays read-only. Azure is excluded from the local-demo verdict; `ALWAYS_ON_ACCEPTANCE_PASSED` applies only to the local demo plus its isolated controller-side copy (design §9, §8).

## Current state

- Read-only audit only: no Azure certificate, trust bundle, service, listener, or agent was changed.
- Azure guest trusts `/etc/nimbusops-az01-ca.pem`, which is byte-identical to the expired demo CA v2: file hash `ebbb4bb6929e7cf1e1342fd7fba24544165a36567b0f5ebeb06af6c740088e22`, SHA-256 fingerprint `33:BD:43:5D:9C:75:FB:78:07:FA:82:33:2E:06:BA:F8:51:D4:B2:22:00:E1:90:14:B0:48:A4:9B:44:12:8E:7F`.
- CA v2 is self-signed (`CN=NimbusOps P0 demo CA v2`), valid `2026-11-25T16:35:05Z` to **2026-11-27T16:40:05Z**. No CA private key exists on the controller or either guest, so in-place renewal is impossible.
- Azure facts: host ID `c95d300f-cc2a-4fc3-9513-552b50f2d666`, target `065758e7-622f-4ed2-ad52-7985083122b4`, install job `9587f49c-fd42-4875-8769-844a32928ea2`, profile `david-azure`, mode `telemetry-only`. Agent `nimbusops-agent.service` is active; clock is synchronized; last telemetry `2026-11-27T05:35:42.405543Z`.
- Server leaf failures are shared by demo and Azure: expired CA is the sole trust anchor, so guest TLS verification, reverse-forward readiness, and app URL health fail. A separate tunnel/telemetry fault is not excluded and needs read-only diagnosis before any migration.

## Per-host issuing CA proposal

- Do **not** share a issuing CA with the local demo. Azure gets its own issuing CA and its own trust bundle.
- Offline root ceremony: root lifetime `3650` days, issuing CA `1095` days, server/agent leaf `90` days. Renewal trigger `≤30` days remaining; alerts at `≤14` and `≤7` days. Keep the root key offline; no CA private key is imported into a live guest.
- Leaf SAN must include `IP:127.0.0.1` for the reverse-forward health URL. TLS verification stays on everywhere: no `curl -k`, no `verify=False`, no hostname-check bypass.
- Multi-certificate bundle ordering is `[UNVERIFIED]`. Prove it in an isolated TLS handshake before any Azure copy.

## Trust-bundle distribution order

1. `[GATE]` Explicit per-action authorization before **any** Azure connection or change, including read-only writes to a staging path.
2. Build the new bundle on the controller from the new Azure issuing CA; record SHA-256, fingerprint, and UTC timestamp.
3. Verify the bundle locally with `openssl verify -CAfile <bundle> <leaf>` and a TLS handshake using `--cacert` with verification enabled.
4. Copy to an Azure staging path over the approved strict SSH profile; hash-check the staged bytes before replacing anything.
5. Atomically replace `/etc/nimbusops-az01-ca.pem`, preserving the prior file for rollback. Do not remove or delete the old trust anchor until verification succeeds.
6. `[GATE]` Separate explicit authorization before any agent restart or service change on Azure.
7. Re-run verification commands and confirm fresh telemetry through the product API. No fabricated rows.

## Cutover window

- Only after all 13 local acceptance tests have real evidence and the local verdict is final. Cutover is a separate, later, separately authorized maintenance window for `vm-david-az-01`.
- Announce the window, keep the prior bundle available, and stop immediately on any verification failure, console TLS error, or telemetry regression.
- Azure remains outside the local acceptance verdict before, during, and after the cutover.

## Rollback criteria

Roll back to the preserved prior bundle if any of the following occurs: certificate chain or fingerprint mismatch, TLS verification failure with `--cacert`, browser console auth/TLS error, agent fails to become active, telemetry does not become fresh, or clock drift exceeds the fail-closed threshold. Rollback restores the prior bundle from the preserved copy; it never tears down the VM, removes a CA, revokes privileges, or changes the guest unit without a separate gate.

## Verification commands (verification always enabled)

```sh
openssl x509 -in /etc/nimbusops-az01-ca.pem -noout -dates -fingerprint -sha256
openssl verify -CAfile <new-azure-bundle.pem> <azure-server-leaf.pem>
curl --fail --cacert /etc/nimbusops-az01-ca.pem https://127.0.0.1:28443/api/v1/health
```

Browser: load `https://127.0.0.1:28443/` and `http://127.0.0.1:53077/` with certificate verification on; require no console TLS/auth errors and real fleet status. Every Azure command above is `[GATE]`-blocked until separately authorized; none has been executed.

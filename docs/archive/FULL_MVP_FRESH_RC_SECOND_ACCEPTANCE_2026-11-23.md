# Second authorized local acceptance — 86f642e

Session start 2026-11-23 08:22 UTC; hard deadline 09:52 UTC, stop gate effects by
09:32 UTC to reserve cleanup. User authorizes same guest, preserved database and
failed job, root-controlled acceptance CA, one new action after preflight only.
No push/merge/deploy or cloud spend.

## Ledger
- [x] Frozen provenance, guest/disk/key, retained failure and fresh-host eligibility.
- [ ] Root-controlled CA validated with frozen installer helper, actual-path TLS/hash.
- [ ] New single-use launcher/job/token, Zero-Touch and telemetry.
- [ ] Docker lifecycle/isolation/inventory/probe.
- [ ] Clock/recovery/pending/redelivery and actual dashboard.
- [x] Evidence/status and cleanup verified; local documentation commit follows.

Ruling: frozen runtime acceptance, not implementation; keep existing integration
worktree and product bytes unchanged. External acceptance harness is scoped to the
approved VM. Previous spent launcher/job/token are never rearmed or reused.
Fresh means independent clean-installed guest with no previous product enrollment;
it does not mean untouched OS: previous prerequisite packages and failure evidence
must be disclosed and retained. Eligibility remains provisional until checked.

## Outcome: BLOCKED before new admission

Read-only installed guest verification: strict pinned SSH key matched; hostname and
machine ID matched packet; password locked; old preparation unit disabled; no
`/opt/nimbusops-agent`, `/var/lib/nimbusops-agent/agent.json`, legacy
`/var/lib/nimbusops`, NimbusOPS service account or temporary executor. Docker
29.1.3 prerequisites remain. Thus independent clean-install/no-prior-enrollment
claim is supported, not an untouched-OS claim. VM/disk UUID match packet.

Runtime directories backend/agent/deploy/frontend have no Git diff between frozen
`86f642e8e5b1151055b7d50578ec553fbbc3c03a` and HEAD `97d01bd`; packaged 11 sources
and artifact hash verified. Existing helper `provenance.py` labels current HEAD
"Frozen SHA"; this alone is not frozen-runtime proof. No backend was started.

Confirmed admission blocker using frozen product function
`check_onboarding_ownership(db, 'nimbusops-fresh-rc')`, transaction rolled back:
`ApiError: a provisioning job owns this hostname`. Old job remains VERIFYING,
INSTALL_ADMITTED, reconciliation_required=True; ownership is **HELD**, generation 1
(not RECONCILING as initially stated in commentary). Counts unchanged: 1 job,
1 bootstrap token, 0 hosts. No new job/token created.

`services/provisioning.py:247-269` only releases FAILED/REVALIDATE jobs without
bootstrap token or reconciliation requirement. No supported operator route to
release this admitted reservation was found. Changing target ID does not bypass
hostname ownership; changing hostname or directly editing reservation would evade
the safety contract. User approval for a new session does not authorize silently
changing frozen product state semantics.

Ruling: stop before privileged staging/dispatch rather than alter ownership,
hostname, frozen code or old failed job. Cost: CA/TLS and all remaining gates remain
unexecuted this session. A durable supported reconciliation/release action is
needed before another same-host job can be admitted on this preserved database.

## Preparation and cleanup

External-only scripts were prepared for root-controlled path
`/etc/nimbusops-acceptance/session2/ca.pem` and frozen helper SHA256
`aeaa45c348ede5f587e047c93d31f46845571d6aaa560523c179156e973d34a6`.
Payload capture uses placeholder input, not an issued bootstrap token. One harness
string replacement initially changed runtime directory too; FileNotFoundError
occurred before DB access; narrowed replacement reran successfully. Generated
payload hash `2d1023446dfbeb025f8427fbfc21ac390216f533602623a00713b29f4b251b27`.
These scripts were **not transferred/executed** on guest; no CA/new launcher/control
or sudo grant was installed. Frozen CA helper and actual-path TLS/hash therefore
are **NOT RUN** for this session, not a pass inherited from earlier evidence.

Guest cleanly shut down after read-only inspection. Rescue ISO was then booted for
planned preparation, but aborted before console login/mount/write when admission
blocker was found. Powered off that live ISO session; no installed disk mounted or
snapshot restored. Optical media removed; boot order restored disk/DVD. No backend,
proxy, relay, tunnel, executor, temporary sudo or firewall rule created this session.
Old spent launcher and evidence retained. Zero cloud spend.
Final 08:29 UTC verification: VM poweroff, media empty, boot order disk/DVD;
WSL has no 21443/21444/22243 listener (unrelated 20443 untouched). Release consistency
tests `python -m pytest -q backend/tests/test_tls_release.py backend/tests/test_rebuild_release.py`:
2 passed, one dependency deprecation warning. `git diff --check` passed. Session
lasted about seven minutes. Unchecked gates above are blocked/not executed.

Next action: review/authorize a supported auditable reconciliation transition for
the proven pre-enrollment admitted failure; code change would require a new frozen
candidate/approval, not a claim that this SHA passed.

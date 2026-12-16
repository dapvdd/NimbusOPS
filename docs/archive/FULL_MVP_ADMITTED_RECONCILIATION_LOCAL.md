# Local recovery of an admitted installation failure

This patch changes the product candidate, not the frozen acceptance runtime
`86f642e8e5b1151055b7d50578ec553fbbc3c03a`. It does not reconcile the historical
job or change release readiness. Full MVP RC remains BLOCKED.

## Product operation

An authenticated ADMIN who requested the job can call:

```http
POST /api/v1/provisioning/jobs/{job_id}/reconcile
Authorization: Bearer <operator-session>
```

There is no client-supplied evidence override. The server requires:

- INSTALL_ADMITTED, VERIFYING or FAILED, with reconciliation still required;
- the worker's latest installer outcome is INSTALL_TRANSPORT_FAILED with a
  recorded wrapper installer exit of 1–254 and the same SSH exit status;
- matching ownership generation, HELD reservation, and unconsumed linked token;
- no consumed-by identity, expected Host, target/ownership Host binding, or
  existing Host with that hostname;
- exclusive acquisition of the same local worker lock used during dispatch.

Missing/malformed evidence, timeout/cancellation, transport-only failure,
successful installer exit, SSH exit 255, active worker, or enrollment prevents
release (409). This intentionally conservative mechanism does not claim remote
rollback or accept a mere operator assertion that an installer has stopped.
No SSH command, installer replay, or historical database mutation is performed.

In one SQLite transaction the product revokes the old bootstrap token, marks
the old job FAILED / RECONCILED_NO_ENROLLMENT, disables further dispatch, releases
the reservation, and appends an OPERATOR event containing actor ID, timestamp,
evidence sequence and ownership generation. Audit failure rolls everything back.
The job, consumed approval, previous events, and ownership generation survive.
Repeated successful requests return the same result without releasing a newer
owner or duplicating the reconciliation event. Concurrent requests may receive
409 while the worker lock is held; retry the same request.

Response: `{"target_id":"...","next":"PREFLIGHT_AND_CONFIRM_REQUIRED"}`.
Run a fresh preflight and confirmation to create a **new** job; do not reuse the
old approval or installer. Read the retained history through
`GET /api/v1/provisioning/jobs/{job_id}`.

## See the local flow safely

From the repository root (existing Python test dependencies required):

```powershell
python -m pytest backend/tests/test_provisioning_reconciliation.py -q -s
```

The fixture uses a new temporary SQLite database and a simulated failed SSH
installer; authentication, HTTP API, worker admission/evidence persistence,
token revocation, reservation transaction, history, and new confirmation run
through real local product code. No network connection to the fixture address
is made. The main test prints:

```text
PRODUCT FLOW: admitted failure -> confirm 409 -> reconcile 200 -> confirm 202; old job FAILED, one audit event, replacement HELD generation 2
```

Other cases cover insufficient evidence, authentication/role/ownership denial,
active worker/admission exclusion, consumed token, actual concurrent enrollment
and confirmation, repeated/concurrent reconciliation, and audit-write rollback.
This is local regression evidence, not live SSH/KVM or release acceptance.

## Red evidence before implementation

On the unchanged product, the fixture reached VERIFYING / INSTALL_ADMITTED;
new confirmation returned 409, and the intended reconcile request returned 404.
The initial run reported 9 failed tests. After implementation, the original
9 cases passed before additional concurrency and rollback coverage was added.

## Verification record

- Full Python suite: `python -m pytest -q` — 645 passed, 11 skipped;
  dependency deprecation warnings from Starlette/AnyIO and websockets.
- Focused reconciliation suite — 15 passed, including audit rollback and races.
- Frontend: `npm test -- --reporter=dot` — 241 passed (33 files);
  React Router future-flag warnings, no UI changes.
- Strict type check of the service and API: no issues found.
- Black check of the service/new tests and `git diff --check`: passed.
- Separate reviewer could not start because its model was unavailable;
  direct patch review was used, not an independent review claim.

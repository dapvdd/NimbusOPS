# NimbusOPS local synthetic demo — 2026-11-23

## Verified outcome and scope

The existing `frontend/scripts/finalization-browser.py` completed **19 passed,
0 failed**, exit code **0**, on 2026-11-23 using real headless Chromium, Vite and
uvicorn, a newly seeded disposable SQLite database and no request interception.
There were **0 browser page errors** and **0 non-GET provisioning requests**.
No fixture repair or shared-source change was needed.

This is an **undeployed synthetic local demonstration**, not release acceptance.
No VM, historical state, agent, SSH transport, provisioning worker, installer,
Docker command or privileged operation was used. No commit or push was performed.
Follow `../FULL_MVP_OPERATOR_RUNBOOK.md` for the broader candidate boundaries.

## Exact clean-state startup (PowerShell, two terminals)

Prerequisites already present during verification: Python with backend requirements
and Playwright/Chromium, Node, and installed frontend dependencies. Do not install
packages or enable a worker for this demo. Use fresh terminals so environment
changes are local to those shells. Ports 8000 and 5173 must be free; do not stop
unrelated processes to obtain them.

### Terminal 1 — new database, seed, backend

```powershell
$Repo = 'C:\Users\user\.local\share\opencode\worktree\2bef8e\full-mvp-integration'
$Python = (Get-Command python -ErrorAction Stop).Source
$Demo = Join-Path $env:LOCALAPPDATA ('Temp\opencode\nimbusops-fullmvp-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Demo -ErrorAction Stop | Out-Null
Get-ChildItem Env: | Where-Object Name -Like 'NIMBUSOPS_*' |
    ForEach-Object { Remove-Item "Env:$($_.Name)" }
$env:PYTHONPATH = $Repo
$env:NIMBUSOPS_DATABASE_URL = 'sqlite:///' + (Join-Path $Demo 'demo.sqlite3').Replace('\', '/')
$env:NIMBUSOPS_TOKEN_PEPPER = [guid]::NewGuid().ToString('N')
$env:NIMBUSOPS_ENROLLMENT_MODE = 'disabled'
$env:NIMBUSOPS_SESSION_COOKIE_SECURE = 'false' # LOCAL loopback HTTP ONLY
$env:NIMBUSOPS_BROWSER_ORIGINS = 'http://127.0.0.1:5173'
$env:NIMBUSOPS_CORS_ORIGINS = 'http://127.0.0.1:5173'
Write-Host "Disposable demo directory: $Demo"
Set-Location $Demo # empty CWD prevents repository .env loading by the backend
& $Python -c "import os, pathlib, runpy; runpy.run_path(str(pathlib.Path(os.environ['PYTHONPATH']) / 'frontend/scripts/finalization-browser.py'))['seed']()"
if ($LASTEXITCODE -ne 0) { throw 'Seed failed; do not start backend' }
& $Python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Do not run `seed()` again against the same database: fixtures use fixed IDs.
Start a fresh `$Demo` directory for every new presentation.

### Terminal 2 — frontend

```powershell
$Repo = 'C:\Users\user\.local\share\opencode\worktree\2bef8e\full-mvp-integration'
Get-ChildItem Env: | Where-Object Name -Like 'NIMBUSOPS_*' |
    ForEach-Object { Remove-Item "Env:$($_.Name)" }
Set-Location (Join-Path $Repo 'frontend')
$env:API_PROXY_TARGET = 'http://127.0.0.1:8000'
node .\node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173 --strictPort
```

The direct Node invocation matches the verified harness and avoids PowerShell npm
wrapper-policy differences. The runbook equivalent is
`npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`.

Open **http://127.0.0.1:5173**. Health endpoint:
**http://127.0.0.1:8000/api/v1/health**. These are startup instructions, not URLs
left running by this verification. Keep `127.0.0.1` consistent rather than mixing
it with `localhost`; browser origins and cookies are deliberately constrained.

### Public fixture credentials — never use on a deployed system

| Username | Role/use | Password |
|---|---|---|
| `browser-admin` | ADMIN; own synthetic setup history | `Disposable-browser-only-42!` |
| `browser-viewer` | VIEWER; read-only exploration | `Disposable-browser-only-42!` |
| `browser-other` | Separate ADMIN fixture for ownership-isolation tests | `Disposable-browser-only-42!` |

These are public, synthetic fixture accounts, not staging or production credentials.
The signing pepper in the manual startup is newly generated and disposable.

## Suggested 3–5 minute walkthrough

1. **0:00–0:45 — Sign in and fleet.** Log in as `browser-admin`; show Overview
   and Servers. Explain the four seeded hosts: `synthetic-online`,
   `synthetic-stale`, `synthetic-offline`, and `synthetic-revoked`. Search for
   `OFFLINE`, clear search, select PUBLIC-CLOUD, then ALL and Refresh.
2. **0:45–1:45 — Host detail.** Open `synthetic-online`. Show Overview,
   Monitoring, Deployments and Activity. Point out the single synthetic telemetry
   sample, empty container inventory, and `never-created` deployment. Optionally
   open Revoke host to demonstrate typed confirmation, then press Escape;
   **do not confirm a mutation**.
3. **1:45–2:30 — Activity and history.** Open Activity, load older operations
   (50 to 65), filter FAILED (22), then RUNNING (empty). These are seeded terminal
   rows, not evidence that Docker actions ran.
4. **2:30–3:30 — Safe onboarding boundary.** Open Add Server. Automatic Setup
   shows no authorized targets. Inspect the failed synthetic job with reason
   `SYNTHETIC_OFFLINE`; setup history pages from 50 to 65 owner-scoped rows.
   Switch to Manual Bootstrap, enter a synthetic hostname and continue to mode
   selection. **Do not generate a token, install an agent, dispatch provisioning,
   or submit deployment operations.**
5. **3:30–4:30 — Settings and read-only role.** Show account, health/recheck and
   copy reference controls. Sign out, sign in as `browser-viewer`, and show that
   Add Server is unavailable. End by explicitly distinguishing UI integration
   evidence from real infrastructure acceptance.

## Synthetic limitations

- Fleet connectivity is timestamp-derived. No agent refreshes the rows, so the
  initially online host naturally becomes stale/offline as the demo ages. Refresh
  fetches existing state; it does not manufacture a heartbeat. Start with a newly
  seeded database immediately before presenting.
- The dataset contains four hosts, one telemetry sample, an empty inventory,
  65 completed operation records and 66 failed provisioning jobs: 65 belong to
  `browser-admin`, one belongs to `browser-other`. Ownership isolation deliberately
  hides the latter from the first administrator.
- The disabled connection mirror is not an authorized SSH target. All job rows
  are already FAILED with dispatch blocked. Image `never-pulled:synthetic` and
  container `never-created` are labels only; no real container exists.
- Monitoring does not demonstrate sustained collection, restart recovery, real
  Zero-Touch enrollment, Docker execution or production security/availability.
  Real Ubuntu/Docker acceptance remains separate and was not executed here.
- Browser-network-offline recovery is an explicit browser fault test, not a
  simulated agent transport outage. Busy-dialog focus testing is an isolated
  actual-component/local-state check with no API requests.
- The 19-check suite reports HTTP 401/404 responses while deliberately exercising
  invalid login, revoked/absent sessions and a missing host. It does not claim an
  error-free HTTP log; page errors were empty. Additional API-level negative
  assertions exercise CSRF, origin and role denials.

## Reproduce the automated verification

From the repository root:

```powershell
python frontend/scripts/finalization-browser.py --help
python frontend/scripts/finalization-browser.py --output C:\Users\user\AppData\Local\Temp\opencode\nimbusops-demo-verification-20261123
```

For another run choose a new output directory to preserve prior evidence. The
harness strips inherited `NIMBUSOPS_*` configuration, seeds in a new empty working
directory, selects free loopback ports, starts its own servers, and tears down
only those processes. Its database is removed on scope exit; artifacts remain.

Observed run:

- Exit **0**; **19 PASS, 0 FAIL**; no browser page errors.
- Web origin was `http://127.0.0.1:58853`; backend port was **58852**. Both
  servers were stopped by the harness; these historical URLs are not usable now.
- Backend logged owned PID **19868**. The harness did not persist the Vite PID;
  it retained the owned process handle and terminated it during cleanup.
- Captured browser HTTP-error counts: **7 × 401**, **6 × 404**. Captured
  non-GET provisioning requests: **0**.
- Artifacts: `C:\Users\user\AppData\Local\Temp\opencode\nimbusops-demo-verification-20261123\`
  (`results.json`, `backend.log`, `vite.log`, `trace.zip`,
  `mobile-servers.png`, `isolated-dialog-restored.png`).

Coverage: authentication and persistence; revoked-session reauthentication;
overview/fleet search, filtering and refresh; all four host tabs; typed dialog
guard/dismissal/focus; activity paging and filtering; Settings probes/clipboard;
safe onboarding; job discovery, paging, ownership and recovery; CSRF/origin
denials; real 404 panel; mobile layout/keyboard focus; logout/viewer authorization;
explicit browser-offline retry; isolated busy-dialog focus containment.

## Independent pinned-revision rerun

After the coordinator's interrupted `frozen-browser` run, an independent rerun
at **`915beb2bda9f0a191ffc5c6b16fa583314f31196`** completed **19 PASS, 0 FAIL**,
exit **0**, without changing the browser script or shared application source.
The PowerShell command ran in the foreground with shell timeout **0** (disabled):

```powershell
$env:PYTHONUTF8 = '1'
python frontend/scripts/finalization-browser.py --output C:/Users/user/AppData/Local/Temp/opencode/nimbusops-fresh-rc/browser-independent-915beb2-utf8
```

- Evidence directory: `C:\Users\user\AppData\Local\Temp\opencode\nimbusops-fresh-rc\browser-independent-915beb2-utf8\`.
  Retained artifacts are `results.json`, `trace.zip`, `backend.log`, `vite.log`,
  `mobile-servers.png` and `isolated-dialog-restored.png`.
- Parsed results confirm **0 page errors**, **0 non-GET provisioning requests**,
  and the expected negative-path HTTP responses (**7 × 401**, **6 × 404**).
- The historical web/backend ports were **57787 / 57786**. Direct socket checks
  after the harness exited confirmed neither port accepted connections.
- Earlier `frozen-browser/vite.log` records startup on port 64192 but no crash
  diagnostic; its backend log records successful requests before interruption.
  These retained logs alone do **not** establish who stopped the earlier Vite
  process. Parent/process lifetime is a hypothesis, not a confirmed root cause.
- The script prints exception text directly in its check failure handler
  (`finalization-browser.py:286`), so a cp1252 encoding error while printing a
  Unicode diagnostic can interrupt reporting before `results.json` is written.
  UTF-8 was explicitly enabled for this successful rerun; no source fix or
  assertion weakening was necessary. This rerun does not independently prove
  the precise character or termination mechanism in the previous failed run.

No VM/backend shared files were edited, and no commit or push was performed.

## Stop and cleanup

For the manual demonstration, press **Ctrl+C in each of the two owned terminals**
and close them to discard their environment. Do not kill all Python/Node processes.
State remains only in the exact `$Demo` directory printed by Terminal 1; keep it
for inspection or remove only that explicitly identified disposable directory
after all its writers have stopped. Never delete a default/ambiguous database path.
No long-lived demo process was left running by this verification.

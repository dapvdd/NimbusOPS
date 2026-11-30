# NimbusOPS Always-On Operator Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build operator-owned supervision, permanent PKI lifecycle, tunnel resilience, clock gating and encrypted backup for the local NimbusOPS demo without touching product code or Azure.

**Architecture:** All new runtime code lives under `scripts/p0/always_on/`. A Task Scheduler pair (startup supervisor + 1-minute watchdog tick) drives small Python modules that share atomic JSON state under `C:\ProgramData\NimbusOps\always-on\`. PKI is ceremony-signed offline-by-process, leaf renewal activates through a controlled proxy restart with TLS verification and rollback; destructive rehearsal uses a copied controller-side runtime on separate ports and DB.

**Tech Stack:** Python 3.11+ (`cryptography 50.0.1`, stdlib `sqlite3`, `ctypes`, `subprocess`, `urllib`), pytest, PowerShell 5.1, Windows Task Scheduler (`S4U` principal), Windows OpenSSH, guest `systemd`/`curl`.

**Spec:** `docs/design/NIMBUSOPS-ALWAYS-ON-OPERATOR-HARNESS-DESIGN.md` — approved 2026-11-28, including the six accepted decisions recorded at its end.

## Global Constraints

- Baseline branch `integration/full-mvp-rc`, SHA `826f73a10281365fa4bb8f0246469b278f44022d`. Preserve 14 modified + 5 untracked paths; never `git add -A`, never revert or reformat them.
- No implementation until this plan is approved. Every `[GATE]` action needs separate explicit authorization at execution time.
- Product code untouched: no write API, no direct DB write, no queue injection, no manual `docker run`, no hidden enrollment, no duplicate registration, no hostname change, no forced product status. User personally runs preflight and `Confirm installation`; SSH `255` and token expiry are never treated as installer exit; reconciliation only when `reconciliation_allowed=true`.
- Demo identity preserved: `192.168.56.107:22`, `ubuntuserver`, machine ID `aad2ec2ba41a4093ba48bf984d1d9f2d`, instance `demo`. No VM replacement, reinstall, snapshot restore, teardown, CA removal, privilege revocation, or intentional tunnel shutdown.
- SSH only via `C:\Windows\System32\OpenSSH\ssh.exe` with `-F none -N -T -i C:\Users\user\.ssh\nimbusops-acceptance -p 22 -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityAgent=none -o StrictHostKeyChecking=yes -o UserKnownHostsFile=C:\Users\user\.ssh\known_hosts -o GlobalKnownHostsFile=/dev/null -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o ForwardAgent=no -o ExitOnForwardFailure=yes -o ServerAliveInterval=10 -o ServerAliveCountMax=3`; child processes use `CREATE_NO_WINDOW`.
- TLS verification always on: no `curl -k`, no `verify=False`, no disabled hostname check. Server SAN `IP:127.0.0.1`; migration bundle is old CA v2 (`ebbb4bb6…`) first, then new issuing CA. Never generate a new CA on restart; old trust remains accepted until a separately authorized retirement.
- Docker access stays host-scoped ADMIN opt-in: no `NOPASSWD: ALL`, socket permission change, prune/removal or broad sudo grant. `telemetry-only` agents intentionally omit Docker inventory; `INVENTORY_NOT_FOUND` is expected until opt-in.
- Live endpoints `53075/53076/53077/28443`. Isolated endpoints `54075/54076/54077/29443/59080`; isolated DB at `C:\ProgramData\NimbusOps\always-on\rehearsal\runtime\demo-copy.sqlite3`; live DB read-only source `C:\Users\user\AppData\Local\Temp\opencode\nimbusops-ubuntu-p0-0xk_lcve\demo.sqlite3`.
- State root `C:\ProgramData\NimbusOps\always-on\` (`state\`, `logs\`, `pki\`, `backups\`, `config\`, `rehearsal\`). Root ceremony dir `%USERPROFILE%\.nimbusops-pki-root\` with operator-only ACL, outside Git and runtime.
- Lifetimes: root `3650` days, issuing CA `1095` days, server leaf `90` days. Renew at `≤30` days; alert at `≤14` and `≤7` days. Drift warn `>5 s`, block `>60 s` or backwards jump or unsynchronized. Health interval `30 s`; restart backoff `5→10→20→…→300 s`; crash-loop after `5` restarts in `10` minutes. Watchdog repetition `1` minute. Backup retention `7` daily + `4` weekly.
- Backup encryption: AESGCM + PBKDF2-HMAC-SHA256, DPAPI via native `crypt32.dll` under operator account; distinct 32-byte recovery key only at `%USERPROFILE%\.nimbusops-pki-root\recovery\backup-recovery.key`, never in an archive, ProgramData state, Git or logs; operator copies it off-machine out of band.
- W32Time peers `time.windows.com` and fallback `pool.ntp.org`; drift gate stays fail-closed until sync is proven.
- Azure read-only throughout; deliverable is a migration document only. No push or merge. Record exact SHA and evidence under `C:\Users\user\AppData\Local\Temp\opencode\always-on\`.
- Verdict rule: `ALWAYS_ON_ACCEPTANCE_PASSED` only with all 13 tests and the six mandatory categories (reboot, certificate lifecycle, network interruption, TLS verification, telemetry, recovery) backed by real evidence; otherwise `PARTIALLY_HARDENED` or `BLOCKED`. Local demo scope only; Azure excluded.

## Review Focus

- Unsynchronized or backwards-jumping clock must block PKI activation, not be bypassed → `test_unsynchronized_blocks`, `test_backwards_jump_blocks`, `test_drift_block_prevents_activation` (Tasks 4, 5).
- A duplicate or unowned SSH forward must never be killed or duplicated by PID alone → `test_duplicate_never_stopped`, `test_ownership_flags_reused_from_tunnels_ps1` (Task 7).
- Rehearsal and backup drills must leave the live DB byte-identical → `test_create_env_copies_db_without_touching_live`, `test_backup_does_not_modify_source` (Tasks 2, 8).
- Failed TLS verification must roll back the previous cert and log `ROLLBACK` without key material → `test_rollback_on_failed_verification` (Task 5).
- Occupied or foreign ports/listeners must fail closed instead of being adopted → `test_foreign_listener_rejected`, `test_supervisor_refuses_unowned_listener` (Tasks 2, 6).

Each test snippet below assumes its own `tests/test_<module>.py` defines the small local fixtures/helpers named in that task (for example `make_live_db`, `fake_runner`, `ok_state`). No shared fixture file and no network call is required for those unit tests.

---

## Task 1: Harness config and safe file helpers

**Files:**
- Create: `scripts/p0/always_on/config.template.json`
- Create: `scripts/p0/always_on/common.py`
- Test: `scripts/p0/always_on/tests/test_common.py`

**Interfaces:**
- Consumes: approved spec paths and thresholds in Global Constraints.
- Produces: `ROOT: Path`, `REPO: Path`, `state_path(name: str) -> Path`, `log_path(name: str) -> Path`, `atomic_write_json(path: Path, payload: dict) -> None`, `append_event(path: Path, event: dict) -> None`, `utc_now() -> datetime`, `run(argv: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]`, `sha256_file(path: Path) -> str`, `load_config(path: Path) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
def test_atomic_write_json_is_all_or_nothing(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    atomic_write_json(target, {"a": 1})
    assert json.loads(target.read_text()) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))
    monkeypatch.setattr(common.os, "replace", lambda *_: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError, match="boom"):
        atomic_write_json(target, {"a": 2})
    assert json.loads(target.read_text()) == {"a": 1}

def test_append_event_is_jsonl_without_newline_injection(tmp_path):
    path = tmp_path / "events.jsonl"
    append_event(path, {"action": "RENEW\nBAD", "fingerprint": "aa"})
    record = json.loads(path.read_text().splitlines()[0])
    assert "\n" not in record["action"] and record["fingerprint"] == "aa"

def test_config_template_has_no_secret_keys():
    cfg = json.loads((REPO / "scripts/p0/always_on/config.template.json").read_text())
    flat = json.dumps(cfg).lower()
    assert all(word not in flat for word in ("token", "password", "pepper", "private_key"))
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_common.py`

- [ ] **Step 3: Implement** `common.py` with the exact signatures above. Use `os.replace` from a same-directory `*.tmp` file, `json.dumps(..., ensure_ascii=True)`, newline-escaped JSONL append under an exclusive lock, `utc_now()` timezone-aware, `run()` with `CREATE_NO_WINDOW` on Windows. Write `config.template.json` containing only live/isolated ports, probe URLs, thresholds, script paths and profile references — no secrets.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — `git add scripts/p0/always_on/config.template.json scripts/p0/always_on/common.py scripts/p0/always_on/tests/test_common.py` then `git commit -m "feat(p0): add always-on harness config and atomic state helpers"`.

## Task 2: Isolated rehearsal environment

**Files:**
- Create: `scripts/p0/always_on/rehearsal.py`
- Test: `scripts/p0/always_on/tests/test_rehearsal.py`

**Interfaces:**
- Consumes: `sha256_file`, `atomic_write_json`, `ROOT` from Task 1.
- Produces: `@dataclass(frozen=True) class RehearsalEnv: root: Path; db_path: Path; config_path: Path; proxy_path: Path; ports: dict[str, int]; target: str`, `PORTS: dict[str, int] = {"backend": 54075, "frontend": 54076, "app": 54077, "proxy": 29443, "origin": 59080}`, `create_env(live_db: Path, dest: Path, ports: dict[str, int] | None = None) -> RehearsalEnv`, `RehearsalEnv.assert_ports_free() -> None`, `remove_env(env: RehearsalEnv) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def make_live_db(path):
    with sqlite3.connect(path) as db:
        db.execute("create table hosts (id text)")
        db.execute("insert into hosts values ('demo-host')")
    return path

def test_create_env_copies_db_without_touching_live(tmp_path):
    live = make_live_db(tmp_path / "live.sqlite3")
    before = sha256_file(live)
    env = create_env(live, tmp_path / "iso")
    assert sqlite3.connect(env.db_path).execute("select id from hosts").fetchone() == ("demo-host",)
    assert sha256_file(live) == before
    assert env.ports == PORTS and env.target == "127.0.0.1"

def test_foreign_listener_rejected(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", PORTS["proxy"]))
        with pytest.raises(RuntimeError, match="port.*occupied"):
            env.assert_ports_free()

def test_remove_env_requires_marker(tmp_path):
    env = create_env(make_live_db(tmp_path / "live.sqlite3"), tmp_path / "iso")
    (env.root / ".nimbusops-isolated").unlink()
    with pytest.raises(RuntimeError, match="marker"):
        remove_env(env)
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_rehearsal.py`

- [ ] **Step 3: Implement** `rehearsal.py`. Copy the DB with `sqlite3.connect(...).backup(...)`, never by file copy. Write a marker `.nimbusops-isolated` containing the absolute root path; `remove_env` refuses without an exact marker match and removes only that isolated root. Render `proxy_path` from the approved `proxy-v2.py` source with ports, release root and cert paths replaced; bind only `127.0.0.1`. `assert_ports_free()` probes all five isolated ports and raises on any live listener.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add isolated controller-side rehearsal environment`.

## Task 3: PKI ceremony, issuance and verification

**Files:**
- Create: `scripts/p0/always_on/pki.py`
- Test: `scripts/p0/always_on/tests/test_pki.py`

**Interfaces:**
- Consumes: `cryptography 50.0.1`, `utc_now` from Task 1.
- Produces: `@dataclass(frozen=True) class VerificationResult: ok: bool; reasons: tuple[str, ...]`, `ceremony(root_dir: Path, issuing_dir: Path) -> dict[str, str]`, `issue_server(issuing_dir: Path, out_dir: Path, valid_days: int = 90) -> dict[str, str]`, `build_bundle(old_ca: Path, issuing_ca: Path, out: Path) -> None`, `verify_chain(cert: Path, bundle: Path, san_ip: str = "127.0.0.1", now: datetime | None = None, key: Path | None = None) -> VerificationResult`, `days_remaining(cert: Path, now: datetime | None = None) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def material(tmp_path):
    root, pki = tmp_path / "root", tmp_path / "pki"
    ceremony(root, pki)
    issue_server(pki, tmp_path / "issued")
    old = make_self_signed_fixture(tmp_path / "old-ca.pem")  # local test helper, 365 days
    bundle = tmp_path / "bundle.pem"
    build_bundle(old, pki / "issuing.pem", bundle)
    return SimpleNamespace(root=root, pki=pki, cert=tmp_path / "issued" / "server.pem",
                           bundle=bundle, other=make_self_signed_fixture(tmp_path / "other-ca.pem"))

def test_chain_verifies_with_old_and_new_ca(material):
    assert verify_chain(material.cert, material.bundle).ok

def test_untrusted_ca_and_hostname_mismatch_rejected(tmp_path, material):
    untrusted = tmp_path / "untrusted.pem"
    untrusted.write_text(material.other.read_text())
    assert not verify_chain(material.cert, untrusted, san_ip="127.0.0.1").ok
    assert not verify_chain(material.cert, material.bundle, san_ip="127.0.0.2").ok

def test_bundle_contains_no_private_key(material):
    assert "PRIVATE KEY" not in material.bundle.read_text()

def test_root_key_stays_in_ceremony_dir(material):
    assert not (material.pki / "root.key").exists()
    assert (material.root / "root.key").exists()

def test_days_remaining_uses_utc(material):
    assert days_remaining(material.cert, now=utc_now()) in range(89, 91)
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_pki.py`

- [ ] **Step 3: Implement** `pki.py`. Root `3650` days, issuing `1095` days signed by root, server `90` days signed by issuing with CN/SAN `IP:127.0.0.1`. `ceremony` writes root material only under `root_dir` as `root.key`/`root.pem`; issuing material is `issuing.key`/`issuing.pem` under `issuing_dir`, server material is `server.key`/`server.pem` under `out_dir`. It returns public fingerprints and the root-key path, never key bytes. `build_bundle` concatenates old CA then issuing CA. `verify_chain` checks issuer chain, validity window at `now`, SAN, and key match when `key` is given; no TLS setting is ever relaxed.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add offline-root PKI ceremony and chain verification`.

## Task 4: Drift gate with W32Time semantics

**Files:**
- Create: `scripts/p0/always_on/drift.py`
- Test: `scripts/p0/always_on/tests/test_drift.py`

**Interfaces:**
- Consumes: `run`, `atomic_write_json`, `state_path`, `utc_now` from Task 1.
- Produces: `@dataclass(frozen=True) class DriftState: status: str; offset_s: float; source: str; threshold_s: float; blocked_operation: str`, `class DriftBlocked(RuntimeError)`, `w32time_status(runner=run) -> str`, `check_drift(runner=run, status: str | None = None, stripchart_text: str | None = None, guest_now: datetime | None = None, now: datetime | None = None) -> DriftState`, `assert_can_issue(state: DriftState, operation: str) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def runner_stub():
    return lambda argv, timeout=30: CompletedProcess(argv, 0, "", "")

def test_unsynchronized_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="UNSYNCHRONIZED", stripchart_text="")
    assert state.status == "BLOCKED" and state.threshold_s == 60

def test_offset_over_60_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00:01:30.000s")
    assert state.status == "BLOCKED" and state.offset_s > 60

def test_backwards_jump_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="-00:00:03.000s")
    assert state.status == "BLOCKED"

def test_guest_time_disagreement_blocks(runner_stub):
    state = check_drift(runner=runner_stub, status="SYNCHRONIZED", stripchart_text="+00.100s",
                        guest_now=utc_now() - timedelta(minutes=5))
    assert state.status == "BLOCKED"

def test_assert_can_issue_raises():
    with pytest.raises(DriftBlocked):
        assert_can_issue(DriftState("BLOCKED", 0.0, "w32tm", 60, "issue"), "issue")
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_drift.py`

- [ ] **Step 3: Implement** `drift.py`. `w32time_status` parses `w32tm /query /status`: exit nonzero, `Source: Local CMOS Clock`, or absent stratum means `UNSYNCHRONIZED`. Parse `w32tm /stripchart ... /dataonly` last sample as signed offset, accepting both `+00.100s` and `+00:01:30.000s` forms. Warn `>5 s`, block `>60 s`, any negative jump, or guest/controller disagreement `>60 s`. Persist `drift-state.json` with `source`, `offset_s`, `threshold_s`, `blocked_operation`, UTC timestamp. No bypass flag or "accept anyway" path.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add fail-closed clock drift gate`.

## Task 5: Certificate lifecycle with activation and rollback

**Files:**
- Create: `scripts/p0/always_on/cert_lifecycle.py`
- Test: `scripts/p0/always_on/tests/test_cert_lifecycle.py`

**Interfaces:**
- Consumes: `pki.verify_chain`, `pki.days_remaining`, `drift.assert_can_issue`, `common.append_event`, `common.state_path` from Tasks 3, 4.
- Produces: `inspect(now: datetime | None = None) -> dict`, `activate(candidate_dir: Path, drift_state: DriftState, reload_fn=..., verify_fn=...) -> dict`, `renew(issuing_dir: Path, drift_state: DriftState, reload_fn=..., verify_fn=...) -> dict`, `rollback(previous_dir: Path, reload_fn=..., verify_fn=...) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def pki_case(tmp_path, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "state_path", lambda name: tmp_path / name)
    monkeypatch.setattr(cert_lifecycle, "atomic_write_json", lambda *a, **k: None)
    events = []
    state_log = tmp_path / "cert-events.jsonl"
    ok_state = DriftState("OK", 0.1, "w32tm", 60, "")
    return SimpleNamespace(tmp=tmp_path, events=events, state_log=state_log,
                           candidate=tmp_path / "candidate", previous=tmp_path / "previous",
                           issuing=tmp_path / "issuing", ok_state=ok_state,
                           reload_fn=lambda: events.append("reload"))

def test_renew_when_30_days(pki_case, monkeypatch):
    monkeypatch.setattr(cert_lifecycle, "days_remaining", lambda *_: 29)
    result = renew(pki_case.issuing, pki_case.ok_state,
                   reload_fn=pki_case.reload_fn, verify_fn=lambda: True)
    assert result["action"] == "RENEW" and pki_case.events == ["reload"]

def test_rollback_on_failed_verification(pki_case):
    result = activate(pki_case.candidate, pki_case.ok_state,
                      reload_fn=pki_case.reload_fn, verify_fn=lambda: False)
    assert result["action"] == "ROLLBACK" and pki_case.events == ["reload", "reload"]
    assert json.loads(pki_case.state_log.read_text().splitlines()[-1])["action"] == "ROLLBACK"

def test_drift_block_prevents_activation(pki_case):
    with pytest.raises(DriftBlocked):
        activate(pki_case.candidate, DriftState("BLOCKED", 90, "w32tm", 60, "issue"),
                 reload_fn=lambda: pytest.fail("reload must not run"), verify_fn=lambda: True)

def test_events_contain_no_key_material(pki_case):
    assert "PRIVATE KEY" not in pki_case.state_log.read_text()
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_cert_lifecycle.py`

- [ ] **Step 3: Implement** `cert_lifecycle.py`. Inspect issuing CA and server cert; `≤30` days triggers renewal, `≤14`/`≤7` append alert events. Verify issuer chain, validity, SAN and key match before activation; call `assert_can_issue`. Stage candidate under `pki\staging\`, swap via `os.replace` into `pki\issued\server\`, keep previous in `pki\previous\`. `reload_fn` restarts the proxy through the supervisor (brief gap accepted); `verify_fn` performs TLS-verified guest-side health probe. On any failure restore previous and reload again. Append JSONL to `state\cert-events.jsonl` with UTC timestamp, action, before/after fingerprints and result; never key bytes.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add certificate lifecycle with rollback`.

## Task 6: Supervisor with restart, backoff and crash-loop escalation

**Files:**
- Create: `scripts/p0/always_on/supervise.py`
- Test: `scripts/p0/always_on/tests/test_supervise.py`

**Interfaces:**
- Consumes: `run`, `state_path`, `log_path`, `load_config`, `utc_now`, `atomic_write_json` from Task 1.
- Produces: `@dataclass(frozen=True) class Component: name: str; probe: str; start: tuple[str, ...]; stop: tuple[str, ...]; port: int | None`, `class Supervisor`, `Supervisor.__init__(self, config: dict, state_file: Path | None = None, runner=run)`, `Supervisor.tick(now: datetime | None = None) -> list[dict]`, `Supervisor.status() -> dict`, `Supervisor.run_forever(interval_s: int = 30) -> None`, `backoff_delay(failures: int) -> float`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def supervisor_case():
    config = {"components": [{"name": "backend", "probe": "GET http://127.0.0.1:54075/api/v1/health",
                              "start": ("python", "-m", "uvicorn", "backend.app.main:app"),
                              "stop": ("python", "-c", "graceful"), "port": 54075}]}
    t0 = datetime(2026, 11, 28, tzinfo=timezone.utc)
    failed = lambda *a, **k: CompletedProcess(a, 1, "", "probe failed")
    return SimpleNamespace(config=config, t0=t0, fake_runner=failed,
                           foreign=CompletedProcess([], 0, "foreign listener", ""))

def test_backoff_sequence_and_cap():
    assert [backoff_delay(n) for n in range(5)] == [5, 10, 20, 40, 80]
    assert backoff_delay(20) == 300

def test_crash_loop_escalates(supervisor_case):
    sup = Supervisor(supervisor_case.config, runner=supervisor_case.fake_runner)
    actions = [sup.tick(now=supervisor_case.t0 + timedelta(seconds=i)) for i in range(6)]
    assert actions[-1][0]["action"] == "ESCALATE"
    assert sum(a[0]["action"] == "RESTART" for a in actions) == 5

def test_supervisor_refuses_unowned_listener(supervisor_case):
    runner = lambda *a, **k: supervisor_case.foreign
    sup = Supervisor(supervisor_case.config, runner=runner)
    assert any(a["action"] == "ALERT" for a in sup.tick())

def test_status_never_mutates_db(supervisor_case):
    cfg = dict(supervisor_case.config)
    assert Supervisor(cfg).status()["mode"] == "read-only"
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_supervise.py`

- [ ] **Step 3: Implement** `supervise.py`. Seven components: backend, worker, frontend, proxy, tunnel, agent, telemetry. Probes are read-only: HTTP GET for health, process identity from config argv/cwd, SQLite `mode=ro` for `hosts.last_seen_at`/`last_telemetry_at`, and read-only SSH `systemctl is-active` for the agent. Restart uses exact configured argv/cwd with `CREATE_NO_WINDOW`; stop is graceful first. The injected `runner` is used for probes and process control in tests; production uses `common.run`. `status()` returns `{"mode": "read-only", "components": {...}, ...}`. No write API, queue injection or product status change. Health interval `30 s`, backoff exponential `5→300 s`, crash-loop `5` restarts in `10 min` then alert only. Per-component rotating logs and `state\supervisor-state.json`.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add component supervisor with backoff and escalation`.

## Task 7: Tunnel watchdog

**Files:**
- Create: `scripts/p0/always_on/tunnel_watchdog.py`
- Test: `scripts/p0/always_on/tests/test_tunnel_watchdog.py`

**Interfaces:**
- Consumes: `scripts/p0/tunnels.ps1` ownership logic, `run`, `state_path`, `utc_now` from Task 1.
- Produces: `@dataclass(frozen=True) class TunnelState: name: str; label: str; failures: int; next_delay_s: float; last_success: datetime | None`, `probe_status(tunnels_script: Path, runner=run) -> dict[str, str]`, `backoff_delay(failures: int) -> float`, `reconcile(state_path: Path | str, status: dict[str, str], now: datetime | None = None, start_fn=..., stop_fn=..., prior: list[TunnelState] | None = None) -> list[dict]`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def watchdog_case(tmp_path):
    fail = lambda *a, **k: pytest.fail("unexpected process action")
    t0 = datetime(2026, 11, 28, tzinfo=timezone.utc)
    return SimpleNamespace(state=tmp_path / "tunnel-state.json", fail=fail, t0=t0,
                           script=Path("scripts/p0/tunnels.ps1"),
                           started=[])

def test_parse_tunnel_labels(watchdog_case):
    runner = lambda *a, **k: CompletedProcess(a, 0,
        "reverse-28443=HEALTHY matched_pids=123\nlocal-53077=NOT_RUNNING\n", "")
    assert probe_status(watchdog_case.script, runner=runner) == {
        "reverse-28443": "HEALTHY", "local-53077": "NOT_RUNNING"}

def test_duplicate_never_stopped(watchdog_case):
    actions = reconcile(watchdog_case.state, {"local-53077": "UNHEALTHY_OR_DUPLICATE"},
                        start_fn=watchdog_case.fail, stop_fn=watchdog_case.fail)
    assert actions and all(a["action"] == "ALERT" for a in actions)

def test_not_running_uses_backoff_then_start(watchdog_case):
    actions = reconcile(watchdog_case.state, {"local-53077": "NOT_RUNNING"}, now=watchdog_case.t0,
                        start_fn=lambda name: watchdog_case.started.append(name),
                        stop_fn=watchdog_case.fail)
    assert actions[0]["delay_s"] >= 5 and any(a["action"] == "START" for a in actions)

def test_two_healthy_probes_reset_backoff(watchdog_case):
    s = TunnelState("local-53077", "HEALTHY", 4, 80, None)
    assert reconcile(watchdog_case.state, {"local-53077": "HEALTHY"},
                     start_fn=watchdog_case.fail, stop_fn=watchdog_case.fail,
                     prior=[s, s])[0]["failures"] == 0

def test_ownership_flags_reused_from_tunnels_ps1(watchdog_case):
    text = watchdog_case.script.read_text()
    for flag in ("StrictHostKeyChecking=yes", "UserKnownHostsFile=", "ExitOnForwardFailure=yes", "CreationDate"):
        assert flag in text
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_tunnel_watchdog.py`

- [ ] **Step 3: Implement** `tunnel_watchdog.py`. Parse exact `HEALTHY`, `UNHEALTHY_OR_DUPLICATE`, `NOT_RUNNING` labels from `tunnels.ps1 -Action status`. Start only via `tunnels.ps1 -Action start`; never call `stop` on a duplicate/unowned process; stale sessions are identified by ownership and endpoint, not age. Heartbeat is a bounded `15 s` read-only SSH probe (`ConnectTimeout=8`) using the strict argv from Global Constraints. Backoff `5→300 s`, reset after two consecutive healthy probes. Persist `state\tunnel-state.json` with desired endpoints, last success, failure count and actions taken.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add tunnel watchdog with ownership-safe reconnect`.

## Task 8: Encrypted backup and restore

**Files:**
- Create: `scripts/p0/always_on/backup.py`
- Test: `scripts/p0/always_on/tests/test_backup.py`

**Interfaces:**
- Consumes: `sqlite3` online backup API, native `crypt32.dll`, `cryptography` AESGCM/PBKDF2HMAC, `utc_now` from Task 1.
- Produces: `backup_recovery_key_path(root_dir: Path) -> Path`, `dpapi_wrap(data: bytes, entropy: bytes) -> bytes`, `dpapi_unwrap(wrapped: bytes, entropy: bytes) -> bytes`, `create_archive(db_path: Path, dest: Path, root_dir: Path, now: datetime | None = None, entropy: bytes | None = None) -> Path`, `restore_archive(archive: Path, dest: Path, root_dir: Path, entropy: bytes | None = None) -> dict`, `prune(dest: Path, now: datetime | None = None, daily: int = 7, weekly: int = 4) -> list[Path]`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def backup_case(tmp_path, monkeypatch):
    # DPAPI is Windows-only; unit tests use a reversible local stub.
    monkeypatch.setattr(backup, "dpapi_wrap", lambda data, entropy: b"WRAP" + data)
    monkeypatch.setattr(backup, "dpapi_unwrap", lambda data, entropy: data[4:])
    db = tmp_path / "demo.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("create table hosts (id text)")
        conn.execute("insert into hosts values ('demo-host')")
    root = tmp_path / "pki-root"
    wrong = tmp_path / "wrong-root"
    backups = tmp_path / "backups"
    fixed_now = datetime(2026, 11, 28, tzinfo=timezone.utc)
    archive = create_archive(db, backups, root, now=fixed_now)
    return SimpleNamespace(db=db, root=root, wrong=wrong, backups=backups,
                           archive=archive, now=fixed_now, out=tmp_path / "restore")

def test_roundtrip_and_integrity(backup_case):
    out = restore_archive(backup_case.archive, backup_case.out, backup_case.root)
    assert out["integrity"] == "ok" and out["host_count"] == 1

def test_wrong_recovery_key_fails(backup_case):
    with pytest.raises(ValueError, match="recovery key"):
        restore_archive(backup_case.archive, backup_case.out, backup_case.wrong)

def test_no_secret_in_archive_or_state(backup_case):
    data = backup_case.archive.read_bytes()
    assert b"PRIVATE KEY" not in data and b"NIMBUSOPS_TOKEN_PEPPER" not in data

def test_backup_does_not_modify_source(backup_case):
    before = sha256_file(backup_case.db)
    create_archive(backup_case.db, backup_case.backups, backup_case.root, now=backup_case.now)
    assert sha256_file(backup_case.db) == before

def test_prune_keeps_7_daily_4_weekly(backup_case):
    for day in range(15):
        create_archive(backup_case.db, backup_case.backups, backup_case.root,
                       now=backup_case.now - timedelta(days=day))
    removed = prune(backup_case.backups, now=backup_case.now)
    assert len(list(backup_case.backups.glob("*.nimbusops.enc"))) == 7 + 4
    assert len(removed) == 15 - (7 + 4)
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_backup.py`

- [ ] **Step 3: Implement** `backup.py`. Snapshot with `src.backup(dst)` only. Generate a random data key, encrypt archive payload with AESGCM, wrap data key with `CryptProtectData` (`CRYPTPROTECT_UI_FORBIDDEN`) plus entropy derived from the recovery key, and unwrap with `CryptUnprotectData`; call the module-level `dpapi_wrap`/`dpapi_unwrap` names (not imported aliases) so unit tests can stub the Windows-only call. Recovery key is created once, `0600`-equivalent ACL, only under `root_dir\recovery\`; no archive ever contains it. `restore_archive` verifies the recovery-key-derived entropy before unwrapping and raises `ValueError("recovery key ...")` on mismatch or absence. Restore decrypts into a fresh isolated directory, runs `PRAGMA integrity_check`, compares host/inventory counts, and never replaces live data. Archives use suffix `.nimbusops.enc`. `prune` removes only archives created by this module, retaining `7` daily + `4` weekly, and returns the removed paths.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add encrypted backup and isolated restore drill`.

## Task 9: Aggregate status CLI

**Files:**
- Create: `scripts/p0/always_on/status.py`
- Test: `scripts/p0/always_on/tests/test_status.py`

**Interfaces:**
- Consumes: `Supervisor.status()`, `probe_status()`, `inspect()`, `check_drift()` from Tasks 4–7.
- Produces: `collect(config_path: Path, db_path: Path, tunnels_script: Path) -> dict`, `main(argv: list[str] | None = None) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def status_case(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"components": ["backend", "worker", "frontend", "proxy",
                                              "tunnel", "agent", "telemetry"]}))
    return SimpleNamespace(cfg=cfg, db=tmp_path / "demo.sqlite3",
                           script=Path("scripts/p0/tunnels.ps1"))

def test_collect_seven_components(status_case):
    report = collect(status_case.cfg, status_case.db, status_case.script)
    assert set(report["components"]) == {"backend", "worker", "frontend", "proxy",
                                         "tunnel", "agent", "telemetry"}

def test_exit_codes(status_case, monkeypatch):
    monkeypatch.setattr(status, "collect", lambda *a, **k: {"ok": True, "components": {}})
    assert main(["--config", str(status_case.cfg)]) == 0
    monkeypatch.setattr(status, "collect", lambda *a, **k: {"ok": False, "components": {}})
    assert main(["--config", str(status_case.cfg)]) == 2

def test_no_secret_values_in_output(status_case):
    assert "PRIVATE KEY" not in json.dumps(collect(status_case.cfg, status_case.db, status_case.script))
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_status.py`

- [ ] **Step 3: Implement** `status.py`. Merge supervisor, tunnel, cert and drift state into one JSON report; exit `0` all healthy, `1` warning, `2` unhealthy/blocked. Support `--config`, `--json`, `--env <isolated-root>`. No secret material in output.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add always-on status CLI`.

## Task 10: Task Scheduler installer

**Files:**
- Create: `scripts/p0/always_on/install_task.ps1`
- Test: `scripts/p0/always_on/tests/test_install_task.ps1`

**Interfaces:**
- Consumes: resolved paths of `supervise.py` and `tunnel_watchdog.py`, operator account from `$env:USERDOMAIN\$env:USERNAME`.
- Produces: tasks `NimbusOpsAlwaysOnSupervisor` (At startup, persistent `--loop`) and `NimbusOpsAlwaysOnWatchdog` (`-Once` + `1-minute` repetition, one-shot `--tick`), both `S4U`, `Highest`, `MultipleInstances IgnoreNew`, `ExecutionTimeLimit 5 minutes`.

- [ ] **Step 1: Write the failing test**

```powershell
function Assert($condition, $message) { if (-not $condition) { throw $message } }
$tokens=$null; $errors=$null
[void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot '..\install_task.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
$text = Get-Content (Join-Path $PSScriptRoot '..\install_task.ps1') -Raw
Assert ($text -match 'AtStartup') 'Startup trigger missing'
Assert ($text -match 'RepetitionInterval.*1') 'One-minute watchdog repetition missing'
Assert ($text -match 'S4U') 'Run whether logged on or not requires S4U, not a stored password'
Assert ($text -match '-Apply') 'Applying must be explicit'
Assert ($text -notmatch 'DavidLab-Monitoring-Tunnel') 'Unrelated scheduled task must not be touched'
```

- [ ] **Step 2: Run test, confirm FAIL** — `powershell -NoProfile -File scripts/p0/always_on/tests/test_install_task.ps1`

- [ ] **Step 3: Implement** `install_task.ps1`. Dry-run prints the planned definitions; `-Apply` registers both tasks idempotently via `Register-ScheduledTask`. If S4U principal creation fails, stop and report — never fall back to storing a password. Do not modify `DavidLab-Monitoring-Tunnel`.

- [ ] **Step 4: Run test, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add gated Task Scheduler installer`.

## Task 11: W32Time configuration script

**Files:**
- Create: `scripts/p0/always_on/configure_time.ps1`
- Test: `scripts/p0/always_on/tests/test_configure_time.ps1`

**Interfaces:**
- Consumes: accepted peers `time.windows.com`, `pool.ntp.org`.
- Produces: dry-run default; `-Apply` sets `/manualpeerlist:"time.windows.com pool.ntp.org" /syncfromflags:manual /reliable:no /update`, starts `W32Time`, runs `w32tm /resync`, prints `w32tm /query /status`. Drift gate remains fail-closed until sync is confirmed.

- [ ] **Step 1: Write the failing test**

```powershell
function Assert($condition, $message) { if (-not $condition) { throw $message } }
$text = Get-Content (Join-Path $PSScriptRoot '..\configure_time.ps1') -Raw
Assert ($text -match 'time\.windows\.com') 'Primary NTP peer missing'
Assert ($text -match 'pool\.ntp\.org') 'Fallback NTP peer missing'
Assert ($text -match '-Apply') 'Service change must be explicit'
Assert ($text -notmatch 'w32tm\s+/config.*/syncfromflags:domhier') 'Do not silently use domain hierarchy'
```

- [ ] **Step 2: Run test, confirm FAIL** — `powershell -NoProfile -File scripts/p0/always_on/tests/test_configure_time.ps1`

- [ ] **Step 3: Implement** `configure_time.ps1` with the exact commands in Interfaces. No `net stop w32time`, no registry bypass, no guest NTP change.

- [ ] **Step 4: Run test, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add approved W32Time configuration script`.

## Task 12: Acceptance harness and verdict

**Files:**
- Create: `scripts/p0/always_on/acceptance.py`
- Test: `scripts/p0/always_on/tests/test_acceptance.py`

**Interfaces:**
- Consumes: `collect`, `check_drift`, `create_archive`, `restore_archive`, `verdict` logic below.
- Produces: `record_evidence(test_id: int, result: str, artifacts: list[Path], out_dir: Path) -> Path`, `verdict(results: dict[int, str], categories: dict[str, bool]) -> str`, `run_checks(config_path: Path, out_dir: Path, gates: set[str]) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.fixture
def verdict_case():
    results = {n: "PASS" for n in range(1, 14)}
    cats = {k: True for k in ("reboot", "cert_lifecycle", "network", "tls", "telemetry", "recovery")}
    return SimpleNamespace(results=results, cats=cats, cfg=Path("scripts/p0/always_on/config.template.json"))

def test_full_verdict(verdict_case):
    assert verdict(verdict_case.results, verdict_case.cats) == "ALWAYS_ON_ACCEPTANCE_PASSED"

def test_partial_verdict(verdict_case):
    cats = dict(verdict_case.cats, reboot=False)
    assert verdict(verdict_case.results, cats) == "PARTIALLY_HARDENED"

def test_blocked_verdict():
    assert verdict({1: "FAIL"}, {}) == "BLOCKED"

def test_evidence_has_sha_and_utc(tmp_path):
    path = record_evidence(2, "PASS", [], tmp_path)
    row = json.loads(path.read_text().splitlines()[-1])
    assert row["test_id"] == 2 and len(row["sha256"]) == 64 and row["utc"].endswith("Z")

def test_gated_check_does_not_run_without_authorization(verdict_case, tmp_path):
    out = run_checks(verdict_case.cfg, tmp_path, gates=set())
    assert out[8]["result"] == "SKIPPED_GATED"
```

- [ ] **Step 2: Run tests, confirm FAIL** — `python -m pytest -q scripts/p0/always_on/tests/test_acceptance.py`

- [ ] **Step 3: Implement** `acceptance.py`. The 13 checks and pass criteria are copied verbatim from spec §9. Evidence JSONL under `C:\Users\user\AppData\Local\Temp\opencode\always-on\` with `test_id`, `result`, `sha256`, `utc`, `artifacts`; `sha256` is computed over the canonical JSON of the same record with the `sha256` field omitted. Checks `3,4,5,6,9,10,13` use the isolated env; `7` (network interruption) and `8` (reboot) require explicit gates for any live execution, otherwise they are recorded as `ISOLATED_SEAM`/`SKIPPED_GATED`; `1,2,11,12` require live evidence. No result may be synthesized from a mock — seam tests are labeled `ISOLATED_SEAM` and cannot satisfy `ALWAYS_ON_ACCEPTANCE_PASSED`.

- [ ] **Step 4: Run tests, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit paths only, message `feat(p0): add acceptance evidence recorder and verdict logic`.

## Task 13: Azure migration plan document

**Files:**
- Create: `docs/design/NIMBUSOPS-AZURE-TRUST-MIGRATION-PLAN.md`

**Interfaces:**
- Consumes: Azure facts in spec §1.3, §1.8 and §8.
- Produces: documentation only with sections: current state, per-host issuing CA proposal, trust-bundle distribution order, cutover window, rollback criteria, verification commands with certificate verification enabled, and explicit `[GATE]` for any Azure action.

- [ ] **Step 1: Write the failing check** — `python -c "from pathlib import Path; t=Path('docs/design/NIMBUSOPS-AZURE-TRUST-MIGRATION-PLAN.md').read_text().lower(); assert all(s in t for s in ('current state','per-host','cutover','rollback','[gate]'))"`

- [ ] **Step 2: Run check, confirm FAIL** — same command.

- [ ] **Step 3: Write the document** from the approved spec. No Azure connection, no trust or service change. State explicitly that Azure is excluded from the local verdict.

- [ ] **Step 4: Run check, confirm PASS** — same command.

- [ ] **Step 5: Commit** — explicit path only, message `docs(p0): add Azure trust migration plan`.

## Task 14: Gated rollout and real acceptance evidence

**Files:**
- Create evidence under `C:\Users\user\AppData\Local\Temp\opencode\always-on\` (not in Git).
- No runtime/product change beyond the previously approved gates.

**Interfaces:**
- Consumes: all modules from Tasks 1–12 and the approved spec.
- Produces: 13 real evidence records, exact Git SHA, and one final verdict.

- [ ] **Step 1: Read-only diagnosis before any PKI action** — run `python scripts/p0/always_on/status.py --json` and a read-only SSH telemetry/tunnel probe; record that telemetry stopped before CA expiry and whether a separate tunnel fault exists. If unresolved, stop and report; do not attribute telemetry loss to the expired CA without evidence.

- [ ] **Step 2: Build isolated env and run isolated tests** — `python scripts/p0/always_on/rehearsal.py --create`, then `python scripts/p0/always_on/acceptance.py --check 3,4,5,6,9,13 --env <isolated-root>`. Verify live DB SHA unchanged.

- [ ] **Step 3: Execute gated system changes one at a time** — `[GATE]` root ceremony, `[GATE]` issuing CA/trust activation, `[GATE]` `configure_time.ps1 -Apply`, `[GATE]` `install_task.ps1 -Apply`, `[GATE]` controlled proxy restart and network-interruption test, `[GATE]` guest agent stop (otherwise observe natural failure), `[GATE]` VM reboot. Stop on any refusal; do not substitute a mock.

- [ ] **Step 4: Run live tests** — `python scripts/p0/always_on/acceptance.py --check 1,2,7,10,11,12 --gates <granted-ids>`; `7` and `10` run live only with their gates, otherwise they remain isolated-seam evidence; then `8` after authorized reboot. Require real PIDs, listeners `53075/53076/53077/28443`, guest `curl --fail --cacert <bundle>` HTTP 200, fresh `last_seen_at`/`last_telemetry_at`, and browser UI with no TLS/auth console errors.

- [ ] **Step 5: Record verdict** — `python scripts/p0/always_on/acceptance.py --verdict`, record exact SHA with `git rev-parse HEAD`, and report one of `ALWAYS_ON_ACCEPTANCE_PASSED`, `PARTIALLY_HARDENED`, `BLOCKED` with explicit gaps. No commit is implied by this task; commit only coherent tested documentation after review.

---

## Deliberate omissions

- skipped: agent X.509 issuance; add only if product TLS changes and non-duplicating delivery are authorized.
- skipped: zero-gap proxy handoff; add only if a brief controlled listener gap is unacceptable.
- skipped: air-gapped root hardware; add only if a second machine or token is supplied.

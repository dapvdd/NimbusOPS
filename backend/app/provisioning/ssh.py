"""Fixed read-only SSH preflight. Never accept connection details from HTTP.

Policy and key files must be managed by the service operator, outside the web
root. Passwords, private key contents and remote output are never logged.
"""

import hashlib
import ipaddress
import json
import re
import shlex
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

# Windows opens a console for every ssh.exe child; hide the transient flash.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def validate_privileged_runner(value: str) -> str:
    """Accept only a root-owned absolute target-side runner path."""
    if value and (
        not re.fullmatch(r"/[a-zA-Z0-9_-][a-zA-Z0-9_./-]*", value)
        or ".." in value.split("/")
    ):
        raise ValueError("INVALID_PRIVILEGED_RUNNER")
    return value


def validate_target_ca_bundle(value: str | None) -> str | None:
    """Validate the one simple absolute CA path grammar used by the product."""
    if value is None:
        return None
    parts = value.split("/")
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"/[a-zA-Z0-9_./-]+", value)
        or ".." in parts
        or "." in parts
        or "//" in value
    ):
        raise ValueError("invalid absolute target CA bundle path")
    return value


def validate_app_access_url(value: str) -> str:
    """Validate an operator-supplied browser URL without accepting credentials."""
    if not isinstance(value, str):
        raise ValueError("invalid application access URL")
    if not value:
        return ""
    parts = urlsplit(value)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or not re.fullmatch(r"[A-Za-z0-9._-]+", parts.hostname)
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "\\" in value
        or any(part == ".." for part in parts.path.split("/"))
    ):
        raise ValueError("invalid application access URL")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("invalid application access URL") from None
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("invalid application access URL")
    return value


@dataclass(frozen=True)
class Target:
    id: str
    address: str
    username: str
    hostname: str
    identity_file: str
    known_hosts: str
    machine_id: str
    port: int = 22
    ca_bundle: str | None = None
    instance: str = ""
    privileged_runner: str = ""
    agent_mode: str = "telemetry-only"
    app_access_url: str = ""

    def __post_init__(self) -> None:
        validate_target_ca_bundle(self.ca_bundle)
        validate_privileged_runner(self.privileged_runner)
        ipaddress.ip_address(self.address)  # No DNS rebinding or option injection.
        for value in (self.id, self.username, self.hostname):
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,252}", value):
                raise ValueError("invalid target policy")
        if not re.fullmatch(r"[a-f0-9]{32}", self.machine_id):
            raise ValueError("explicit machine binding required")
        if not 1 <= self.port <= 65535:
            raise ValueError("invalid SSH port")
        if self.instance and not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", self.instance):
            raise ValueError("invalid installation instance")
        if self.agent_mode not in ("telemetry-only", "executor"):
            raise ValueError("invalid agent mode")
        validate_app_access_url(self.app_access_url)
        for value in (self.identity_file, self.known_hosts):
            absolute = value.startswith("/") or re.fullmatch(
                r"[A-Za-z]:[\\/][^\r\n\x00]+", value
            )
            if not absolute or any(c in value for c in "\r\n\x00"):
                raise ValueError("absolute server-side credential references required")


def load_targets(path: Path) -> dict[str, Target]:
    """Load explicit machine authorization; absent policy disables setup."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    targets = {key: Target(id=key, **value) for key, value in data.items()}
    for attr in ("machine_id", "address", "hostname"):
        values = [getattr(target, attr) for target in targets.values()]
        if len(values) != len(set(values)):
            raise ValueError("duplicate target identity")
    return targets


def ssh_argv(target: Target) -> list[str]:
    """Ignore user SSH config/agent and require pre-provisioned trust."""
    return [
        "ssh",
        "-F",
        "none",
        "-T",
        "-p",
        str(target.port),
        "-i",
        target.identity_file,
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "IdentityAgent=none",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={target.known_hosts}",
        "-o",
        "GlobalKnownHostsFile=/dev/null",
        "-o",
        "PasswordAuthentication=no",
        "-o",
        "KbdInteractiveAuthentication=no",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=10",
        "-o",
        "ServerAliveCountMax=2",
        f"{target.username}@{target.address}",
    ]


def privileged_argv(args: list[str], runner: str = "") -> list[str]:
    """Target-owned narrow root runner; the default remains explicit `sudo -n`.

    A rehearsal runner is root-owned on the target and validates every
    argument. It never changes what the product installs or how it enrolls.
    """
    if not runner:
        return ["sudo", "-n", *args]
    return ["sudo", "-n", validate_privileged_runner(runner), *args]


PREFLIGHT = """set -eu
. /etc/os-release
printf '%s\\n' "$ID" "$VERSION_ID" "$(uname -m)" "$(hostname)" "$(cat /etc/machine-id)"
if {sudo} test -e {state}/agent.json; then
  printf 'existing\\n'
else
  {sudo} test ! -e {state}/agent.json
  {sudo} test ! -e {unit}
  printf 'clean\\n'
fi
"""


def preflight_script(target: Target) -> str:
    suffix = f"-{target.instance}" if target.instance else ""
    return PREFLIGHT.format(
        sudo=shlex.join(privileged_argv([], target.privileged_runner)),
        state=f"/var/lib/nimbusops-agent{suffix}",
        unit=f"/etc/systemd/system/nimbusops-agent{suffix}.service",
    )


def parse_preflight(target: Target, output: str) -> dict[str, str]:
    """Fail closed for existing identity, OS mismatch or changed machine."""
    lines = output.strip().splitlines()
    supported = {
        ("ubuntu", "24.04"): "Ubuntu 24.04",
        ("debian", "12"): "Debian 12",
        ("debian", "13"): "Debian 13",
    }
    expected_tail = ["x86_64", target.hostname, target.machine_id, "clean"]
    label = supported.get((lines[0], lines[1])) if len(lines) == 6 else None
    if label is None or lines[2:] != expected_tail:
        raise ValueError("PREFLIGHT_IDENTITY_OR_COMPATIBILITY_REJECTED")
    return {
        "hostname": target.hostname,
        "os": label,
        "architecture": "amd64",
        "machine_id": target.machine_id,
        "identity": "absent",
    }


def preflight(target: Target) -> dict[str, str]:
    """Read target facts with fixed script; discard raw diagnostics."""
    try:
        result = subprocess.run(
            ssh_argv(target) + ["bash -s"],
            # Preserve LF on Windows: Bash reads the exact script from stdin.
            input=preflight_script(target).encode("utf-8"),
            capture_output=True,
            timeout=30,
            check=False,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("SSH_PREFLIGHT_UNAVAILABLE") from None
    if result.returncode:
        raise ValueError("SSH_PREFLIGHT_REJECTED")
    return parse_preflight(target, result.stdout.decode("utf-8"))


def namespace_installer(source: str, instance: str) -> str:
    """Rename every installer-owned resource for an isolated installation.

    Blank instance keeps the canonical paths used by historical hosts. The
    pinned archive is never modified on disk; only its extracted install.sh is
    adapted, with exact replacement of the fixed resource prefix.
    """
    if not instance:
        return source
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", instance):
        raise ValueError("INVALID_INSTALLATION_INSTANCE")
    return source.replace("nimbusops-agent", f"nimbusops-agent-{instance}")


def configure_installer_mode(source: str, mode: str) -> str:
    """Opt in to executor mode without modifying the pinned archive on disk."""
    if mode == "telemetry-only":
        return source
    if mode != "executor":
        raise ValueError("INVALID_AGENT_MODE")
    flag = " --telemetry-only"
    if source.count(flag) != 3:
        raise ValueError("INSTALLER_CONTRACT_CHANGED")
    match = re.search(
        r'^id (nimbusops-agent(?:-[a-z0-9-]+)?) >/dev/null 2>&1 \|\| useradd ',
        source,
        re.MULTILINE,
    )
    if match is None:
        raise ValueError("INSTALLER_CONTRACT_CHANGED")
    user = match.group(1)
    user_line = (
        f'id {user} >/dev/null 2>&1 || useradd --system --home-dir "$state" '
        f"--shell /usr/sbin/nologin {user}"
    )
    if source.count(user_line) != 1 or source.count("ReadWritePaths=$state") != 1:
        raise ValueError("INSTALLER_CONTRACT_CHANGED")
    source = source.replace(flag, "")
    source = source.replace(
        user_line,
        user_line
        + "\ngetent group docker >/dev/null 2>&1 || { echo 'Docker group is required for executor mode' >&2; exit 2; }"
        + f"\nusermod -aG docker {user}",
    )
    return source.replace("ReadWritePaths=$state", "ReadWritePaths=$state /run/docker.sock")


AGENT_RELEASE = "nimbusops-agent-1.0.0rc2-debian1-linux-amd64.tar.gz"
AGENT_SHA256 = "7a62c9c7be4412577940406c1c729fd4e6b29c3a2901abac41c100b6d903c6c4"


def adapt_installer(source: str) -> str:
    """Adapt the immutable manual installer for stdin and tmpfs bootstrap input."""
    old = "read -r -s -p 'Bootstrap token (hidden): ' token </dev/tty"
    newline = "printf '\\n' >/dev/tty"
    if source.count(old) != 1 or source.count(newline) != 1:
        raise ValueError("INSTALLER_CONTRACT_CHANGED")
    source = source.replace(old, "IFS= read -r token").replace(newline, ":")
    source = source.replace('"$state/bootstrap.token"', '"$secret/bootstrap.token"')
    prefix = """secret=$(mktemp -d /dev/shm/nimbusops-bootstrap.XXXXXX)
chmod 0700 "$secret"
chown nimbusops-agent:nimbusops-agent "$secret"
trap 'rm -rf "$secret"' EXIT
"""
    source = source.replace("IFS= read -r token", prefix + "IFS= read -r token")
    source = source.replace(
        "trap 'rm -f \"$secret/bootstrap.token\"' EXIT",
        "trap 'rm -rf \"$secret\"' EXIT",
    )
    return source


INSTALL_PHASES = (
    "LOCK_ACQUIRED",
    "IDENTITY_ABSENT",
    "ARCHIVE_DOWNLOADED",
    "ARCHIVE_VERIFIED",
    "ARCHIVE_EXTRACTED",
    "ADAPTER_READY",
    "INSTALLER_STARTED",
)
CAPTURE_LIMIT = 4096


@dataclass(frozen=True)
class InstallEvidence:
    """Allowlisted observations, never proof of remote rollback or enrollment."""

    phases: tuple[str, ...] = ()
    installer_exit_status: int | None = None
    transport_exit_status: int | None = None
    outcome: str = "TRANSPORT_FAILED"


def _evidence(
    output: str | bytes | None, status: int | None, outcome: str
) -> InstallEvidence:
    """Drop all text except complete fixed records within a bounded prefix."""
    if isinstance(output, bytes):
        output = output.decode("ascii", errors="replace")
    phases: list[str] = []
    installer_status = None
    for line in (output or "")[:CAPTURE_LIMIT].splitlines(keepends=True):
        if not line.endswith("\n"):
            continue
        record = line[:-1]
        if record.startswith("NIMBUSOPS/1 "):
            value = record[len("NIMBUSOPS/1 ") :]
            if value in INSTALL_PHASES and value not in phases:
                phases.append(value)
            match = re.fullmatch(r"INSTALLER_EXIT ([0-9]{1,3})", value)
            if match and 0 <= int(match[1]) <= 255:
                installer_status = int(match[1])
    return InstallEvidence(tuple(phases), installer_status, status, outcome)


class InstallCancelled(KeyboardInterrupt):
    """Local cancellation stops waiting, not necessarily the remote installer."""

    def __init__(self, evidence: InstallEvidence) -> None:
        super().__init__("INSTALL_CANCELLED_OUTCOME_UNKNOWN")
        self.evidence = evidence


def _run_install(
    argv: list[str], *, input: str, timeout: int
) -> subprocess.CompletedProcess[str]:
    """Drain stdout with bounded memory; never capture stderr or persist raw text."""
    captured = bytearray()
    with subprocess.Popen(
        argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    ) as process:
        assert process.stdout is not None and process.stdin is not None

        def drain() -> None:
            assert process.stdout is not None
            while chunk := process.stdout.read(1024):
                captured.extend(chunk[: max(0, CAPTURE_LIMIT - len(captured))])

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            try:
                process.stdin.write(input.encode("ascii"))
                process.stdin.close()
            except BrokenPipeError:
                pass
            process.wait(timeout=timeout)
        except BaseException as exc:
            process.kill()
            process.wait()
            reader.join()
            if isinstance(exc, subprocess.TimeoutExpired):
                raise subprocess.TimeoutExpired(
                    "ssh-install", timeout, output=bytes(captured)
                ) from None
            if isinstance(exc, KeyboardInterrupt):
                raise InstallCancelled(
                    _evidence(bytes(captured), None, "CANCELLED")
                ) from None
            raise
        reader.join()
        return subprocess.CompletedProcess(
            argv, process.returncode, captured.decode("ascii", errors="replace")
        )


class InstallOutcomeUnknown(ValueError):
    """Only the transport exit status is safe; it is not proof of remote rollback."""

    def __init__(
        self, exit_status: int | None = None, *, evidence: InstallEvidence | None = None
    ) -> None:
        super().__init__("INSTALL_OUTCOME_UNKNOWN")
        self.evidence = evidence or InstallEvidence(transport_exit_status=exit_status)
        self.exit_status = self.evidence.transport_exit_status


def install_script(target: Target, origin: str, *, acquire_lock: bool = True) -> str:
    """Build the bounded remote wrapper for the pinned, immutable installer."""
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", origin):
        raise ValueError("HTTPS_ORIGIN_REQUIRED")
    import inspect

    ca_download = (
        f" --cacert {shlex.quote(target.ca_bundle)}" if target.ca_bundle else ""
    )
    ca_install = (
        f" --ca-bundle {shlex.quote(target.ca_bundle)}" if target.ca_bundle else ""
    )

    adapter = (
        "import re\n"
        + inspect.getsource(adapt_installer)
        + "\n"
        + inspect.getsource(namespace_installer)
        + "\n"
        + inspect.getsource(configure_installer_mode)
        + f"""
from pathlib import Path
p = Path("install.sh")
adapted = namespace_installer(adapt_installer(p.read_text()), {target.instance!r})
p.write_text(configure_installer_mode(adapted, {target.agent_mode!r}))
"""
    )
    if target.instance and target.ca_bundle:
        adapter += f'''
ca_helper = Path("prepare-ca.py")
source = ca_helper.read_text()
original = 'CONFIG_DIR = Path("/etc/nimbusops-agent")'
if source.count(original) != 1:
    raise ValueError("CA_HELPER_CONTRACT_CHANGED")
ca_helper.write_text(source.replace(original, namespace_installer(original, {target.instance!r})))
'''
    suffix = f"-{target.instance}" if target.instance else ""
    lock = (
        f"exec 9>/run/nimbusops-agent-install{suffix}.lock\nflock -n 9 || exit 73"
        if acquire_lock else ""
    )
    script = f"""set +x
set -eu
# Only the wrapper can write the protocol channel; installer output is discarded.
exec 3>&1
exec >/dev/null 2>&1
umask 077
{lock}
printf 'NIMBUSOPS/1 LOCK_ACQUIRED\\n' >&3
test ! -e /var/lib/nimbusops-agent{suffix}/agent.json
test ! -e /etc/systemd/system/nimbusops-agent{suffix}.service
printf 'NIMBUSOPS/1 IDENTITY_ABSENT\\n' >&3
IFS= read -r bootstrap
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
curl --fail --silent --show-error --proto '=https' --tlsv1.2{ca_download} {shlex.quote(origin + '/releases/' + AGENT_RELEASE)} -o agent.tar.gz
printf 'NIMBUSOPS/1 ARCHIVE_DOWNLOADED\\n' >&3
printf '%s  %s\\n' {AGENT_SHA256} agent.tar.gz | sha256sum --check --status
printf 'NIMBUSOPS/1 ARCHIVE_VERIFIED\\n' >&3
tar -xzf agent.tar.gz
printf 'NIMBUSOPS/1 ARCHIVE_EXTRACTED\\n' >&3
python3 -c {shlex.quote(adapter)}
printf 'NIMBUSOPS/1 ADAPTER_READY\\n' >&3
printf 'NIMBUSOPS/1 INSTALLER_STARTED\\n' >&3
set +e
printf '%s\\n' "$bootstrap" | bash install.sh {shlex.quote(origin)} {shlex.quote(target.hostname)}{ca_install} 3>&-
installer_status=$?
unset bootstrap
printf 'NIMBUSOPS/1 INSTALLER_EXIT %s\\n' "$installer_status" >&3
exit "$installer_status"
"""
    return script


def _result_paths(target: Target) -> str:
    suffix = f"-{target.instance}" if target.instance else ""
    return f"""root=/var/lib/nimbusops-agent-install{suffix}-results
identity=/var/lib/nimbusops-agent{suffix}/agent.json
unit=/etc/systemd/system/nimbusops-agent{suffix}.service
[[ $(cat /etc/machine-id) == {shlex.quote(target.machine_id)} ]] || exit 74
IFS= read -r binding
[[ $binding =~ ^[a-f0-9]{{64}}$ ]] || exit 74
jobdir=$root/$binding
"""


def durable_wrapper(target: Target, payload: str) -> str:
    """Claim once on disk, then run the pinned payload outside the SSH session."""
    suffix = f"-{target.instance}" if target.instance else ""
    task = f'''set -eu
jobdir=$1
set +e
bash -c {shlex.quote(payload)} >"$jobdir/observations"
status=$?
set -e
grep -Fxq "NIMBUSOPS/1 INSTALLER_EXIT $status" "$jobdir/observations" || exit 75
printf 'NIMBUSOPS/2 %s %s\\n' "$2" "$status" >"$jobdir/result.pending"
sync -f "$jobdir/result.pending"
mv -T -- "$jobdir/result.pending" "$jobdir/result"
sync -f "$jobdir"
exit "$status"
'''
    # A launch claim without a terminal record is not proof of failure.
    # File descriptor 9 (instance lock) is inherited by the detached task.
    return f'''set +x
set -eu
umask 077
{_result_paths(target)}
IFS= read -r bootstrap
[[ $bootstrap =~ ^[A-Za-z0-9_-]{{1,1024}}$ ]] || exit 74
exec 9>>/run/nimbusops-agent-install{suffix}.lock
flock -n 9 || exit 73
mkdir -p -m 0700 -- "$root"
[[ ! -L $root && $(stat -c '%u:%a' "$root") == "$EUID:700" ]] || exit 74
mkdir -m 0700 -- "$jobdir" || exit 73
sync -f "$root"
set +e
printf '%s\\n' "$bootstrap" | setsid --fork --wait bash -c {shlex.quote(task)} -- "$jobdir" "$binding" >/dev/null 2>&1
status=$?
unset bootstrap
exec 9>&-
[[ ! -f $jobdir/observations ]] || cat -- "$jobdir/observations"
exit "$status"
'''


def result_script(target: Target) -> str:
    """Read only a terminal result while holding the existing instance lock."""
    suffix = f"-{target.instance}" if target.instance else ""
    return f'''set +x
set -eu
{_result_paths(target)}
exec 9</run/nimbusops-agent-install{suffix}.lock
flock -n 9 || exit 73
[[ ! -L $root && $(stat -c '%u:%a' "$root") == "$EUID:700" ]] || exit 74
[[ ! -L $jobdir && $(stat -c '%u:%a' "$jobdir") == "$EUID:700" ]] || exit 74
[[ ! -e $identity && ! -L $identity && ! -e $unit && ! -L $unit ]] || exit 75
[[ -f $jobdir/result && ! -L $jobdir/result ]] || exit 75
cat -- "$jobdir/result"
'''


def verify_legacy_cleanup(target: Target, job_id: str, generation: int) -> str | None:
    """Read a root-controlled receipt, with a fresh check under the instance lock."""
    if not re.fullmatch(r"[a-f0-9-]{36}", job_id) or generation < 1:
        return None
    try:
        result = _run_install(
            ssh_argv(target) + [shlex.join(privileged_argv(["legacy-cleanup-status"], target.privileged_runner))],
            input="", timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    expected = f"NIMBUSOPS/CANCEL/1 {job_id} {target.id} {generation} {target.machine_id}"
    if result.returncode != 0 or result.stdout not in (expected + "\n", expected + "\r\n"):
        return None
    return hashlib.sha256((expected + "\n").encode("ascii")).hexdigest()


def read_installer_failure(target: Target, binding: str) -> int | None:
    """Return a proven nonzero installer exit, never a transport exit."""
    if not re.fullmatch(r"[a-f0-9]{64}", binding):
        return None
    try:
        result = _run_install(
            ssh_argv(target) + [shlex.join(privileged_argv(["bash", "-c", result_script(target)], target.privileged_runner))],
            input=binding + "\n", timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    match = re.fullmatch(rf"NIMBUSOPS/2 {binding} ([0-9]{{1,3}})\r?\n", result.stdout)
    if result.returncode == 0 and match and 1 <= int(match[1]) <= 254:
        return int(match[1])
    return None


def install(
    target: Target, origin: str, token: str, *, binding: str | None = None,
) -> InstallEvidence:
    """Execute the pinned installer with an explicit noninteractive input adapter.

    The verified archive is immutable. Only its terminal-input lines and its
    resource prefix (for isolated instances) are adapted. SSH failures are
    ambiguous: callers MUST reconcile, never blindly retry.
    """
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,1024}", token):
        raise ValueError("INVALID_BOOTSTRAP_INPUT")
    script = install_script(target, origin, acquire_lock=binding is None)
    if binding is not None:
        if not re.fullmatch(r"[a-f0-9]{64}", binding):
            raise ValueError("INVALID_INSTALL_BINDING")
        script = durable_wrapper(target, script)
    try:
        result = _run_install(
            ssh_argv(target) + [shlex.join(privileged_argv(["bash", "-c", script], target.privileged_runner))],
            input=(binding + "\n" if binding else "") + token + "\n",
            timeout=600,
        )
    except subprocess.TimeoutExpired as exc:
        raise InstallOutcomeUnknown(
            evidence=_evidence(exc.output, None, "TIMED_OUT")
        ) from None
    except KeyboardInterrupt as exc:
        if isinstance(exc, InstallCancelled):
            raise
        raise InstallCancelled(InstallEvidence(outcome="CANCELLED")) from None
    except OSError:
        raise InstallOutcomeUnknown() from None
    evidence = _evidence(
        getattr(result, "stdout", None),
        result.returncode,
        "TRANSPORT_FAILED" if result.returncode else "COMPLETED",
    )
    if result.returncode:
        raise InstallOutcomeUnknown(evidence=evidence)
    return evidence

"""The browser cannot choose commands, addresses, keys, or trust policy."""

import json

import pytest


def test_custom_ca_crosses_sudo_explicitly(monkeypatch):
    import shlex
    from types import SimpleNamespace
    from backend.app.provisioning.ssh import install

    captured = {}

    def run(argv, **kwargs):
        captured["command"] = argv[-1]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("backend.app.provisioning.ssh._run_install", run)
    target = Target(
        "test",
        "192.0.2.10",
        "installer",
        "new-vm",
        "/key",
        "/known",
        "a" * 32,
        ca_bundle="/etc/nimbusops/enterprise.pem",
    )
    install(target, "https://demo.example", "secret")
    command = shlex.split(captured["command"])
    assert command[:4] == ["sudo", "-n", "bash", "-c"]
    script = command[4]
    assert "--cacert /etc/nimbusops/enterprise.pem" in script
    assert "--ca-bundle /etc/nimbusops/enterprise.pem" in script
    assert "sudo -E" not in script


@pytest.mark.parametrize(
    "path", ["relative.pem", "", "/tmp/ca\n.pem", "/tmp/$(bad)", "/tmp/ca file.pem"]
)
def test_policy_rejects_unsafe_ca_paths(path):
    with pytest.raises(ValueError, match="CA"):
        Target(
            "test",
            "192.0.2.10",
            "installer",
            "new-vm",
            "/key",
            "/known",
            "a" * 32,
            ca_bundle=path,
        )


from backend.app.provisioning.ssh import Target, load_targets, ssh_argv, parse_preflight


def test_install_transport_keeps_token_out_of_argv(monkeypatch):
    from backend.app.provisioning.ssh import install

    captured = {}

    def run(argv, **kwargs):
        from types import SimpleNamespace

        captured.update(argv=argv, **kwargs)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("backend.app.provisioning.ssh._run_install", run)
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/run/key", "/etc/known", "a" * 32
    )
    install(target, "https://demo.example", "ephemeral-secret")
    assert "ephemeral-secret" not in str(captured["argv"])
    assert captured["input"] == "ephemeral-secret\n"
    command = captured["argv"][-1]
    from backend.app.provisioning.ssh import AGENT_SHA256

    assert AGENT_SHA256 in command
    assert "--reenroll" not in command
    assert "agent.json" in command


def test_automatic_adapter_moves_only_bootstrap_file_to_memory():
    from backend.app.provisioning.ssh import adapt_installer, namespace_installer
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[2] / "deploy/agent-install.sh"
    ).read_text()
    adapted = adapt_installer(source)
    assert '"$state/bootstrap.token"' not in adapted
    assert '"$secret/bootstrap.token"' in adapted
    assert "mktemp -d /dev/shm/" in adapted
    assert '"$state/agent.json"' in adapted  # Persistent host identity is unchanged.


def test_namespace_installer_preserves_historical_resources():
    from backend.app.provisioning.ssh import namespace_installer
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "deploy/agent-install.sh").read_text()
    assert namespace_installer(source, "") == source
    namespaced = namespace_installer(source, "demo")
    assert "nimbusops-agent-demo.service" in namespaced
    assert "/var/lib/nimbusops-agent-demo" in namespaced
    assert "/opt/nimbusops-agent-demo" in namespaced
    assert "id nimbusops-agent-demo" in namespaced
    assert "/etc/nimbusops-agent-demo/ca-bundle.pem" in namespaced
    assert "nimbusops-agent-install" not in source  # wrapper lock stays outside installer


def test_executor_mode_removes_telemetry_flag_and_allows_docker_socket():
    from backend.app.provisioning.ssh import configure_installer_mode
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "deploy/agent-install.sh").read_text()
    assert configure_installer_mode(source, "telemetry-only") == source
    executor = configure_installer_mode(source, "executor")
    assert "--telemetry-only" not in executor
    assert "usermod -aG docker nimbusops-agent" in executor
    assert "ReadWritePaths=$state /run/docker.sock" in executor


def test_executor_mode_works_with_namespaced_installer():
    from backend.app.provisioning.ssh import configure_installer_mode, namespace_installer
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "deploy/agent-install.sh").read_text()
    adapted = configure_installer_mode(namespace_installer(source, "demo"), "executor")
    assert "--telemetry-only" not in adapted
    assert "usermod -aG docker nimbusops-agent-demo" in adapted
    assert "ReadWritePaths=$state /run/docker.sock" in adapted


def test_instance_isolation_changes_preflight_and_installer_command():
    from backend.app.provisioning.ssh import Target, install_script, preflight_script

    target = Target("demo", "192.0.2.20", "ubuntu", "demo-vm", "/key", "/known", "c" * 32, instance="demo")
    script = preflight_script(target)
    assert "/var/lib/nimbusops-agent-demo/agent.json" in script
    assert "/etc/systemd/system/nimbusops-agent-demo.service" in script
    assert "/var/lib/nimbusops-agent/agent.json" not in script

    command = install_script(target, "https://controller.example")
    assert "/run/nimbusops-agent-install-demo.lock" in command
    assert "/var/lib/nimbusops-agent-demo/agent.json" in command
    assert "namespace_installer" in command

    import pytest
    from backend.app.provisioning.ssh import namespace_installer

    for value in ("../x", "a b", "A", "x" * 33):
        with pytest.raises(ValueError):
            namespace_installer("#!/bin/bash\n", value)


def test_install_script_wires_executor_mode_and_instance_into_installer():
    """Execute the generated adapter exactly as the remote wrapper would."""
    import shlex
    import shutil
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    from backend.app.provisioning.ssh import Target, install_script

    target = Target(
        "demo", "192.0.2.20", "ubuntu", "demo-vm", "/key", "/known", "c" * 32,
        instance="demo", agent_mode="executor",
    )
    command = install_script(target, "https://controller.example")
    tokens = shlex.split(command)
    code = tokens[tokens.index("-c") + 1]
    source = Path(__file__).resolve().parents[2] / "deploy/agent-install.sh"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        shutil.copy(source, work / "install.sh")
        subprocess.run([sys.executable, "-c", code], cwd=work, check=True)
        adapted = (work / "install.sh").read_text()
    assert "--telemetry-only" not in adapted
    assert "usermod -aG docker nimbusops-agent-demo" in adapted
    assert "ReadWritePaths=$state /run/docker.sock" in adapted
    assert "state=/var/lib/nimbusops-agent-demo" in adapted
    assert "target=/opt/nimbusops-agent-demo" in adapted
    assert "nimbusops-agent-demo.service" in adapted


def test_install_script_keeps_default_installer_telemetry_only():
    import shlex
    import shutil
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    from backend.app.provisioning.ssh import Target, install_script

    target = Target(
        "historical", "192.0.2.21", "ubuntu", "old-vm", "/key", "/known", "d" * 32
    )
    command = install_script(target, "https://controller.example")
    tokens = shlex.split(command)
    code = tokens[tokens.index("-c") + 1]
    source = Path(__file__).resolve().parents[2] / "deploy/agent-install.sh"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        shutil.copy(source, work / "install.sh")
        subprocess.run([sys.executable, "-c", code], cwd=work, check=True)
        adapted = (work / "install.sh").read_text()
    assert adapted.count(" --telemetry-only") == 3
    assert "docker" not in adapted.lower()
    assert "state=/var/lib/nimbusops-agent" in adapted
    assert "nimbusops-agent.service" in adapted


def test_custom_ca_persistence_uses_same_instance_as_service(tmp_path):
    import runpy
    import shlex
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    from backend.app.provisioning.ssh import install_script

    deploy = Path(__file__).resolve().parents[2] / "deploy"
    shutil.copyfile(deploy / "agent-install.sh", tmp_path / "install.sh")
    shutil.copyfile(deploy / "prepare-ca.py", tmp_path / "prepare-ca.py")
    target = Target(
        "demo", "192.0.2.20", "ubuntu", "demo-vm", "/key", "/known", "c" * 32,
        instance="demo", ca_bundle="/etc/nimbusops/ca.pem",
    )
    argv = shlex.split(install_script(target, "https://controller.example"))
    subprocess.run([sys.executable, "-c", argv[argv.index("-c") + 1]],
                   cwd=tmp_path, check=True)
    helper = runpy.run_path(str(tmp_path / "prepare-ca.py"))
    assert helper["CONFIG_DIR"].as_posix() == "/etc/nimbusops-agent-demo"
    assert "persisted_ca=/etc/nimbusops-agent-demo/ca-bundle.pem" in (
        tmp_path / "install.sh"
    ).read_text()


def test_lost_transport_result_is_recovered_without_reexecuting(tmp_path):
    import shutil
    import subprocess
    import time

    from backend.app.provisioning.ssh import durable_wrapper, result_script

    bash = shutil.which("bash")
    if not bash or not shutil.which("flock"):
        pytest.skip("requires Linux Bash and flock")
    binding = "a" * 64
    # Use the real remote wrapper, substituting only its isolated paths and
    # installer payload. Hold the install open after the transport is gone.
    machine = subprocess.check_output([bash, "-c", "cat /etc/machine-id"], text=True).strip()
    target = Target("demo", "192.0.2.20", "ubuntu", "demo-vm", "/key", "/known", machine, instance="demo")
    def isolated(script):
        return (script.replace("/run/nimbusops-agent-install-demo.lock", str(tmp_path / "lock"))
                .replace("/var/lib/nimbusops-agent-install-demo-results", str(tmp_path / "results"))
                .replace("/var/lib/nimbusops-agent-demo/agent.json", str(tmp_path / "identity"))
                .replace("/etc/systemd/system/nimbusops-agent-demo.service", str(tmp_path / "unit")))

    def read_result(key=binding):
        return subprocess.run([bash, "-c", isolated(result_script(target))], cwd=tmp_path,
                              input=key + "\n", text=True, capture_output=True)

    payload = "echo run >> executions; while [[ ! -e finish ]]; do sleep .05; done; printf 'NIMBUSOPS/1 INSTALLER_EXIT 42\\n'; exit 42"
    script = isolated(durable_wrapper(target, payload))
    launcher = subprocess.Popen([bash, "-c", script], cwd=tmp_path, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
    try:
        launcher.stdin.write(binding + "\nfixture-token\n")
        launcher.stdin.close()
        until = time.monotonic() + 4
        while not (tmp_path / "executions").exists() and time.monotonic() < until:
            time.sleep(.02)
        assert (tmp_path / "executions").read_text() == "run\n"
        launcher.stdout.close()
        launcher.kill()
        launcher.wait(timeout=5)
        assert read_result().returncode != 0
    finally:
        (tmp_path / "finish").touch()
        launcher.wait(timeout=5)
    until = time.monotonic() + 4
    result = read_result()
    while result.returncode != 0 and time.monotonic() < until:
        time.sleep(.02)
        result = read_result()
    assert result.returncode == 0 and result.stdout.strip() == f"NIMBUSOPS/2 {binding} 42"
    assert read_result("b" * 64).returncode != 0
    duplicate = subprocess.run([bash, "-c", script], cwd=tmp_path,
                               input=binding + "\nfixture-token\n", text=True, timeout=5)
    assert duplicate.returncode != 0
    assert (tmp_path / "executions").read_text() == "run\n"
    (tmp_path / "identity").touch()
    assert read_result().returncode != 0


def test_missing_policy_disables_automatic_setup(tmp_path):
    assert load_targets(tmp_path / "absent.json") == {}


def test_policy_rejects_duplicate_machine_aliases(tmp_path):
    policy = tmp_path / "targets.json"
    entry = dict(
        address="192.0.2.10",
        username="installer",
        hostname="new-vm",
        identity_file="/run/secrets/install",
        known_hosts="/etc/nimbusops/known_hosts",
        machine_id="a" * 32,
        port=22,
    )
    policy.write_text(json.dumps({"one": entry, "two": entry}))
    with pytest.raises(ValueError):
        load_targets(policy)


def test_ssh_disables_ambient_config_and_requires_pinned_host_key():
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/run/key", "/etc/known", "a" * 32
    )
    argv = ssh_argv(target)
    assert "StrictHostKeyChecking=yes" in argv
    assert "IdentitiesOnly=yes" in argv
    assert "BatchMode=yes" in argv
    assert "PasswordAuthentication=no" in argv
    assert argv[1:3] == ["-F", "none"]


def test_ssh_argv_accepts_windows_absolute_credential_paths():
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm",
        r"C:\Users\user\.ssh\ssh-davidlab-azure.pem",
        r"C:\Users\user\.ssh\known_hosts",
        "a" * 32,
    )
    argv = ssh_argv(target)
    assert argv[argv.index("-i") + 1] == r"C:\Users\user\.ssh\ssh-davidlab-azure.pem"
    assert "UserKnownHostsFile=" + r"C:\Users\user\.ssh\known_hosts" in argv


@pytest.mark.parametrize(
    "output",
    [
        "ubuntu\n22.04\nx86_64\nnew-vm\n" + "a" * 32 + "\nclean\n",
        "debian\n11\nx86_64\nnew-vm\n" + "a" * 32 + "\nclean\n",
        "fedora\n41\nx86_64\nnew-vm\n" + "a" * 32 + "\nclean\n",
        "debian\n12\naarch64\nnew-vm\n" + "a" * 32 + "\nclean\n",
        "ubuntu\n24.04\nx86_64\nnew-vm\n" + "a" * 32 + "\nexisting\n",
        "ubuntu\n24.04\nx86_64\nother-vm\n" + "a" * 32 + "\nclean\n",
        "ubuntu\n24.04\nx86_64\nnew-vm\n" + "b" * 32 + "\nclean\n",
    ],
)
def test_preflight_rejects_incompatible_or_changed_identity(output):
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/run/key", "/etc/known", "a" * 32
    )
    with pytest.raises(ValueError, match="PREFLIGHT_IDENTITY_OR_COMPATIBILITY_REJECTED"):
        parse_preflight(target, output)


@pytest.mark.parametrize("status,installer_status", [(0, 0), (1, 42), (255, None)])
def test_install_keeps_only_fixed_checkpoint_and_numeric_evidence(
    monkeypatch, status, installer_status
):
    from types import SimpleNamespace
    from backend.app.provisioning import ssh

    output = (
        "secret-password\nNIMBUSOPS/1 LOCK_ACQUIRED\nNIMBUSOPS/1 ARCHIVE_VERIFIED\n"
    )
    if installer_status is not None:
        output += f"NIMBUSOPS/1 INSTALLER_EXIT {installer_status}\n"
    output += "NIMBUSOPS/1 secret-token\n"
    monkeypatch.setattr(
        ssh,
        "_run_install",
        lambda *a, **kw: SimpleNamespace(returncode=status, stdout=output),
    )
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32
    )
    if status:
        with pytest.raises(ssh.InstallOutcomeUnknown) as caught:
            ssh.install(target, "https://demo.example", "secret-token")
        evidence = caught.value.evidence
    else:
        evidence = ssh.install(target, "https://demo.example", "secret-token")
    assert evidence.phases == ("LOCK_ACQUIRED", "ARCHIVE_VERIFIED")
    assert evidence.installer_exit_status == installer_status
    assert evidence.transport_exit_status == status
    assert "secret" not in repr(evidence)


def test_timeout_preserves_safe_partial_evidence(monkeypatch):
    import subprocess
    from backend.app.provisioning import ssh

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(
            "secret-command",
            600,
            output=b"NIMBUSOPS/1 LOCK_ACQUIRED\nsecret-token\n",
            stderr=b"password",
        )

    monkeypatch.setattr(ssh, "_run_install", timeout)
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32
    )
    with pytest.raises(ssh.InstallOutcomeUnknown) as caught:
        ssh.install(target, "https://demo.example", "secret-token")
    assert caught.value.evidence.phases == ("LOCK_ACQUIRED",)
    assert caught.value.evidence.outcome == "TIMED_OUT"
    assert caught.value.evidence.installer_exit_status is None
    assert "secret" not in str(caught.value)


def test_cancellation_is_not_reported_as_remote_rollback(monkeypatch):
    from backend.app.provisioning import ssh

    def cancel(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(ssh, "_run_install", cancel)
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32
    )
    with pytest.raises(ssh.InstallCancelled) as caught:
        ssh.install(target, "https://demo.example", "secret-token")
    assert caught.value.evidence.outcome == "CANCELLED"


def test_bounded_transport_drains_large_output_without_persisting_it():
    import sys
    from backend.app.provisioning.ssh import _run_install

    # Local Python only: no SSH, installer, root, network, or durable output.
    result = _run_install(
        [
            sys.executable,
            "-c",
            "import sys; sys.stdin.readline(); sys.stdout.write('x' * 1000000)",
        ],
        input="test\n",
        timeout=5,
    )
    assert result.returncode == 0
    assert len(result.stdout) == 4096


def test_bounded_transport_timeout_kills_only_local_waiter():
    import subprocess
    import sys
    from backend.app.provisioning.ssh import _run_install

    with pytest.raises(subprocess.TimeoutExpired) as caught:
        _run_install(
            [
                sys.executable,
                "-c",
                "import sys,time; sys.stdout.buffer.write(b'NIMBUSOPS/1 LOCK_ACQUIRED\\n'); sys.stdout.flush(); time.sleep(30)",
            ],
            input="test\n",
            timeout=1,
        )
    assert caught.value.output == b"NIMBUSOPS/1 LOCK_ACQUIRED\n"


def test_protocol_rejects_incomplete_unknown_and_unbounded_numeric_records(monkeypatch):
    from types import SimpleNamespace
    from backend.app.provisioning import ssh

    output = (
        "NIMBUSOPS/1 INSTALLER_EXIT 999\n"
        "NIMBUSOPS/1 INSTALLER_EXIT -1\n"
        "NIMBUSOPS/1 LOCK_ACQUIRED secret-token\n"
        "NIMBUSOPS/1 PASSWORD secret-token\n"
        "x" * 4096 + "\nNIMBUSOPS/1 ARCHIVE_VERIFIED\n"
    )
    monkeypatch.setattr(
        ssh,
        "_run_install",
        lambda *a, **kw: SimpleNamespace(returncode=255, stdout=output),
    )
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32
    )
    with pytest.raises(ssh.InstallOutcomeUnknown) as caught:
        ssh.install(target, "https://demo.example", "secret-token")
    assert caught.value.evidence.phases == ()
    assert caught.value.evidence.installer_exit_status is None


def test_preflight_sends_exact_lf_bytes_to_ssh(monkeypatch):
    import subprocess
    from backend.app.provisioning.ssh import preflight

    target = Target("test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32)

    def run(argv, *, input, **kwargs):
        assert isinstance(input, bytes) and b"\r" not in input
        assert not kwargs.get("text")
        return subprocess.CompletedProcess(
            argv, 0, b"ubuntu\n24.04\nx86_64\nnew-vm\n" + b"a" * 32 + b"\nclean\n"
        )

    monkeypatch.setattr("backend.app.provisioning.ssh.subprocess.run", run)
    assert preflight(target)["identity"] == "absent"


def test_privileged_runner_constrains_sudo_to_the_helper(monkeypatch):
    """A target-owned narrow runner must constrain both preflight and install."""
    import shlex
    from types import SimpleNamespace

    from backend.app.provisioning.ssh import Target, install, preflight_script

    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32,
        instance="demo", privileged_runner="/usr/local/sbin/nimbusops-p0",
    )
    script = preflight_script(target)
    assert "sudo -n /usr/local/sbin/nimbusops-p0 test -e /var/lib/nimbusops-agent-demo/agent.json" in script

    captured = {}

    def run(argv, **kwargs):
        captured["command"] = argv[-1]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("backend.app.provisioning.ssh._run_install", run)
    install(target, "https://127.0.0.1:28443", "ephemeral")
    command = shlex.split(captured["command"])
    assert command[:5] == ["sudo", "-n", "/usr/local/sbin/nimbusops-p0", "bash", "-c"]
    assert "ephemeral" not in command


def test_privileged_runner_is_not_global(monkeypatch):
    """A demo runner must not be injected into another target's preflight."""
    from backend.app.provisioning.ssh import Target, preflight_script

    monkeypatch.setenv("NIMBUSOPS_PRIVILEGED_RUNNER", "/usr/local/sbin/nimbusops-p0")
    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32,
        instance="demo",
    )
    assert "sudo -n test -e /var/lib/nimbusops-agent-demo/agent.json" in preflight_script(target)


def test_privileged_runner_rejects_unsafe_values():
    from backend.app.provisioning.ssh import Target

    for value in ("sudo -n", "/tmp/helper;id", "/tmp/helper arg", "//helper", "relative"):
        with pytest.raises(ValueError, match="PRIVILEGED_RUNNER"):
            Target(
                "test", "192.0.2.10", "installer", "new-vm", "/key", "/known", "a" * 32,
                privileged_runner=value,
            )

@pytest.mark.parametrize(
    "distro_id,version,label",
    [
        ("ubuntu", "24.04", "Ubuntu 24.04"),
        ("debian", "12", "Debian 12"),
        ("debian", "13", "Debian 13"),
    ],
)
def test_preflight_accepts_supported_platforms_with_exact_os_label(distro_id, version, label):
    from backend.app.provisioning.ssh import parse_preflight

    target = Target(
        "test", "192.0.2.10", "installer", "new-vm", "/run/key", "/etc/known", "a" * 32
    )
    output = distro_id + "\n" + version + "\nx86_64\nnew-vm\n" + "a" * 32 + "\nclean\n"
    facts = parse_preflight(target, output)
    assert facts["os"] == label
    assert facts["architecture"] == "amd64"
    assert facts["identity"] == "absent"

@pytest.mark.parametrize(
    "distro_id,version,arch,accepted",
    [
        ("ubuntu", "24.04", "x86_64", True),
        ("debian", "12", "x86_64", True),
        ("debian", "13", "x86_64", True),
        ("debian", "11", "x86_64", False),
        ("ubuntu", "22.04", "x86_64", False),
        ("fedora", "41", "x86_64", False),
        ("debian", "12", "aarch64", False),
    ],
)
def test_installer_os_gate_accepts_only_supported_platforms(distro_id, version, arch, accepted):
    import subprocess
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "deploy/agent-install.sh").read_text()
    lines = source.splitlines()
    start = lines.index("source /etc/os-release")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("bundle="))
    gate = "\n".join(lines[start + 1:end]).replace("$(uname -m)", '"' + arch + '"')
    # Feed via stdin: avoids bash.exe $-token expansion on Windows and is correct on Linux.
    script = 'ID=' + distro_id + '\nVERSION_ID=' + version + '\n' + gate + '\n'
    result = subprocess.run(["bash", "-s"], input=script.encode(), capture_output=True)
    stderr = result.stderr.decode()
    if accepted:
        assert result.returncode == 0, stderr
    else:
        assert result.returncode == 2
        assert "Ubuntu 24.04" in stderr
        assert "Debian 12" in stderr
        assert "Debian 13" in stderr

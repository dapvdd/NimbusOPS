"""Tests for scripts/p0/always_on/status.py - Task 9 (TDD)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import scripts.p0.always_on.common as common
import scripts.p0.always_on.status as status
import scripts.p0.always_on.supervise as supervise
import scripts.p0.always_on.tunnel_watchdog as tunnel_watchdog
from scripts.p0.always_on.common import REPO
from scripts.p0.always_on.status import collect, main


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


# ---------------------------------------------------------------------------
# Helpers for state seeding
# ---------------------------------------------------------------------------

_SEVEN = ("backend", "worker", "frontend", "proxy", "tunnel", "agent", "telemetry")


def _seed_healthy_state(root: Path) -> None:
    state_dir = root / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "supervisor-state.json").write_text(
        json.dumps(
            {
                "utc": "2026-11-28T00:00:00+00:00",
                "components": {
                    name: {
                        "status": "HEALTHY",
                        "failures": 0,
                        "delay_s": 0,
                        "last_probe": "2026-11-28T00:00:00+00:00",
                        "last_action": "OK",
                        "restarts": [],
                    }
                    for name in _SEVEN
                },
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "tunnel-state.json").write_text(
        json.dumps(
            {
                "utc": "2026-11-28T00:00:00+00:00",
                "desired_endpoints": ["reverse-28443", "local-53077"],
                "tunnels": {
                    "reverse-28443": {"name": "reverse-28443", "label": "HEALTHY", "failures": 0},
                    "local-53077": {"name": "local-53077", "label": "HEALTHY", "failures": 0},
                },
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "cert-lifecycle-state.json").write_text(
        json.dumps(
            {
                "utc": "2026-11-28T00:00:00+00:00",
                "action": "ACTIVATE",
                "result": "OK",
                "before": "",
                "after": "abcd1234",
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "drift-state.json").write_text(
        json.dumps(
            {
                "status": "OK",
                "offset_s": 0.1,
                "source": "w32tm",
                "threshold_s": 60.0,
                "blocked_operation": "",
                "utc_timestamp": "2026-11-28T00:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# R1: list[str] vs list[dict] config shapes
# ---------------------------------------------------------------------------


def test_r1_list_str_never_constructs_supervisor(status_case, monkeypatch):
    def _forbid_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not be constructed for list[str] components")

    monkeypatch.setattr(status, "Supervisor", _forbid_supervisor)
    monkeypatch.setattr(common, "ROOT", status_case.cfg.parent / "empty_root")
    report = collect(status_case.cfg, status_case.db, status_case.script)
    assert set(report["components"]) == set(_SEVEN)
    assert all(report["components"][name]["status"] == "UNKNOWN" for name in _SEVEN)


def test_r1_list_dict_uses_supervisor_status_with_state_file_override(tmp_path, monkeypatch):
    template_cfg = json.loads(
        (REPO / "scripts" / "p0" / "always_on" / "config.template.json").read_text(encoding="utf-8")
    )
    root = tmp_path / "isolated"
    _seed_healthy_state(root)
    template_cfg["state_root"] = str(root)
    cfg = tmp_path / "config.dict.json"
    cfg.write_text(json.dumps(template_cfg), encoding="utf-8")

    seen_state_files: list[Path | None] = []
    orig_supervisor = supervise.Supervisor

    class _SpySupervisor(orig_supervisor):
        def __init__(self, config, state_file=None, runner=common.run):
            seen_state_files.append(state_file)
            super().__init__(config, state_file=state_file, runner=runner)

    monkeypatch.setattr(status, "Supervisor", _SpySupervisor)
    report = collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert seen_state_files == [root / "state" / "supervisor-state.json"]
    assert set(report["components"]) == set(_SEVEN)
    assert report["exit_code"] == 0
    assert report["ok"] is True


# ---------------------------------------------------------------------------
# R6: No live action / no subprocesses / no mutations
# ---------------------------------------------------------------------------


def test_no_live_action_never_runs_subprocesses(tmp_path, monkeypatch):
    def _fail_run(*args, **kwargs):
        pytest.fail(f"forbidden live subprocess execution: {args}")

    monkeypatch.setattr(common, "run", _fail_run)
    monkeypatch.setattr(supervise, "run", _fail_run)
    monkeypatch.setattr(tunnel_watchdog, "run", _fail_run)
    monkeypatch.setattr(subprocess, "run", _fail_run)
    monkeypatch.setattr(
        tunnel_watchdog,
        "probe_status",
        lambda *a, **k: pytest.fail("probe_status must not be called live"),
    )

    template_cfg = json.loads(
        (REPO / "scripts" / "p0" / "always_on" / "config.template.json").read_text(encoding="utf-8")
    )
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    template_cfg["state_root"] = str(root)
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps(template_cfg), encoding="utf-8")

    db = tmp_path / "nonexistent.sqlite3"
    report = collect(cfg, db, Path("scripts/p0/tunnels.ps1"))
    assert report["ok"] is True
    assert not db.exists()


# ---------------------------------------------------------------------------
# Exit codes 0 / 1 / 2 and --env / --json CLI flags
# ---------------------------------------------------------------------------


def test_cli_exit_0_healthy_with_env_and_json(tmp_path, capsys):
    root = tmp_path / "rehearsal"
    _seed_healthy_state(root)
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN)}), encoding="utf-8")

    rc = main(["--config", str(cfg), "--env", str(root), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["status"] == "HEALTHY"
    assert set(payload["components"]) == set(_SEVEN)


def test_cli_exit_1_warning_when_drift_warn_or_state_missing(tmp_path, capsys):
    root = tmp_path / "rehearsal"
    _seed_healthy_state(root)
    (root / "state" / "drift-state.json").write_text(
        json.dumps({"status": "WARN", "offset_s": 12.0, "source": "w32tm", "threshold_s": 60.0}),
        encoding="utf-8",
    )
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN)}), encoding="utf-8")

    rc = main(["--config", str(cfg), "--env", str(root), "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["status"] == "WARN"


def test_cli_exit_2_unhealthy_when_drift_blocked(tmp_path, capsys):
    root = tmp_path / "rehearsal"
    _seed_healthy_state(root)
    (root / "state" / "drift-state.json").write_text(
        json.dumps(
            {
                "status": "BLOCKED",
                "offset_s": 95.0,
                "source": "w32tm",
                "threshold_s": 60.0,
                "blocked_operation": "offset_exceeded",
            }
        ),
        encoding="utf-8",
    )
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN)}), encoding="utf-8")

    rc = main(["--config", str(cfg), "--env", str(root), "--json"])
    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["status"] == "UNHEALTHY"


def test_env_redirects_state_reads_from_default_root(tmp_path, monkeypatch, capsys):
    default_root = tmp_path / "programdata"
    isolated_root = tmp_path / "rehearsal"
    _seed_healthy_state(default_root)
    _seed_healthy_state(isolated_root)
    (isolated_root / "state" / "tunnel-state.json").write_text(
        json.dumps(
            {
                "desired_endpoints": ["reverse-28443", "local-53077"],
                "tunnels": {
                    "reverse-28443": {"name": "reverse-28443", "label": "UNHEALTHY_OR_DUPLICATE"},
                    "local-53077": {"name": "local-53077", "label": "HEALTHY"},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(common, "ROOT", default_root)
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(default_root)}), encoding="utf-8")

    rc = main(["--config", str(cfg), "--env", str(isolated_root), "--json"])
    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["state_root"] == str(isolated_root)
    assert payload["tunnel"]["status"] == "UNHEALTHY"
    assert payload["components"]["tunnel"]["status"] == "UNHEALTHY"


def test_corrupt_and_missing_state_files_fail_closed_to_warning(tmp_path):
    root = tmp_path / "broken"
    state_dir = root / "state"
    state_dir.mkdir(parents=True)
    (state_dir / "supervisor-state.json").write_text("{not json", encoding="utf-8")
    (state_dir / "tunnel-state.json").write_text("[]", encoding="utf-8")
    (state_dir / "drift-state.json").write_text("{corrupt", encoding="utf-8")
    # cert-lifecycle-state.json intentionally missing

    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(root)}), encoding="utf-8")

    report = collect(cfg, tmp_path / "nonexistent.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert report["exit_code"] == 1
    assert report["status"] == "WARN"
    assert report["ok"] is False
    assert report["supervisor"]["state"] == "corrupt"
    assert report["tunnel"]["state"] == "corrupt"
    assert report["drift"]["state"] == "corrupt"
    assert report["cert"]["state"] == "missing"
    assert all(report["components"][name]["status"] == "UNKNOWN" for name in _SEVEN)


def test_secret_patterns_redacted_if_present_in_state(tmp_path, monkeypatch):
    monkeypatch.setenv("NIMBUSOPS_TOKEN_PEPPER", "super-secret-pepper-value")
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    (root / "state" / "supervisor-state.json").write_text(
        json.dumps(
            {
                "components": {
                    "backend": {
                        "status": "ALERT",
                        "reason": "-----BEGIN EC PRIVATE KEY-----ABC-----END EC PRIVATE KEY----- NIMBUSOPS_TOKEN_PEPPER=super-secret-pepper-value",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(root)}), encoding="utf-8")
    dumped = json.dumps(collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1")))
    assert "PRIVATE KEY" not in dumped
    assert "NIMBUSOPS_TOKEN_PEPPER" not in dumped
    assert "super-secret-pepper-value" not in dumped


def test_default_config_with_env_and_human_output(tmp_path, monkeypatch, capsys):
    def _fail_run(*args, **kwargs):
        pytest.fail(f"forbidden live subprocess execution: {args}")

    monkeypatch.setattr(common, "run", _fail_run)
    monkeypatch.setattr(supervise, "run", _fail_run)
    root = tmp_path / "iso"
    _seed_healthy_state(root)

    rc = main(["--env", str(root)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "status=HEALTHY" in out


def test_corrupt_fields_in_valid_json_fail_closed_without_crash(tmp_path):
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    (root / "state" / "supervisor-state.json").write_text(
        json.dumps(
            {
                "components": {
                    "backend": {"status": "HEALTHY", "failures": "bad", "restarts": "not-a-list"},
                    "worker": "not-a-dict",
                    "frontend": {"status": "HEALTHY", "failures": True},
                }
            }
        ),
        encoding="utf-8",
    )
    template_cfg = json.loads(
        (REPO / "scripts" / "p0" / "always_on" / "config.template.json").read_text(encoding="utf-8")
    )
    template_cfg["state_root"] = str(root)
    template_cfg["thresholds"] = {"crash_loop_restarts": "bad", "renew_days": "nope"}
    cfg_dict = tmp_path / "cfg_dict.json"
    cfg_dict.write_text(json.dumps(template_cfg), encoding="utf-8")

    rep_dict = collect(cfg_dict, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert rep_dict["exit_code"] == 1
    assert rep_dict["supervisor"]["state"] == "corrupt"
    assert rep_dict["components"]["worker"]["status"] == "UNKNOWN"

    cfg_str = tmp_path / "cfg_str.json"
    cfg_str.write_text(
        json.dumps({"components": list(_SEVEN), "state_root": str(root)}),
        encoding="utf-8",
    )
    rep_str = collect(cfg_str, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert rep_str["exit_code"] == 1
    assert rep_str["supervisor"]["state"] == "corrupt"
    assert rep_str["components"]["frontend"]["failures"] == 0


def test_malformed_dict_and_mixed_components_fail_closed(tmp_path):
    root = tmp_path / "iso"
    _seed_healthy_state(root)

    cfg_mixed = tmp_path / "mixed.json"
    cfg_mixed.write_text(
        json.dumps({"components": ["backend", {"name": "worker", "probe": "http://127.0.0.1:1"}], "state_root": str(root)}),
        encoding="utf-8",
    )
    rep_mixed = collect(cfg_mixed, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert rep_mixed["exit_code"] == 2
    assert rep_mixed["ok"] is False
    assert "error" in rep_mixed

    cfg_malformed = tmp_path / "malformed.json"
    cfg_malformed.write_text(
        json.dumps({"components": [{"name": "backend"}], "state_root": str(root)}),
        encoding="utf-8",
    )
    rep_malformed = collect(cfg_malformed, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert rep_malformed["exit_code"] == 2
    assert rep_malformed["ok"] is False
    assert "error" in rep_malformed


def test_dict_key_secrets_and_key_names_redacted(tmp_path):
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    (root / "state" / "supervisor-state.json").write_text(
        json.dumps(
            {
                "components": {
                    "backend": {
                        "status": "ALERT",
                        "reason": {
                            "token": "raw-secret-123",
                            "api_key": "raw-api-key-456",
                            "password": "raw-password-789",
                            "secret": "raw-secret-abc",
                            "private_key": "raw-priv-def",
                            "NIMBUSOPS_TOKEN_PEPPER": "raw-pepper-ghi",
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(root)}), encoding="utf-8")
    dumped = json.dumps(collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1")))
    for leaked in (
        "raw-secret-123",
        "raw-api-key-456",
        "raw-password-789",
        "raw-secret-abc",
        "raw-priv-def",
        "raw-pepper-ghi",
        "NIMBUSOPS_TOKEN_PEPPER",
    ):
        assert leaked not in dumped


def test_restarting_and_warning_normalize_to_warn_not_unknown(tmp_path):
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    sup_state = json.loads((root / "state" / "supervisor-state.json").read_text(encoding="utf-8"))
    sup_state["components"]["backend"]["status"] = "RESTARTING"
    (root / "state" / "supervisor-state.json").write_text(json.dumps(sup_state), encoding="utf-8")

    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(root)}), encoding="utf-8")
    report = collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert report["supervisor"]["status"] == "WARN"
    assert report["status"] == "WARN"
    assert report["exit_code"] == 1


def test_empty_tunnel_state_reported_corrupt_not_missing(tmp_path):
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    (root / "state" / "tunnel-state.json").write_text("{}", encoding="utf-8")

    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(root)}), encoding="utf-8")
    report = collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert report["tunnel"]["state"] == "corrupt"
    assert report["tunnel"]["status"] == "UNKNOWN"


def test_cert_pem_expiry_and_lifecycle_actions(tmp_path, monkeypatch):
    root = tmp_path / "iso"
    _seed_healthy_state(root)
    server_pem = root / "pki" / "issued" / "server" / "server.pem"
    server_pem.parent.mkdir(parents=True, exist_ok=True)
    server_pem.write_text("stub-pem", encoding="utf-8")

    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"components": list(_SEVEN), "state_root": str(root)}), encoding="utf-8")

    # Expired on-disk PEM when cert-lifecycle-state.json is missing must still be UNHEALTHY (exit 2)
    (root / "state" / "cert-lifecycle-state.json").unlink()
    monkeypatch.setattr(status.pki, "days_remaining", lambda path: 0)
    rep_expired = collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert rep_expired["cert"]["status"] == "UNHEALTHY"
    assert rep_expired["exit_code"] == 2

    # Expiring within renew_days when cert-lifecycle-state.json is missing must be WARN (exit 1)
    monkeypatch.setattr(status.pki, "days_remaining", lambda path: 10)
    rep_expiring = collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
    assert rep_expiring["cert"]["status"] == "WARN"
    assert rep_expiring["exit_code"] == 1

    # ROLLBACK / OK and ALERT_7 / OK -> WARN (exit 1)
    monkeypatch.setattr(status.pki, "days_remaining", lambda path: 80)
    for act in ("ROLLBACK", "ALERT_7"):
        (root / "state" / "cert-lifecycle-state.json").write_text(
            json.dumps({"action": act, "result": "OK"}),
            encoding="utf-8",
        )
        rep = collect(cfg, tmp_path / "missing.sqlite3", Path("scripts/p0/tunnels.ps1"))
        assert rep["cert"]["status"] == "WARN"
        assert rep["exit_code"] == 1



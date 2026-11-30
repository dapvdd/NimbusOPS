"""Tests for scripts/p0/always_on/acceptance.py -- Task 12 (TDD)."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.p0.always_on.acceptance import (
    record_evidence,
    run_checks,
    verdict,
)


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


def test_evidence_sha_covers_canonical_record_without_sha_field(tmp_path):
    path = record_evidence(13, "PASS", [tmp_path / "a.bin"], tmp_path)
    row = json.loads(path.read_text().splitlines()[-1])
    unsigned = {k: v for k, v in row.items() if k != "sha256"}
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    assert row["sha256"] == hashlib.sha256(canonical).hexdigest()
    assert row["artifacts"] == [str(tmp_path / "a.bin")]


def test_gated_check_does_not_run_without_authorization(verdict_case, tmp_path):
    out = run_checks(verdict_case.cfg, tmp_path, gates=set())
    assert out[8]["result"] == "SKIPPED_GATED"
    assert out[7]["result"] == "SKIPPED_GATED"


def test_authorized_gate_still_never_synthesizes_pass(verdict_case, tmp_path):
    out = run_checks(verdict_case.cfg, tmp_path, gates={"reboot", "network_interruption"})
    assert out[8]["result"] != "PASS"
    assert out[8]["result"] != "SKIPPED_GATED"
    assert out[7]["result"] != "PASS"


def test_non_gated_checks_are_labeled_seams(verdict_case, tmp_path):
    out = run_checks(verdict_case.cfg, tmp_path, gates=set())
    for test_id in (1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13):
        assert out[test_id]["result"] == "ISOLATED_SEAM"


def test_seam_results_cannot_produce_full_verdict(verdict_case, tmp_path):
    out = run_checks(verdict_case.cfg, tmp_path, gates=set())
    results = {k: v["result"] for k, v in out.items()}
    cats = {k: True for k in ("reboot", "cert_lifecycle", "network", "tls", "telemetry", "recovery")}
    assert verdict(results, cats) == "PARTIALLY_HARDENED"


def test_direct_cli_verdict_works_from_repo_root(tmp_path):
    script = Path(__file__).resolve().parents[1] / "acceptance.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--verdict", "--evidence-dir", str(tmp_path)],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[3],
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["verdict"] == "BLOCKED"


def _run_acceptance_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    script = Path(__file__).resolve().parents[1] / "acceptance.py"
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


def test_direct_cli_check_labels_seams_and_records_evidence(tmp_path):
    env = tmp_path / "isolated"
    env.mkdir()
    evidence = tmp_path / "evidence"
    proc = _run_acceptance_cli(
        "--check", "3,4",
        "--env", str(env),
        "--evidence-dir", str(evidence),
        cwd=Path(__file__).resolve().parents[3],
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert set(payload["checks"]) == {"3", "4"}
    assert all(row["result"] == "ISOLATED_SEAM" for row in payload["checks"].values())
    rows = [
        json.loads(line)
        for line in (evidence / "evidence.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert {row["test_id"] for row in rows} == {3, 4}
    assert all(row["result"] != "PASS" for row in rows)
    assert all(str(env) in row["artifacts"] for row in rows)


def test_direct_cli_check_rejects_unknown_test_id(tmp_path):
    proc = _run_acceptance_cli(
        "--check", "3,99",
        "--evidence-dir", str(tmp_path),
        cwd=Path(__file__).resolve().parents[3],
    )
    assert proc.returncode != 0
    assert "unknown test id: 99" in proc.stderr.lower()


def test_direct_cli_check_rejects_missing_env(tmp_path):
    missing = tmp_path / "absent"
    proc = _run_acceptance_cli(
        "--check", "3",
        "--env", str(missing),
        "--evidence-dir", str(tmp_path),
        cwd=Path(__file__).resolve().parents[3],
    )
    assert proc.returncode != 0
    assert "--env path does not exist" in proc.stderr.lower()

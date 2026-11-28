"""Acceptance evidence recorder and verdict logic.

Consumes: evidence rows produced by status, drift, lifecycle, backup and operator gates.
Produces: record_evidence, verdict, run_checks, --verdict and bounded --check CLIs.
No result is synthesized from a mock; seam labels never count as PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

# ponytail: direct ``python acceptance.py`` invocation needs the repo root on sys.path; pytest supplies it elsewhere.
_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from scripts.p0.always_on.common import load_config, utc_now  # noqa: E402

TEST_IDS = tuple(range(1, 14))
CATEGORIES = ("reboot", "cert_lifecycle", "network", "tls", "telemetry", "recovery")
GATED_TESTS = {7: "network_interruption", 8: "reboot"}
_DEFAULT_CONFIG = Path(__file__).resolve().parent / "config.template.json"

PASS = "PASS"
SEAM = "ISOLATED_SEAM"
SKIPPED = "SKIPPED_GATED"
PENDING = "PENDING_LIVE_EVIDENCE"


def _utc_stamp() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def record_evidence(
    test_id: int,
    result: str,
    artifacts: list[Path],
    out_dir: Path,
) -> Path:
    """Append one canonical, self-hashed evidence row to ``evidence.jsonl``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    unsigned: dict[str, Any] = {
        "test_id": int(test_id),
        "result": str(result),
        "artifacts": [str(Path(item)) for item in artifacts],
        "utc": _utc_stamp(),
    }
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    row = dict(unsigned, sha256=hashlib.sha256(canonical).hexdigest())
    path = out / "evidence.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, ensure_ascii=True) + "\n")
    return path


def verdict(results: dict[int, str], categories: dict[str, bool]) -> str:
    """Return the only three allowed verdicts; SEAM/SKIPPED never pass."""
    if set(results) != set(TEST_IDS) or set(categories) != set(CATEGORIES):
        return "BLOCKED"
    if all(results[test_id] == PASS for test_id in TEST_IDS) and all(
        categories[name] is True for name in CATEGORIES
    ):
        return "ALWAYS_ON_ACCEPTANCE_PASSED"
    return "PARTIALLY_HARDENED"


def run_checks(config_path: Path, out_dir: Path, gates: set[str]) -> dict[int, dict[str, str]]:
    """Label each check without executing it.

    ponytail: an evidence-labeling dispatcher, not a test executor. Add real
    executors only when their gates are authorized; never label a seam PASS.
    """
    load_config(Path(config_path))
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    authorized = set(gates)
    results: dict[int, dict[str, str]] = {}
    for test_id in TEST_IDS:
        if test_id in GATED_TESTS:
            gate = GATED_TESTS[test_id]
            if gate in authorized:
                results[test_id] = {
                    "result": PENDING,
                    "reason": f"gate {gate} authorized; live evidence not yet recorded",
                }
            else:
                results[test_id] = {
                    "result": SKIPPED,
                    "reason": f"gate {gate} not authorized",
                }
        else:
            results[test_id] = {
                "result": SEAM,
                "reason": "isolated seam; real evidence required for PASS",
            }
    return results


def _default_evidence_dir() -> Path:
    return Path(tempfile.gettempdir()) / "opencode" / "always-on"


def _read_evidence(path: Path) -> dict[int, dict[str, Any]]:
    """Return the latest row per test id from an evidence JSONL file."""
    latest: dict[int, dict[str, Any]] = {}
    if not path.exists():
        return latest
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        latest[int(row["test_id"])] = row
    return latest


def _all_pass(rows: dict[int, dict[str, Any]], test_ids: tuple[int, ...]) -> bool:
    return all(rows.get(test_id, {}).get("result") == PASS for test_id in test_ids)


def _categories_from(rows: dict[int, dict[str, Any]]) -> dict[str, bool]:
    return {
        "reboot": _all_pass(rows, (8,)),
        "cert_lifecycle": _all_pass(rows, (3, 4)),
        "network": _all_pass(rows, (7,)),
        "tls": _all_pass(rows, (2,)),
        "telemetry": _all_pass(rows, (11,)),
        "recovery": _all_pass(rows, (5, 6, 10, 13)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Always-on acceptance evidence and verdict.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verdict", action="store_true", help="Print the verdict from recorded evidence.")
    mode.add_argument("--check", metavar="IDS", help="Comma-separated test ids to label and record.")
    parser.add_argument("--env", type=Path, help="Isolated rehearsal root recorded as an evidence artifact.")
    parser.add_argument("--gates", default="", help="Comma-separated authorized gate ids.")
    parser.add_argument("--evidence-dir", type=Path, default=_default_evidence_dir())
    args = parser.parse_args(argv)

    if args.env is not None and not args.env.exists():
        parser.error(f"--env path does not exist: {args.env}")

    gates: set[str] = set()
    for raw in args.gates.split(","):
        token = raw.strip()
        if not token:
            continue
        if token not in set(GATED_TESTS.values()):
            parser.error(f"unknown gate id: {token}")
        gates.add(token)

    if args.check is not None:
        test_ids: list[int] = []
        for raw in args.check.split(","):
            token = raw.strip()
            if not token:
                continue
            try:
                test_id = int(token)
            except ValueError:
                parser.error(f"invalid test id: {token}")
            if test_id not in TEST_IDS:
                parser.error(f"unknown test id: {token}")
            test_ids.append(test_id)
        if not test_ids:
            parser.error("--check requires at least one test id")
        labels = run_checks(_DEFAULT_CONFIG, args.env or args.evidence_dir, gates)
        artifacts = [args.env] if args.env is not None else []
        payload: dict[str, Any] = {
            "checks": {str(test_id): labels[test_id] for test_id in test_ids},
            "evidence_dir": str(args.evidence_dir),
        }
        if args.env is not None:
            payload["env"] = str(args.env)
        for test_id in test_ids:
            record_evidence(test_id, labels[test_id]["result"], artifacts, args.evidence_dir)
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    if not args.verdict:
        parser.print_usage(sys.stderr)
        return 2
    rows = _read_evidence(args.evidence_dir / "evidence.jsonl")
    results = {
        test_id: row["result"]
        for test_id, row in rows.items()
        if test_id in TEST_IDS
    }
    categories = _categories_from(rows)
    print(
        json.dumps(
            {"verdict": verdict(results, categories), "results": results, "categories": categories},
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

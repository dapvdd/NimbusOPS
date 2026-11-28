"""Read-only aggregate status CLI for the always-on operator harness.

Consumes persisted JSON state from Supervisor, Tunnel Watchdog, Cert Lifecycle,
and Clock Drift Gate, plus read-only cert expiry inspection. Never runs probes,
subprocesses, DB writes, or state mutations.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

import scripts.p0.always_on.common as common
import scripts.p0.always_on.pki as pki
import scripts.p0.always_on.supervise as supervise
from scripts.p0.always_on.common import REPO, utc_now

Supervisor = supervise.Supervisor

_DEFAULT_CONFIG = REPO / "scripts" / "p0" / "always_on" / "config.template.json"
_DEFAULT_TUNNELS_SCRIPT = REPO / "scripts" / "p0" / "tunnels.ps1"
_DESIRED_TUNNELS = ("reverse-28443", "local-53077")

_PEM_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_SECRET_KV_RE = re.compile(
    r"(?i)\b(NIMBUSOPS_TOKEN_PEPPER|token|secret|password|api_key)\s*[:=]\s*\S+"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+\S+")

_SEVERITY = {
    "HEALTHY": 0,
    "OK": 0,
    "WARN": 1,
    "WARNING": 1,
    "UNKNOWN": 1,
    "RESTARTING": 1,
    "UNHEALTHY": 2,
    "BLOCKED": 2,
    "ALERT": 2,
    "ESCALATED": 2,
    "FAIL": 2,
}


def _severity(label: Any) -> int:
    if not isinstance(label, str):
        return 1
    return _SEVERITY.get(label.strip().upper(), 1)


def _worst_status(*labels: str) -> str:
    sev = max((_severity(x) for x in labels), default=1)
    if sev >= 2:
        return "UNHEALTHY"
    if sev == 1:
        return "WARN" if any(x == "WARN" for x in labels) else "UNKNOWN"
    return "HEALTHY"


def _scrub_str(text: str) -> str:
    cleaned = _PEM_KEY_RE.sub("[REDACTED]", text)
    cleaned = cleaned.replace("PRIVATE KEY", "[REDACTED]")
    cleaned = _SECRET_KV_RE.sub(lambda m: f"{m.group(1)}=[REDACTED]", cleaned)
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    cleaned = cleaned.replace("NIMBUSOPS_TOKEN_PEPPER", "[REDACTED]")
    pepper = os.environ.get("NIMBUSOPS_TOKEN_PEPPER", "")
    if pepper and len(pepper) >= 4:
        cleaned = cleaned.replace(pepper, "[REDACTED]")
    return cleaned


def _redact(value: Any) -> Any:
    if isinstance(value, str):
        return _scrub_str(value)
    if isinstance(value, dict):
        return {str(k): _redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, tuple):
        return [_redact(item) for item in value]
    return value


def _resolve_state_file(state_root: Path, filename: str) -> Path:
    primary = state_root / "state" / filename
    if primary.exists():
        return primary
    fallback = state_root / filename
    if fallback.exists():
        return fallback
    return primary


def _read_json_safe(path: Path) -> tuple[str, dict[str, Any]]:
    if not path.exists():
        return "missing", {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "corrupt", {}
    if not isinstance(parsed, dict):
        return "corrupt", {}
    return "ok", parsed


def _resolve_state_root(cfg: dict[str, Any], env_root: Path | None) -> Path:
    if env_root is not None:
        return Path(env_root)
    state_root_raw = cfg.get("state_root")
    if isinstance(state_root_raw, str) and state_root_raw.strip():
        return Path(state_root_raw)
    if cfg.get("isolated") and isinstance(cfg.get("root"), str) and cfg["root"].strip():
        return Path(cfg["root"])
    return Path(common.ROOT)


def _collect_supervisor(
    cfg: dict[str, Any],
    state_root: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], str]:
    sf = _resolve_state_file(state_root, "supervisor-state.json")
    file_state, raw_data = _read_json_safe(sf)
    raw_components = cfg.get("components", [])

    if not isinstance(raw_components, list):
        return (
            {
                "status": "UNKNOWN",
                "state": "corrupt",
                "state_file": str(sf),
                "components": {},
            },
            {},
            "invalid components configuration",
        )

    if all(isinstance(item, str) for item in raw_components):
        persisted = raw_data.get("components", {}) if file_state == "ok" else {}
        if not isinstance(persisted, dict):
            persisted = {}
            file_state = "corrupt"
        comps: dict[str, dict[str, Any]] = {}
        for name in raw_components:
            entry = persisted.get(name, {})
            if not isinstance(entry, dict):
                entry = {}
            comps[name] = {
                "status": entry.get("status", "UNKNOWN"),
                "failures": int(entry.get("failures", 0)) if isinstance(entry.get("failures"), int) else 0,
                "delay_s": entry.get("delay_s", 0),
                "restarts_in_window": len(entry.get("restarts", []))
                if isinstance(entry.get("restarts"), list)
                else 0,
                "last_probe": entry.get("last_probe"),
                "last_action": entry.get("last_action"),
                "reason": entry.get("reason"),
            }
    else:
        dict_entries = [item for item in raw_components if isinstance(item, dict)]
        sup = Supervisor({**cfg, "components": dict_entries}, state_file=sf)
        snap = sup.status()
        comps = dict(snap.get("components", {}))
        persisted = raw_data.get("components", {}) if file_state == "ok" else {}
        if isinstance(persisted, dict):
            for name, details in comps.items():
                entry = persisted.get(name, {})
                if isinstance(entry, dict) and entry.get("reason"):
                    details["reason"] = entry.get("reason")

    if file_state != "ok":
        for details in comps.values():
            details["status"] = "UNKNOWN"
        sup_status = "UNKNOWN"
    elif not comps:
        sup_status = "UNKNOWN"
    else:
        sup_status = _worst_status(*(str(d.get("status", "UNKNOWN")) for d in comps.values()))

    return (
        {
            "status": sup_status,
            "state": file_state,
            "state_file": str(sf),
            "utc": raw_data.get("utc") if file_state == "ok" else None,
            "components": comps,
        },
        comps,
        "",
    )


def _collect_tunnel(state_root: Path) -> dict[str, Any]:
    sf = _resolve_state_file(state_root, "tunnel-state.json")
    file_state, raw_data = _read_json_safe(sf)
    if file_state != "ok":
        return {
            "status": "UNKNOWN",
            "state": file_state,
            "state_file": str(sf),
            "tunnels": {},
        }

    tunnels_raw = raw_data.get("tunnels", {})
    if not isinstance(tunnels_raw, dict) or not tunnels_raw:
        return {
            "status": "UNKNOWN",
            "state": "corrupt" if not isinstance(tunnels_raw, dict) else "missing",
            "state_file": str(sf),
            "tunnels": {},
        }

    desired = raw_data.get("desired_endpoints")
    if isinstance(desired, list) and desired and all(isinstance(x, str) for x in desired):
        endpoints = list(dict.fromkeys([*desired, *tunnels_raw.keys()]))
    else:
        endpoints = list(dict.fromkeys([*_DESIRED_TUNNELS, *tunnels_raw.keys()]))

    tunnels_out: dict[str, dict[str, Any]] = {}
    worst_sev = 0
    for name in endpoints:
        entry = tunnels_raw.get(name)
        if not isinstance(entry, dict):
            tunnels_out[name] = {"name": name, "label": "UNKNOWN"}
            worst_sev = max(worst_sev, 1)
            continue
        label = str(entry.get("label", "UNKNOWN"))
        tunnels_out[name] = {
            "name": name,
            "label": label,
            "failures": entry.get("failures", 0),
            "last_success_utc": entry.get("last_success_utc"),
        }
        if label in ("UNHEALTHY_OR_DUPLICATE", "NOT_RUNNING"):
            worst_sev = max(worst_sev, 2)
        elif label != "HEALTHY":
            worst_sev = max(worst_sev, 1)

    t_status = "UNHEALTHY" if worst_sev >= 2 else ("UNKNOWN" if worst_sev == 1 else "HEALTHY")
    return {
        "status": t_status,
        "state": file_state,
        "state_file": str(sf),
        "utc": raw_data.get("utc"),
        "tunnels": tunnels_out,
    }


def _collect_cert(cfg: dict[str, Any], state_root: Path) -> dict[str, Any]:
    sf = _resolve_state_file(state_root, "cert-lifecycle-state.json")
    file_state, raw_data = _read_json_safe(sf)
    thresholds = cfg.get("thresholds", {}) if isinstance(cfg.get("thresholds"), dict) else {}
    renew_days = int(thresholds.get("renew_days", 30))

    issuing_pem = state_root / "pki" / "issuing" / "issuing.pem"
    server_pem = state_root / "pki" / "issued" / "server" / "server.pem"
    issuing_days: int | None = None
    server_days: int | None = None
    cert_parse_error = False
    for attr, path in (("issuing", issuing_pem), ("server", server_pem)):
        if path.is_file():
            try:
                days = pki.days_remaining(path)
                if attr == "issuing":
                    issuing_days = days
                else:
                    server_days = days
            except Exception:
                cert_parse_error = True

    if file_state != "ok":
        status_label = "UNHEALTHY" if cert_parse_error else "UNKNOWN"
        return {
            "status": status_label,
            "state": file_state,
            "state_file": str(sf),
            "issuing_days": issuing_days,
            "server_days": server_days,
        }

    action = str(raw_data.get("action", "UNKNOWN"))
    result = str(raw_data.get("result", "UNKNOWN"))
    if cert_parse_error or action == "VERIFY_FAILED" or result in ("FAIL", "ALERT"):
        status_label = "UNHEALTHY"
    elif action in ("ALERT_7", "ALERT_14", "ROLLBACK"):
        status_label = "WARN"
    elif action in ("ACTIVATE", "RENEW", "OK") and result == "OK":
        status_label = "HEALTHY"
    else:
        status_label = "UNKNOWN"

    for days in (issuing_days, server_days):
        if days is None:
            continue
        if days <= 0:
            status_label = "UNHEALTHY"
        elif days <= renew_days and _severity(status_label) < 1:
            status_label = "WARN"

    return {
        "status": status_label,
        "state": file_state,
        "state_file": str(sf),
        "utc": raw_data.get("utc"),
        "action": action,
        "result": result,
        "issuing_days": issuing_days,
        "server_days": server_days,
    }


def _collect_drift(state_root: Path) -> dict[str, Any]:
    sf = _resolve_state_file(state_root, "drift-state.json")
    file_state, raw_data = _read_json_safe(sf)
    if file_state != "ok":
        return {
            "status": "UNKNOWN",
            "state": file_state,
            "state_file": str(sf),
        }

    raw_status = str(raw_data.get("status", "UNKNOWN")).upper()
    if raw_status in ("OK", "HEALTHY"):
        drift_status = "HEALTHY"
    elif raw_status == "WARN":
        drift_status = "WARN"
    elif raw_status == "BLOCKED":
        drift_status = "UNHEALTHY"
    else:
        drift_status = "UNKNOWN"

    return {
        "status": drift_status,
        "raw_status": raw_status,
        "state": file_state,
        "state_file": str(sf),
        "offset_s": raw_data.get("offset_s"),
        "source": raw_data.get("source"),
        "threshold_s": raw_data.get("threshold_s"),
        "blocked_operation": raw_data.get("blocked_operation"),
        "utc_timestamp": raw_data.get("utc_timestamp"),
    }


def collect(
    config_path: Path,
    db_path: Path,
    tunnels_script: Path,
    env_root: Path | None = None,
) -> dict[str, Any]:
    """Collect read-only aggregate status across supervisor, tunnel, cert, and drift state."""
    cfg_path = Path(config_path)
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            raise ValueError("config root must be a JSON object")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return _redact(
            {
                "ok": False,
                "status": "UNHEALTHY",
                "exit_code": 2,
                "mode": "read-only",
                "utc": utc_now().isoformat(),
                "error": f"config load failed: {exc}",
                "components": {},
            }
        )

    state_root = _resolve_state_root(cfg, env_root)
    sup_section, components, cfg_err = _collect_supervisor(cfg, state_root)
    tunnel_section = _collect_tunnel(state_root)
    cert_section = _collect_cert(cfg, state_root)
    drift_section = _collect_drift(state_root)

    if "tunnel" in components:
        sup_tunnel_status = str(components["tunnel"].get("status", "UNKNOWN"))
        merged_tunnel_status = _worst_status(sup_tunnel_status, tunnel_section["status"])
        components["tunnel"]["status"] = merged_tunnel_status
        components["tunnel"]["watchdog"] = {
            "status": tunnel_section["status"],
            "tunnels": tunnel_section.get("tunnels", {}),
        }

    if "proxy" in components and cert_section["status"] in ("WARN", "UNHEALTHY"):
        components["proxy"]["cert_status"] = cert_section["status"]

    all_statuses = [
        sup_section["status"],
        tunnel_section["status"],
        cert_section["status"],
        drift_section["status"],
        *(str(c.get("status", "UNKNOWN")) for c in components.values()),
    ]
    max_sev = max((_severity(s) for s in all_statuses), default=1)
    if cfg_err:
        max_sev = max(max_sev, 2)

    if max_sev >= 2:
        overall_status, ok, exit_code = "UNHEALTHY", False, 2
    elif max_sev == 1:
        overall_status, ok, exit_code = "WARN", False, 1
    else:
        overall_status, ok, exit_code = "HEALTHY", True, 0

    report: dict[str, Any] = {
        "ok": ok,
        "status": overall_status,
        "exit_code": exit_code,
        "mode": "read-only",
        "utc": utc_now().isoformat(),
        "state_root": str(state_root),
        "db_path": str(db_path),
        "tunnels_script": str(tunnels_script),
        "components": components,
        "supervisor": sup_section,
        "tunnel": tunnel_section,
        "cert": cert_section,
        "drift": drift_section,
    }
    if cfg_err:
        report["error"] = cfg_err
    return _redact(report)


def _exit_code_from_report(report: dict[str, Any]) -> int:
    if isinstance(report.get("exit_code"), int) and not isinstance(report.get("exit_code"), bool):
        return int(report["exit_code"])
    status_val = report.get("status")
    if isinstance(status_val, str):
        sev = _severity(status_val)
        return sev
    if "ok" in report:
        return 0 if report["ok"] else 2
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aggregate read-only status for always-on harness.")
    parser.add_argument(
        "--config",
        type=Path,
        default=_DEFAULT_CONFIG,
        help="Path to always-on JSON config.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit aggregate status report as JSON.",
    )
    parser.add_argument(
        "--env",
        type=Path,
        default=None,
        help="Isolated rehearsal root directory (overrides default ProgramData state root).",
    )
    args = parser.parse_args(argv)

    db_path = Path(args.env) / "demo-copy.sqlite3" if args.env is not None else Path(common.ROOT) / "demo.sqlite3"
    if args.env is not None:
        report = collect(args.config, db_path, _DEFAULT_TUNNELS_SCRIPT, env_root=args.env)
    else:
        report = collect(args.config, db_path, _DEFAULT_TUNNELS_SCRIPT)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status_label = report.get("status") or ("HEALTHY" if report.get("ok") else "UNHEALTHY")
        print(f"status={status_label}")
        for name, entry in (report.get("components") or {}).items():
            comp_status = entry.get("status", "UNKNOWN") if isinstance(entry, dict) else entry
            print(f"  {name}: {comp_status}")

    return _exit_code_from_report(report)


if __name__ == "__main__":
    raise SystemExit(main())

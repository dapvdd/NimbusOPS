"""Agent main loop: enroll (once), then heartbeat + telemetry cycles.

Graceful shutdown on SIGINT/SIGTERM. No inbound ports. Normal mode executes
approved Docker operations; telemetry-only mode disables all Docker paths.
"""

from __future__ import annotations

import json
import logging
import pathlib
import signal
import socket
import sys
import threading
import time

from . import __version__
from .client import AuthError, Sender
from .config import (
    DEFAULT_INTERVAL,
    DEFAULT_SERVER_URL,
    Config,
    ConfigError,
    Identity,
    backup_identity,
    collect_host_info,
    load_identity,
    restore_backup,
    save_identity,
)
from .telemetry import collect_telemetry, host_info_snapshot
from .worker import CommandWorker, FileOutcomeStore, SenderCommandAdapter

logger = logging.getLogger("nimbusops.agent")

_stop = {"requested": False}


def request_stop(_signum, _frame) -> None:
    _stop["requested"] = True


def install_signal_handlers() -> None:
    signal.signal(signal.SIGINT, request_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, request_stop)


def run_reenroll(
    state_path: pathlib.Path,
    token: str,
    server_url: str,
    agent_mode: str | None,
    hostname: str | None = None,
    ca_bundle: str | None = None,
) -> int:
    """Task 2.1: one-shot re-enroll.

    Exit codes:
      0: success (identity written, heartbeat verified, backup removed)
      2: failure (preconditions failed or server rejected; original restored)
    """
    token = (token or "").strip()
    if not token:
        print("nimbusops-agent: reenroll requires a bootstrap token", file=sys.stderr)
        return 2

    state_path = pathlib.Path(state_path)
    backup_path = backup_identity(state_path, prefix="agent.json.pre-reenroll-")

    sender = Sender(
        server_url=server_url,
        host_id="pending-reenroll",
        ca_bundle=ca_bundle,
        agent_token="",
    )
    try:
        ok, result = sender.enroll(
            hostname=hostname or socket.gethostname(),
            bootstrap_token=token,
            info={"agent_mode": agent_mode} if agent_mode else {},
        )
        if not ok or not isinstance(result, dict):
            print("nimbusops-agent: reenrollment rejected by server", file=sys.stderr)
            if backup_path:
                restore_backup(state_path, backup_path)
            return 2

        new_identity = Identity(host_id=result["host_id"], agent_token=result["agent_token"])
        save_identity(state_path, new_identity)

        # Verify heartbeat with new credential
        verify_sender = Sender(
            server_url=server_url,
            host_id=new_identity.host_id,
            ca_bundle=ca_bundle,
            agent_token=new_identity.agent_token,
        )
        try:
            info = host_info_snapshot()
            if agent_mode:
                info["agent_mode"] = agent_mode
            hb_ok, _detail = verify_sender.send_heartbeat(info)
            if not hb_ok:
                print("nimbusops-agent: heartbeat verification failed after re-enroll", file=sys.stderr)
                if backup_path:
                    restore_backup(state_path, backup_path)
                return 2
        finally:
            verify_sender.close()

        # Success: remove backup
        if backup_path:
            try:
                backup_path.unlink()
            except OSError:
                pass
        return 0
    except Exception as exc:
        print(f"nimbusops-agent: reenroll error: {type(exc).__name__}", file=sys.stderr)
        if backup_path:
            restore_backup(state_path, backup_path)
        return 2
    finally:
        sender.close()


def run_apply_credential_file(
    state_path: pathlib.Path,
    candidate_path: pathlib.Path,
    server_url: str,
    agent_mode: str | None = None,
    ca_bundle: str | None = None,
) -> int:
    """Task 2.2: apply a candidate credential file.

    Exit codes:
      0: verified + identity replaced + candidate + backup removed
      1: network failure (everything kept)
      2: precondition failure (missing identity, candidate == state, malformed JSON, etc.)
      3: server 401/403 (everything kept, candidate kept for retry)
    """
    state_path = pathlib.Path(state_path).resolve()
    candidate_path = pathlib.Path(candidate_path).resolve()

    if state_path == candidate_path:
        print("nimbusops-agent: candidate file cannot be the same as state file", file=sys.stderr)
        return 2

    current_identity = load_identity(state_path)
    if current_identity is None:
        print(f"nimbusops-agent: state file does not exist or is invalid: {state_path}", file=sys.stderr)
        return 2

    if not candidate_path.is_file():
        print(f"nimbusops-agent: candidate file not found: {candidate_path}", file=sys.stderr)
        return 2

    try:
        cand_data = json.loads(candidate_path.read_text(encoding="utf-8"))
        if not isinstance(cand_data, dict):
            raise ValueError("not a JSON object")
        new_token = cand_data.get("agent_token")
        if not new_token or not isinstance(new_token, str):
            raise ValueError("missing agent_token")
    except Exception as exc:
        print(f"nimbusops-agent: malformed candidate credential file: {type(exc).__name__}", file=sys.stderr)
        return 2

    backup_path = backup_identity(state_path, prefix="agent.json.pre-apply-")

    # Send one heartbeat with candidate token to verify
    verify_sender = Sender(
        server_url=server_url,
        host_id=current_identity.host_id,
        ca_bundle=ca_bundle,
        agent_token=new_token,
    )
    try:
        info = host_info_snapshot()
        if agent_mode:
            info["agent_mode"] = agent_mode
        try:
            hb_ok, detail = verify_sender.send_heartbeat(info)
        except AuthError as exc:
            print(f"nimbusops-agent: credentials rejected by server: {exc}", file=sys.stderr)
            if backup_path:
                try:
                    backup_path.unlink()
                except OSError:
                    pass
            return 3

        if not hb_ok:
            print(f"nimbusops-agent: network failure verifying credential: {detail}", file=sys.stderr)
            if backup_path:
                try:
                    backup_path.unlink()
                except OSError:
                    pass
            return 1

        # Verified! Update state file
        new_identity = Identity(host_id=current_identity.host_id, agent_token=new_token)
        save_identity(state_path, new_identity)

        # Remove candidate and backup files
        try:
            candidate_path.unlink()
        except OSError:
            pass
        if backup_path:
            try:
                backup_path.unlink()
            except OSError:
                pass
        return 0
    finally:
        verify_sender.close()


def ensure_enrolled(cfg: Config) -> tuple[Identity, bool]:
    """Return (identity, created_now). Enrolls when no stored identity exists."""
    identity = load_identity(cfg.state_file)
    if identity is not None:
        return identity, False

    sender = Sender(
        server_url=cfg.server_url,
        host_id="pending-enrollment",
        ca_bundle=cfg.ca_bundle,
        agent_token=cfg.enrollment_token,
    )
    try:
        ok, result = sender.enroll(
            hostname=cfg.hostname or socket.gethostname(),
            enrollment_token=cfg.enrollment_token,
            bootstrap_token=cfg.bootstrap_token or None,
            info=collect_host_info(cfg),
        )
    finally:
        sender.close()
    if not ok:
        raise RuntimeError(f"enrollment failed: {result}")
    identity = Identity(host_id=result["host_id"], agent_token=result["agent_token"])
    save_identity(cfg.state_file, identity)
    logger.info("enrolled as host_id=%s (identity saved to %s)", identity.host_id, cfg.state_file)
    return identity, True


def run_cycle(
    sender: Sender, worker: CommandWorker | None = None, *, telemetry_only: bool = False,
    inventory_executor=None,
) -> tuple[bool, str]:
    """One heartbeat + telemetry (+ optional command poll) cycle.

    In the long-running loop the worker runs on its own thread (see run()),
    so a 120s image pull can never block heartbeat/telemetry; run_cycle is
    then called with worker=None. --once keeps the synchronous poll.
    """
    info = host_info_snapshot()
    info["agent_mode"] = "telemetry-only" if telemetry_only else "executor"
    # Phase 5 (FR-03): attach a read-only, managed-only docker inventory
    # snapshot when Docker is available; heartbeat stays inventory-less when
    # it is not (additive). An incomplete inventory (malformed/truncated
    # rows) is attached with incomplete=true rather than hidden.
    if not telemetry_only:
        try:
            if inventory_executor is None:
                from .docker_exec import DockerExecutor
                inventory_executor = DockerExecutor()
            inv = inventory_executor.inventory()
            result = inv.get("result")
            if isinstance(result, dict) and "containers" in result:
                info["inventory"] = result
        except Exception as exc:  # inventory never breaks the monitoring loop
            logger.debug("inventory unavailable: %s", exc)
    ok_hb, detail_hb = sender.send_heartbeat(info)
    telemetry = collect_telemetry()
    ok_t, detail_t = sender.send_telemetry(telemetry)

    detail = f"heartbeat: {detail_hb}; telemetry: {detail_t}"
    if worker is not None and not telemetry_only:
        try:
            outcome = worker.poll_once()
            detail += f"; commands: {outcome.value}"
        except AuthError:
            raise
        except Exception as exc:  # command failures never kill monitoring
            detail += f"; commands: {type(exc).__name__}: {exc}"
    return ok_hb and ok_t, detail


def run(cfg: Config) -> int:
    install_signal_handlers()
    try:
        identity, created = ensure_enrolled(cfg)
    except AuthError as exc:
        logger.error("enrollment rejected: %s", exc)
        return 2
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 2

    if created:
        pass  # Freshly enrolled; continue into main loop.

    # docker_enabled verdicts expire: at most ~3 heartbeat intervals old.
    sender = Sender(
        server_url=cfg.server_url, host_id=identity.host_id,
        agent_token=identity.agent_token, ca_bundle=cfg.ca_bundle,
        docker_enabled_ttl=max(90.0, cfg.interval * 3),
    )
    # Docker integration is optional: monitoring runs whether or not Docker works.
    worker = None
    inventory_executor = None
    if not cfg.telemetry_only:
        from .docker_exec import DockerExecutor

        inventory_executor = DockerExecutor()
        # Pending operation outcomes survive restarts in a journal beside the
        # identity file. Telemetry-only agents never create a worker or journal.
        # A corrupt journal is quarantined inside FileOutcomeStore; an
        # unreadable one disables Docker execution (fail-closed) but must
        # never kill heartbeat/telemetry.
        journal = cfg.state_file.with_name("pending-results.json")
        try:
            store = FileOutcomeStore(journal)
        except Exception as exc:  # noqa: BLE001 - monitoring must survive
            logger.error(
                "outcome journal unavailable (%s); Docker execution disabled, "
                "heartbeat/telemetry continue", type(exc).__name__,
            )
            store = None
        if store is not None:
            worker = CommandWorker(
                http=SenderCommandAdapter(sender),
                executor=DockerExecutor(),
                outcome_store=store,
            )
    logger.info(
        "agent %s started: server=%s interval=%.1fs state=%s",
        __version__, cfg.server_url, cfg.interval, cfg.state_file,
    )
    exit_code = 0
    # Command execution (incl. a bounded 120s pull) runs on its own thread
    # so heartbeat/telemetry keep their cadence during long operations.
    # The worker waits for the first heartbeat verdict before polling.
    heartbeat_ready = threading.Event()
    worker_state: dict = {"exit_code": 0}

    def _worker_loop() -> None:
        poll_interval = max(1.0, min(cfg.interval, 10.0))
        while not _stop["requested"]:
            if not heartbeat_ready.wait(timeout=0.5):
                continue
            try:
                worker.poll_once()  # type: ignore[union-attr]
            except AuthError:
                logger.error("credentials rejected in command worker, stopping")
                worker_state["exit_code"] = 3
                _stop["requested"] = True
                return
            except Exception as exc:  # command failures never kill monitoring
                logger.warning("command poll failed: %s: %s", type(exc).__name__, exc)
            deadline = time.monotonic() + poll_interval
            while not _stop["requested"] and time.monotonic() < deadline:
                time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))

    worker_thread = None
    if worker is not None and not cfg.once:
        worker_thread = threading.Thread(
            target=_worker_loop, name="nimbusops-command-worker", daemon=True
        )
        worker_thread.start()
    try:
        while not _stop["requested"]:
            started = time.monotonic()
            try:
                # --once: synchronous poll (single cycle, then exit).
                # Long-running: worker thread polls; this loop only reports.
                ok, detail = run_cycle(
                    sender,
                    worker if cfg.once else None,
                    telemetry_only=cfg.telemetry_only,
                    inventory_executor=inventory_executor,
                )
                heartbeat_ready.set()
                if not ok:
                    logger.warning("cycle incomplete: %s", detail)
            except AuthError as exc:
                logger.error("credentials rejected, stopping: %s", exc)
                exit_code = 3
                break
            if cfg.once:
                exit_code = 0 if ok else 1
                break
            elapsed = time.monotonic() - started
            wait = max(0.0, cfg.interval - elapsed)
            deadline = time.monotonic() + wait
            while not _stop["requested"] and time.monotonic() < deadline:
                time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))
        if worker_state["exit_code"]:
            exit_code = worker_state["exit_code"]
    finally:
        _stop["requested"] = True
        if worker_thread is not None:
            worker_thread.join(timeout=2.0)
        sender.close()
        logger.info("agent stopped (exit=%d)", exit_code)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="nimbusops-agent", description="NimbusOps host agent", allow_abbrev=False)
    parser.add_argument("--server-url", default=None, help="Control server base URL")
    parser.add_argument("--hostname", default=None, help="Exact dashboard-selected enrollment hostname")
    parser.add_argument("--ca-bundle", default=None, help="Absolute PEM CA bundle for control-plane TLS")
    # NOTE: there is deliberately no --enrollment-token / --bootstrap-token
    # argv option: process arguments are world-readable. Tokens come from
    # the environment or a token file only.
    parser.add_argument(
        "--enrollment-token-file",
        default=None,
        help="Path to a file containing the legacy enrollment token",
    )
    parser.add_argument(
        "--allow-insecure-http",
        action="store_true",
        help="DEV ONLY: allow plain HTTP to a non-loopback server (credentials exposed)",
    )
    parser.add_argument(
        "--bootstrap-token-file",
        default=None,
        help="Path to a file containing a single-use bootstrap enrollment token (preferred)",
    )
    parser.add_argument("--interval", type=float, default=None, help="Sampling interval seconds")
    parser.add_argument("--state-file", default=None, help="Path for identity storage")
    parser.add_argument("--once", action="store_true", help="Run one cycle and exit (testing)")
    parser.add_argument("--telemetry-only", action="store_true", help="Disable Docker inventory and operation execution/polling")
    parser.add_argument("--reenroll", action="store_true", help="Run one-shot re-enrollment and exit")
    parser.add_argument("--apply-credential-file", default=None, help="Apply a candidate credential file and exit")
    args = parser.parse_args(argv)

    import os

    # RC2 F01: the bootstrap token is a high-value single-use secret. Read it
    # from the environment or a file, never from argv (process arguments are
    # world-readable on common POSIX systems and appear in process listings).
    bootstrap_token = os.environ.get("NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN", "").strip()
    if args.bootstrap_token_file:
        if bootstrap_token:
            print(
                "nimbusops-agent: invalid configuration: set only one of "
                "NIMBUSOPS_AGENT_BOOTSTRAP_TOKEN or --bootstrap-token-file",
                file=sys.stderr,
            )
            return 2
        try:
            bootstrap_token = pathlib.Path(args.bootstrap_token_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            print(
                f"nimbusops-agent: invalid configuration: cannot read bootstrap token file: {type(exc).__name__}",
                file=sys.stderr,
            )
            return 2
        if not bootstrap_token:
            print("nimbusops-agent: invalid configuration: bootstrap token file is empty", file=sys.stderr)
            return 2

    enrollment_token = os.environ.get("NIMBUSOPS_AGENT_ENROLLMENT_TOKEN", "").strip()
    if args.enrollment_token_file:
        if enrollment_token:
            print(
                "nimbusops-agent: invalid configuration: set only one of "
                "NIMBUSOPS_AGENT_ENROLLMENT_TOKEN or --enrollment-token-file",
                file=sys.stderr,
            )
            return 2
        try:
            enrollment_token = pathlib.Path(args.enrollment_token_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            print(
                f"nimbusops-agent: invalid configuration: cannot read enrollment token file: {type(exc).__name__}",
                file=sys.stderr,
            )
            return 2
        if not enrollment_token:
            print("nimbusops-agent: invalid configuration: enrollment token file is empty", file=sys.stderr)
            return 2

    # The onboarding wizard and the reviewed wrapper already speak
    # NIMBUSOPS_AGENT_MODE; honor it in the agent itself so a manual run
    # (e.g. Windows CMD, where no wrapper translates it to a flag) cannot
    # silently fall back to executor. --telemetry-only always wins: an
    # explicit flag may only ever narrow Docker access, never widen it.
    agent_mode_env = os.environ.get("NIMBUSOPS_AGENT_MODE", "").strip().lower()
    if agent_mode_env not in ("", "telemetry-only", "executor"):
        print(
            "nimbusops-agent: invalid configuration: "
            "NIMBUSOPS_AGENT_MODE must be telemetry-only or executor",
            file=sys.stderr,
        )
        return 2
    telemetry_only = args.telemetry_only or agent_mode_env == "telemetry-only"

    allow_insecure_raw = os.environ.get("NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP", "").strip().lower()
    if allow_insecure_raw in ("", "false", "0", "no"):
        allow_insecure_http = bool(args.allow_insecure_http)
    elif allow_insecure_raw in ("true", "1", "yes"):
        allow_insecure_http = True
    else:
        print(
            "nimbusops-agent: invalid configuration: "
            "NIMBUSOPS_AGENT_ALLOW_INSECURE_HTTP must be true or false",
            file=sys.stderr,
        )
        return 2

    try:
        interval_raw = (
            args.interval
            if args.interval is not None
            else os.environ.get("NIMBUSOPS_AGENT_INTERVAL", DEFAULT_INTERVAL)
        )
        cfg = Config(
            server_url=args.server_url or os.environ.get("NIMBUSOPS_AGENT_SERVER_URL", DEFAULT_SERVER_URL),
            enrollment_token=enrollment_token,
            bootstrap_token=bootstrap_token,
            ca_bundle=args.ca_bundle or os.environ.get("NIMBUSOPS_AGENT_CA_BUNDLE") or None,
            hostname=args.hostname or os.environ.get("NIMBUSOPS_AGENT_HOSTNAME") or None,
            interval=float(interval_raw),
            state_file=pathlib.Path(
                args.state_file or os.environ.get("NIMBUSOPS_AGENT_STATE_FILE", str(pathlib.Path.home() / ".nimbusops" / "agent.json"))
            ),
            once=args.once,
            telemetry_only=telemetry_only,
            environment=(os.environ.get("NIMBUSOPS_AGENT_ENVIRONMENT", "").strip() or None),
            allow_insecure_http=allow_insecure_http,
        )
    except (ConfigError, ValueError) as exc:
        print(f"nimbusops-agent: invalid configuration: {exc}", file=sys.stderr)
        return 2

    if args.reenroll:
        agent_mode = "telemetry-only" if cfg.telemetry_only else "executor"
        return run_reenroll(
            state_path=cfg.state_file,
            token=cfg.bootstrap_token,
            server_url=cfg.server_url,
            agent_mode=agent_mode,
            hostname=cfg.hostname,
            ca_bundle=cfg.ca_bundle,
        )

    if args.apply_credential_file:
        agent_mode = "telemetry-only" if cfg.telemetry_only else "executor"
        return run_apply_credential_file(
            state_path=cfg.state_file,
            candidate_path=pathlib.Path(args.apply_credential_file),
            ca_bundle=cfg.ca_bundle,
            server_url=cfg.server_url,
            agent_mode=agent_mode,
        )

    return run(cfg)


if __name__ == "__main__":
    sys.exit(main())

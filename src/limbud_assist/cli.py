"""Command-line interface for LimbudAssist."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from limbud_assist.bridge.client import BridgeError, DirectBridgeClient, DryRunBridgeClient
from limbud_assist.config import AppConfig, load_config
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.paths import default_cache_dir, default_config_path, default_log_dir


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="limbud-assist",
        description="Direct Bridge-first desktop and headless automation assistant for Limbus Company.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=default_config_path(),
        help="Path to config.yaml (default: repository config.yaml).",
    )
    parser.add_argument(
        "--health",
        action="store_true",
        help="Query Direct Bridge GET /health, print JSON and ACTk status, and exit.",
    )
    parser.add_argument(
        "--sync-masterdb",
        action="store_true",
        help="Fetch static Mirror Dungeon metadata from Direct Bridge and save snapshot JSON.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Force DryRunBridgeClient (read-only GETs, no POST mutations) regardless of config.",
    )
    parser.add_argument(
        "--mode",
        choices=("daily", "mirror", "claim", "achievements"),
        help="Run the specified automation runner headlessly.",
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Launch the PySide6 LimbudAssist desktop UI.",
    )
    return parser


def _make_direct_client(cfg: AppConfig, logger: AssistLogger | None = None) -> DirectBridgeClient:
    return DirectBridgeClient(
        base_url=f"http://127.0.0.1:{cfg.bridge.port}",
        timeout=cfg.bridge.dispatch_timeout_sec,
        logger=logger,
    )


def _run_health(cfg: AppConfig) -> int:
    client = _make_direct_client(cfg)
    try:
        health = client.get_health()
    except BridgeError as exc:
        print(f"Bridge health check failed: {exc}", file=sys.stderr)
        print("ACTk SpeedHackDetector: UNKNOWN (bridge unreachable)")
        return 1
    finally:
        client.close()

    print(json.dumps(health, indent=2))
    components = health.get("components")
    detector = components.get("speedHackDetector") if isinstance(components, dict) else None
    tripped = bool(detector.get("isCheatDetected", False)) if isinstance(detector, dict) else False
    if tripped:
        print("ACTk SpeedHackDetector: TRIPPED (isCheatDetected=True)")
        return 1
    print("ACTk SpeedHackDetector: SAFE (isCheatDetected=False)")
    return 0


def _run_sync_masterdb(cfg: AppConfig) -> int:
    client = _make_direct_client(cfg)
    snapshot_path = default_cache_dir() / "masterdb_snapshot.json"
    try:
        saved = MasterDB.sync_from_bridge(client, snapshot_path)
    except BridgeError as exc:
        print(f"MasterDB sync failed: {exc}", file=sys.stderr)
        return 1
    finally:
        client.close()

    print(f"Saved MasterDB snapshot to: {saved}")
    return 0


def _run_mode(mode: str, cfg: AppConfig, *, force_dry_run: bool) -> int:
    logger = AssistLogger(log_dir=default_log_dir(), on_line=print)
    raw_client = _make_direct_client(cfg, logger=logger)
    use_dry_run = force_dry_run or cfg.bridge.execution_mode == "dry_run"
    client: DirectBridgeClient | DryRunBridgeClient = (
        DryRunBridgeClient(raw_client, logger=logger) if use_dry_run else raw_client
    )
    db = MasterDB.load()

    try:
        if mode == "daily":
            from limbud_assist.main_tasks.daily import DailyRoutineRunner

            return int(DailyRoutineRunner(cfg, client, db, logger).run())
        if mode == "claim":
            from limbud_assist.main_tasks.claims import AutoClaimRunner

            res = AutoClaimRunner(cfg.auto_claim, client, logger).run()
            return 0 if res.get("ok", True) else 1
        if mode == "mirror":
            from limbud_assist.mirror.runner import MirrorDungeonRunner

            return int(MirrorDungeonRunner(cfg, client, db, logger).run())
        if mode == "achievements":
            from limbud_assist.mirror.achievements import MirrorAchievementClaimer

            res = MirrorAchievementClaimer(client, logger).run()
            return 0 if res.get("ok", True) else 1
        print(f"Unsupported mode: {mode}", file=sys.stderr)
        return 1
    except Exception as exc:
        logger.error("CLI", f"Execution failed in mode {mode!r}: {exc}")
        return 1
    finally:
        client.close()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for LimbudAssist."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    cfg = load_config(args.config)

    if args.ui:
        from limbud_assist.ui.app import launch_ui

        return launch_ui(config_path=args.config)
    if args.health:
        return _run_health(cfg)
    if args.sync_masterdb:
        return _run_sync_masterdb(cfg)
    if args.mode:
        return _run_mode(args.mode, cfg, force_dry_run=args.dry_run)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

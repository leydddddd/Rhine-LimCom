"""Command-line interface for RhineLimCom."""

from __future__ import annotations

from dataclasses import asdict
import argparse
from collections.abc import Mapping
from datetime import datetime, timezone
import glob
import json
import os
from pathlib import Path
import sys
from typing import Sequence

from limbud_assist.battle_log import (
    CANONICAL_INVARIANTS,
    BattleLogParseError,
    ValidationReport,
    live_validation_config,
    parse_battle_log_envelope,
    parse_battle_log_set,
    validate_battle_log,
)
from limbud_assist.bridge.client import BridgeError, DirectBridgeClient, DryRunBridgeClient
from limbud_assist.bridge.native_bridge import detach_native_bridge, ensure_native_bridge_attached
from limbud_assist.config import AppConfig, load_config
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.paths import (
    default_cache_dir,
    default_config_path,
    default_data_dir,
    default_log_dir,
)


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
        "--attach",
        action="store_true",
        help="Attach LimbudNative.dll via RhinesseLoader to running LimbusCompany.exe and print JSON result.",
    )
    parser.add_argument(
        "--detach",
        action="store_true",
        help="Detach the active RhinesseLoader session via POST /core/detach and print JSON result.",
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
        choices=("daily", "mirror", "battle", "claim", "achievements"),
        help="Run the specified automation runner headlessly.",
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Launch the PySide6 RhineLimCom desktop UI.",
    )
    parser.add_argument(
        "--validate-log",
        type=Path,
        metavar="PATH",
        help="Validate a BattleLogSet or ReqPacket_BattleLog JSON file offline.",
    )
    parser.add_argument(
        "--validate-log-batch",
        type=str,
        metavar="DIR_OR_GLOB",
        help="Batch-validate BattleLogSet/ReqPacket_BattleLog JSON files in a directory or glob offline.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use calibrated live-capture validation config (live_validation_config) with --validate-log / --validate-log-batch.",
    )
    parser.add_argument(
        "--record-battle",
        type=Path,
        metavar="PATH",
        help="Validate a BattleLogSet/ReqPacket_BattleLog JSON file offline via P1 and append an observation row to JSONL.",
    )
    parser.add_argument(
        "--variant",
        type=str,
        metavar="NAME",
        help="Config variant label recorded with --record-battle.",
    )
    parser.add_argument(
        "--observations",
        type=Path,
        default=None,
        metavar="PATH",
        help="Output JSONL path for --record-battle (default: data/battle_log_observations.jsonl).",
    )
    return parser


def _make_direct_client(cfg: AppConfig, logger: AssistLogger | None = None) -> DirectBridgeClient:
    return DirectBridgeClient(
        base_url=f"http://127.0.0.1:{cfg.bridge.port}",
        timeout=cfg.bridge.dispatch_timeout_sec,
        logger=logger,
    )


def _run_attach(cfg: AppConfig) -> int:
    res = ensure_native_bridge_attached(
        bridge_url=f"http://127.0.0.1:{cfg.bridge.port}",
        delivery_mode=cfg.bridge.delivery_mode,
        loader_dir=cfg.bridge.loader_dir,
    )
    print(json.dumps(asdict(res), indent=2))
    return 0 if res.ok else 1


def _run_detach(cfg: AppConfig) -> int:
    res = detach_native_bridge(bridge_url=f"http://127.0.0.1:{cfg.bridge.port}")
    print(json.dumps(asdict(res), indent=2))
    return 0 if res.ok else 1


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
    use_dry_run = force_dry_run or cfg.bridge.execution_mode == "dry_run"
    if not use_dry_run and cfg.bridge.auto_attach:
        attach_res = ensure_native_bridge_attached(
            bridge_url=f"http://127.0.0.1:{cfg.bridge.port}",
            delivery_mode=cfg.bridge.delivery_mode,
            loader_dir=cfg.bridge.loader_dir,
        )
        if attach_res.ok:
            logger.info("Bridge", attach_res.message)
        else:
            logger.error("Bridge", attach_res.message)
            return 1
    raw_client = _make_direct_client(cfg, logger=logger)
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
        if mode == "battle":
            from limbud_assist.battle.runner import BattleRunner

            return int(BattleRunner(cfg, client, db, logger).run())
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


def _load_and_validate_log(
    file_path: Path, *, live: bool = False
) -> tuple[str, ValidationReport]:
    """Read, auto-detect, parse, and validate a battle-log JSON file offline."""
    text = file_path.read_text(encoding="utf-8-sig")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BattleLogParseError(f"{file_path}: malformed JSON ({exc})") from exc
    if not isinstance(raw, Mapping):
        raise BattleLogParseError(
            f"{file_path}: expected JSON object, got {type(raw).__name__}"
        )

    config = live_validation_config() if live else None
    is_envelope = "log" in raw or ("type" in raw and "uuid" in raw)
    if is_envelope:
        envelope, log_set = parse_battle_log_envelope(raw)
        return "envelope", validate_battle_log(log_set, envelope=envelope, config=config)

    log_set = parse_battle_log_set(raw)
    return "standalone", validate_battle_log(log_set, config=config)


def _format_invariant_line(invariant_id: int, name: str, status: str, details: Sequence[str]) -> str:
    detail_suffix = f" — {'; '.join(details)}" if details else ""
    return f"  [{status}] #{invariant_id} {name}{detail_suffix}"


def _run_validate_log(file_path: Path, *, live: bool = False) -> int:
    try:
        kind, report = _load_and_validate_log(file_path, live=live)
    except (OSError, UnicodeDecodeError, BattleLogParseError) as exc:
        print(f"Validation error for {file_path}: {exc}", file=sys.stderr)
        return 1

    print(f"File: {file_path}")
    print(f"Kind: {kind}")
    print(f"Status: {report.status}")
    print("Invariants:")
    for item in report.results:
        print(_format_invariant_line(item.invariant_id, item.name, item.status, item.details))
    return 0 if report.passed else 1


def _collect_batch_files(target: str) -> list[Path]:
    candidate = Path(target)
    if candidate.is_dir():
        return sorted(p for p in candidate.rglob("*.json") if p.is_file())

    deduped: dict[str, Path] = {}
    for match in glob.glob(target, recursive=True):
        path = Path(match)
        if not path.is_file():
            continue
        key = os.path.normcase(str(path.resolve()))
        deduped.setdefault(key, path)
    return sorted(deduped.values(), key=lambda p: str(p))


def _format_batch_issue_summary(report: ValidationReport) -> str:
    parts: list[str] = []
    for severity in ("FAIL", "WARN"):
        items = [item for item in report.results if item.status == severity]
        if not items:
            continue
        rendered = []
        for item in items:
            if item.details:
                rendered.append(
                    f"#{item.invariant_id} {item.name} ({'; '.join(item.details)})"
                )
            else:
                rendered.append(f"#{item.invariant_id} {item.name}")
        parts.append(f"{severity}: {', '.join(rendered)}")
    return " | ".join(parts)


def _run_validate_log_batch(target: str, *, live: bool = False) -> int:
    files = _collect_batch_files(target)
    if not files:
        print(f"No battle-log files matched: {target}", file=sys.stderr)
        return 1

    overall_counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "ERROR": 0}
    inv_counts: dict[int, dict[str, int]] = {
        inv_id: {"PASS": 0, "WARN": 0, "FAIL": 0}
        for inv_id in range(1, len(CANONICAL_INVARIANTS) + 1)
    }

    print(f"Batch audit: {target}")
    print("Files:")
    for file_path in files:
        try:
            kind, report = _load_and_validate_log(file_path, live=live)
        except (OSError, UnicodeDecodeError, BattleLogParseError) as exc:
            overall_counts["ERROR"] += 1
            print(f"  [ERROR] {file_path} — {exc}")
            continue

        overall_counts[report.status] += 1
        for item in report.results:
            inv_counts[item.invariant_id][item.status] += 1

        issue_summary = _format_batch_issue_summary(report)
        suffix = f" — {issue_summary}" if issue_summary else ""
        print(f"  [{report.status}] {file_path} ({kind}){suffix}")

    print("Summary:")
    print(
        f"  Total: {len(files)} | PASS: {overall_counts['PASS']} | "
        f"WARN: {overall_counts['WARN']} | FAIL: {overall_counts['FAIL']} | "
        f"ERROR: {overall_counts['ERROR']}"
    )
    print("Invariants:")
    for inv_id, name in enumerate(CANONICAL_INVARIANTS, start=1):
        counts = inv_counts[inv_id]
        print(
            f"  #{inv_id} {name}: PASS={counts['PASS']} WARN={counts['WARN']} FAIL={counts['FAIL']}"
        )

    return 0 if (overall_counts["FAIL"] == 0 and overall_counts["ERROR"] == 0) else 1


def _build_observation_row(
    file_path: Path,
    variant: str,
    kind: str,
    report: ValidationReport,
    cfg: AppConfig,
    timestamp: str | None = None,
) -> dict[str, object]:
    """Build a structured JSONL observation record from a P1 ValidationReport."""
    row_status = "PASS" if report.status == "PASS" else "WARN"
    bl = cfg.battle_log
    return {
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
        "variant": variant,
        "source_file": str(file_path),
        "kind": kind,
        "status": row_status,
        "validation_status": report.status,
        "config_variant": {
            "sanitize_enabled": bl.sanitize_enabled,
            "enabled_transforms": list(bl.enabled_transforms),
            "damage_factor": bl.damage_factor,
            "defense_hp_delta": bl.defense_hp_delta,
            "defense_mp_delta": bl.defense_mp_delta,
            "sanitize_max_timescale": bl.sanitize_max_timescale,
        },
        "transforms_applied": [],
        "invariants": [
            {
                "id": item.invariant_id,
                "name": item.name,
                "status": item.status,
                "details": list(item.details),
            }
            for item in report.results
        ],
        "server_acceptance": {
            "reward_settlement": None,
            "error_popups": None,
            "integrity_flags": None,
        },
        "notes": "",
    }


def _run_record_battle(
    file_path: Path,
    variant: str | None,
    cfg: AppConfig,
    observations_path: Path | None = None,
) -> int:
    if variant is None or not variant.strip():
        print(
            "--record-battle requires a non-empty --variant <name>.",
            file=sys.stderr,
        )
        return 1

    try:
        kind, report = _load_and_validate_log(file_path)
    except (OSError, UnicodeDecodeError, BattleLogParseError) as exc:
        print(f"Observation error for {file_path}: {exc}", file=sys.stderr)
        return 1

    row = _build_observation_row(file_path, variant.strip(), kind, report, cfg)
    out_path = (
        observations_path
        if observations_path is not None
        else default_data_dir() / "battle_log_observations.jsonl"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(
        f"Recorded: {row['status']} (validation={row['validation_status']}) "
        f"variant={row['variant']} file={file_path} -> {out_path}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for RhineLimCom."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.validate_log is not None:
        return _run_validate_log(args.validate_log, live=args.live)
    if args.validate_log_batch is not None:
        return _run_validate_log_batch(args.validate_log_batch, live=args.live)
    if args.record_battle is not None:
        if args.variant is None or not args.variant.strip():
            print(
                "--record-battle requires a non-empty --variant <name>.",
                file=sys.stderr,
            )
            return 1
        cfg = load_config(args.config)
        return _run_record_battle(
            args.record_battle,
            args.variant,
            cfg,
            observations_path=args.observations,
        )

    cfg = load_config(args.config)

    if args.ui:
        from limbud_assist.ui.app import launch_ui

        return launch_ui(config_path=args.config)
    if args.attach:
        return _run_attach(cfg)
    if args.detach:
        return _run_detach(cfg)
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

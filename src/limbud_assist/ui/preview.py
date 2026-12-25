"""Offline dry-run Battle Log preview and canonical 2-turn sample generator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from limbud_assist.battle_log.registry import build_chain
from limbud_assist.battle_log.schema import (
    BattleLogEnvelope,
    BattleLogSet,
    BattlerModelLog,
    BeforeStartLog,
    BuffLog,
    DamageLog,
    EgoStartData,
    SkillLog,
    TurnLogSet,
    UnitStartData,
)
from limbud_assist.battle_log.validator import ValidationConfig, validate_battle_log
from limbud_assist.config import BattleLogConfig, evaluate_battle_log_config_warnings
from limbud_assist.ui.feature_metadata import (
    INVARIANT_LABELS,
    friendly_feature_name,
    friendly_invariant_name,
)

PreviewStatus = Literal["PASS", "WARN", "FAIL"]

_WARNING_FIELD_PREFIXES: tuple[tuple[str, str], ...] = (
    ("damage_factor=", "Damage Factor "),
    ("defense_hp_delta=", "Defense HP Delta "),
    ("defense_mp_delta=", "Defense MP Delta "),
)


def _humanize_preview_warning(text: str) -> str:
    out = text
    for raw_prefix, friendly_prefix in _WARNING_FIELD_PREFIXES:
        out = out.replace(raw_prefix, friendly_prefix)
    for inv_key, inv_label in INVARIANT_LABELS.items():
        if inv_key in out:
            out = out.replace(inv_key, inv_label)
    return out


@dataclass(frozen=True, slots=True)
class PreviewOutcome:
    """Result of an offline dry-run Battle Log configuration preview."""

    status: PreviewStatus
    config_warnings: tuple[str, ...]
    invariant_status: str
    applied_transforms: tuple[str, ...]
    summary: str


def build_sample_battle_log() -> BattleLogSet:
    """Build a small, strictly valid 2-turn BattleLogSet (2 players vs 1 enemy)."""
    return BattleLogSet(
        v=2,
        before=BeforeStartLog(
            t=1,
            sid=500101,
            egi=(),
            egs=(2, 1, 0, 1, 0, 2, 1),
            un=(
                UnitStartData(
                    pid=10101,
                    l=45,
                    sl=4,
                    pn=1,
                    hp=210,
                    mp=0,
                    egs=(EgoStartData(id=20101, l=4),),
                ),
                UnitStartData(
                    pid=10203,
                    l=45,
                    sl=4,
                    pn=2,
                    hp=195,
                    mp=0,
                    egs=(EgoStartData(id=20201, l=3),),
                ),
            ),
            f=101,
        ),
        logs=(
            TurnLogSet(
                w=1,
                r=1,
                ba=(
                    BattlerModelLog(
                        uid=1001,
                        id=10101,
                        hp=210,
                        mp=0,
                        bf=(BuffLog(id=1001, va=2),),
                    ),
                    BattlerModelLog(uid=1002, id=10203, hp=195, mp=0, bf=()),
                    BattlerModelLog(
                        uid=2001,
                        id=90011,
                        hp=200,
                        mp=0,
                        bf=(BuffLog(id=2001, va=1),),
                    ),
                ),
                sk=(
                    SkillLog(uid=1001, aid=1, sid=1010101, ty=1, ta=2001, i=0, aw=0, tc=2),
                    SkillLog(uid=1002, aid=2, sid=1020301, ty=1, ta=2001, i=0, aw=0, tc=2),
                ),
                egs=(2, 1, 0, 1, 0, 2, 1),
                dam=(
                    DamageLog(id1=1001, id2=2001, aid=1, val=60, dst=0, bfk=0),
                    DamageLog(id1=1002, id2=2001, aid=2, val=40, dst=0, bfk=0),
                    DamageLog(id1=2001, id2=1001, aid=3, val=20, dst=0, bfk=0),
                ),
            ),
            TurnLogSet(
                w=1,
                r=2,
                ba=(
                    BattlerModelLog(
                        uid=1001,
                        id=10101,
                        hp=190,
                        mp=10,
                        bf=(BuffLog(id=1001, va=1),),
                    ),
                    BattlerModelLog(uid=1002, id=10203, hp=195, mp=12, bf=()),
                    BattlerModelLog(uid=2001, id=90011, hp=100, mp=-5, bf=()),
                ),
                sk=(
                    SkillLog(uid=1001, aid=4, sid=1010102, ty=1, ta=2001, i=0, aw=0, tc=3),
                ),
                egs=(3, 1, 0, 1, 0, 2, 1),
                dam=(
                    DamageLog(id1=1001, id2=2001, aid=4, val=50, dst=0, bfk=0),
                ),
            ),
        ),
    )


def build_sample_envelope(turn_count: int = 2) -> BattleLogEnvelope:
    """Build a valid sample BattleLogEnvelope matching realistic battle pacing."""
    start_ms = 1_700_000_000_000
    duration_ms = max(2, turn_count) * 10_000
    return BattleLogEnvelope(
        type="ReqPacket_BattleLog",
        uuid="550e8400-e29b-41d4-a716-446655440000",
        platform=1,
        packet_id=101,
        battle_start_ms=start_ms,
        request_date_ms=start_ms + duration_ms,
    )


def _chain_specs_for_config(cfg: BattleLogConfig) -> list[str | tuple[str, dict[str, Any]]]:
    specs: list[str | tuple[str, dict[str, Any]]] = []
    for name in cfg.enabled_transforms:
        if name == "damage_amplifier":
            specs.append((name, {"factor": cfg.damage_factor}))
        elif name == "defense_modifier":
            specs.append(
                (
                    name,
                    {
                        "hp_delta": cfg.defense_hp_delta,
                        "mp_delta": cfg.defense_mp_delta,
                    },
                )
            )
        else:
            specs.append(name)
    return specs


def preview_battle_log_config(
    cfg: BattleLogConfig,
    sample: BattleLogSet | None = None,
) -> PreviewOutcome:
    """Run an offline dry-run of `cfg` against `sample` without touching the bridge."""
    try:
        vcfg = ValidationConfig()
        sample_log = sample if sample is not None else build_sample_battle_log()
        envelope = build_sample_envelope(len(sample_log.logs))
        config_warnings = tuple(evaluate_battle_log_config_warnings(cfg, vcfg))

        if not cfg.enabled_transforms:
            report = validate_battle_log(sample_log, envelope=envelope, config=vcfg)
            applied_transforms: tuple[str, ...] = ()
            applied_ok = report.passed
            failed_invariants = tuple(item.name for item in report.failed_invariants)
            invariant_warnings = tuple(
                f"{friendly_invariant_name(item.name)}: {item.details[0]}"
                if item.details
                else friendly_invariant_name(item.name)
                for item in report.results
                if item.status == "WARN"
            )
        else:
            specs = _chain_specs_for_config(cfg)
            chain = build_chain(specs, name="OfflinePreview", config=vcfg)
            result = chain.apply(sample_log, envelope=envelope, config=vcfg)
            report = result.report
            applied_ok = result.applied
            applied_transforms = tuple(cfg.enabled_transforms) if result.applied else ()
            failed_invariants = result.failed_invariants
            invariant_warnings = tuple(result.warnings) if result.applied else ()

        invariant_status = report.status
        if not applied_ok or invariant_status == "FAIL":
            status: PreviewStatus = "FAIL"
            fail_names = (
                ", ".join(friendly_invariant_name(inv) for inv in failed_invariants)
                or "validation error"
            )
            summary = f"Dry-run FAIL — rolled back ({fail_names})."
        elif config_warnings or invariant_status == "WARN":
            status = "WARN"
            first_warn = config_warnings[0] if config_warnings else (
                invariant_warnings[0] if invariant_warnings else "threshold warning"
            )
            summary = f"Dry-run WARN — {_humanize_preview_warning(first_warn)}"
        else:
            status = "PASS"
            if applied_transforms:
                names = ", ".join(friendly_feature_name(t) for t in applied_transforms)
                mode_note = "active" if cfg.sanitize_enabled else "monitor-only"
                summary = f"Dry-run PASS — 7/7 invariants passed ({mode_note}: {names})."
            else:
                summary = "Dry-run PASS — 7/7 invariants passed (no transforms selected)."

        return PreviewOutcome(
            status=status,
            config_warnings=config_warnings,
            invariant_status=invariant_status,
            applied_transforms=applied_transforms,
            summary=summary,
        )
    except Exception as exc:
        return PreviewOutcome(
            status="FAIL",
            config_warnings=(),
            invariant_status="FAIL",
            applied_transforms=(),
            summary=f"Dry-run FAIL — {_humanize_preview_warning(str(exc))}",
        )

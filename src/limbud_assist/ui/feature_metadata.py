"""Single source of truth for user-facing feature names and plain-language tooltips."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

FeatureLayer = Literal["log", "runtime"]


@dataclass(frozen=True, slots=True)
class FeatureDisplayMeta:
    """User-facing display name, plain-language help text, and subsystem layer."""

    key: str
    friendly_name: str
    help_text: str
    layer: FeatureLayer


FEATURE_DISPLAY_METADATA: dict[str, FeatureDisplayMeta] = {
    "damage_amplifier": FeatureDisplayMeta(
        key="damage_amplifier",
        friendly_name="Damage Boost",
        help_text=(
            "Scales outgoing hit damage in the battle log by the Damage Boost multiplier "
            "and reconciles final HP. Recommended range is 0.75x–2.00x; values outside trigger warnings."
        ),
        layer="log",
    ),
    "defense_modifier": FeatureDisplayMeta(
        key="defense_modifier",
        friendly_name="Defense Tuning",
        help_text=(
            "Adjusts incoming damage and per-round Sanity changes on target units in the battle log. "
            "Keeps HP and Sanity totals consistent across turns."
        ),
        layer="log",
    ),
    "victory_normalizer": FeatureDisplayMeta(
        key="victory_normalizer",
        friendly_name="Survivor Guarantee",
        help_text=(
            "Reduces logged ally damage so deployed Sinners stay above 0 HP in the battle log. "
            "Shapes only the battle log; final win or loss is reported separately."
        ),
        layer="log",
    ),
    "mp_economy_tuning": FeatureDisplayMeta(
        key="mp_economy_tuning",
        friendly_name="MP Economy",
        help_text=(
            "Scales unit Sanity values across turns within legal bounds and per-round step limits. "
            "Dead units keep their Sanity frozen."
        ),
        layer="log",
    ),
    "buff_duration_scaling": FeatureDisplayMeta(
        key="buff_duration_scaling",
        friendly_name="Buff Duration",
        help_text=(
            "Scales and clamps buff stack counts stored in battle log wire values only. "
            "Does not alter separate turn-duration fields."
        ),
        layer="log",
    ),
    "ego_stock_refill": FeatureDisplayMeta(
        key="ego_stock_refill",
        friendly_name="EGO Stock Refill",
        help_text=(
            "Adjusts EGO sin resource counts across battle log turns within per-turn gain limits. "
            "Skips increases on turns with no skills used."
        ),
        layer="log",
    ),
    "effect_injector": FeatureDisplayMeta(
        key="effect_injector",
        friendly_name="Effect Injector",
        help_text=(
            "Upserts buff or debuff entries in battle log wire records using master metadata IDs. "
            "Wire logs store stack values only, with no separate turn-duration field."
        ),
        layer="log",
    ),
    "damage_type_mastery": FeatureDisplayMeta(
        key="damage_type_mastery",
        friendly_name="Damage Type Mastery",
        help_text=(
            "Remaps logged damage source types within valid range (0–10) per target or default preference. "
            "Changes only the battle log record."
        ),
        layer="log",
    ),
    "immortal": FeatureDisplayMeta(
        key="immortal",
        friendly_name="Immortal Floor",
        help_text=(
            "Reduces logged incoming damage so targeted units remain above a minimum HP floor. "
            "Preserves HP and Sanity consistency across turns."
        ),
        layer="log",
    ),
    "heal_regeneration": FeatureDisplayMeta(
        key="heal_regeneration",
        friendly_name="Heal Regeneration",
        help_text=(
            "Applies bounded per-round HP recovery to living targets in the battle log without reviving fallen units. "
            "Triggers warnings under live validation and fails closed under strict validation."
        ),
        layer="log",
    ),
    "revive_fallen": FeatureDisplayMeta(
        key="revive_fallen",
        friendly_name="Revive Fallen",
        help_text=(
            "Restores defeated units in battle log snapshots while keeping original unit IDs stable. "
            "Strict validation still flags unlogged resurrections and rolls back safely."
        ),
        layer="log",
    ),
    "infinite_ego": FeatureDisplayMeta(
        key="infinite_ego",
        friendly_name="Infinite EGO Stock",
        help_text=(
            "Tops up EGO sin stock arrays toward a target value within per-turn delta limits. "
            "Never increases total stock on turns with no skills used."
        ),
        layer="log",
    ),
    "mp_unlimited": FeatureDisplayMeta(
        key="mp_unlimited",
        friendly_name="MP Unlimited",
        help_text=(
            "Drives target unit Sanity toward a chosen value within legal bounds and per-round step limits. "
            "Keeps dead units' Sanity frozen."
        ),
        layer="log",
    ),
    "loadout_optimizer": FeatureDisplayMeta(
        key="loadout_optimizer",
        friendly_name="Loadout Optimizer",
        help_text=(
            "Composes effect, damage-type, sustain, and resource macros using optional master metadata presets. "
            "Fails closed and reverts to the original log if any invariant check fails."
        ),
        layer="log",
    ),
    "battle_skip": FeatureDisplayMeta(
        key="battle_skip",
        friendly_name="Battle Speed",
        help_text=(
            "Accelerates battle playback up to a hard 2.0x speed cap. "
            "Flag-gated and fail-closed, reverting safely to normal speed if checks trip."
        ),
        layer="runtime",
    ),
    "instant_kill": FeatureDisplayMeta(
        key="instant_kill",
        friendly_name="One-Shot Enemies",
        help_text=(
            "Boosts hit damage to defeat enemy targets quickly within strict damage caps. "
            "Flag-gated, fail-closed, and targets enemies only by default."
        ),
        layer="runtime",
    ),
    "clash_dominance": FeatureDisplayMeta(
        key="clash_dominance",
        friendly_name="Clash Dominance",
        help_text=(
            "Raises clash power by a dynamic margin above the opponent's clash range up to a bounded power cap. "
            "Flag-gated, fail-closed, and targets players only by default."
        ),
        layer="runtime",
    ),
}


INVARIANT_LABELS: dict[str, str] = {
    "hp_mp_reconciliation": "HP/MP Reconciliation",
    "per_round_monotonicity": "Per-Round Monotonicity",
    "uid_roster_stability": "Roster UID Stability",
    "sequential_round_wave_counters": "Round & Wave Sequence",
    "ego_stock_consistency": "E.G.O Stock Consistency",
    "plausibility_boundaries": "Plausibility Boundaries",
    "envelope_coherence": "Envelope Coherence",
}


def friendly_invariant_name(key: str) -> str:
    """Return the human-readable name for a canonical battle-log invariant key."""
    return INVARIANT_LABELS.get(key, key.replace("_", " ").title())


def friendly_feature_name(key: str) -> str:
    """Return the user-facing name for an internal feature key, falling back to `key`."""
    meta = FEATURE_DISPLAY_METADATA.get(key)
    return meta.friendly_name if meta is not None else key


def feature_help_text(key: str) -> str:
    """Return the plain-language help text for an internal feature key, or empty string."""
    meta = FEATURE_DISPLAY_METADATA.get(key)
    return meta.help_text if meta is not None else ""

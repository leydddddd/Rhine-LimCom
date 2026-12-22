"""Named BattleLogSet transform registry and built-in invariant-preserving factories."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
import inspect
import logging
import math
from types import MappingProxyType
from typing import Any, Literal

from limbud_assist.battle_log.schema import (
    BattleLogSet,
    BattlerModelLog,
    DamageLog,
    UnitStartData,
)
from limbud_assist.battle_log.transforms import (
    CANONICAL_INVARIANTS,
    FieldContext,
    Transform,
    TransformChain,
    TransformStep,
    _require_finite_number,
    _require_strict_int,
    clamp_field,
    reconcile_end_state,
    redistribute,
    scale_field,
    shift_field,
)
from limbud_assist.battle_log.validator import ValidationConfig, _match_start_units
from limbud_assist.logging_setup import AssistLogger

_VALID_TARGET_SCOPES: frozenset[str] = frozenset(
    {"players_only", "enemies_only", "all"}
)


@dataclass(frozen=True, slots=True)
class TransformSpec:
    """Metadata and factory registration for a named BattleLogSet transform."""

    name: str
    description: str
    target_fields: tuple[str, ...]
    preserved_invariants: tuple[str, ...]
    default_params: Mapping[str, Any]
    factory: Callable[..., Transform]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("TransformSpec.name must be a non-empty string")
        if not callable(self.factory):
            raise ValueError("TransformSpec.factory must be callable")
        if not isinstance(self.default_params, Mapping):
            raise ValueError("TransformSpec.default_params must be a Mapping")
        object.__setattr__(self, "target_fields", tuple(self.target_fields))
        object.__setattr__(
            self, "preserved_invariants", tuple(self.preserved_invariants)
        )
        object.__setattr__(
            self,
            "default_params",
            MappingProxyType(dict(self.default_params)),
        )


def _hit_cap_for_damage(
    dmg: DamageLog,
    player_levels: Mapping[int, int],
    cfg: ValidationConfig,
) -> int:
    attacker_level = player_levels.get(dmg.id1)
    if attacker_level is not None and attacker_level >= 1:
        level_cap = max(
            cfg.warn_single_hit_damage,
            int(attacker_level * cfg.max_single_hit_to_level_ratio),
        )
        return min(cfg.max_single_hit_damage, level_cap)
    return cfg.max_single_hit_damage


def _proportional_bounded_redistribute(
    old_vals: list[int],
    caps: list[int],
    lo: int,
    target_sum: int,
) -> list[int]:
    """Redistribute ``old_vals`` proportionally to sum to ``target_sum`` within ``[lo, cap_i]``."""
    k = len(old_vals)
    if k == 0:
        return []

    sum_lo = lo * k
    sum_hi = sum(max(lo, c) for c in caps)
    clamped_target = max(sum_lo, min(sum_hi, target_sum))

    effective_caps = [max(lo, c) for c in caps]
    out = [0] * k
    active = list(range(k))
    rem = clamped_target

    while active:
        active_weight_sum = sum(old_vals[i] for i in active)
        if active_weight_sum > 0:
            weights = {i: old_vals[i] for i in active}
            total_w = active_weight_sum
        else:
            weights = {i: 1 for i in active}
            total_w = len(active)

        ideals = {i: Fraction(rem * weights[i], total_w) for i in active}

        saturated_hi = [i for i in active if ideals[i] >= effective_caps[i]]
        if saturated_hi:
            for i in saturated_hi:
                out[i] = effective_caps[i]
                rem -= effective_caps[i]
            active = [i for i in active if i not in saturated_hi]
            continue

        saturated_lo = [i for i in active if ideals[i] <= lo]
        if saturated_lo:
            for i in saturated_lo:
                out[i] = lo
                rem -= lo
            active = [i for i in active if i not in saturated_lo]
            continue

        floored = {i: math.floor(ideals[i]) for i in active}
        deficit = rem - sum(floored.values())
        ranked = sorted(active, key=lambda i: (-(ideals[i] - floored[i]), i))
        for rank_idx, i in enumerate(ranked):
            out[i] = floored[i] + (1 if rank_idx < deficit else 0)
        break

    return out


def make_damage_amplifier(
    *,
    factor: float = 1.5,
    only_player_attackers: bool = False,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform scaling outgoing damage by ``factor in [1.0, 2.0]`` with reconciliation."""
    checked_factor = _require_finite_number(factor, label="factor")
    if not (1.0 <= float(checked_factor) <= 2.0):
        raise ValueError(
            f"damage_amplifier factor must be in [1.0, 2.0], got {checked_factor!r}"
        )
    if not isinstance(only_player_attackers, bool):
        raise ValueError("only_player_attackers must be a bool")

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_uids = frozenset(matched_players.keys())
        player_levels = {uid: unit.l for uid, unit in matched_players.items()}

        if only_player_attackers:
            scale_step = scale_field(
                "DamageLog.val",
                checked_factor,
                predicate=lambda ctx: ctx.item.id1 in player_uids,
            )
        else:
            scale_step = scale_field("DamageLog.val", checked_factor)

        scaled = scale_step(log_set)

        clamped = clamp_field(
            "DamageLog.val",
            cfg.min_damage_value,
            max(cfg.min_damage_value, cfg.max_single_hit_damage),
        )(scaled)

        caps_by_level_uid: dict[int, list[int]] = {}
        for uid, level in player_levels.items():
            if level >= 1:
                level_cap = max(
                    cfg.warn_single_hit_damage,
                    int(level * cfg.max_single_hit_to_level_ratio),
                )
                if level_cap < cfg.max_single_hit_damage:
                    caps_by_level_uid.setdefault(
                        max(cfg.min_damage_value, level_cap), []
                    ).append(uid)

        for cap_val, uids in caps_by_level_uid.items():
            uid_set = frozenset(uids)
            clamped = clamp_field(
                "DamageLog.val",
                cfg.min_damage_value,
                cap_val,
                predicate=lambda ctx, target=uid_set: ctx.item.id1 in target,
            )(clamped)

        return reconcile_end_state(clamped, config=cfg)

    return _transform


def _resolve_target_uids(
    log_set: BattleLogSet,
    matched_players: Mapping[int, UnitStartData],
    target_scope: Literal["players_only", "enemies_only", "all"],
) -> frozenset[int]:
    player_uids = frozenset(matched_players.keys())
    if target_scope == "players_only":
        return player_uids
    all_uids = {b.uid for turn in log_set.logs for b in turn.ba}
    if target_scope == "enemies_only":
        return frozenset(all_uids - player_uids)
    return frozenset(all_uids)


def make_defense_modifier(
    *,
    hp_delta: int = 0,
    mp_delta: int = 0,
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform adjusting incoming HP damage mitigation and round-step MP."""
    checked_hp_delta = _require_strict_int(hp_delta, label="hp_delta")
    checked_mp_delta = _require_strict_int(mp_delta, label="mp_delta")
    if target_scope not in _VALID_TARGET_SCOPES:
        raise ValueError(
            f"Invalid target_scope {target_scope!r}; expected one of {sorted(_VALID_TARGET_SCOPES)}"
        )

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs or (checked_hp_delta == 0 and checked_mp_delta == 0):
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_levels = {uid: unit.l for uid, unit in matched_players.items()}
        target_uids = _resolve_target_uids(log_set, matched_players, target_scope)
        if not target_uids:
            return log_set

        orig_mp_by_turn: list[dict[int, int]] = [
            {b.uid: b.mp for b in turn.ba} for turn in log_set.logs
        ]

        current = log_set
        if checked_hp_delta != 0:
            lo_dmg = max(0, cfg.min_damage_value)
            for uid in sorted(target_uids):
                def _redistribute_uid_damage(
                    values: list[int],
                    ctxs: list[FieldContext],
                    *,
                    _lo: int = lo_dmg,
                    _delta: int = checked_hp_delta,
                ) -> list[int]:
                    total = sum(values)
                    target_sum = max(0, total - _delta)
                    caps = [
                        _hit_cap_for_damage(ctx.item, player_levels, cfg)
                        for ctx in ctxs
                    ]
                    return _proportional_bounded_redistribute(
                        values, caps, _lo, target_sum
                    )

                current = redistribute(
                    "DamageLog.val",
                    _redistribute_uid_damage,
                    scope="per_turn",
                    predicate=lambda ctx, target_uid=uid: (
                        ctx.item.id2 == target_uid and ctx.item.val >= 0
                    ),
                )(current)

            current = reconcile_end_state(current, config=cfg)

        if checked_mp_delta != 0:
            new_turns = list(current.logs)
            for t_idx in range(1, len(new_turns)):
                prev_turn = new_turns[t_idx - 1]
                curr_turn = new_turns[t_idx]
                prev_by_uid: dict[int, BattlerModelLog] = {
                    b.uid: b for b in prev_turn.ba
                }
                orig_prev_mp = orig_mp_by_turn[t_idx - 1]
                orig_curr_mp = orig_mp_by_turn[t_idx]

                new_ba = []
                changed = False
                for b in curr_turn.ba:
                    if b.uid not in target_uids or b.uid not in prev_by_uid:
                        new_ba.append(b)
                        continue
                    prev_b = prev_by_uid[b.uid]
                    orig_step = orig_curr_mp[b.uid] - orig_prev_mp[b.uid]
                    desired_step = max(
                        -cfg.max_mp_delta_per_round,
                        min(cfg.max_mp_delta_per_round, orig_step + checked_mp_delta),
                    )
                    if prev_b.hp == 0:
                        desired_step = min(0, desired_step)
                    new_mp = max(
                        cfg.min_mp, min(cfg.max_mp, prev_b.mp + desired_step)
                    )
                    if new_mp != b.mp:
                        changed = True
                        new_ba.append(replace(b, mp=new_mp))
                    else:
                        new_ba.append(b)

                if changed:
                    new_turns[t_idx] = replace(curr_turn, ba=tuple(new_ba))

            current = replace(current, logs=tuple(new_turns))

        return current

    return _transform


def make_victory_normalizer(
    *,
    min_ally_hp: int = 1,
    player_damage_shift: int = 0,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform down-shifting incoming ally damage so deployed allies survive."""
    checked_min_ally_hp = _require_strict_int(min_ally_hp, label="min_ally_hp")
    if checked_min_ally_hp < 1:
        raise ValueError(
            f"victory_normalizer min_ally_hp must be >= 1, got {checked_min_ally_hp!r}"
        )
    checked_player_damage_shift = _require_strict_int(
        player_damage_shift, label="player_damage_shift"
    )
    if checked_player_damage_shift < 0:
        raise ValueError(
            f"victory_normalizer player_damage_shift must be >= 0, got {checked_player_damage_shift!r}"
        )

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_uids = frozenset(matched_players.keys())
        hp_by_uid = {uid: u.hp for uid, u in matched_players.items()}
        floor_by_uid = {
            uid: min(u.hp, checked_min_ally_hp) for uid, u in matched_players.items()
        }

        lo_dmg = max(0, cfg.min_damage_value)
        hi_dmg = max(lo_dmg, cfg.max_single_hit_damage)

        current = log_set
        if checked_player_damage_shift > 0 and player_uids:
            current = shift_field(
                "DamageLog.val",
                -checked_player_damage_shift,
                predicate=lambda ctx: ctx.item.id2 in player_uids and ctx.item.val > 0,
            )(current)
        current = clamp_field("DamageLog.val", lo_dmg, hi_dmg)(current)

        for t_idx in range(len(current.logs)):
            for d_idx in range(len(current.logs[t_idx].dam)):
                dmg = current.logs[t_idx].dam[d_idx]
                if dmg.val <= 0 or dmg.id2 not in player_uids:
                    continue
                uid = dmg.id2
                cur_hp = hp_by_uid[uid]
                allowed = max(0, cur_hp - floor_by_uid[uid])
                if dmg.val > allowed:
                    current = shift_field(
                        "DamageLog.val",
                        -(dmg.val - allowed),
                        predicate=lambda ctx, _t=t_idx, _d=d_idx: (
                            ctx.turn_index == _t and ctx.item_index == _d
                        ),
                    )(current)
                    hp_by_uid[uid] = cur_hp - allowed
                else:
                    hp_by_uid[uid] = cur_hp - dmg.val

        current = clamp_field("BattlerModelLog.hp", 0, None)(current)
        current = clamp_field("BattlerModelLog.mp", cfg.min_mp, cfg.max_mp)(current)

        return reconcile_end_state(current, config=cfg)

    return _transform


TRANSFORM_REGISTRY: dict[str, TransformSpec] = {
    "damage_amplifier": TransformSpec(
        name="damage_amplifier",
        description="Scale outgoing damage values by factor in [1.0, 2.0] and reconcile battler HP/MP state.",
        target_fields=("DamageLog.val", "BattlerModelLog.hp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"factor": 1.5, "only_player_attackers": False}
        ),
        factory=make_damage_amplifier,
    ),
    "defense_modifier": TransformSpec(
        name="defense_modifier",
        description="Shift incoming damage mitigation (hp_delta) and round-step MP (mp_delta) with HP/MP reconciliation.",
        target_fields=("DamageLog.val", "BattlerModelLog.hp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"hp_delta": 0, "mp_delta": 0, "target_scope": "players_only"}
        ),
        factory=make_defense_modifier,
    ),
    "victory_normalizer": TransformSpec(
        name="victory_normalizer",
        description="Down-shift incoming ally damage and reconcile HP/MP into plausibility bounds so deployed allies survive.",
        target_fields=("DamageLog.val", "BattlerModelLog.hp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"min_ally_hp": 1, "player_damage_shift": 0}
        ),
        factory=make_victory_normalizer,
    ),
}


def register_transform(
    spec: TransformSpec, *, overwrite: bool = False
) -> TransformSpec:
    """Register a ``TransformSpec`` in ``TRANSFORM_REGISTRY``."""
    if not isinstance(spec, TransformSpec):
        raise ValueError(
            f"Expected TransformSpec, got {type(spec).__name__}"
        )
    if spec.name in TRANSFORM_REGISTRY and not overwrite:
        raise ValueError(f"Transform {spec.name!r} is already registered")
    TRANSFORM_REGISTRY[spec.name] = spec
    return spec


def get_transform_spec(name: str) -> TransformSpec:
    """Retrieve a registered ``TransformSpec`` by name."""
    if name not in TRANSFORM_REGISTRY:
        raise KeyError(f"Unknown registered transform: {name!r}")
    return TRANSFORM_REGISTRY[name]


def build_transform(name: str, /, **params: Any) -> Transform:
    """Instantiate a registered transform by name with merged default parameters."""
    spec = get_transform_spec(name)
    merged = dict(spec.default_params)
    merged.update(params)
    return spec.factory(**merged)


def build_chain(
    specs: Sequence[str | tuple[str, Mapping[str, Any]] | Mapping[str, Any]],
    *,
    name: str = "TransformChain",
    config: ValidationConfig | None = None,
    logger: logging.Logger | AssistLogger | None = None,
) -> TransformChain:
    """Build a ``TransformChain`` from registered transform names or ``(name, params)`` specs."""
    steps: list[TransformStep] = []
    for idx, entry in enumerate(specs):
        params: dict[str, Any]
        if isinstance(entry, str):
            transform_name = entry
            params = {}
        elif (
            isinstance(entry, tuple)
            and len(entry) == 2
            and isinstance(entry[0], str)
            and isinstance(entry[1], Mapping)
        ):
            transform_name = entry[0]
            params = dict(entry[1])
        elif isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
            transform_name = entry["name"]
            if "params" in entry:
                raw_params = entry["params"]
                if not isinstance(raw_params, Mapping):
                    raise ValueError(
                        f"Chain spec {idx}: 'params' must be a Mapping"
                    )
                params = dict(raw_params)
            else:
                params = {k: v for k, v in entry.items() if k != "name"}
        else:
            raise ValueError(
                f"Chain spec {idx}: expected str, (name, params) tuple, or mapping with 'name'"
            )

        spec = get_transform_spec(transform_name)
        if config is not None and "config" not in params:
            try:
                sig = inspect.signature(spec.factory)
                if "config" in sig.parameters:
                    params["config"] = config
            except (TypeError, ValueError):
                pass

        transform = build_transform(transform_name, **params)
        steps.append(
            TransformStep(
                name=transform_name,
                transform=transform,
                preserved_invariants=spec.preserved_invariants,
            )
        )

    return TransformChain(steps, name=name, logger=logger)

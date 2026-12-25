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
    BuffLog,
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
from limbud_assist.battle_log.validator import (
    ValidationConfig,
    _build_body_to_parts_map,
    _effective_turn_damage,
    _match_start_units,
)
from limbud_assist.logging_setup import AssistLogger

_VALID_TARGET_SCOPES: frozenset[str] = frozenset(
    {"players_only", "enemies_only", "all"}
)
_VALID_POLARITIES: frozenset[str] = frozenset({"buff", "debuff"})
_ARCHETYPE_DST_MAP: dict[str, int] = {
    "burn": 1,
    "combustion": 1,
    "bleed": 1,
    "laceration": 1,
    "tremor": 1,
    "vibration": 1,
    "rupture": 1,
    "burst": 1,
    "sinking": 1,
    "poise": 3,
    "breath": 3,
    "charge": 3,
    "slash": 0,
    "pierce": 0,
    "penetrate": 0,
    "blunt": 0,
    "hit": 0,
}
DAMAGE_FACTOR_MIN: float = 0.5
DAMAGE_FACTOR_MAX: float = 4.0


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
    """Create a transform scaling outgoing damage by ``factor in [0.5, 4.0]`` with reconciliation."""
    checked_factor = _require_finite_number(factor, label="factor")
    if not (DAMAGE_FACTOR_MIN <= float(checked_factor) <= DAMAGE_FACTOR_MAX):
        raise ValueError(
            f"damage_amplifier factor must be in [{DAMAGE_FACTOR_MIN}, {DAMAGE_FACTOR_MAX}], got {checked_factor!r}"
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
    """Create a transform down-shifting incoming ally damage so deployed allies survive.

    Note: ``ReqPacket_Exit*`` reports win/loss separately from ``ReqPacket_BattleLog``
    (e.g., ``ReqPacket_ExitMirrorDungeonMapNode.noderesult``,
    ``ReqPacket_ExitStageBattle.iswin``), so ``victory_normalizer`` modifies only the
    uploaded ``BattleLogSet`` trajectory and does NOT change the effective outcome sent by
    ``ReqPacket_Exit*``.
    """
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


def make_mp_economy_tuning(
    *,
    factor: float = 1.0,
    include_start_mp: bool = True,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform scaling battler MP within bounds with per-round cap and dead-unit freeze."""
    checked_factor = _require_finite_number(factor, label="factor")
    if not (0.0 <= float(checked_factor) <= 4.0):
        raise ValueError(
            f"mp_economy_tuning factor must be in [0.0, 4.0], got {checked_factor!r}"
        )
    if not isinstance(include_start_mp, bool):
        raise ValueError("include_start_mp must be a bool")

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs:
            return log_set

        if include_start_mp:
            current = scale_field("UnitStartData.mp", checked_factor, rounding="round")(
                log_set
            )
            current = clamp_field("UnitStartData.mp", cfg.min_mp, cfg.max_mp)(current)
            current = scale_field(
                "BattlerModelLog.mp", checked_factor, rounding="round"
            )(current)
        else:
            current = scale_field(
                "BattlerModelLog.mp",
                checked_factor,
                rounding="round",
                predicate=lambda ctx: ctx.turn_index is not None and ctx.turn_index >= 1,
            )(log_set)

        current = clamp_field("BattlerModelLog.mp", cfg.min_mp, cfg.max_mp)(current)

        new_turns = list(current.logs)
        turns_changed = False
        for t_idx in range(1, len(new_turns)):
            prev_turn = new_turns[t_idx - 1]
            curr_turn = new_turns[t_idx]
            prev_by_uid: dict[int, BattlerModelLog] = {
                b.uid: b for b in prev_turn.ba
            }
            new_ba: list[BattlerModelLog] = []
            changed = False
            for b in curr_turn.ba:
                prev_b = prev_by_uid.get(b.uid)
                if prev_b is None:
                    new_ba.append(b)
                    continue
                lo_mp = max(cfg.min_mp, prev_b.mp - cfg.max_mp_delta_per_round)
                hi_mp = min(
                    cfg.max_mp,
                    prev_b.mp if prev_b.hp == 0 else prev_b.mp + cfg.max_mp_delta_per_round,
                )
                if lo_mp > hi_mp:
                    lo_mp = hi_mp
                new_mp = max(lo_mp, min(hi_mp, b.mp))
                if new_mp != b.mp:
                    changed = True
                    new_ba.append(replace(b, mp=new_mp))
                else:
                    new_ba.append(b)

            if changed:
                turns_changed = True
                new_turns[t_idx] = replace(curr_turn, ba=tuple(new_ba))

        if turns_changed:
            return replace(current, logs=tuple(new_turns))
        return current

    return _transform


def make_buff_duration_scaling(
    *,
    factor: float = 1.0,
    min_value: int = 0,
    max_value: int = 99,
) -> Transform:
    """Create a transform scaling and clamping ``BuffLog.va`` values."""
    checked_factor = _require_finite_number(factor, label="factor")
    if not (0.0 <= float(checked_factor) <= 4.0):
        raise ValueError(
            f"buff_duration_scaling factor must be in [0.0, 4.0], got {checked_factor!r}"
        )
    checked_min = _require_strict_int(min_value, label="min_value")
    checked_max = _require_strict_int(max_value, label="max_value")
    if checked_min < 0 or checked_max < checked_min:
        raise ValueError(
            f"buff_duration_scaling requires 0 <= min_value <= max_value, "
            f"got min_value={checked_min!r}, max_value={checked_max!r}"
        )

    scale_step = scale_field("BuffLog.va", checked_factor, rounding="round")
    clamp_step = clamp_field("BuffLog.va", checked_min, checked_max)

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        return clamp_step(scale_step(log_set))

    return _transform


def make_ego_stock_refill(
    *,
    delta: int = 0,
    include_before_egs: bool = False,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform shifting EGO sin stock ``egs`` arrays within per-turn and empty-skill invariants."""
    checked_delta = _require_strict_int(delta, label="delta")
    if not isinstance(include_before_egs, bool):
        raise ValueError("include_before_egs must be a bool")

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if checked_delta == 0:
            return log_set

        current = log_set
        if include_before_egs:
            current = shift_field("BeforeStartLog.egs", checked_delta)(current)
            current = clamp_field("BeforeStartLog.egs", 0, cfg.max_ego_stock_value)(
                current
            )

        for t_idx in range(len(current.logs)):
            prev_egs = (
                current.before.egs if t_idx == 0 else current.logs[t_idx - 1].egs
            )
            curr_turn = current.logs[t_idx]
            if not curr_turn.egs or len(curr_turn.egs) != len(prev_egs):
                continue

            can_increase = bool(curr_turn.sk)
            if checked_delta > 0 and not can_increase:
                if sum(curr_turn.egs) > sum(prev_egs):
                    continue
                for s_idx in range(len(curr_turn.egs)):
                    old_val = current.logs[t_idx].egs[s_idx]
                    prev_val = prev_egs[s_idx]
                    lo_val = max(0, prev_val - cfg.max_ego_stock_delta_per_turn)
                    hi_val = min(cfg.max_ego_stock_value, prev_val)
                    if lo_val > hi_val:
                        lo_val = hi_val
                    if old_val < lo_val:
                        current = shift_field(
                            "TurnLogSet.egs",
                            lo_val - old_val,
                            predicate=lambda ctx, _t=t_idx, _s=s_idx: (
                                ctx.turn_index == _t and ctx.item_index == _s
                            ),
                        )(current)
                continue

            for s_idx in range(len(curr_turn.egs)):
                old_val = current.logs[t_idx].egs[s_idx]
                prev_val = prev_egs[s_idx]
                lo_val = max(0, prev_val - cfg.max_ego_stock_delta_per_turn)
                hi_val = min(
                    cfg.max_ego_stock_value,
                    prev_val + cfg.max_ego_stock_delta_per_turn,
                )
                if lo_val > hi_val:
                    lo_val = hi_val
                target = max(lo_val, min(hi_val, old_val + checked_delta))
                if target != old_val:
                    current = shift_field(
                        "TurnLogSet.egs",
                        target - old_val,
                        predicate=lambda ctx, _t=t_idx, _s=s_idx: (
                            ctx.turn_index == _t and ctx.item_index == _s
                        ),
                    )(current)

        return current

    return _transform


def make_effect_injector(
    *,
    buff_id: int = 0,
    magnitude: int = 0,
    duration: int = 1,
    polarity: Literal["buff", "debuff"] = "buff",
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    max_value: int = 99,
) -> Transform:
    """Create a transform upserting ``BuffLog(id, va)`` on targeted battlers.

    Note: wire ``BuffLog`` exposes only ``{id, va}`` with no separate duration field
    (``il2cpp.cs:159174-159184``). ``duration`` is validated (``>= 1``) and ``va`` is
    clamped non-negatively to ``[0, max_value]`` regardless of ``polarity`` so it
    remains compatible with ``buff_duration_scaling`` (``va >= 0``).
    """
    checked_buff_id = _require_strict_int(buff_id, label="buff_id")
    if checked_buff_id < 0:
        raise ValueError(
            f"effect_injector buff_id must be >= 0, got {checked_buff_id!r}"
        )
    checked_magnitude = _require_strict_int(magnitude, label="magnitude")
    if checked_magnitude < 0:
        raise ValueError(
            f"effect_injector magnitude must be >= 0, got {checked_magnitude!r}"
        )
    checked_duration = _require_strict_int(duration, label="duration")
    if checked_duration < 1:
        raise ValueError(
            f"effect_injector duration must be >= 1, got {checked_duration!r}"
        )
    checked_max_value = _require_strict_int(max_value, label="max_value")
    if checked_max_value < 0:
        raise ValueError(
            f"effect_injector max_value must be >= 0, got {checked_max_value!r}"
        )
    if not isinstance(polarity, str) or polarity not in _VALID_POLARITIES:
        raise ValueError(
            f"Invalid polarity {polarity!r}; expected one of {sorted(_VALID_POLARITIES)}"
        )
    if not isinstance(target_scope, str) or target_scope not in _VALID_TARGET_SCOPES:
        raise ValueError(
            f"Invalid target_scope {target_scope!r}; expected one of {sorted(_VALID_TARGET_SCOPES)}"
        )

    eff_va = min(checked_max_value, checked_magnitude)

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs or checked_buff_id == 0 or checked_magnitude == 0:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        target_uids = _resolve_target_uids(log_set, matched_players, target_scope)
        if not target_uids:
            return log_set

        new_turns = list(log_set.logs)
        turns_changed = False
        for t_idx, turn in enumerate(log_set.logs):
            new_ba: list[BattlerModelLog] = []
            ba_changed = False
            for b in turn.ba:
                if b.uid not in target_uids:
                    new_ba.append(b)
                    continue
                found = False
                new_bf_list: list[BuffLog] = []
                bf_changed = False
                for bf in b.bf:
                    if bf.id == checked_buff_id and not found:
                        found = True
                        if bf.va != eff_va:
                            new_bf_list.append(BuffLog(id=checked_buff_id, va=eff_va))
                            bf_changed = True
                        else:
                            new_bf_list.append(bf)
                    else:
                        new_bf_list.append(bf)
                if not found:
                    new_bf_list.append(BuffLog(id=checked_buff_id, va=eff_va))
                    bf_changed = True
                if bf_changed:
                    ba_changed = True
                    new_ba.append(replace(b, bf=tuple(new_bf_list)))
                else:
                    new_ba.append(b)

            if ba_changed:
                turns_changed = True
                new_turns[t_idx] = replace(turn, ba=tuple(new_ba))

        if turns_changed:
            return replace(log_set, logs=tuple(new_turns))
        return log_set

    return _transform


def make_damage_type_mastery(
    *,
    preferred_dst: int | None = None,
    target_dst_map: Mapping[int, int] | None = None,
    only_player_attackers: bool = True,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform setting ``DamageLog.dst`` within ``valid_damage_source_types``."""
    if not isinstance(only_player_attackers, bool):
        raise ValueError("only_player_attackers must be a bool")

    cfg = config or ValidationConfig()

    checked_preferred_dst: int | None = None
    if preferred_dst is not None:
        checked_preferred_dst = _require_strict_int(
            preferred_dst, label="preferred_dst"
        )
        if checked_preferred_dst not in cfg.valid_damage_source_types:
            raise ValueError(
                f"preferred_dst={checked_preferred_dst} not in valid_damage_source_types "
                f"{sorted(cfg.valid_damage_source_types)}"
            )

    checked_map: dict[int, int] = {}
    if target_dst_map is not None:
        if not isinstance(target_dst_map, Mapping):
            raise ValueError(
                f"target_dst_map must be a Mapping, got {type(target_dst_map).__name__}"
            )
        for raw_k, raw_v in target_dst_map.items():
            k = _require_strict_int(raw_k, label="target_dst_map key")
            v = _require_strict_int(raw_v, label="target_dst_map value")
            if v not in cfg.valid_damage_source_types:
                raise ValueError(
                    f"target_dst_map[{k}]={v} not in valid_damage_source_types "
                    f"{sorted(cfg.valid_damage_source_types)}"
                )
            checked_map[k] = v

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs or (checked_preferred_dst is None and not checked_map):
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_uids = frozenset(matched_players.keys())

        new_turns = list(log_set.logs)
        turns_changed = False
        for t_idx, turn in enumerate(log_set.logs):
            new_dam: list[DamageLog] = []
            dam_changed = False
            for dmg in turn.dam:
                if only_player_attackers and dmg.id1 not in player_uids:
                    new_dam.append(dmg)
                    continue
                if dmg.id2 in checked_map:
                    new_dst = checked_map[dmg.id2]
                elif checked_preferred_dst is not None:
                    new_dst = checked_preferred_dst
                else:
                    new_dst = dmg.dst

                if new_dst != dmg.dst:
                    dam_changed = True
                    new_dam.append(replace(dmg, dst=new_dst))
                else:
                    new_dam.append(dmg)

            if dam_changed:
                turns_changed = True
                new_turns[t_idx] = replace(turn, dam=tuple(new_dam))

        if turns_changed:
            return replace(log_set, logs=tuple(new_turns))
        return log_set

    return _transform


def make_immortal(
    *,
    min_ally_hp: int = 1,
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform keeping targeted units at or above ``min_ally_hp`` with reconciliation."""
    checked_min_hp = _require_strict_int(min_ally_hp, label="min_ally_hp")
    if checked_min_hp < 1:
        raise ValueError(
            f"immortal min_ally_hp must be >= 1, got {checked_min_hp!r}"
        )
    if not isinstance(target_scope, str) or target_scope not in _VALID_TARGET_SCOPES:
        raise ValueError(
            f"Invalid target_scope {target_scope!r}; expected one of {sorted(_VALID_TARGET_SCOPES)}"
        )

    cfg = config or ValidationConfig()
    if target_scope == "players_only":
        return make_victory_normalizer(
            min_ally_hp=checked_min_hp,
            player_damage_shift=0,
            config=cfg,
        )

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if not log_set.logs:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_uids = set(matched_players.keys())
        target_uids = _resolve_target_uids(log_set, matched_players, target_scope)
        if not target_uids:
            return log_set

        lo_dmg = max(0, cfg.min_damage_value)
        hi_dmg = max(lo_dmg, cfg.max_single_hit_damage)
        current = clamp_field("DamageLog.val", lo_dmg, hi_dmg)(log_set)

        hp_by_uid: dict[int, int] = {}
        floor_by_uid: dict[int, int] = {}

        for t_idx in range(len(current.logs)):
            turn = current.logs[t_idx]
            for b in turn.ba:
                if b.uid in target_uids and b.uid not in hp_by_uid:
                    start_hp = (
                        matched_players[b.uid].hp
                        if b.uid in matched_players and t_idx == 0
                        else b.hp
                    )
                    hp_by_uid[b.uid] = start_hp
                    floor_by_uid[b.uid] = min(start_hp, checked_min_hp)

            body_to_parts = (
                _build_body_to_parts_map(turn, player_uids)
                if cfg.pair_body_part_damage
                else {}
            )

            for d_idx in range(len(current.logs[t_idx].dam)):
                dmg = current.logs[t_idx].dam[d_idx]
                if dmg.val <= 0:
                    continue
                affected_uids: list[int] = []
                if dmg.id2 in target_uids and dmg.id2 in hp_by_uid:
                    affected_uids.append(dmg.id2)
                for body_uid, part_uids in body_to_parts.items():
                    if (
                        dmg.id2 in part_uids
                        and body_uid in target_uids
                        and body_uid in hp_by_uid
                        and body_uid not in affected_uids
                    ):
                        affected_uids.append(body_uid)
                if not affected_uids:
                    continue

                allowed = min(
                    max(0, hp_by_uid[u] - floor_by_uid[u]) for u in affected_uids
                )
                actual_dmg = min(dmg.val, allowed)
                if actual_dmg < dmg.val:
                    current = shift_field(
                        "DamageLog.val",
                        -(dmg.val - actual_dmg),
                        predicate=lambda ctx, _t=t_idx, _d=d_idx: (
                            ctx.turn_index == _t and ctx.item_index == _d
                        ),
                    )(current)
                for u in affected_uids:
                    hp_by_uid[u] = hp_by_uid[u] - actual_dmg

        current = clamp_field("BattlerModelLog.hp", 0, None)(current)
        current = clamp_field("BattlerModelLog.mp", cfg.min_mp, cfg.max_mp)(current)
        return reconcile_end_state(current, config=cfg)

    return _transform


def make_heal_regeneration(
    *,
    heal_per_round: int = 0,
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    cap_to_start_hp: bool = True,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform adding per-round HP regeneration to living targeted units.

    Never resurrects units at ``hp == 0``. Under ``live_validation_config()``
    (``allow_unlogged_hp_heal=True`` / ``allow_unlogged_hp_mitigation=True``), unlogged
    heals emit ``WARN``; under strict ``ValidationConfig()``, unlogged heals ``FAIL``
    invariants #1/#2 so ``TransformChain`` fails closed.
    """
    checked_heal = _require_strict_int(heal_per_round, label="heal_per_round")
    if checked_heal < 0:
        raise ValueError(
            f"heal_regeneration heal_per_round must be >= 0, got {checked_heal!r}"
        )
    if not isinstance(target_scope, str) or target_scope not in _VALID_TARGET_SCOPES:
        raise ValueError(
            f"Invalid target_scope {target_scope!r}; expected one of {sorted(_VALID_TARGET_SCOPES)}"
        )
    if not isinstance(cap_to_start_hp, bool):
        raise ValueError("cap_to_start_hp must be a bool")

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if checked_heal == 0 or not log_set.logs:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_uids = set(matched_players.keys())
        target_uids = _resolve_target_uids(log_set, matched_players, target_scope)
        if not target_uids:
            return log_set

        start_hp_by_uid: dict[int, int] = {
            uid: unit.hp for uid, unit in matched_players.items()
        }
        prev_orig_hp: dict[int, int] = {}
        prev_new_hp: dict[int, int] = {}

        new_turns = list(log_set.logs)
        turns_changed = False

        for t_idx, turn in enumerate(log_set.logs):
            if t_idx == 0:
                for b in turn.ba:
                    if b.hp > 0 and b.uid not in start_hp_by_uid:
                        start_hp_by_uid[b.uid] = b.hp
                    prev_orig_hp[b.uid] = b.hp
                    prev_new_hp[b.uid] = b.hp
                continue

            next_orig_by_uid: dict[int, BattlerModelLog] = {}
            next_turn_dmg_by_uid: dict[int, int] = {}
            if t_idx + 1 < len(log_set.logs):
                next_turn = log_set.logs[t_idx + 1]
                next_orig_by_uid = {b.uid: b for b in next_turn.ba}
                body_to_parts = (
                    _build_body_to_parts_map(turn, player_uids)
                    if cfg.pair_body_part_damage
                    else {}
                )
                dmg_by_target: dict[int, int] = {}
                for dmg in turn.dam:
                    if dmg.val > 0:
                        dmg_by_target[dmg.id2] = dmg_by_target.get(dmg.id2, 0) + dmg.val
                for b in turn.ba:
                    next_turn_dmg_by_uid[b.uid] = _effective_turn_damage(
                        b.uid, dmg_by_target, body_to_parts
                    )

            new_ba: list[BattlerModelLog] = []
            ba_changed = False
            for b in turn.ba:
                if b.hp > 0 and b.uid not in start_hp_by_uid:
                    start_hp_by_uid[b.uid] = b.hp

                if b.uid not in target_uids or b.hp <= 0:
                    prev_orig_hp[b.uid] = b.hp
                    prev_new_hp[b.uid] = b.hp
                    new_ba.append(b)
                    continue

                if b.uid in prev_new_hp and prev_orig_hp[b.uid] > 0:
                    orig_delta = b.hp - prev_orig_hp[b.uid]
                    healed_hp = prev_new_hp[b.uid] + orig_delta + checked_heal
                else:
                    healed_hp = b.hp + checked_heal

                if cap_to_start_hp:
                    cap_hp = start_hp_by_uid.get(b.uid, b.hp)
                    healed_hp = min(cap_hp, healed_hp)

                next_orig_b = next_orig_by_uid.get(b.uid)
                if next_orig_b is not None and next_orig_b.hp == 0:
                    lethal_ceiling = max(b.hp, next_turn_dmg_by_uid.get(b.uid, 0))
                    healed_hp = min(healed_hp, lethal_ceiling)

                healed_hp = max(1, healed_hp)
                prev_orig_hp[b.uid] = b.hp
                prev_new_hp[b.uid] = healed_hp
                if healed_hp != b.hp:
                    ba_changed = True
                    new_ba.append(replace(b, hp=healed_hp))
                else:
                    new_ba.append(b)

            if ba_changed:
                turns_changed = True
                new_turns[t_idx] = replace(turn, ba=tuple(new_ba))

        if turns_changed:
            return replace(log_set, logs=tuple(new_turns))
        return log_set

    return _transform


def make_revive_fallen(
    *,
    revive_hp: int = 0,
    max_revives_per_unit: int = 1,
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform restoring fallen units (``hp == 0``) to ``min(start_hp, revive_hp)``.

    Keeps the exact ``uid`` and ``id`` (preserving #3 ``uid_roster_stability``) and
    preserves dead-unit MP on the revival turn. Note that under strict
    ``ValidationConfig``, invariant #2 flags ``unlogged resurrection`` so
    ``TransformChain`` fails closed unless the caller explicitly handles resurrection.
    """
    checked_revive_hp = _require_strict_int(revive_hp, label="revive_hp")
    if checked_revive_hp < 0:
        raise ValueError(
            f"revive_fallen revive_hp must be >= 0, got {checked_revive_hp!r}"
        )
    checked_max_revives = _require_strict_int(
        max_revives_per_unit, label="max_revives_per_unit"
    )
    if checked_max_revives < 0:
        raise ValueError(
            f"revive_fallen max_revives_per_unit must be >= 0, got {checked_max_revives!r}"
        )
    if not isinstance(target_scope, str) or target_scope not in _VALID_TARGET_SCOPES:
        raise ValueError(
            f"Invalid target_scope {target_scope!r}; expected one of {sorted(_VALID_TARGET_SCOPES)}"
        )

    cfg = config or ValidationConfig()

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if checked_revive_hp == 0 or checked_max_revives == 0 or not log_set.logs:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        player_uids = set(matched_players.keys())
        target_uids = _resolve_target_uids(log_set, matched_players, target_scope)
        if not target_uids:
            return log_set

        start_hp_by_uid: dict[int, int] = {
            uid: unit.hp for uid, unit in matched_players.items()
        }
        seen_positive: set[int] = set()
        revive_counts: dict[int, int] = {}
        prev_by_uid: dict[int, BattlerModelLog] = {}

        new_turns = list(log_set.logs)
        turns_changed = False

        for t_idx, turn in enumerate(log_set.logs):
            if t_idx == 0:
                for b in turn.ba:
                    if b.hp > 0:
                        seen_positive.add(b.uid)
                        start_hp_by_uid.setdefault(b.uid, b.hp)
                    prev_by_uid[b.uid] = b
                continue

            prev_turn = new_turns[t_idx - 1]
            body_to_parts = (
                _build_body_to_parts_map(prev_turn, player_uids)
                if cfg.pair_body_part_damage
                else {}
            )
            prev_dmg_by_target: dict[int, int] = {}
            for dmg in prev_turn.dam:
                if dmg.val > 0:
                    prev_dmg_by_target[dmg.id2] = (
                        prev_dmg_by_target.get(dmg.id2, 0) + dmg.val
                    )

            new_ba: list[BattlerModelLog] = []
            ba_changed = False
            curr_by_uid: dict[int, BattlerModelLog] = {}

            for b in turn.ba:
                if b.hp > 0:
                    seen_positive.add(b.uid)
                    start_hp_by_uid.setdefault(b.uid, b.hp)
                    new_ba.append(b)
                    curr_by_uid[b.uid] = b
                    continue

                prev_b = prev_by_uid.get(b.uid)
                if b.uid not in target_uids or prev_b is None:
                    new_ba.append(b)
                    curr_by_uid[b.uid] = b
                    continue

                used_revives = revive_counts.get(b.uid, 0)
                if (
                    prev_b.hp == 0
                    and (b.uid in seen_positive or prev_b.hp == 0)
                    and used_revives < checked_max_revives
                ):
                    start_hp = start_hp_by_uid.get(b.uid, checked_revive_hp)
                    restored_hp = min(start_hp, checked_revive_hp)
                    frozen_mp = min(b.mp, prev_b.mp)
                    revive_counts[b.uid] = used_revives + 1
                    updated = replace(b, hp=restored_hp, mp=frozen_mp)
                    new_ba.append(updated)
                    curr_by_uid[b.uid] = updated
                    if updated != b:
                        ba_changed = True
                elif prev_b.hp > 0 and used_revives > 0:
                    td = _effective_turn_damage(
                        b.uid, prev_dmg_by_target, body_to_parts
                    )
                    carried_hp = max(0, prev_b.hp - td)
                    updated = replace(b, hp=carried_hp) if carried_hp != b.hp else b
                    new_ba.append(updated)
                    curr_by_uid[b.uid] = updated
                    if updated != b:
                        ba_changed = True
                else:
                    new_ba.append(b)
                    curr_by_uid[b.uid] = b

            prev_by_uid = curr_by_uid
            if ba_changed:
                turns_changed = True
                new_turns[t_idx] = replace(turn, ba=tuple(new_ba))

        if turns_changed:
            return replace(log_set, logs=tuple(new_turns))
        return log_set

    return _transform


def make_infinite_ego(
    *,
    target_stock: int | None = None,
    include_before_egs: bool = False,
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform moving EGO sin stock ``egs`` toward ``target_stock`` within #5 bounds."""
    if not isinstance(include_before_egs, bool):
        raise ValueError("include_before_egs must be a bool")

    cfg = config or ValidationConfig()
    checked_target: int | None = None
    if target_stock is not None:
        checked_target = _require_strict_int(target_stock, label="target_stock")
        if not (0 <= checked_target <= cfg.max_ego_stock_value):
            raise ValueError(
                f"infinite_ego target_stock={checked_target} outside [0, {cfg.max_ego_stock_value}]"
            )

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if checked_target is None:
            return log_set

        current = log_set
        if include_before_egs and current.before.egs:
            target_before = tuple(
                max(0, min(cfg.max_ego_stock_value, checked_target))
                for _ in current.before.egs
            )
            if target_before != current.before.egs:
                current = replace(
                    current, before=replace(current.before, egs=target_before)
                )

        if not current.logs:
            return current

        new_turns = list(current.logs)
        turns_changed = False
        for t_idx in range(len(new_turns)):
            prev_egs = (
                current.before.egs if t_idx == 0 else new_turns[t_idx - 1].egs
            )
            curr_turn = new_turns[t_idx]
            if not curr_turn.egs or len(curr_turn.egs) != len(prev_egs):
                continue

            can_increase = bool(curr_turn.sk)
            desired: list[int] = []
            for prev_val in prev_egs:
                lo_val = max(0, prev_val - cfg.max_ego_stock_delta_per_turn)
                hi_val = min(
                    cfg.max_ego_stock_value,
                    prev_val + cfg.max_ego_stock_delta_per_turn,
                )
                if lo_val > hi_val:
                    lo_val = hi_val
                desired.append(max(lo_val, min(hi_val, checked_target)))

            if not can_increase and sum(desired) > sum(prev_egs):
                capped: list[int] = []
                for prev_val in prev_egs:
                    lo_val = max(0, prev_val - cfg.max_ego_stock_delta_per_turn)
                    hi_val = min(cfg.max_ego_stock_value, prev_val)
                    if lo_val > hi_val:
                        lo_val = hi_val
                    capped.append(max(lo_val, min(hi_val, checked_target)))
                desired = capped

            new_egs = tuple(desired)
            if new_egs != curr_turn.egs:
                turns_changed = True
                new_turns[t_idx] = replace(curr_turn, egs=new_egs)

        if turns_changed:
            return replace(current, logs=tuple(new_turns))
        return current

    return _transform


def make_mp_unlimited(
    *,
    target_mp: int | None = None,
    include_start_mp: bool = True,
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a transform raising/setting battler MP toward ``target_mp`` within #1/#2/#6 bounds."""
    if not isinstance(include_start_mp, bool):
        raise ValueError("include_start_mp must be a bool")
    if not isinstance(target_scope, str) or target_scope not in _VALID_TARGET_SCOPES:
        raise ValueError(
            f"Invalid target_scope {target_scope!r}; expected one of {sorted(_VALID_TARGET_SCOPES)}"
        )

    cfg = config or ValidationConfig()
    checked_target: int | None = None
    if target_mp is not None:
        checked_target = _require_strict_int(target_mp, label="target_mp")
        if not (cfg.min_mp <= checked_target <= cfg.max_mp):
            raise ValueError(
                f"mp_unlimited target_mp={checked_target} outside [{cfg.min_mp}, {cfg.max_mp}]"
            )

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        if checked_target is None or not log_set.logs:
            return log_set

        matched_players, _ = _match_start_units(log_set)
        target_uids = _resolve_target_uids(log_set, matched_players, target_scope)
        if not target_uids:
            return log_set

        current = log_set
        if include_start_mp and target_scope in ("players_only", "all"):
            new_un = tuple(
                replace(u, mp=checked_target) if u.mp != checked_target else u
                for u in current.before.un
            )
            if new_un != current.before.un:
                current = replace(current, before=replace(current.before, un=new_un))

        new_turns = list(current.logs)
        turns_changed = False

        if include_start_mp:
            t0 = new_turns[0]
            new_ba_0 = tuple(
                replace(b, mp=checked_target)
                if b.uid in target_uids and b.mp != checked_target
                else b
                for b in t0.ba
            )
            if new_ba_0 != t0.ba:
                turns_changed = True
                new_turns[0] = replace(t0, ba=new_ba_0)

        for t_idx in range(1, len(new_turns)):
            prev_by_uid = {b.uid: b for b in new_turns[t_idx - 1].ba}
            curr_turn = new_turns[t_idx]
            new_ba: list[BattlerModelLog] = []
            ba_changed = False
            for b in curr_turn.ba:
                if b.uid not in target_uids:
                    new_ba.append(b)
                    continue
                prev_b = prev_by_uid.get(b.uid)
                if prev_b is None:
                    new_mp = checked_target
                elif prev_b.hp == 0:
                    lo_mp = max(cfg.min_mp, prev_b.mp - cfg.max_mp_delta_per_round)
                    hi_mp = min(cfg.max_mp, prev_b.mp)
                    if lo_mp > hi_mp:
                        lo_mp = hi_mp
                    new_mp = max(lo_mp, min(hi_mp, checked_target))
                else:
                    lo_mp = max(cfg.min_mp, prev_b.mp - cfg.max_mp_delta_per_round)
                    hi_mp = min(cfg.max_mp, prev_b.mp + cfg.max_mp_delta_per_round)
                    if lo_mp > hi_mp:
                        lo_mp = hi_mp
                    new_mp = max(lo_mp, min(hi_mp, checked_target))

                if new_mp != b.mp:
                    ba_changed = True
                    new_ba.append(replace(b, mp=new_mp))
                else:
                    new_ba.append(b)

            if ba_changed:
                turns_changed = True
                new_turns[t_idx] = replace(curr_turn, ba=tuple(new_ba))

        if turns_changed:
            return replace(current, logs=tuple(new_turns))
        return current

    return _transform


def make_loadout_optimizer(
    *,
    buff_id: int = 0,
    buff_magnitude: int = 0,
    buff_duration: int = 1,
    buff_polarity: Literal["buff", "debuff"] = "buff",
    preferred_dst: int | None = None,
    min_ally_hp: int = 1,
    enable_immortal: bool = False,
    heal_per_round: int = 0,
    target_ego_stock: int | None = None,
    target_mp: int | None = None,
    only_player_attackers: bool = True,
    target_scope: Literal["players_only", "enemies_only", "all"] = "players_only",
    config: ValidationConfig | None = None,
) -> Transform:
    """Create a composite macro orchestrating effect, damage-type, sustain, EGO, and MP macros."""
    if not isinstance(enable_immortal, bool):
        raise ValueError("enable_immortal must be a bool")

    cfg = config or ValidationConfig()
    effect_step = make_effect_injector(
        buff_id=buff_id,
        magnitude=buff_magnitude,
        duration=buff_duration,
        polarity=buff_polarity,
        target_scope=target_scope,
    )
    dst_step = make_damage_type_mastery(
        preferred_dst=preferred_dst,
        only_player_attackers=only_player_attackers,
        config=cfg,
    )
    immortal_step = make_immortal(
        min_ally_hp=min_ally_hp,
        target_scope=target_scope,
        config=cfg,
    )
    heal_step = make_heal_regeneration(
        heal_per_round=heal_per_round,
        target_scope=target_scope,
        config=cfg,
    )
    ego_step = make_infinite_ego(
        target_stock=target_ego_stock,
        config=cfg,
    )
    mp_step = make_mp_unlimited(
        target_mp=target_mp,
        target_scope=target_scope,
        config=cfg,
    )

    pipeline: list[Transform] = []
    if buff_id > 0 and buff_magnitude > 0:
        pipeline.append(effect_step)
    if preferred_dst is not None:
        pipeline.append(dst_step)
    if enable_immortal:
        pipeline.append(immortal_step)
    if heal_per_round > 0:
        pipeline.append(heal_step)
    if target_ego_stock is not None:
        pipeline.append(ego_step)
    if target_mp is not None:
        pipeline.append(mp_step)

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        current = log_set
        for step in pipeline:
            current = step(current)
        return current

    return _transform


def build_masterdb_loadout_params(
    masterdb: Any,
    *,
    archetype: str = "",
    target_dst: int | None = None,
) -> dict[str, Any]:
    """Extract safe ``loadout_optimizer`` parameters from ``masterdb`` for ``archetype``."""
    if not isinstance(archetype, str):
        raise ValueError(
            f"archetype must be a str, got {type(archetype).__name__}"
        )

    cfg = ValidationConfig()
    resolved_dst: int | None = None
    if target_dst is not None:
        checked_dst = _require_strict_int(target_dst, label="target_dst")
        if checked_dst not in cfg.valid_damage_source_types:
            raise ValueError(
                f"target_dst={checked_dst} not in valid_damage_source_types "
                f"{sorted(cfg.valid_damage_source_types)}"
            )
        resolved_dst = checked_dst

    canonical_arch = archetype.strip().lower()
    if masterdb is not None and canonical_arch:
        canon_fn = getattr(masterdb, "_canonical_keyword", None)
        if callable(canon_fn):
            try:
                canon_res = canon_fn(archetype)
                if isinstance(canon_res, str) and canon_res.strip():
                    canonical_arch = canon_res.strip().lower()
            except Exception:
                pass

    if resolved_dst is None and canonical_arch:
        resolved_dst = _ARCHETYPE_DST_MAP.get(canonical_arch)

    buff_id = 0
    buff_magnitude = 0
    if masterdb is not None:
        get_buff_fn = getattr(masterdb, "get_start_buff", None)
        start_buffs_map = getattr(masterdb, "_start_buffs", None)
        if callable(get_buff_fn) and isinstance(start_buffs_map, Mapping):
            fallback_id = 0
            for raw_key in sorted(start_buffs_map.keys(), key=str):
                try:
                    meta = get_buff_fn(str(raw_key))
                except Exception:
                    meta = None
                if not isinstance(meta, Mapping):
                    continue
                raw_id = meta.get("id", raw_key)
                try:
                    parsed_id = int(str(raw_id).strip())
                except (ValueError, TypeError):
                    continue
                if parsed_id <= 0:
                    continue
                if fallback_id == 0:
                    fallback_id = parsed_id
                haystack = " ".join(
                    str(meta.get(field, "")).lower()
                    for field in ("name", "description")
                )
                if canonical_arch and canonical_arch in haystack:
                    buff_id = parsed_id
                    break
            if buff_id == 0 and fallback_id > 0:
                buff_id = fallback_id
            if buff_id > 0:
                buff_magnitude = 2

        recipes_fn = getattr(masterdb, "recipes_for_archetype", None)
        if callable(recipes_fn) and canonical_arch:
            try:
                recipes = recipes_fn(canonical_arch)
            except Exception:
                recipes = ()
            if recipes and resolved_dst is None and 5 in cfg.valid_damage_source_types:
                resolved_dst = 5

    return {
        "buff_id": buff_id,
        "buff_magnitude": buff_magnitude,
        "buff_duration": 1,
        "buff_polarity": "buff",
        "preferred_dst": resolved_dst,
        "min_ally_hp": 1,
        "enable_immortal": False,
        "heal_per_round": 0,
        "target_ego_stock": None,
        "target_mp": None,
        "only_player_attackers": True,
        "target_scope": "players_only",
    }


TRANSFORM_REGISTRY: dict[str, TransformSpec] = {
    "damage_amplifier": TransformSpec(
        name="damage_amplifier",
        description=f"Scale outgoing damage values by factor in [{DAMAGE_FACTOR_MIN}, {DAMAGE_FACTOR_MAX}] and reconcile battler HP/MP state.",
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
        description="Down-shift incoming ally damage and reconcile HP/MP into plausibility bounds so deployed allies survive. Note: ReqPacket_Exit* reports win/loss separately from ReqPacket_BattleLog (e.g., ReqPacket_ExitMirrorDungeonMapNode.noderesult, ReqPacket_ExitStageBattle.iswin), so victory_normalizer modifies only the uploaded BattleLogSet trajectory and does NOT change the effective outcome sent by ReqPacket_Exit*.",
        target_fields=("DamageLog.val", "BattlerModelLog.hp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"min_ally_hp": 1, "player_damage_shift": 0}
        ),
        factory=make_victory_normalizer,
    ),
    "mp_economy_tuning": TransformSpec(
        name="mp_economy_tuning",
        description="Scale battler MP (and optionally starting UnitStartData.mp) within [min_mp, max_mp] with per-round step caps and dead-unit MP freeze.",
        target_fields=("UnitStartData.mp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType({"factor": 1.0, "include_start_mp": True}),
        factory=make_mp_economy_tuning,
    ),
    "buff_duration_scaling": TransformSpec(
        name="buff_duration_scaling",
        description="Scale and clamp BuffLog.va values (wire BuffLog exposes only {id, va} with no separate duration/turn field per B0 dump evidence il2cpp.cs:159174-159184).",
        target_fields=("BuffLog.va",),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"factor": 1.0, "min_value": 0, "max_value": 99}
        ),
        factory=make_buff_duration_scaling,
    ),
    "ego_stock_refill": TransformSpec(
        name="ego_stock_refill",
        description="Shift and clamp EGO sin stock egs arrays (targets BeforeStartLog.egs and TurnLogSet.egs, not EgoGiftLog, per B0 dump evidence il2cpp.cs:327799-327813) within per-turn delta and empty-skill bounds.",
        target_fields=("BeforeStartLog.egs", "TurnLogSet.egs"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType({"delta": 0, "include_before_egs": False}),
        factory=make_ego_stock_refill,
    ),
    "effect_injector": TransformSpec(
        name="effect_injector",
        description="Upsert BuffLog(id, va) entries onto targeted battlers (wire BuffLog exposes only {id, va} with no separate duration field per il2cpp.cs:159174-159184).",
        target_fields=("BuffLog.id", "BuffLog.va"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {
                "buff_id": 0,
                "magnitude": 0,
                "duration": 1,
                "polarity": "buff",
                "target_scope": "players_only",
                "max_value": 99,
            }
        ),
        factory=make_effect_injector,
    ),
    "damage_type_mastery": TransformSpec(
        name="damage_type_mastery",
        description="Set DamageLog.dst to preferred or per-target damage source type within valid_damage_source_types (0..10).",
        target_fields=("DamageLog.dst",),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {
                "preferred_dst": None,
                "target_dst_map": None,
                "only_player_attackers": True,
            }
        ),
        factory=make_damage_type_mastery,
    ),
    "immortal": TransformSpec(
        name="immortal",
        description="Keep targeted battlers at or above min_ally_hp by capping incoming DamageLog.val and reconciling HP/MP end state.",
        target_fields=("DamageLog.val", "BattlerModelLog.hp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"min_ally_hp": 1, "target_scope": "players_only"}
        ),
        factory=make_immortal,
    ),
    "heal_regeneration": TransformSpec(
        name="heal_regeneration",
        description="Apply per-round HP regeneration to living targeted battlers (never resurrects hp=0; warns under live_validation_config and fails closed under strict ValidationConfig).",
        target_fields=("BattlerModelLog.hp",),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {
                "heal_per_round": 0,
                "target_scope": "players_only",
                "cap_to_start_hp": True,
            }
        ),
        factory=make_heal_regeneration,
    ),
    "revive_fallen": TransformSpec(
        name="revive_fallen",
        description="Restore fallen battlers (hp=0) to min(start_hp, revive_hp) while keeping uid/id stable and dead-unit MP frozen (flags #2 unlogged resurrection under strict ValidationConfig).",
        target_fields=("BattlerModelLog.hp",),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {
                "revive_hp": 0,
                "max_revives_per_unit": 1,
                "target_scope": "players_only",
            }
        ),
        factory=make_revive_fallen,
    ),
    "infinite_ego": TransformSpec(
        name="infinite_ego",
        description="Refill EGO sin stock egs toward target_stock within max_ego_stock_delta_per_turn and empty-skill bounds.",
        target_fields=("BeforeStartLog.egs", "TurnLogSet.egs"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {"target_stock": None, "include_before_egs": False}
        ),
        factory=make_infinite_ego,
    ),
    "mp_unlimited": TransformSpec(
        name="mp_unlimited",
        description="Set or ramp targeted battler MP toward target_mp within [min_mp, max_mp], max_mp_delta_per_round, and dead-unit MP freeze.",
        target_fields=("UnitStartData.mp", "BattlerModelLog.mp"),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {
                "target_mp": None,
                "include_start_mp": True,
                "target_scope": "players_only",
            }
        ),
        factory=make_mp_unlimited,
    ),
    "loadout_optimizer": TransformSpec(
        name="loadout_optimizer",
        description="Composite Stage C macro composing effect_injector, damage_type_mastery, immortal, heal_regeneration, infinite_ego, and mp_unlimited.",
        target_fields=(
            "BuffLog.id",
            "BuffLog.va",
            "DamageLog.dst",
            "DamageLog.val",
            "BattlerModelLog.hp",
            "UnitStartData.mp",
            "BattlerModelLog.mp",
            "BeforeStartLog.egs",
            "TurnLogSet.egs",
        ),
        preserved_invariants=CANONICAL_INVARIANTS,
        default_params=MappingProxyType(
            {
                "buff_id": 0,
                "buff_magnitude": 0,
                "buff_duration": 1,
                "buff_polarity": "buff",
                "preferred_dst": None,
                "min_ally_hp": 1,
                "enable_immortal": False,
                "heal_per_round": 0,
                "target_ego_stock": None,
                "target_mp": None,
                "only_player_attackers": True,
                "target_scope": "players_only",
            }
        ),
        factory=make_loadout_optimizer,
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

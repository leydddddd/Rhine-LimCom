"""Pure, composable, invariant-checked transformations for BattleLogSet payloads."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
import inspect
import logging
import math
from typing import Any, Literal

from limbud_assist.battle_log.schema import (
    SCHEMA_ANCHORS,
    BattleLogEnvelope,
    BattleLogSet,
    BattlerModelLog,
    UnitStartData,
    TurnLogSet,
)
from limbud_assist.battle_log.validator import (
    ValidationConfig,
    ValidationReport,
    _build_body_to_parts_map,
    _effective_turn_damage,
    _match_start_units,
    validate_battle_log,
)
from limbud_assist.logging_setup import AssistLogger

CANONICAL_INVARIANTS: tuple[str, ...] = (
    "hp_mp_reconciliation",
    "per_round_monotonicity",
    "uid_roster_stability",
    "sequential_round_wave_counters",
    "ego_stock_consistency",
    "plausibility_boundaries",
    "envelope_coherence",
)

_CANONICAL_INVARIANT_SET: frozenset[str] = frozenset(CANONICAL_INVARIANTS)

Transform = Callable[[BattleLogSet], BattleLogSet]

_CONTAINER_ONLY_FIELDS: dict[str, frozenset[str]] = {
    "BattleLogSet": frozenset({"before", "logs"}),
    "BeforeStartLog": frozenset({"egi", "un"}),
    "UnitStartData": frozenset({"egs"}),
    "TurnLogSet": frozenset({"ba", "sk", "dam"}),
    "BattlerModelLog": frozenset({"bf"}),
}

_TURN_SCOPED_STRUCTS: frozenset[str] = frozenset(
    {"TurnLogSet", "BattlerModelLog", "BuffLog", "SkillLog", "DamageLog"}
)

_SELECTABLE_INT_FIELDS: dict[str, frozenset[str]] = {
    struct: frozenset(
        field
        for field in fields
        if field not in _CONTAINER_ONLY_FIELDS.get(struct, frozenset())
    )
    for struct, fields in SCHEMA_ANCHORS.items()
    if struct != "ReqPacket_BattleLog"
}

_VALID_ROUNDING_MODES: frozenset[str] = frozenset({"round", "floor", "ceil", "trunc"})
_VALID_REDISTRIBUTE_SCOPES: frozenset[str] = frozenset({"per_turn", "global"})
_VALID_BUILTIN_RULES: frozenset[str] = frozenset({"uniform", "equal", "reverse"})

_PositionKey = tuple[int | None, int | None, int | None]


def _require_strict_int(value: Any, *, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label}: expected strict int, got {type(value).__name__}")
    return value


def _require_finite_number(value: Any, *, label: str) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label}: expected int or float, got {type(value).__name__}")
    if not math.isfinite(float(value)):
        raise ValueError(f"{label}: expected finite number, got {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class FieldContext:
    """Contextual metadata passed to selector predicates and custom rules."""

    log_set: BattleLogSet
    turn_index: int | None = None
    item_index: int | None = None
    sub_index: int | None = None
    turn: TurnLogSet | None = None
    item: Any = None
    parent: Any = None


@dataclass(frozen=True, slots=True)
class FieldSelector:
    """Validated selector targeting an integer wire field on a BattleLogSet struct."""

    struct: str
    field: str
    predicate: Callable[[FieldContext], bool] | None = None

    def __post_init__(self) -> None:
        valid_fields = _SELECTABLE_INT_FIELDS.get(self.struct)
        if valid_fields is None:
            raise ValueError(
                f"Unknown or non-transformable BattleLogSet struct: {self.struct!r}"
            )
        if self.field not in valid_fields:
            if self.field in SCHEMA_ANCHORS[self.struct]:
                raise ValueError(
                    f"Field {self.struct}.{self.field} is a non-integer container field"
                )
            raise ValueError(
                f"Unknown field {self.field!r} for struct {self.struct!r}"
            )
        if self.predicate is not None and not callable(self.predicate):
            raise ValueError("FieldSelector.predicate must be callable or None")


def parse_selector(
    selector: str | FieldSelector,
    *,
    predicate: Callable[[FieldContext], bool] | None = None,
) -> FieldSelector:
    """Parse and validate a ``'StructName.field_name'`` string or ``FieldSelector``."""
    if predicate is not None and not callable(predicate):
        raise ValueError("predicate must be callable or None")

    if isinstance(selector, FieldSelector):
        base = FieldSelector(
            struct=selector.struct,
            field=selector.field,
            predicate=selector.predicate,
        )
        if predicate is None:
            return base
        if base.predicate is None:
            return replace(base, predicate=predicate)
        first_pred = base.predicate
        second_pred = predicate

        def _composed(ctx: FieldContext) -> bool:
            return bool(first_pred(ctx) and second_pred(ctx))

        return replace(base, predicate=_composed)

    if isinstance(selector, str):
        parts = selector.split(".")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise ValueError(
                f"Invalid selector {selector!r}; expected 'StructName.field_name'"
            )
        return FieldSelector(struct=parts[0], field=parts[1], predicate=predicate)

    raise ValueError(
        f"Expected str or FieldSelector, got {type(selector).__name__}"
    )


def _match(
    predicate: Callable[[FieldContext], bool] | None, ctx: FieldContext
) -> bool:
    return True if predicate is None else bool(predicate(ctx))


def _collect_matches(
    log_set: BattleLogSet,
    selector: FieldSelector,
) -> list[tuple[_PositionKey, FieldContext, int]]:
    """Collect matching ``(position_key, context, int_value)`` tuples in traversal order."""
    struct = selector.struct
    field = selector.field
    pred = selector.predicate
    matches: list[tuple[_PositionKey, FieldContext, int]] = []

    if struct == "BattleLogSet":
        ctx = FieldContext(log_set=log_set, item=log_set)
        if _match(pred, ctx):
            matches.append(((None, None, None), ctx, getattr(log_set, field)))
        return matches

    if struct == "BeforeStartLog":
        before = log_set.before
        if field == "egs":
            for idx, val in enumerate(before.egs):
                ctx = FieldContext(
                    log_set=log_set, item_index=idx, item=before, parent=log_set
                )
                if _match(pred, ctx):
                    matches.append(((None, idx, None), ctx, val))
        else:
            ctx = FieldContext(log_set=log_set, item=before, parent=log_set)
            if _match(pred, ctx):
                matches.append(((None, None, None), ctx, getattr(before, field)))
        return matches

    if struct == "EgoGiftLog":
        for idx, gift in enumerate(log_set.before.egi):
            ctx = FieldContext(
                log_set=log_set,
                item_index=idx,
                item=gift,
                parent=log_set.before,
            )
            if _match(pred, ctx):
                matches.append(((None, idx, None), ctx, getattr(gift, field)))
        return matches

    if struct == "UnitStartData":
        for idx, unit in enumerate(log_set.before.un):
            ctx = FieldContext(
                log_set=log_set,
                item_index=idx,
                item=unit,
                parent=log_set.before,
            )
            if _match(pred, ctx):
                matches.append(((None, idx, None), ctx, getattr(unit, field)))
        return matches

    if struct == "EgoStartData":
        for u_idx, unit in enumerate(log_set.before.un):
            for e_idx, ego in enumerate(unit.egs):
                ctx = FieldContext(
                    log_set=log_set,
                    item_index=u_idx,
                    sub_index=e_idx,
                    item=ego,
                    parent=unit,
                )
                if _match(pred, ctx):
                    matches.append(((None, u_idx, e_idx), ctx, getattr(ego, field)))
        return matches

    for t_idx, turn in enumerate(log_set.logs):
        if struct == "TurnLogSet":
            if field == "egs":
                for s_idx, val in enumerate(turn.egs):
                    ctx = FieldContext(
                        log_set=log_set,
                        turn_index=t_idx,
                        item_index=s_idx,
                        turn=turn,
                        item=turn,
                        parent=log_set,
                    )
                    if _match(pred, ctx):
                        matches.append(((t_idx, s_idx, None), ctx, val))
            else:
                ctx = FieldContext(
                    log_set=log_set,
                    turn_index=t_idx,
                    turn=turn,
                    item=turn,
                    parent=log_set,
                )
                if _match(pred, ctx):
                    matches.append(((t_idx, None, None), ctx, getattr(turn, field)))
        elif struct == "BattlerModelLog":
            for b_idx, battler in enumerate(turn.ba):
                ctx = FieldContext(
                    log_set=log_set,
                    turn_index=t_idx,
                    item_index=b_idx,
                    turn=turn,
                    item=battler,
                    parent=turn,
                )
                if _match(pred, ctx):
                    matches.append(((t_idx, b_idx, None), ctx, getattr(battler, field)))
        elif struct == "BuffLog":
            for b_idx, battler in enumerate(turn.ba):
                for bf_idx, buff in enumerate(battler.bf):
                    ctx = FieldContext(
                        log_set=log_set,
                        turn_index=t_idx,
                        item_index=b_idx,
                        sub_index=bf_idx,
                        turn=turn,
                        item=buff,
                        parent=battler,
                    )
                    if _match(pred, ctx):
                        matches.append(
                            ((t_idx, b_idx, bf_idx), ctx, getattr(buff, field))
                        )
        elif struct == "SkillLog":
            for s_idx, skill in enumerate(turn.sk):
                ctx = FieldContext(
                    log_set=log_set,
                    turn_index=t_idx,
                    item_index=s_idx,
                    turn=turn,
                    item=skill,
                    parent=turn,
                )
                if _match(pred, ctx):
                    matches.append(((t_idx, s_idx, None), ctx, getattr(skill, field)))
        elif struct == "DamageLog":
            for d_idx, dmg in enumerate(turn.dam):
                ctx = FieldContext(
                    log_set=log_set,
                    turn_index=t_idx,
                    item_index=d_idx,
                    turn=turn,
                    item=dmg,
                    parent=turn,
                )
                if _match(pred, ctx):
                    matches.append(((t_idx, d_idx, None), ctx, getattr(dmg, field)))

    return matches


def _apply_replacements(
    log_set: BattleLogSet,
    selector: FieldSelector,
    replacements: dict[_PositionKey, int],
) -> BattleLogSet:
    """Return a new immutable ``BattleLogSet`` with matched integer fields replaced."""
    if not replacements:
        return log_set

    struct = selector.struct
    field = selector.field

    if struct == "BattleLogSet":
        return replace(log_set, **{field: replacements[(None, None, None)]})

    if struct == "BeforeStartLog":
        before = log_set.before
        if field == "egs":
            new_egs = tuple(
                replacements.get((None, idx, None), val)
                for idx, val in enumerate(before.egs)
            )
            return replace(log_set, before=replace(before, egs=new_egs))
        return replace(
            log_set,
            before=replace(before, **{field: replacements[(None, None, None)]}),
        )

    if struct == "EgoGiftLog":
        new_egi = tuple(
            replace(gift, **{field: replacements[(None, idx, None)]})
            if (None, idx, None) in replacements
            else gift
            for idx, gift in enumerate(log_set.before.egi)
        )
        return replace(log_set, before=replace(log_set.before, egi=new_egi))

    if struct == "UnitStartData":
        new_un = tuple(
            replace(unit, **{field: replacements[(None, idx, None)]})
            if (None, idx, None) in replacements
            else unit
            for idx, unit in enumerate(log_set.before.un)
        )
        return replace(log_set, before=replace(log_set.before, un=new_un))

    if struct == "EgoStartData":
        new_un_ego: list[UnitStartData] = []
        for u_idx, unit in enumerate(log_set.before.un):
            changed = any(
                (None, u_idx, e_idx) in replacements for e_idx in range(len(unit.egs))
            )
            if not changed:
                new_un_ego.append(unit)
            else:
                new_egs = tuple(
                    replace(ego, **{field: replacements[(None, u_idx, e_idx)]})
                    if (None, u_idx, e_idx) in replacements
                    else ego
                    for e_idx, ego in enumerate(unit.egs)
                )
                new_un_ego.append(replace(unit, egs=new_egs))
        return replace(
            log_set, before=replace(log_set.before, un=tuple(new_un_ego))
        )

    touched_turns = {key[0] for key in replacements if key[0] is not None}
    new_logs: list[TurnLogSet] = []
    for t_idx, turn in enumerate(log_set.logs):
        if t_idx not in touched_turns:
            new_logs.append(turn)
            continue

        if struct == "TurnLogSet":
            if field == "egs":
                new_t_egs = tuple(
                    replacements.get((t_idx, s_idx, None), val)
                    for s_idx, val in enumerate(turn.egs)
                )
                new_logs.append(replace(turn, egs=new_t_egs))
            else:
                new_logs.append(
                    replace(turn, **{field: replacements[(t_idx, None, None)]})
                )
        elif struct == "BattlerModelLog":
            new_ba = tuple(
                replace(b, **{field: replacements[(t_idx, b_idx, None)]})
                if (t_idx, b_idx, None) in replacements
                else b
                for b_idx, b in enumerate(turn.ba)
            )
            new_logs.append(replace(turn, ba=new_ba))
        elif struct == "BuffLog":
            new_ba_buff: list[BattlerModelLog] = []
            for b_idx, b in enumerate(turn.ba):
                changed = any(
                    (t_idx, b_idx, bf_idx) in replacements
                    for bf_idx in range(len(b.bf))
                )
                if not changed:
                    new_ba_buff.append(b)
                else:
                    new_bf = tuple(
                        replace(bf, **{field: replacements[(t_idx, b_idx, bf_idx)]})
                        if (t_idx, b_idx, bf_idx) in replacements
                        else bf
                        for bf_idx, bf in enumerate(b.bf)
                    )
                    new_ba_buff.append(replace(b, bf=new_bf))
            new_logs.append(replace(turn, ba=tuple(new_ba_buff)))
        elif struct == "SkillLog":
            new_sk = tuple(
                replace(sk, **{field: replacements[(t_idx, s_idx, None)]})
                if (t_idx, s_idx, None) in replacements
                else sk
                for s_idx, sk in enumerate(turn.sk)
            )
            new_logs.append(replace(turn, sk=new_sk))
        elif struct == "DamageLog":
            new_dam = tuple(
                replace(d, **{field: replacements[(t_idx, d_idx, None)]})
                if (t_idx, d_idx, None) in replacements
                else d
                for d_idx, d in enumerate(turn.dam)
            )
            new_logs.append(replace(turn, dam=new_dam))

    return replace(log_set, logs=tuple(new_logs))


def _map_field(
    selector: FieldSelector,
    mapper: Callable[[int, FieldContext], int],
) -> Transform:
    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        matches = _collect_matches(log_set, selector)
        if not matches:
            return log_set
        replacements: dict[_PositionKey, int] = {}
        for key, ctx, old_val in matches:
            new_val = _require_strict_int(
                mapper(old_val, ctx),
                label=f"{selector.struct}.{selector.field}",
            )
            replacements[key] = new_val
        return _apply_replacements(log_set, selector, replacements)

    return _transform


def scale_field(
    selector: str | FieldSelector,
    factor: int | float,
    *,
    rounding: Literal["round", "floor", "ceil", "trunc"] = "round",
    predicate: Callable[[FieldContext], bool] | None = None,
) -> Transform:
    """Return a pure Transform multiplying matched integer fields by ``factor``."""
    parsed = parse_selector(selector, predicate=predicate)
    checked_factor = _require_finite_number(factor, label="factor")
    if rounding not in _VALID_ROUNDING_MODES:
        raise ValueError(
            f"Unsupported rounding mode {rounding!r}; expected one of {sorted(_VALID_ROUNDING_MODES)}"
        )

    def _scale(old_val: int, _ctx: FieldContext) -> int:
        if isinstance(checked_factor, int):
            return old_val * checked_factor
        scaled = old_val * float(checked_factor)
        if rounding == "round":
            return int(round(scaled))
        if rounding == "floor":
            return math.floor(scaled)
        if rounding == "ceil":
            return math.ceil(scaled)
        return math.trunc(scaled)

    return _map_field(parsed, _scale)


def shift_field(
    selector: str | FieldSelector,
    delta: int,
    *,
    predicate: Callable[[FieldContext], bool] | None = None,
) -> Transform:
    """Return a pure Transform adding integer ``delta`` to matched fields."""
    parsed = parse_selector(selector, predicate=predicate)
    checked_delta = _require_strict_int(delta, label="delta")

    def _shift(old_val: int, _ctx: FieldContext) -> int:
        return old_val + checked_delta

    return _map_field(parsed, _shift)


def clamp_field(
    selector: str | FieldSelector,
    lo: int | None = None,
    hi: int | None = None,
    *,
    predicate: Callable[[FieldContext], bool] | None = None,
) -> Transform:
    """Return a pure Transform clamping matched integer fields to ``[lo, hi]``."""
    parsed = parse_selector(selector, predicate=predicate)
    checked_lo = None if lo is None else _require_strict_int(lo, label="lo")
    checked_hi = None if hi is None else _require_strict_int(hi, label="hi")
    if checked_lo is not None and checked_hi is not None and checked_lo > checked_hi:
        raise ValueError(
            f"clamp_field requires lo <= hi, got lo={checked_lo} > hi={checked_hi}"
        )

    def _clamp(old_val: int, _ctx: FieldContext) -> int:
        val = old_val
        if checked_lo is not None and val < checked_lo:
            val = checked_lo
        if checked_hi is not None and val > checked_hi:
            val = checked_hi
        return val

    return _map_field(parsed, _clamp)


def _uniform_redistribute(values: list[int]) -> list[int]:
    n = len(values)
    if n == 0:
        return []
    total = sum(values)
    q, r = divmod(total, n)
    return [q + 1 if i < r else q for i in range(n)]


def _validate_redistribute_output(
    result: Any, expected_len: int, *, label: str
) -> list[int]:
    if isinstance(result, (str, bytes, bytearray)) or not isinstance(result, Sequence):
        raise ValueError(
            f"{label}: redistribute rule must return a Sequence of ints, got {type(result).__name__}"
        )
    if len(result) != expected_len:
        raise ValueError(
            f"{label}: redistribute rule returned {len(result)} items, expected {expected_len}"
        )
    return [
        _require_strict_int(item, label=f"{label}[{idx}]")
        for idx, item in enumerate(result)
    ]


def _resolve_rule_callable(
    rule: str | Callable[..., Sequence[int]],
) -> Callable[[list[int], list[FieldContext]], Sequence[int]]:
    if isinstance(rule, str):
        if rule not in _VALID_BUILTIN_RULES:
            raise ValueError(
                f"Unknown redistribute rule {rule!r}; expected one of {sorted(_VALID_BUILTIN_RULES)}"
            )
        if rule in ("uniform", "equal"):
            return lambda values, _ctxs: _uniform_redistribute(values)
        return lambda values, _ctxs: list(reversed(values))

    if not callable(rule):
        raise ValueError(
            f"redistribute rule must be a rule name or callable, got {type(rule).__name__}"
        )

    try:
        sig = inspect.signature(rule)
    except (TypeError, ValueError):
        def _fallback_call(values: list[int], ctxs: list[FieldContext]) -> Sequence[int]:
            try:
                return rule(values, ctxs)
            except TypeError:
                return rule(values)

        return _fallback_call

    accepts_two = False
    accepts_one = False
    try:
        sig.bind([], [])
        accepts_two = True
    except TypeError:
        pass
    try:
        sig.bind([])
        accepts_one = True
    except TypeError:
        pass

    if not accepts_one and not accepts_two:
        raise ValueError(
            "redistribute callable rule must accept (values) or (values, contexts)"
        )

    if accepts_two:
        return lambda values, ctxs: rule(values, ctxs)
    return lambda values, _ctxs: rule(values)


def redistribute(
    selector: str | FieldSelector,
    rule: str | Callable[..., Sequence[int]],
    *,
    scope: Literal["per_turn", "global"] = "per_turn",
    predicate: Callable[[FieldContext], bool] | None = None,
) -> Transform:
    """Return a pure Transform redistributing matched integer fields per turn or globally."""
    parsed = parse_selector(selector, predicate=predicate)
    if scope not in _VALID_REDISTRIBUTE_SCOPES:
        raise ValueError(
            f"Invalid scope {scope!r}; expected 'per_turn' or 'global'"
        )
    rule_fn = _resolve_rule_callable(rule)
    effective_scope: Literal["per_turn", "global"] = (
        scope if parsed.struct in _TURN_SCOPED_STRUCTS else "global"
    )
    label = f"redistribute({parsed.struct}.{parsed.field})"

    def _transform(log_set: BattleLogSet) -> BattleLogSet:
        matches = _collect_matches(log_set, parsed)
        if not matches:
            return log_set

        replacements: dict[_PositionKey, int] = {}
        if effective_scope == "global":
            keys = [m[0] for m in matches]
            ctxs = [m[1] for m in matches]
            vals = [m[2] for m in matches]
            new_vals = _validate_redistribute_output(
                rule_fn(vals, ctxs), len(vals), label=label
            )
            for key, new_val in zip(keys, new_vals):
                replacements[key] = new_val
        else:
            groups: dict[int, list[tuple[_PositionKey, FieldContext, int]]] = {}
            for entry in matches:
                t_idx = entry[0][0]
                assert t_idx is not None
                groups.setdefault(t_idx, []).append(entry)
            for group in groups.values():
                keys = [m[0] for m in group]
                ctxs = [m[1] for m in group]
                vals = [m[2] for m in group]
                new_vals = _validate_redistribute_output(
                    rule_fn(vals, ctxs), len(vals), label=label
                )
                for key, new_val in zip(keys, new_vals):
                    replacements[key] = new_val

        return _apply_replacements(log_set, parsed, replacements)

    return _transform


def reconcile_end_state(
    log_set: BattleLogSet,
    *,
    config: ValidationConfig | None = None,
) -> BattleLogSet:
    """Re-derive per-unit HP and dead-unit MP freezes forward from starting/spawn HP."""
    if not log_set.logs:
        return log_set

    cfg = config or ValidationConfig()
    matched_players, _ = _match_start_units(log_set)
    player_uids = set(matched_players.keys())

    new_turns: list[TurnLogSet] = []
    for t_idx, turn in enumerate(log_set.logs):
        if t_idx == 0:
            new_ba_0 = tuple(
                replace(b, hp=matched_players[b.uid].hp)
                if b.uid in matched_players and b.hp != matched_players[b.uid].hp
                else b
                for b in turn.ba
            )
            new_turns.append(
                turn if new_ba_0 == turn.ba else replace(turn, ba=new_ba_0)
            )
            continue

        prev_turn = new_turns[t_idx - 1]
        prev_by_uid = {b.uid: b for b in prev_turn.ba}
        body_to_parts = (
            _build_body_to_parts_map(prev_turn, player_uids)
            if cfg.pair_body_part_damage
            else {}
        )
        dmg_by_target: dict[int, int] = {}
        for dmg in prev_turn.dam:
            if dmg.val > 0:
                dmg_by_target[dmg.id2] = dmg_by_target.get(dmg.id2, 0) + dmg.val

        new_ba_list: list[BattlerModelLog] = []
        changed = False
        for b in turn.ba:
            prev_b = prev_by_uid.get(b.uid)
            if prev_b is None:
                new_ba_list.append(b)
                continue

            turn_dmg = _effective_turn_damage(b.uid, dmg_by_target, body_to_parts)
            next_hp = 0 if prev_b.hp == 0 else max(0, prev_b.hp - turn_dmg)
            if prev_b.hp == 0:
                lo_mp = max(cfg.min_mp, prev_b.mp - cfg.max_mp_delta_per_round)
                hi_mp = min(cfg.max_mp, prev_b.mp)
                if lo_mp > hi_mp:
                    lo_mp = hi_mp
                next_mp = max(lo_mp, min(hi_mp, b.mp))
            else:
                next_mp = b.mp

            if next_hp != b.hp or next_mp != b.mp:
                changed = True
                new_ba_list.append(replace(b, hp=next_hp, mp=next_mp))
            else:
                new_ba_list.append(b)

        new_turns.append(
            replace(turn, ba=tuple(new_ba_list)) if changed else turn
        )

    return replace(log_set, logs=tuple(new_turns))


@dataclass(frozen=True, slots=True)
class TransformStep:
    """Named transform step declaring the canonical invariants it aims to preserve."""

    name: str
    transform: Transform
    preserved_invariants: tuple[str, ...] = CANONICAL_INVARIANTS

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("TransformStep.name must be a non-empty string")
        if not callable(self.transform):
            raise ValueError("TransformStep.transform must be callable")
        invariants = tuple(self.preserved_invariants)
        unknown = [inv for inv in invariants if inv not in _CANONICAL_INVARIANT_SET]
        if unknown:
            raise ValueError(
                f"Unknown invariant name(s) in preserved_invariants: {unknown}"
            )
        object.__setattr__(self, "preserved_invariants", invariants)


@dataclass(frozen=True, slots=True)
class TransformResult:
    """Outcome of applying a ``TransformChain`` with fail-closed invariant validation."""

    log_set: BattleLogSet
    applied: bool
    report: ValidationReport
    warnings: tuple[str, ...] = ()
    failed_invariants: tuple[str, ...] = ()


class TransformChain:
    """Sequential, fail-closed pipeline of BattleLogSet transforms."""

    def __init__(
        self,
        steps: Sequence[Transform | TransformStep],
        *,
        name: str = "TransformChain",
        logger: logging.Logger | AssistLogger | None = None,
    ) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("TransformChain.name must be a non-empty string")
        normalized: list[TransformStep] = []
        for idx, step in enumerate(steps):
            if isinstance(step, TransformStep):
                normalized.append(step)
            elif callable(step):
                step_name = getattr(step, "__name__", "") or f"step_{idx}"
                normalized.append(TransformStep(name=step_name, transform=step))
            else:
                raise ValueError(
                    f"Step {idx} must be a Transform or TransformStep, got {type(step).__name__}"
                )
        self.name = name
        self.steps: tuple[TransformStep, ...] = tuple(normalized)
        self._logger = logger

    def _emit_warning(self, message: str) -> None:
        if self._logger is None:
            logging.getLogger(__name__).warning("%s", message)
        elif isinstance(self._logger, AssistLogger):
            self._logger.warning("BattleLog", message)
        else:
            self._logger.warning("%s", message)

    def apply(
        self,
        log_set: BattleLogSet,
        *,
        envelope: BattleLogEnvelope | None = None,
        config: ValidationConfig | None = None,
    ) -> TransformResult:
        """Apply all steps and validate against the 7 invariants; fail closed on failure."""
        candidate = log_set
        for step in self.steps:
            candidate = step.transform(candidate)

        report = validate_battle_log(candidate, envelope=envelope, config=config)
        if not report.passed:
            failed_names = tuple(item.name for item in report.failed_invariants)
            warn_msg = (
                f"TransformChain '{self.name}' failed closed on invariants: "
                f"{', '.join(failed_names)}"
            )
            self._emit_warning(warn_msg)
            return TransformResult(
                log_set=log_set,
                applied=False,
                report=report,
                warnings=(warn_msg,),
                failed_invariants=failed_names,
            )

        warn_strings: list[str] = []
        for item in report.results:
            if item.status == "WARN":
                if item.details:
                    for detail in item.details:
                        warn_strings.append(f"{item.name}: {detail}")
                else:
                    warn_strings.append(item.name)

        return TransformResult(
            log_set=candidate,
            applied=True,
            report=report,
            warnings=tuple(warn_strings),
            failed_invariants=(),
        )

    def __call__(self, log_set: BattleLogSet) -> BattleLogSet:
        return self.apply(log_set).log_set

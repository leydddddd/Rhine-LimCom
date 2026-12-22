"""Read-only 7-invariant validator for Limbus Company BattleLogSet payloads.

Implements the canonical 7 invariants documented in ``OLD_HANDOFF.md`` §2.7c.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
import uuid

from limbud_assist.battle_log.schema import (
    BattleLogEnvelope,
    BattleLogSet,
    BattlerModelLog,
    UnitStartData,
)

Severity = Literal["PASS", "WARN", "FAIL"]


@dataclass(frozen=True, slots=True)
class ValidationConfig:
    """Configurable thresholds for the 7 battle-log invariants."""

    min_mp: int = -45
    max_mp: int = 45
    min_damage_value: int = 0
    warn_single_hit_damage: int = 2500
    max_single_hit_damage: int = 10000
    max_single_hit_to_level_ratio: float = 150.0
    valid_damage_source_types: frozenset[int] = frozenset(range(0, 11))
    expected_ego_stock_len: int = 7
    max_ego_stock_value: int = 999
    max_ego_stock_delta_per_turn: int = 30
    max_mp_delta_per_round: int = 45
    allow_unlogged_hp_heal: bool = False
    min_seconds_per_round: float = 2.0
    warn_seconds_per_round: float = 5.0
    min_inter_battle_seconds: float = 3.0


@dataclass(frozen=True, slots=True)
class InvariantResult:
    """Result for a single invariant check."""

    invariant_id: int
    name: str
    status: Severity
    details: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Aggregated validation report across all 7 invariants."""

    results: tuple[InvariantResult, ...]

    @property
    def passed(self) -> bool:
        return all(item.status != "FAIL" for item in self.results)

    @property
    def has_warnings(self) -> bool:
        return any(item.status == "WARN" for item in self.results)

    @property
    def status(self) -> Severity:
        if any(item.status == "FAIL" for item in self.results):
            return "FAIL"
        if any(item.status == "WARN" for item in self.results):
            return "WARN"
        return "PASS"

    @property
    def failed_invariants(self) -> tuple[InvariantResult, ...]:
        return tuple(item for item in self.results if item.status == "FAIL")

    def by_id(self, invariant_id: int) -> InvariantResult:
        for item in self.results:
            if item.invariant_id == invariant_id:
                return item
        raise KeyError(f"Unknown invariant_id: {invariant_id}")

    def summary(self) -> str:
        lines = [f"ValidationReport [{self.status}]"]
        for item in self.results:
            detail_suffix = f" — {'; '.join(item.details)}" if item.details else ""
            lines.append(
                f"  [{item.status}] #{item.invariant_id} {item.name}{detail_suffix}"
            )
        return "\n".join(lines)


def _merge_status(current: Severity, candidate: Severity) -> Severity:
    if current == "FAIL" or candidate == "FAIL":
        return "FAIL"
    if current == "WARN" or candidate == "WARN":
        return "WARN"
    return "PASS"


def _match_start_units(
    log_set: BattleLogSet,
) -> tuple[dict[int, UnitStartData], list[UnitStartData]]:
    """Match ``before.un`` entries to turn-0 ``ba`` battlers by ``pid == id`` in order."""
    if not log_set.logs:
        return {}, list(log_set.before.un)
    by_id: dict[int, deque[BattlerModelLog]] = defaultdict(deque)
    for battler in log_set.logs[0].ba:
        by_id[battler.id].append(battler)
    matched: dict[int, UnitStartData] = {}
    unmatched: list[UnitStartData] = []
    for unit in log_set.before.un:
        queue = by_id.get(unit.pid)
        if queue:
            battler = queue.popleft()
            matched[battler.uid] = unit
        else:
            unmatched.append(unit)
    return matched, unmatched


def _check_hp_mp_reconciliation(
    log_set: BattleLogSet,
    matched_players: dict[int, UnitStartData],
    unmatched_players: list[UnitStartData],
    cfg: ValidationConfig,
) -> InvariantResult:
    name = "hp_mp_reconciliation"
    if not log_set.logs:
        return InvariantResult(1, name, "PASS", ("No turn logs present.",))

    status: Severity = "PASS"
    details: list[str] = []

    for unit in unmatched_players:
        status = "FAIL"
        details.append(
            f"UnitStartData pid={unit.pid} has no matching battler in turn 0 ba"
        )

    turn0_by_uid = {b.uid: b for b in log_set.logs[0].ba}
    for uid, start_unit in matched_players.items():
        b0 = turn0_by_uid[uid]
        if b0.hp != start_unit.hp or b0.mp != start_unit.mp:
            status = "FAIL"
            details.append(
                f"Turn 0 battler uid={uid} (id={b0.id}) mismatch vs before.un: "
                f"got (hp={b0.hp}, mp={b0.mp}), expected (hp={start_unit.hp}, mp={start_unit.mp})"
            )

    for t_idx, turn in enumerate(log_set.logs):
        for b in turn.ba:
            if b.hp < 0:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} uid={b.uid}: negative hp={b.hp}"
                )
            if not (cfg.min_mp <= b.mp <= cfg.max_mp):
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} uid={b.uid}: mp={b.mp} outside [{cfg.min_mp}, {cfg.max_mp}]"
                )

    unlogged_heal_uids: set[int] = set()
    first_seen: dict[int, tuple[int, int]] = {}
    last_seen: dict[int, tuple[int, int]] = {}
    for t_idx, turn in enumerate(log_set.logs):
        for b in turn.ba:
            if b.uid not in first_seen:
                start_hp = (
                    matched_players[b.uid].hp
                    if b.uid in matched_players and t_idx == 0
                    else b.hp
                )
                first_seen[b.uid] = (t_idx, start_hp)
            last_seen[b.uid] = (t_idx, b.hp)

    for t_idx in range(len(log_set.logs) - 1):
        curr_turn = log_set.logs[t_idx]
        next_turn = log_set.logs[t_idx + 1]
        next_by_uid = {b.uid: b for b in next_turn.ba}
        dmg_by_target: dict[int, int] = defaultdict(int)
        for dmg in curr_turn.dam:
            if dmg.val > 0:
                dmg_by_target[dmg.id2] += dmg.val

        for prev_b in curr_turn.ba:
            next_b = next_by_uid.get(prev_b.uid)
            if next_b is None:
                continue
            turn_dmg = dmg_by_target.get(prev_b.uid, 0)
            if next_b.hp > 0:
                if next_b.hp > prev_b.hp:
                    unlogged_heal_uids.add(prev_b.uid)
                    if cfg.allow_unlogged_hp_heal:
                        status = _merge_status(status, "WARN")
                        details.append(
                            f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                            f"unlogged HP heal {prev_b.hp}->{next_b.hp}"
                        )
                    else:
                        status = "FAIL"
                        details.append(
                            f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                            f"unlogged HP increase {prev_b.hp}->{next_b.hp}"
                        )
                elif prev_b.hp - turn_dmg != next_b.hp:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                        f"prev_hp({prev_b.hp}) - turn_dmg({turn_dmg}) != next_hp({next_b.hp})"
                    )
            else:
                if prev_b.hp > 0 and prev_b.hp - turn_dmg > 0:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                        f"died from hp={prev_b.hp} with insufficient turn_dmg={turn_dmg}"
                    )

    for uid, (t_start, start_hp) in first_seen.items():
        t_end, end_hp = last_seen[uid]
        cum_dmg = sum(
            d.val
            for t in range(t_start, t_end)
            for d in log_set.logs[t].dam
            if d.id2 == uid and d.val > 0
        )
        if end_hp > 0:
            if start_hp - cum_dmg != end_hp:
                if (
                    end_hp > start_hp - cum_dmg
                    and cfg.allow_unlogged_hp_heal
                    and uid in unlogged_heal_uids
                ):
                    status = _merge_status(status, "WARN")
                else:
                    status = "FAIL"
                    details.append(
                        f"End-state uid={uid}: start_hp({start_hp}) - "
                        f"cumulative_dmg({cum_dmg}) != end_hp({end_hp})"
                    )
        else:
            if start_hp - cum_dmg > 0:
                status = "FAIL"
                details.append(
                    f"End-state uid={uid}: dead at end_hp=0 with start_hp({start_hp}) - "
                    f"cumulative_dmg({cum_dmg}) > 0"
                )

    return InvariantResult(1, name, status, tuple(details))


def _check_per_round_monotonicity(
    log_set: BattleLogSet,
    cfg: ValidationConfig,
) -> InvariantResult:
    name = "per_round_monotonicity"
    if not log_set.logs:
        return InvariantResult(2, name, "PASS", ("No turn logs present.",))

    status: Severity = "PASS"
    details: list[str] = []

    for t_idx, turn in enumerate(log_set.logs):
        for b in turn.ba:
            if not (cfg.min_mp <= b.mp <= cfg.max_mp):
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} uid={b.uid}: mp={b.mp} outside [{cfg.min_mp}, {cfg.max_mp}]"
                )

    for t_idx in range(len(log_set.logs) - 1):
        curr_turn = log_set.logs[t_idx]
        next_turn = log_set.logs[t_idx + 1]
        next_by_uid = {b.uid: b for b in next_turn.ba}
        dmg_by_target: dict[int, int] = defaultdict(int)
        for dmg in curr_turn.dam:
            if dmg.val > 0:
                dmg_by_target[dmg.id2] += dmg.val

        for prev_b in curr_turn.ba:
            next_b = next_by_uid.get(prev_b.uid)
            if next_b is None:
                continue

            if prev_b.hp == 0:
                if next_b.hp != 0:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                        f"unlogged resurrection 0->{next_b.hp}"
                    )
                if next_b.mp > prev_b.mp:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                        f"dead unit gained MP {prev_b.mp}->{next_b.mp}"
                    )
            else:
                if next_b.hp < prev_b.hp:
                    turn_dmg = dmg_by_target.get(prev_b.uid, 0)
                    hp_drop = prev_b.hp - next_b.hp
                    if turn_dmg < hp_drop:
                        status = "FAIL"
                        details.append(
                            f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                            f"HP dropped by {hp_drop} with only {turn_dmg} logged damage"
                        )
                elif next_b.hp > prev_b.hp:
                    if cfg.allow_unlogged_hp_heal:
                        status = _merge_status(status, "WARN")
                        details.append(
                            f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                            f"unlogged HP heal {prev_b.hp}->{next_b.hp}"
                        )
                    else:
                        status = "FAIL"
                        details.append(
                            f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                            f"unlogged HP increase {prev_b.hp}->{next_b.hp}"
                        )

            mp_delta = abs(next_b.mp - prev_b.mp)
            if mp_delta > cfg.max_mp_delta_per_round:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx}->{t_idx + 1} uid={prev_b.uid}: "
                    f"MP delta {mp_delta} exceeds max_mp_delta_per_round={cfg.max_mp_delta_per_round}"
                )

    return InvariantResult(2, name, status, tuple(details))


def _check_uid_roster_stability(
    log_set: BattleLogSet,
    matched_players: dict[int, UnitStartData],
) -> InvariantResult:
    name = "uid_roster_stability"
    if not log_set.logs:
        return InvariantResult(3, name, "PASS", ("No turn logs present.",))

    status: Severity = "PASS"
    details: list[str] = []

    uid_to_id: dict[int, int] = {}
    first_positive_hp: dict[int, tuple[int, int]] = {}
    player_uids = set(matched_players.keys())

    for t_idx, turn in enumerate(log_set.logs):
        seen_in_turn: set[int] = set()
        for b in turn.ba:
            if b.uid in seen_in_turn:
                status = "FAIL"
                details.append(f"Turn {t_idx}: duplicate uid={b.uid} in ba")
            seen_in_turn.add(b.uid)

            if b.uid in uid_to_id:
                if uid_to_id[b.uid] != b.id:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx} uid={b.uid}: unit id changed "
                        f"{uid_to_id[b.uid]}->{b.id}"
                    )
            else:
                uid_to_id[b.uid] = b.id

            if b.hp > 0 and b.uid not in first_positive_hp:
                first_positive_hp[b.uid] = (t_idx, b.hp)
            elif b.hp == 0 and b.uid in first_positive_hp:
                t_first, start_hp = first_positive_hp[b.uid]
                cum_dmg = sum(
                    d.val
                    for k in range(t_first, t_idx)
                    for d in log_set.logs[k].dam
                    if d.id2 == b.uid and d.val > 0
                )
                if cum_dmg < start_hp:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx} uid={b.uid}: at hp=0 without lethal cumulative damage "
                        f"({cum_dmg} < {start_hp})"
                    )

        if t_idx > 0:
            prev_turn = log_set.logs[t_idx - 1]
            prev_uids = {b.uid for b in prev_turn.ba}
            if turn.w == prev_turn.w:
                missing_mid_wave = sorted(prev_uids - seen_in_turn)
                if missing_mid_wave:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx} (wave {turn.w}): units vanished mid-wave {missing_mid_wave}"
                    )
            else:
                missing_players = sorted(player_uids - seen_in_turn)
                if missing_players:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx} (wave {turn.w}): player uids missing across wave transition "
                        f"{missing_players}"
                    )

        for d_idx, dmg in enumerate(turn.dam):
            if dmg.id2 not in seen_in_turn:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} dam[{d_idx}]: target id2={dmg.id2} not in turn ba"
                )
        for s_idx, skill in enumerate(turn.sk):
            if skill.uid not in seen_in_turn:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} sk[{s_idx}]: uid={skill.uid} not in turn ba"
                )

    return InvariantResult(3, name, status, tuple(details))


def _check_sequential_round_wave_counters(log_set: BattleLogSet) -> InvariantResult:
    name = "sequential_round_wave_counters"
    if not log_set.logs:
        return InvariantResult(4, name, "FAIL", ("BattleLogSet.logs is empty.",))

    status: Severity = "PASS"
    details: list[str] = []

    first = log_set.logs[0]
    if first.w != 1 or first.r != 1:
        status = "FAIL"
        details.append(
            f"First turn must start at (w=1, r=1), got (w={first.w}, r={first.r})"
        )

    for t_idx in range(1, len(log_set.logs)):
        prev = log_set.logs[t_idx - 1]
        curr = log_set.logs[t_idx]
        if curr.w == prev.w:
            if curr.r != prev.r + 1:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx}: same wave w={curr.w} requires r={prev.r + 1}, got r={curr.r}"
                )
        elif curr.w == prev.w + 1:
            if curr.r not in (prev.r + 1, 1):
                status = "FAIL"
                details.append(
                    f"Turn {t_idx}: wave transition {prev.w}->{curr.w} requires "
                    f"r={prev.r + 1} or r=1, got r={curr.r}"
                )
        else:
            status = "FAIL"
            details.append(
                f"Turn {t_idx}: invalid wave transition w={prev.w}->{curr.w}"
            )

    return InvariantResult(4, name, status, tuple(details))


def _check_ego_stock_consistency(
    log_set: BattleLogSet,
    cfg: ValidationConfig,
) -> InvariantResult:
    name = "ego_stock_consistency"
    status: Severity = "PASS"
    details: list[str] = []

    before_egs = log_set.before.egs
    if len(before_egs) != cfg.expected_ego_stock_len:
        status = "FAIL"
        details.append(
            f"before.egs length {len(before_egs)} != expected {cfg.expected_ego_stock_len}"
        )
    for sin_idx, val in enumerate(before_egs):
        if not (0 <= val <= cfg.max_ego_stock_value):
            status = "FAIL"
            details.append(
                f"before.egs[{sin_idx}]={val} outside [0, {cfg.max_ego_stock_value}]"
            )

    for t_idx, turn in enumerate(log_set.logs):
        if len(turn.egs) != len(before_egs):
            status = "FAIL"
            details.append(
                f"Turn {t_idx} egs length {len(turn.egs)} != before.egs length {len(before_egs)}"
            )
        for sin_idx, val in enumerate(turn.egs):
            if not (0 <= val <= cfg.max_ego_stock_value):
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} egs[{sin_idx}]={val} outside [0, {cfg.max_ego_stock_value}]"
                )

        prev_egs = before_egs if t_idx == 0 else log_set.logs[t_idx - 1].egs
        if len(turn.egs) == len(prev_egs):
            for sin_idx, (prev_val, curr_val) in enumerate(zip(prev_egs, turn.egs)):
                delta = abs(curr_val - prev_val)
                if delta > cfg.max_ego_stock_delta_per_turn:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx} egs[{sin_idx}]: delta {delta} exceeds "
                        f"max_ego_stock_delta_per_turn={cfg.max_ego_stock_delta_per_turn}"
                    )

        if sum(turn.egs) > sum(prev_egs) and not turn.sk:
            status = "FAIL"
            details.append(
                f"Turn {t_idx}: total ego stock increased "
                f"({sum(prev_egs)}->{sum(turn.egs)}) with empty skill list"
            )

    return InvariantResult(5, name, status, tuple(details))


def _check_plausibility_boundaries(
    log_set: BattleLogSet,
    matched_players: dict[int, UnitStartData],
    cfg: ValidationConfig,
) -> InvariantResult:
    name = "plausibility_boundaries"
    status: Severity = "PASS"
    details: list[str] = []

    for u_idx, unit in enumerate(log_set.before.un):
        if unit.l < 1:
            status = "FAIL"
            details.append(f"before.un[{u_idx}] pid={unit.pid}: level l={unit.l} < 1")
        if unit.hp <= 0:
            status = "FAIL"
            details.append(f"before.un[{u_idx}] pid={unit.pid}: hp={unit.hp} <= 0")
        if not (cfg.min_mp <= unit.mp <= cfg.max_mp):
            status = "FAIL"
            details.append(
                f"before.un[{u_idx}] pid={unit.pid}: mp={unit.mp} outside "
                f"[{cfg.min_mp}, {cfg.max_mp}]"
            )

    player_levels = {uid: unit.l for uid, unit in matched_players.items()}

    for t_idx, turn in enumerate(log_set.logs):
        for b in turn.ba:
            if b.hp < 0:
                status = "FAIL"
                details.append(f"Turn {t_idx} uid={b.uid}: negative hp={b.hp}")
            if not (cfg.min_mp <= b.mp <= cfg.max_mp):
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} uid={b.uid}: mp={b.mp} outside "
                    f"[{cfg.min_mp}, {cfg.max_mp}]"
                )

        for d_idx, dmg in enumerate(turn.dam):
            if dmg.val < cfg.min_damage_value:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} dam[{d_idx}]: val={dmg.val} < min_damage_value={cfg.min_damage_value}"
                )
            if dmg.dst not in cfg.valid_damage_source_types:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} dam[{d_idx}]: invalid dst={dmg.dst}"
                )
            if dmg.val > cfg.max_single_hit_damage:
                status = "FAIL"
                details.append(
                    f"Turn {t_idx} dam[{d_idx}]: val={dmg.val} exceeds "
                    f"max_single_hit_damage={cfg.max_single_hit_damage}"
                )
            elif dmg.val > cfg.warn_single_hit_damage:
                status = _merge_status(status, "WARN")
                details.append(
                    f"Turn {t_idx} dam[{d_idx}]: val={dmg.val} exceeds "
                    f"warn_single_hit_damage={cfg.warn_single_hit_damage}"
                )

            attacker_level = player_levels.get(dmg.id1)
            if attacker_level is not None and attacker_level >= 1:
                level_cap = max(
                    cfg.warn_single_hit_damage,
                    int(attacker_level * cfg.max_single_hit_to_level_ratio),
                )
                if dmg.val > level_cap:
                    status = "FAIL"
                    details.append(
                        f"Turn {t_idx} dam[{d_idx}]: val={dmg.val} exceeds level-scaled cap "
                        f"{level_cap} for attacker uid={dmg.id1} (level={attacker_level})"
                    )

    return InvariantResult(6, name, status, tuple(details))


def _is_canonical_uuid(raw_uuid: str) -> bool:
    try:
        parsed = uuid.UUID(raw_uuid)
    except (ValueError, AttributeError, TypeError):
        return False
    return str(parsed) == raw_uuid.lower()


def _check_envelope_coherence(
    log_set: BattleLogSet,
    envelope: BattleLogEnvelope | None,
    cfg: ValidationConfig,
) -> InvariantResult:
    name = "envelope_coherence"
    if envelope is None:
        return InvariantResult(
            7,
            name,
            "WARN",
            ("Envelope metadata was not supplied; cadence and packet checks skipped.",),
        )

    status: Severity = "PASS"
    details: list[str] = []

    if not _is_canonical_uuid(envelope.uuid):
        status = "FAIL"
        details.append(f"Invalid canonical UUID: {envelope.uuid!r}")

    if not envelope.type.strip():
        status = "FAIL"
        details.append("Envelope type must be non-empty")

    if envelope.platform < 0:
        status = "FAIL"
        details.append(f"Envelope platform={envelope.platform} must be >= 0")

    if envelope.packet_id is not None and envelope.packet_id <= 0:
        status = "FAIL"
        details.append(f"Envelope packet_id={envelope.packet_id} must be > 0")

    if (
        envelope.battle_start_ms is not None
        and envelope.request_date_ms is not None
    ):
        if envelope.request_date_ms < envelope.battle_start_ms:
            status = "FAIL"
            details.append(
                f"request_date_ms({envelope.request_date_ms}) < "
                f"battle_start_ms({envelope.battle_start_ms})"
            )
        else:
            duration_sec = (envelope.request_date_ms - envelope.battle_start_ms) / 1000.0
            sec_per_round = duration_sec / max(1, len(log_set.logs))
            if sec_per_round < cfg.min_seconds_per_round:
                status = "FAIL"
                details.append(
                    f"sec_per_round={sec_per_round:.2f}s < "
                    f"min_seconds_per_round={cfg.min_seconds_per_round:.2f}s"
                )
            elif sec_per_round < cfg.warn_seconds_per_round:
                status = _merge_status(status, "WARN")
                details.append(
                    f"sec_per_round={sec_per_round:.2f}s < "
                    f"warn_seconds_per_round={cfg.warn_seconds_per_round:.2f}s"
                )

    return InvariantResult(7, name, status, tuple(details))


def validate_battle_log(
    log_set: BattleLogSet,
    *,
    envelope: BattleLogEnvelope | None = None,
    config: ValidationConfig | None = None,
) -> ValidationReport:
    """Validate a ``BattleLogSet`` (and optional ``BattleLogEnvelope``) against all 7 invariants."""
    cfg = config or ValidationConfig()
    matched_players, unmatched_players = _match_start_units(log_set)

    results = (
        _check_hp_mp_reconciliation(log_set, matched_players, unmatched_players, cfg),
        _check_per_round_monotonicity(log_set, cfg),
        _check_uid_roster_stability(log_set, matched_players),
        _check_sequential_round_wave_counters(log_set),
        _check_ego_stock_consistency(log_set, cfg),
        _check_plausibility_boundaries(log_set, matched_players, cfg),
        _check_envelope_coherence(log_set, envelope, cfg),
    )
    return ValidationReport(results=results)


def validate_packet_sequence(
    entries: Sequence[tuple[BattleLogEnvelope, BattleLogSet]],
    *,
    config: ValidationConfig | None = None,
) -> tuple[tuple[ValidationReport, ...], InvariantResult]:
    """Validate each packet individually and check cross-packet invariant #7 coherence."""
    cfg = config or ValidationConfig()
    reports = tuple(
        validate_battle_log(log_set, envelope=envelope, config=cfg)
        for envelope, log_set in entries
    )

    status: Severity = "PASS"
    details: list[str] = []
    seen_uuids: set[str] = set()
    prev_packet_id: int | None = None
    prev_request_ms: int | None = None

    for idx, (envelope, _) in enumerate(entries):
        if _is_canonical_uuid(envelope.uuid):
            norm_uuid = str(uuid.UUID(envelope.uuid))
        else:
            norm_uuid = envelope.uuid.lower()
            status = "FAIL"
            details.append(f"Entry {idx}: invalid canonical UUID {envelope.uuid!r}")

        if norm_uuid in seen_uuids:
            status = "FAIL"
            details.append(f"Entry {idx}: duplicate packet UUID {envelope.uuid!r}")
        seen_uuids.add(norm_uuid)

        if envelope.packet_id is not None:
            if prev_packet_id is not None and envelope.packet_id <= prev_packet_id:
                status = "FAIL"
                details.append(
                    f"Entry {idx}: non-increasing packet_id {prev_packet_id}->{envelope.packet_id}"
                )
            prev_packet_id = envelope.packet_id

        if envelope.request_date_ms is not None:
            if prev_request_ms is not None:
                if envelope.request_date_ms <= prev_request_ms:
                    status = "FAIL"
                    details.append(
                        f"Entry {idx}: non-increasing request_date_ms "
                        f"{prev_request_ms}->{envelope.request_date_ms}"
                    )
                else:
                    gap_sec = (envelope.request_date_ms - prev_request_ms) / 1000.0
                    if gap_sec < cfg.min_inter_battle_seconds:
                        status = "FAIL"
                        details.append(
                            f"Entry {idx}: inter-battle interval {gap_sec:.2f}s < "
                            f"min_inter_battle_seconds={cfg.min_inter_battle_seconds:.2f}s"
                        )
            prev_request_ms = envelope.request_date_ms

    sequence_result = InvariantResult(
        7,
        "envelope_coherence",
        status,
        tuple(details),
    )
    return reports, sequence_result

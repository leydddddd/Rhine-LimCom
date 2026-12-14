"""Exact DAG floor pathfinder for Limbus Company Mirror Dungeon."""

from __future__ import annotations

from dataclasses import dataclass

ENCOUNTER_NAMES: dict[int, str] = {
    0: "START",
    1: "BATTLE",
    2: "HARD_BATTLE",
    3: "EVENT",
    4: "SAVE",
    5: "AB_BATTLE",
    6: "BOSS",
    7: "EVENT_BATTLE",
    8: "EVENT_HARD_BATTLE",
    9: "EVENT_AB_BATTLE",
    10: "MIRROR_SHOP",
    11: "MIRROR_SELECT_EVENT",
    12: "STAIRS",
    13: "STORY",
    14: "HARD_AB_BATTLE",
    15: "HIDDEN_BATTLE",
}

_SAVE_ENCOUNTER = 4
_SHOP_ENCOUNTER = 10
_EGO_GIFT_ICON_BONUS = 12.0
_BONUS_COST_BONUS = 5.0
_HEAL_DEAD_BOOST = 180.0
_HEAL_LOW_HP_BOOST = 140.0
_BROKE_SHOP_PENALTY = -45.0


def encounter_name(encounter: int) -> str:
    """Return canonical ENCOUNTER enum name or 'UNKNOWN' for unmapped integers."""
    return ENCOUNTER_NAMES.get(encounter, "UNKNOWN")


@dataclass(frozen=True)
class MapNode:
    """Single node in a Mirror Dungeon floor DAG."""

    node_id: int
    floor: int
    sector: int
    encounter: int
    encounter_id: int
    next_nodes: tuple[int, ...]
    has_ego_gift_icon: bool = False
    bonus_cost: int = 0


@dataclass(frozen=True)
class PathDecision:
    """Optimal next node choice and full projected path to the floor boss."""

    next_node_id: int
    best_path: tuple[int, ...]
    total_score: float
    reason: str


def _score_node(
    node: MapNode,
    encounter_weights: dict[str, float],
    *,
    needs_heal: bool,
    any_dead: bool,
    broke_for_shop: bool,
) -> float:
    name = encounter_name(node.encounter)
    score = float(encounter_weights.get(name, 0.0))

    if node.encounter in (_SHOP_ENCOUNTER, _SAVE_ENCOUNTER):
        if needs_heal:
            score += _HEAL_DEAD_BOOST if any_dead else _HEAL_LOW_HP_BOOST
        elif broke_for_shop and node.encounter == _SHOP_ENCOUNTER:
            score += _BROKE_SHOP_PENALTY

    if node.has_ego_gift_icon:
        score += _EGO_GIFT_ICON_BONUS
    if node.bonus_cost > 0:
        score += _BONUS_COST_BONUS
    return score


def choose_next_node(
    current_node_id: int,
    nodes: list[MapNode],
    encounter_weights: dict[str, float],
    party_avg_hp_ratio: float,
    any_dead: bool,
    cost: int,
    heal_hp_threshold: float = 0.55,
    shop_min_cost: int = 150,
) -> PathDecision | None:
    """Compute the optimal next node via cycle-safe memoized backward DP over the floor DAG."""
    node_map: dict[int, MapNode] = {node.node_id: node for node in nodes}
    current = node_map.get(current_node_id)
    if current is None:
        return None

    candidate_ids = [nid for nid in current.next_nodes if nid in node_map]
    if not candidate_ids:
        return None

    needs_heal = bool(any_dead or party_avg_hp_ratio < heal_hp_threshold)
    broke_for_shop = (not needs_heal) and (cost < shop_min_cost)

    node_scores: dict[int, float] = {
        nid: _score_node(
            node,
            encounter_weights,
            needs_heal=needs_heal,
            any_dead=any_dead,
            broke_for_shop=broke_for_shop,
        )
        for nid, node in node_map.items()
    }

    memo: dict[int, tuple[float, tuple[int, ...]]] = {}

    def _dp(node_id: int, visiting: frozenset[int]) -> tuple[float, tuple[int, ...], bool]:
        if node_id in memo:
            val, path = memo[node_id]
            return val, path, False

        node = node_map[node_id]
        next_visiting = visiting | {node_id}
        valid_children = [nid for nid in node.next_nodes if nid in node_map and nid not in next_visiting]
        hit_cycle = any(nid in node_map and nid in next_visiting for nid in node.next_nodes)

        if not valid_children:
            result = (node_scores[node_id], (node_id,))
            if not hit_cycle:
                memo[node_id] = result
            return result[0], result[1], hit_cycle

        best_child_score = float("-inf")
        best_child_path: tuple[int, ...] = ()
        child_cycled = hit_cycle

        for child_id in valid_children:
            c_score, c_path, c_hit = _dp(child_id, next_visiting)
            child_cycled = child_cycled or c_hit
            if c_score > best_child_score:
                best_child_score = c_score
                best_child_path = c_path

        total = node_scores[node_id] + best_child_score
        path = (node_id,) + best_child_path
        if not child_cycled:
            memo[node_id] = (total, path)
        return total, path, child_cycled

    root_visiting = frozenset({current_node_id})
    best_next_id = candidate_ids[0]
    best_total = float("-inf")
    best_path: tuple[int, ...] = ()

    for nid in candidate_ids:
        score, path, _ = _dp(nid, root_visiting)
        if score > best_total:
            best_total = score
            best_next_id = nid
            best_path = path

    chosen = node_map[best_next_id]
    chosen_name = encounter_name(chosen.encounter)
    reason_parts = [f"Next={chosen_name}(#{best_next_id})", f"score={best_total:.1f}"]
    if needs_heal:
        reason_parts.append("heal_boost_active")
    elif broke_for_shop:
        reason_parts.append("shop_penalized_low_cost")

    return PathDecision(
        next_node_id=best_next_id,
        best_path=best_path,
        total_score=best_total,
        reason=" | ".join(reason_parts),
    )

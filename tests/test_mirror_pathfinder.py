"""Unit tests for Mirror Dungeon DAG pathfinder."""

from limbud_assist.mirror.pathfinder import ENCOUNTER_NAMES, MapNode, choose_next_node, encounter_name

_DEFAULT_WEIGHTS = {
    "EVENT": 100.0,
    "MIRROR_SELECT_EVENT": 100.0,
    "MIRROR_SHOP": 75.0,
    "SAVE": 65.0,
    "BATTLE": 40.0,
    "EVENT_BATTLE": 35.0,
    "HARD_BATTLE": 20.0,
    "EVENT_HARD_BATTLE": 15.0,
    "AB_BATTLE": 10.0,
    "EVENT_AB_BATTLE": 5.0,
    "HARD_AB_BATTLE": -10.0,
    "HIDDEN_BATTLE": -50.0,
    "BOSS": 100.0,
    "START": 0.0,
}


def test_encounter_enum_mapping_and_unknown_fallback():
    assert len(ENCOUNTER_NAMES) == 16
    assert encounter_name(0) == "START"
    assert encounter_name(6) == "BOSS"
    assert encounter_name(10) == "MIRROR_SHOP"
    assert encounter_name(15) == "HIDDEN_BATTLE"
    assert encounter_name(999) == "UNKNOWN"


def test_dp_picks_higher_total_future_path_over_greedy_first_node():
    # Node 1 (START) -> 2 (EVENT=100) -> 4 (HARD_AB_BATTLE=-10) -> 6 (BOSS=100) => 190
    # Node 1 (START) -> 3 (BATTLE=40) -> 5 (EVENT=100) -> 7 (EVENT=100) -> 6 (BOSS=100) => 340
    nodes = [
        MapNode(1, 1, 0, 0, 0, (2, 3)),
        MapNode(2, 1, 1, 3, 301, (4,)),
        MapNode(3, 1, 1, 1, 101, (5,)),
        MapNode(4, 1, 2, 14, 1401, (6,)),
        MapNode(5, 1, 2, 3, 302, (7,)),
        MapNode(7, 1, 3, 3, 303, (6,)),
        MapNode(6, 1, 4, 6, 601, ()),
    ]
    decision = choose_next_node(
        current_node_id=1,
        nodes=nodes,
        encounter_weights=_DEFAULT_WEIGHTS,
        party_avg_hp_ratio=0.95,
        any_dead=False,
        cost=200,
    )
    assert decision is not None
    assert decision.next_node_id == 3
    assert decision.best_path == (3, 5, 7, 6)
    assert decision.total_score == 340.0


def test_dp_routes_to_shop_or_save_when_party_needs_heal_or_revive():
    # Healthy party prefers EVENT(100) over MIRROR_SHOP(75)
    # Injured/dead party boosts MIRROR_SHOP/SAVE to route to rest stop before boss
    nodes = [
        MapNode(1, 2, 0, 0, 0, (2, 3)),
        MapNode(2, 2, 1, 3, 301, (4,)),
        MapNode(3, 2, 1, 10, 1001, (4,)),
        MapNode(4, 2, 2, 6, 601, ()),
    ]
    healthy = choose_next_node(1, nodes, _DEFAULT_WEIGHTS, party_avg_hp_ratio=0.90, any_dead=False, cost=200)
    assert healthy is not None
    assert healthy.next_node_id == 2

    low_hp = choose_next_node(1, nodes, _DEFAULT_WEIGHTS, party_avg_hp_ratio=0.40, any_dead=False, cost=50)
    assert low_hp is not None
    assert low_hp.next_node_id == 3

    dead = choose_next_node(1, nodes, _DEFAULT_WEIGHTS, party_avg_hp_ratio=0.80, any_dead=True, cost=50)
    assert dead is not None
    assert dead.next_node_id == 3


def test_dp_penalizes_shop_when_broke_and_rewards_gift_cost_tiebreakers():
    nodes = [
        MapNode(1, 1, 0, 0, 0, (2, 3)),
        MapNode(2, 1, 1, 1, 101, (4,), has_ego_gift_icon=True, bonus_cost=20),
        MapNode(3, 1, 1, 10, 1001, (4,)),
        MapNode(4, 1, 2, 6, 601, ()),
    ]
    # Cost=50 < shop_min_cost=150 -> shop(75-45=30) loses to battle(40+12+5=57)
    broke = choose_next_node(1, nodes, _DEFAULT_WEIGHTS, party_avg_hp_ratio=0.95, any_dead=False, cost=50)
    assert broke is not None
    assert broke.next_node_id == 2


def test_dp_handles_unknown_encounter_cycles_and_missing_node():
    # Unknown encounter 99 -> weight 0.0; cycle 2 -> 3 -> 2 must not infinite loop
    nodes = [
        MapNode(1, 1, 0, 0, 0, (2,)),
        MapNode(2, 1, 1, 99, 0, (3, 4)),
        MapNode(3, 1, 2, 3, 301, (2, 4)),
        MapNode(4, 1, 3, 6, 601, ()),
    ]
    decision = choose_next_node(1, nodes, _DEFAULT_WEIGHTS, 1.0, False, 200)
    assert decision is not None
    assert decision.next_node_id == 2
    assert 4 in decision.best_path

    assert choose_next_node(999, nodes, _DEFAULT_WEIGHTS, 1.0, False, 200) is None
    assert choose_next_node(4, nodes, _DEFAULT_WEIGHTS, 1.0, False, 200) is None

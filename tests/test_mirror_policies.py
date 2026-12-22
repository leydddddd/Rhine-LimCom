"""Unit tests for Mirror Dungeon deterministic scoring policies."""

from __future__ import annotations

from dataclasses import dataclass

from limbud_assist.mirror.policies import (
    choose_battle_reward_card,
    choose_ego_gift,
    choose_event_option,
    choose_mounting_trial,
    choose_start_buffs,
    choose_theme_pack,
    evaluate_clash_guard,
    evaluate_ego_policy,
    evaluate_md_exit_reward,
)


@dataclass(frozen=True)
class _Gift:
    gift_id: int
    name: str
    tier: int
    keyword: str
    tags: tuple[str, ...] = ()
    combine_cost: int = 0


@dataclass(frozen=True)
class _Recipe:
    result_gift_id: int
    ingredient_ids: tuple[int, ...]
    result_keyword: str
    result_tier: int


@dataclass(frozen=True)
class _EventRule:
    event_id: int
    preferred_choice_index: int | None
    avoid_gift_ids: tuple[int, ...] = ()
    prefer_sin_check: bool = False


class FakeMasterDB:
    """Self-contained MasterDB double implementing the Loader protocol."""

    def __init__(self) -> None:
        self.gifts: dict[int, _Gift] = {
            101: _Gift(101, "Hellterfly's Dream", 2, "Burn"),
            102: _Gift(102, "Fiery Down", 3, "Burn"),
            201: _Gift(201, "Glimpse of Flames", 4, "Burn"),
            301: _Gift(301, "Bloody Mist Ingredient", 2, "Bleed"),
            401: _Gift(401, "White Gossypium", 3, "Bleed", tags=("blacklisted",)),
            501: _Gift(501, "Coffee and Cranes", 2, "", tags=("Burn",)),
        }
        self.theme_weights: dict[tuple[int, str], float] = {
            (10, "normal"): 30.0,
            (20, "normal"): -20.0,
            (30, "normal"): 5.0,
        }
        self.recipes: list[_Recipe] = [
            _Recipe(result_gift_id=201, ingredient_ids=(101, 102), result_keyword="Burn", result_tier=4)
        ]
        self.event_rules: dict[int, _EventRule] = {
            7001: _EventRule(7001, preferred_choice_index=1, avoid_gift_ids=(401,), prefer_sin_check=False),
            7002: _EventRule(7002, preferred_choice_index=0, avoid_gift_ids=(401,), prefer_sin_check=False),
        }

    def get_gift(self, gift_id: int) -> _Gift:
        return self.gifts.get(gift_id, _Gift(gift_id, f"Gift #{gift_id}", 1, "", (), 0))

    def get_theme_weight(self, theme_id: int, difficulty: str) -> float:
        return self.theme_weights.get((theme_id, difficulty.lower()), 0.0)

    def get_event_rule(self, event_id: int) -> _EventRule | None:
        return self.event_rules.get(event_id)

    def recipes_for_archetype(self, archetype: str) -> list[_Recipe]:
        return [r for r in self.recipes if r.result_keyword.lower() == archetype.lower()]

    def reserved_ingredients_for_archetype(self, archetype: str, owned_gift_ids: set[int]) -> set[int]:
        reserved: set[int] = set()
        for r in self.recipes_for_archetype(archetype):
            if r.result_gift_id not in owned_gift_ids:
                reserved.update(r.ingredient_ids)
        return reserved


def test_choose_theme_pack_refresh_and_floor5_event_modes():
    db = FakeMasterDB()
    weak_packs = [
        {"theme_id": 20, "is_event": False, "preview_gift_ids": []},
        {"theme_id": 30, "is_event": False, "preview_gift_ids": []},
    ]
    res_refresh = choose_theme_pack(
        weak_packs,
        difficulty="normal",
        primary_archetype="Burn",
        owned_gifts=set(),
        db=db,
        preferred_threshold=10.0,
        free_refreshes_left=1,
        floor=2,
        floor5_event_mode="neutral",
    )
    assert res_refresh["action"] == "refresh"

    res_select = choose_theme_pack(
        weak_packs,
        difficulty="normal",
        primary_archetype="Burn",
        owned_gifts=set(),
        db=db,
        preferred_threshold=10.0,
        free_refreshes_left=0,
        floor=2,
        floor5_event_mode="neutral",
    )
    assert res_select["action"] == "select"
    assert res_select["theme_id"] == 30
    assert res_select["index"] == 1

    f5_packs = [
        {"tid": 10, "isEvent": False, "egs": []},
        {"tid": 30, "isEvent": True, "egs": []},
    ]
    prefer = choose_theme_pack(f5_packs, "normal", "Burn", set(), db, 0.0, 0, 5, "prefer")
    assert prefer["theme_id"] == 30

    avoid = choose_theme_pack(f5_packs, "normal", "Burn", set(), db, 0.0, 0, 5, "avoid")
    assert avoid["theme_id"] == 10


def test_choose_battle_reward_card():
    cards = [
        {"type": "COST"},
        {"rewardType": "STARLIGHT"},
        {"kind": "EGO_GIFT"},
    ]
    idx = choose_battle_reward_card(cards, ["EGO_GIFT", "COST_EGOGIFT", "COST", "STARLIGHT"])
    assert idx == 2
    assert choose_battle_reward_card([{"type": "UNKNOWN"}], ["EGO_GIFT"]) == 0


def test_choose_ego_gift_archetype_recipe_blacklist_and_unknown():
    db = FakeMasterDB()
    # 101 is reserved Burn recipe ingredient; 401 is White Gossypium; 301 is Bleed; 102 is owned
    chosen = choose_ego_gift(
        offered_ids=[401, 301, 102, 101],
        primary_archetype="Burn",
        owned_ids={102},
        db=db,
        avoid_white_gossypium=True,
    )
    assert chosen == 101

    # Unknown gift IDs never crash
    unknown_pick = choose_ego_gift(
        offered_ids=[999999, 401],
        primary_archetype="Burn",
        owned_ids=set(),
        db=db,
        avoid_white_gossypium=True,
    )
    assert unknown_pick == 999999


def test_choose_mounting_trial_avoids_dangerous_enemy_buffs():
    db = FakeMasterDB()
    pairs = [
        {"gift_id": 102, "enemy_buff": "All enemies gain +2 Clash Power and +1 Coin Power"},
        {"gift_id": 101, "enemy_buff": "All enemies gain +15% Max HP"},
    ]
    idx = choose_mounting_trial(pairs, "Burn", owned_ids=set(), db=db, avoid_white_gossypium=True)
    assert idx == 1


def test_choose_event_option_known_rule_blacklisted_override_and_unknown_sin_check():
    db = FakeMasterDB()
    options = [
        {"label": "Take Cost", "sin_affinity": "Wrath", "predicted_rate": "Normal"},
        {"label": "Take Synergy Gift", "reward_gift_id": 101, "sin_affinity": "Lust", "predicted_rate": "High"},
    ]
    assert choose_event_option(7001, options, {"Wrath": 10.0, "Lust": 5.0}, db, True) == 1

    # Event 7002 rule points to index 0, but index 0 grants White Gossypium (401) -> overridden!
    tricky_options = [
        {"label": "Pick up White Gossypium", "reward_gift_id": 401, "predicted_rate": "Very High"},
        {"label": "Walk away safely", "predicted_rate": "Normal"},
    ]
    assert choose_event_option(7002, tricky_options, {}, db, avoid_white_gossypium=True) == 1

    # Unknown event falls back to sin check / predicted rate
    unknown_opts = [
        {"label": "Sloth check", "sin_affinity": "Sloth", "predicted_rate": "Low"},
        {"label": "Wrath check", "sin_affinity": "Wrath", "predicted_rate": "Very High"},
    ]
    assert choose_event_option(999999, unknown_opts, {"Wrath": 25.0, "Sloth": 5.0}, db, True) == 1


def test_choose_start_buffs_respects_priority_and_budget():
    available = [
        {"id": 1, "code": "CHEAP_BUFF", "cost": 20},
        {"id": 2, "code": "ADDITIONAL_START_COST", "cost": 40},
        {"id": 3, "code": "ADDITIONAL_FLOOR_THEME_SLOT", "cost": 50},
    ]
    picked = choose_start_buffs(
        available,
        priority_ids=["ADDITIONAL_FLOOR_THEME_SLOT", "ADDITIONAL_START_COST"],
        budget=75,
    )
    # 50 (id=3) fits, 40 (id=2) doesn't fit remaining 25, then greedy 20 (id=1) fits -> [3, 1]
    assert picked == [3, 1]


def test_evaluate_clash_guard_modes():
    battle = {
        "clashes": [
            {"sinner_id": 1, "winrate": "DOMINATING"},
            {"sinner_id": 3, "winrate": "IMPOSSIBLE"},
            {"sinner_id": 3, "winrate": "HOPELESS"},
            {"sinner_id": 5, "isFatal": True},
        ]
    }
    assert evaluate_clash_guard(battle, "off")["action"] == "none"

    paused = evaluate_clash_guard(battle, "pause_on_fatal")
    assert paused["action"] == "pause"
    assert paused["sinner_ids"] == [3, 5]

    defend = evaluate_clash_guard(battle, "defend_hopeless")
    assert defend["action"] == "defend"
    assert defend["sinner_ids"] == [3, 5]


def test_evaluate_ego_policy_modes_and_safety() -> None:
    battle = {
        "round": 1,
        "allies": [
            {
                "sinnerId": 1,
                "mp": 10,
                "isDead": False,
                "egos": [
                    {"egoId": 20101, "isDefault": True, "canEquipAwaken": True, "canEquipOverclock": True},
                    {"egoId": 20105, "isDefault": False, "canEquipAwaken": True, "canEquipOverclock": True},
                ],
            },
            {
                "sinnerId": 3,
                "mp": 25,
                "isDead": False,
                "egos": [
                    {"egoId": 20301, "isDefault": True, "canEquipAwaken": False, "canEquipOverclock": True},
                ],
            },
            {
                "sinnerId": 5,
                "mp": 20,
                "isDead": False,
                "egos": [
                    {"egoId": 20501, "isDefault": True, "canEquipAwaken": True, "canEquipOverclock": False},
                    {"egoId": 20509, "isDefault": False, "canEquipAwaken": False, "canEquipOverclock": True},
                ],
            },
            {
                "sinnerId": 7,
                "mp": 45,
                "isDead": True,
                "egos": [
                    {"egoId": 20701, "isDefault": False, "canEquipAwaken": True, "canEquipOverclock": True},
                ],
            },
        ],
        "clashes": [
            {"sinnerId": 1, "winrate": "HOPELESS"},
            {"sinnerId": 3, "winrate": "IMPOSSIBLE"},
        ],
    }

    # off -> empty
    assert evaluate_ego_policy(battle, "off", is_boss=True) == []

    # boss_turn1 -> skips non-boss and round != 1; skips dead sinner 7 and non-awaken sinner 3; picks highest mp ready (sinner 5)
    assert evaluate_ego_policy(battle, "boss_turn1", is_boss=False) == []
    assert evaluate_ego_policy({**battle, "round": 2}, "boss_turn1", is_boss=True) == []
    boss_actions = evaluate_ego_policy(battle, "boss_turn1", is_boss=True)
    assert len(boss_actions) == 1
    assert boss_actions[0]["action"] == "ego"
    assert boss_actions[0]["sinner_id"] == 5
    # Prefers ready default 20501 over unready non-default 20509 (never auto-overclocks)
    assert boss_actions[0]["ego_id"] == 20501

    # clash_rescue -> rescues sinner 1 with non-default 20105; skips sinner 3 (canEquipAwaken=False even though overclock=True)
    rescue_actions = evaluate_ego_policy(battle, "clash_rescue", is_boss=False)
    assert len(rescue_actions) == 1
    assert rescue_actions[0]["action"] == "ego"
    assert rescue_actions[0]["sinner_id"] == 1
    assert rescue_actions[0]["ego_id"] == 20105

    # both -> clash_rescue (1) + boss_turn1 (5), deduplicated by sinner_id
    both_actions = evaluate_ego_policy(battle, "both", is_boss=True)
    assert [(a["sinner_id"], a["ego_id"]) for a in both_actions] == [(1, 20105), (5, 20501)]

    # Deduplication check: if highest MP ready ally is also the only threatened sinner, emitted once
    dedup_battle = {
        "round": 1,
        "allies": [
            {
                "sinnerId": 1,
                "mp": 30,
                "isDead": False,
                "egos": [{"egoId": 20105, "isDefault": False, "canEquipAwaken": True}],
            }
        ],
        "clashes": [{"sinnerId": 1, "winrate": "IMPOSSIBLE"}],
    }
    dedup_actions = evaluate_ego_policy(dedup_battle, "both", is_boss=True)
    assert len(dedup_actions) == 1
    assert (dedup_actions[0]["sinner_id"], dedup_actions[0]["ego_id"]) == (1, 20105)


def test_evaluate_md_exit_reward_thresholds() -> None:
    # Floor 1 -> give_up
    d1 = evaluate_md_exit_reward(
        {
            "currentFloor": 1,
            "rewardPopup": {
                "active": True,
                "clearedFloor": 1,
                "moduleConsumption": 5,
                "battlePassExp": 30,
                "isConfirmable": True,
            },
        },
        min_claim_floor=3,
        allow_claim=True,
        available_modules=50,
    )
    assert d1.action == "give_up"
    assert d1.cleared_floor == 1

    # Floor 3 with enough modules -> claim
    d2 = evaluate_md_exit_reward(
        {
            "rewardPopup": {
                "active": True,
                "clearedFloor": 3,
                "moduleConsumption": 5,
                "battlePassExp": 30,
                "isConfirmable": True,
            },
        },
        min_claim_floor=3,
        allow_claim=True,
        available_modules=10,
    )
    assert d2.action == "claim"
    assert d2.bp_per_module == 6.0

    # Floor 3 without enough modules -> to_list (don't forfeit!)
    d3 = evaluate_md_exit_reward(
        {
            "rewardPopup": {
                "active": True,
                "clearedFloor": 3,
                "moduleConsumption": 5,
                "battlePassExp": 30,
                "isConfirmable": True,
            },
        },
        min_claim_floor=3,
        allow_claim=True,
        available_modules=3,
    )
    assert d3.action == "to_list"

    # allow_claim=False -> give_up even on Floor 5
    d4 = evaluate_md_exit_reward(
        {
            "rewardPopup": {
                "active": True,
                "clearedFloor": 5,
                "moduleConsumption": 5,
                "battlePassExp": 30,
                "isConfirmable": True,
            },
        },
        min_claim_floor=3,
        allow_claim=False,
        available_modules=50,
    )
    assert d4.action == "give_up"

    # Not confirmable -> give_up
    d5 = evaluate_md_exit_reward(
        {
            "rewardPopup": {
                "active": True,
                "clearedFloor": 4,
                "moduleConsumption": 5,
                "battlePassExp": 30,
                "isConfirmable": False,
            },
        },
        min_claim_floor=3,
        allow_claim=True,
        available_modules=50,
    )
    assert d5.action == "give_up"

    # Fallback to top-level currentFloor when rewardPopup.clearedFloor is 0
    d6 = evaluate_md_exit_reward(
        {
            "currentFloor": 3,
            "rewardPopup": {
                "active": True,
                "clearedFloor": 0,
                "moduleConsumption": 5,
                "battlePassExp": 25,
                "isConfirmable": True,
            },
        },
        min_claim_floor=3,
        allow_claim=True,
        available_modules=5,
    )
    assert d6.action == "claim"
    assert d6.cleared_floor == 3
    assert d6.bp_per_module == 5.0

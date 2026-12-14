"""Unit tests for the Mirror Dungeon Shop & Rest Stop planner."""

from __future__ import annotations

from dataclasses import dataclass

from limbud_assist.config import ShopStrategyConfig
from limbud_assist.mirror.shop import plan_shop_action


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


class FakeMasterDB:
    """Self-contained MasterDB double for shop planning tests."""

    def __init__(self) -> None:
        self.gifts: dict[int, _Gift] = {
            101: _Gift(101, "Burn Ing A", 2, "Burn"),
            102: _Gift(102, "Burn Ing B", 2, "Burn"),
            103: _Gift(103, "Burn Keeper", 3, "Burn"),
            104: _Gift(104, "Burn Low Non-Recipe", 1, "Burn"),
            201: _Gift(201, "Glimpse of Flames", 4, "Burn"),
            301: _Gift(301, "Bleed Fodder 1", 1, "Bleed"),
            302: _Gift(302, "Bleed Fodder 2", 2, "Bleed"),
            303: _Gift(303, "Sinking Fodder 3", 1, "Sinking"),
            401: _Gift(401, "White Gossypium", 3, "Bleed", tags=("blacklisted",)),
        }
        self.recipes: list[_Recipe] = [
            _Recipe(result_gift_id=201, ingredient_ids=(101, 102), result_keyword="Burn", result_tier=4)
        ]

    def get_gift(self, gift_id: int) -> _Gift:
        return self.gifts.get(gift_id, _Gift(gift_id, f"Gift #{gift_id}", 1, "", (), 0))

    def get_theme_weight(self, theme_id: int, difficulty: str) -> float:
        return 0.0

    def get_event_rule(self, event_id: int):
        return None

    def recipes_for_archetype(self, archetype: str) -> list[_Recipe]:
        return [r for r in self.recipes if r.result_keyword.lower() == archetype.lower()]

    def reserved_ingredients_for_archetype(self, archetype: str, owned_gift_ids: set[int]) -> set[int]:
        reserved: set[int] = set()
        for r in self.recipes_for_archetype(archetype):
            if r.result_gift_id not in owned_gift_ids:
                reserved.update(r.ingredient_ids)
        return reserved


def test_shop_priority_revive_then_heal_then_buy_respecting_reserve():
    db = FakeMasterDB()
    cfg = ShopStrategyConfig(cost_reserve=100, heal_hp_threshold=0.55)
    shop_state = {
        "revive_cost": 50,
        "heal_cost": 40,
        "fkre": 0,
        "fre": 0,
        "slots": [{"type": "eg", "gift_id": 101, "price": 120, "is_sold_out": False}],
    }

    # 1. Dead sinner -> revive first
    act1 = plan_shop_action(
        shop_state,
        owned_gift_ids=[],
        party_units=[{"sinner_id": 1, "hp": 0, "max_hp": 100, "is_dead": True}],
        cost=250,
        floor=2,
        primary_archetype="Burn",
        cfg=cfg,
        db=db,
    )
    assert act1.kind == "revive"
    assert act1.target_id == 1

    # 2. Living but low HP -> heal
    act2 = plan_shop_action(
        shop_state,
        owned_gift_ids=[],
        party_units=[{"sinner_id": 1, "hp": 40, "max_hp": 100}],
        cost=250,
        floor=2,
        primary_archetype="Burn",
        cfg=cfg,
        db=db,
    )
    assert act2.kind == "heal"

    # 3. Healthy party, Floor 2 cost=200 with reserve=100 -> spendable=100 < price=120 -> cannot buy!
    healthy = [{"sinner_id": 1, "hp": 95, "max_hp": 100}]
    act_blocked = plan_shop_action(
        shop_state,
        owned_gift_ids=[],
        party_units=healthy,
        cost=200,
        floor=2,
        primary_archetype="Burn",
        cfg=ShopStrategyConfig(cost_reserve=100, max_normal_refresh=0, max_keyword_refresh=0, skill_replacement=False),
        db=db,
    )
    assert act_blocked.kind == "leave"

    # 4. On Floor 5, cost_reserve is waived -> spendable=200 >= 120 -> buys 101!
    act_floor5 = plan_shop_action(
        shop_state,
        owned_gift_ids=[],
        party_units=healthy,
        cost=200,
        floor=5,
        primary_archetype="Burn",
        cfg=cfg,
        db=db,
    )
    assert act_floor5.kind == "buy"
    assert act_floor5.target_id == 101


def test_shop_never_buys_blacklisted_or_owned_and_prefers_refresh_order():
    db = FakeMasterDB()
    cfg = ShopStrategyConfig(cost_reserve=0, max_keyword_refresh=1, max_normal_refresh=1)
    shop_state = {
        "fkre": 1,
        "fre": 1,
        "slots": [
            {"type": "eg", "gift_id": 401, "price": 50, "is_sold_out": False},
            {"type": "eg", "gift_id": 101, "price": 50, "is_sold_out": False},
        ],
    }
    act = plan_shop_action(shop_state, [101], [{"hp": 100, "max_hp": 100}], 300, 3, "Burn", cfg, db)
    assert act.kind == "refresh_keyword"

    shop_state["fkre"] = 0
    act2 = plan_shop_action(shop_state, [101], [{"hp": 100, "max_hp": 100}], 300, 3, "Burn", cfg, db)
    assert act2.kind == "refresh_normal"


def test_shop_enhance_and_two_stage_fusion_protection():
    db = FakeMasterDB()
    healthy = [{"hp": 100, "max_hp": 100}]
    base_cfg = ShopStrategyConfig(
        cost_reserve=0,
        max_normal_refresh=0,
        max_keyword_refresh=0,
        skill_replacement=False,
    )

    # Enhance Tier 3 Burn keeper (103) when affordable and not reserved
    act_enh = plan_shop_action(
        {"slots": [], "enhance_cost": 80, "enhanceable_gift_ids": [103]},
        owned_gift_ids=[103, 301],
        party_units=healthy,
        cost=200,
        floor=3,
        primary_archetype="Burn",
        cfg=base_cfg,
        db=db,
    )
    assert act_enh.kind == "enhance"
    assert act_enh.target_id == 103

    # Stage A: Fixed-Recipe Synthesis fires when both 101 and 102 are owned
    act_fixed = plan_shop_action(
        {"slots": [], "enhanceable_gift_ids": []},
        owned_gift_ids=[101, 102, 301, 302, 303],
        party_units=healthy,
        cost=200,
        floor=3,
        primary_archetype="Burn",
        cfg=base_cfg,
        db=db,
    )
    assert act_fixed.kind == "fuse_recipe"
    assert act_fixed.target_id == 201
    assert set(act_fixed.ingredient_ids) == {101, 102}

    # Stage B (system_only): 101 is reserved (201 not owned), 104 is Burn Tier 1 (protected by system_only)
    # Only off-archetype unreserved [301, 302, 303] may be rolled!
    act_roll_sys = plan_shop_action(
        {"slots": [], "enhanceable_gift_ids": []},
        owned_gift_ids=[101, 104, 301, 302, 303],
        party_units=healthy,
        cost=200,
        floor=3,
        primary_archetype="Burn",
        cfg=ShopStrategyConfig(
            cost_reserve=0,
            max_normal_refresh=0,
            max_keyword_refresh=0,
            do_not_enhance=True,
            fuse_mode="system_only",
            skill_replacement=False,
        ),
        db=db,
    )
    assert act_roll_sys.kind == "fuse_roll"
    assert set(act_roll_sys.ingredient_ids) == {301, 302, 303}

    # Stage B (aggressive): 101 is STILL protected (reserved ingredient), while 104 (Tier 1 non-recipe Burn)
    # IS eligible alongside 301 and 303!
    act_roll_agg = plan_shop_action(
        {"slots": [], "enhanceable_gift_ids": []},
        owned_gift_ids=[101, 104, 301, 303],
        party_units=healthy,
        cost=200,
        floor=3,
        primary_archetype="Burn",
        cfg=ShopStrategyConfig(
            cost_reserve=0,
            max_normal_refresh=0,
            max_keyword_refresh=0,
            do_not_enhance=True,
            fuse_mode="aggressive",
            skill_replacement=False,
        ),
        db=db,
    )
    assert act_roll_agg.kind == "fuse_roll"
    assert 101 not in act_roll_agg.ingredient_ids
    assert set(act_roll_agg.ingredient_ids) == {104, 301, 303}


def test_shop_skill_replace_and_sell_fallback():
    db = FakeMasterDB()
    healthy = [{"hp": 100, "max_hp": 100}]
    cfg = ShopStrategyConfig(
        cost_reserve=0,
        max_normal_refresh=0,
        max_keyword_refresh=0,
        do_not_enhance=True,
        do_not_fuse=True,
        skill_replacement=True,
        do_not_sell=False,
    )
    act_skill = plan_shop_action(
        {"slots": [{"type": "up", "sinner_id": 4, "price": 90, "is_sold_out": False}]},
        owned_gift_ids=[],
        party_units=healthy,
        cost=100,
        floor=3,
        primary_archetype="Burn",
        cfg=cfg,
        db=db,
    )
    assert act_skill.kind == "skill_replace"
    assert act_skill.target_id == 4

    # Sell blacklisted gift or off-archetype low-tier gift when short on cost
    act_sell = plan_shop_action(
        {"slots": [{"type": "eg", "gift_id": 102, "price": 150, "is_sold_out": False}]},
        owned_gift_ids=[301],
        party_units=healthy,
        cost=50,
        floor=3,
        primary_archetype="Burn",
        cfg=cfg,
        db=db,
    )
    assert act_sell.kind == "sell"
    assert act_sell.target_id == 301

"""Tests for Mirror Dungeon shop policy flags (avoid_white_gossypium)."""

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


class _ShopDB:
    def __init__(self) -> None:
        self.gifts = {
            101: _Gift(101, "Hellterfly's Dream", 2, "Burn"),
            401: _Gift(401, "White Gossypium", 3, "Bleed", tags=("blacklisted",)),
        }

    def get_gift(self, gift_id: int) -> _Gift:
        return self.gifts.get(gift_id, _Gift(gift_id, f"Gift #{gift_id}", 1, "", (), 0))

    def reserved_ingredients_for_archetype(self, archetype: str, owned_gift_ids: set[int]) -> set[int]:
        return set()

    def recipes_for_archetype(self, archetype: str) -> list[Any]:
        return []


def test_shop_avoid_white_gossypium_flag_controls_buy_and_sell() -> None:
    db = _ShopDB()
    cfg = ShopStrategyConfig(
        cost_reserve=0,
        max_normal_refresh=0,
        max_keyword_refresh=0,
        do_not_enhance=True,
        do_not_fuse=True,
        skill_replacement=False,
        do_not_sell=False,
    )
    healthy = [{"hp": 100, "max_hp": 100}]
    shop_state = {"slots": [{"type": "eg", "gift_id": 401, "price": 120, "is_sold_out": False}]}

    # When avoid_white_gossypium=True (default), White Gossypium (#401) is blacklisted
    blocked = plan_shop_action(
        shop_state,
        owned_gift_ids=[],
        party_units=healthy,
        cost=200,
        floor=2,
        primary_archetype="Bleed",
        cfg=cfg,
        db=db,
        avoid_white_gossypium=True,
    )
    assert blocked.kind == "leave"

    # When avoid_white_gossypium=False, White Gossypium (#401) can be purchased for a Bleed team
    allowed = plan_shop_action(
        shop_state,
        owned_gift_ids=[],
        party_units=healthy,
        cost=200,
        floor=2,
        primary_archetype="Bleed",
        cfg=cfg,
        db=db,
        avoid_white_gossypium=False,
    )
    assert allowed.kind == "buy"
    assert allowed.target_id == 401

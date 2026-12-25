"""Stateless single-step Mirror Dungeon Shop & Rest Stop action planner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from limbud_assist.mirror.policies import gift_matches_archetype, is_blacklisted_gift

if TYPE_CHECKING:
    from limbud_assist.config import ShopStrategyConfig
    from limbud_assist.masterdb.loader import MasterDB

_CRITICAL_UNIT_HP_RATIO = 0.35


@dataclass(frozen=True)
class ShopAction:
    """Single deterministic action to execute inside MirrorDungeonShopUIController."""

    kind: str
    target_id: int | None = None
    ingredient_ids: tuple[int, ...] = ()
    keyword: str = ""
    reason: str = ""


def _int_val(mapping: dict[str, Any], *keys: str, default: int = 0) -> int:
    for key in keys:
        val = mapping.get(key)
        if val is not None and not isinstance(val, bool):
            try:
                return int(val)
            except (TypeError, ValueError):
                continue
    return default


def _unit_hp_ratio(unit: dict[str, Any]) -> float:
    if "hp_ratio" in unit or "hpRatio" in unit:
        raw = unit.get("hp_ratio", unit.get("hpRatio", 1.0))
        try:
            return max(0.0, min(1.0, float(raw)))
        except (TypeError, ValueError):
            return 1.0
    hp = float(unit.get("hp", 100.0))
    max_hp = float(unit.get("max_hp", unit.get("maxHp", 100.0)))
    if max_hp <= 0.0:
        return 1.0 if hp > 0.0 else 0.0
    return max(0.0, min(1.0, hp / max_hp))


def _is_unit_dead(unit: dict[str, Any]) -> bool:
    if bool(unit.get("is_dead") or unit.get("isDead")):
        return True
    hp = unit.get("hp")
    if hp is not None and not isinstance(hp, bool):
        try:
            return float(hp) <= 0.0
        except (TypeError, ValueError):
            return False
    return False


def _slot_is_sold_out(slot: dict[str, Any]) -> bool:
    return bool(slot.get("is_sold_out") or slot.get("isSoldOut") or slot.get("IsSoldOut"))


def _slot_type(slot: dict[str, Any]) -> str:
    return str(slot.get("type") or slot.get("slot_type") or slot.get("slotType") or "").strip().lower()


def _slot_price(slot: dict[str, Any]) -> int:
    return max(0, _int_val(slot, "price", "cost", default=0))


def _slot_gift_id(slot: dict[str, Any]) -> int:
    return _int_val(slot, "gift_id", "giftId", "ego_gift_id", "egoGiftId", "id", default=0)


def _plan_heal_or_revive(
    shop_state: dict[str, Any],
    party_units: list[dict[str, Any]],
    cost: int,
    cfg: ShopStrategyConfig,
) -> ShopAction | None:
    if cfg.do_not_heal:
        return None
    can_heal = bool(shop_state.get("can_heal", shop_state.get("canHeal", True)))
    if not can_heal or not party_units:
        return None

    revive_cost = max(0, _int_val(shop_state, "revive_cost", "reviveCost", default=50))
    dead_units = [u for u in party_units if _is_unit_dead(u)]
    if dead_units and cost >= revive_cost:
        target_id = _int_val(dead_units[0], "sinner_id", "sinnerId", "unit_id", "unitId", "id", default=0)
        return ShopAction(
            kind="revive",
            target_id=target_id if target_id > 0 else None,
            reason=f"Reviving dead sinner (cost={revive_cost})",
        )

    living_ratios = [_unit_hp_ratio(u) for u in party_units if not _is_unit_dead(u)]
    if not living_ratios:
        return None
    avg_hp = sum(living_ratios) / len(living_ratios)
    any_critical = any(ratio < _CRITICAL_UNIT_HP_RATIO for ratio in living_ratios)
    heal_cost = max(0, _int_val(shop_state, "heal_cost", "healCost", default=40))
    if (avg_hp < cfg.heal_hp_threshold or any_critical) and cost >= heal_cost:
        return ShopAction(
            kind="heal",
            reason=f"Healing party (avg_hp={avg_hp:.2f}, heal_cost={heal_cost})",
        )
    return None


def _desirable_buy_candidates(
    slots: list[dict[str, Any]],
    owned_set: set[int],
    reserved: set[int],
    primary_archetype: str,
    db: MasterDB,
    avoid_white_gossypium: bool = True,
) -> list[tuple[tuple[int, int, int, int], int, int, str]]:
    """Return sorted [(sort_key, gift_id, price, keyword)] for unsold desirable shop EGO gifts."""
    candidates: list[tuple[tuple[int, int, int, int], int, int, str]] = []
    for slot in slots:
        if not isinstance(slot, dict) or _slot_is_sold_out(slot) or _slot_type(slot) != "eg":
            continue
        gid = _slot_gift_id(slot)
        if gid <= 0 or gid in owned_set or (avoid_white_gossypium and is_blacklisted_gift(gid, db)):
            continue
        meta = db.get_gift(gid)
        is_reserved = gid in reserved
        is_arch = gift_matches_archetype(meta, primary_archetype)
        if not (is_reserved or is_arch):
            continue
        price = _slot_price(slot)
        tier = max(1, _int_val({"t": getattr(meta, "tier", 1)}, "t", default=1))
        # Higher priority tuple wins: reserved > archetype match > higher tier > cheaper
        sort_key = (1 if is_reserved else 0, 1 if is_arch else 0, tier, -price)
        candidates.append((sort_key[:3] + (-price,), gid, price, str(getattr(meta, "keyword", "") or "")))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates


def _plan_refresh(
    shop_state: dict[str, Any],
    spendable: int,
    primary_archetype: str,
    cfg: ShopStrategyConfig,
) -> ShopAction | None:
    fkre = max(0, _int_val(shop_state, "free_keyword_refreshes", "fkre", default=0))
    if fkre > 0:
        return ShopAction(
            kind="refresh_keyword",
            keyword=primary_archetype,
            reason=f"Using free keyword refresh ({primary_archetype})",
        )

    fre = max(0, _int_val(shop_state, "free_normal_refreshes", "fre", default=0))
    if fre > 0:
        return ShopAction(
            kind="refresh_normal",
            reason="Using free normal refresh",
        )

    kw_used = max(0, _int_val(shop_state, "keyword_refreshes_used", "keywordRefreshesUsed", default=0))
    kw_cost = max(0, _int_val(shop_state, "keyword_refresh_cost", "keywordRefreshCost", default=60))
    if kw_used < cfg.max_keyword_refresh and kw_cost <= spendable:
        return ShopAction(
            kind="refresh_keyword",
            keyword=primary_archetype,
            reason=f"Using paid keyword refresh ({primary_archetype}, cost={kw_cost})",
        )

    norm_used = max(0, _int_val(shop_state, "normal_refreshes_used", "normalRefreshesUsed", default=0))
    norm_cost = max(0, _int_val(shop_state, "normal_refresh_cost", "normalRefreshCost", default=40))
    if norm_used < cfg.max_normal_refresh and norm_cost <= spendable:
        return ShopAction(
            kind="refresh_normal",
            reason=f"Using paid normal refresh (cost={norm_cost})",
        )
    return None


def _plan_enhance(
    shop_state: dict[str, Any],
    owned_gift_ids: list[int],
    owned_set: set[int],
    reserved: set[int],
    spendable: int,
    primary_archetype: str,
    cfg: ShopStrategyConfig,
    db: MasterDB,
) -> ShopAction | None:
    if cfg.do_not_enhance:
        return None
    enhance_cost = max(0, _int_val(shop_state, "enhance_cost", "enhanceCost", default=80))
    if enhance_cost > spendable:
        return None

    has_enhanceable_list = "enhanceable_gift_ids" in shop_state or "enhanceableGiftIds" in shop_state
    enhanceable_raw = shop_state.get("enhanceable_gift_ids", shop_state.get("enhanceableGiftIds"))
    enhanceable_set = set(enhanceable_raw) if isinstance(enhanceable_raw, (list, tuple, set)) else set()

    gift_levels = shop_state.get("gift_levels", shop_state.get("giftLevels"))
    has_levels = isinstance(gift_levels, dict)

    candidates: list[tuple[int, int]] = []
    for gid in dict.fromkeys(owned_gift_ids):
        if gid not in owned_set or gid in reserved:
            continue
        if has_enhanceable_list and gid not in enhanceable_set:
            continue
        if has_levels:
            lvl = gift_levels.get(gid, gift_levels.get(str(gid), 0))
            if isinstance(lvl, int) and lvl >= 2:
                continue
        meta = db.get_gift(gid)
        tier = max(1, _int_val({"t": getattr(meta, "tier", 1)}, "t", default=1))
        if tier < 3 or not gift_matches_archetype(meta, primary_archetype):
            continue
        candidates.append((tier, gid))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], -item[1]), reverse=True)
    best_tier, best_gid = candidates[0]
    return ShopAction(
        kind="enhance",
        target_id=best_gid,
        keyword=primary_archetype,
        reason=f"Enhancing Tier-{best_tier} {primary_archetype} gift #{best_gid}",
    )


def _plan_fusion(
    shop_state: dict[str, Any],
    owned_gift_ids: list[int],
    owned_set: set[int],
    reserved: set[int],
    spendable: int,
    primary_archetype: str,
    cfg: ShopStrategyConfig,
    db: MasterDB,
) -> ShopAction | None:
    if cfg.do_not_fuse:
        return None
    fuse_cost = max(0, _int_val(shop_state, "fuse_cost", "fuseCost", default=0))
    if fuse_cost > spendable:
        return None

    # Stage A: Fixed-Recipe Synthesis
    if cfg.enable_fixed_recipes:
        recipes = db.recipes_for_archetype(primary_archetype)
        ready_recipes = [
            r
            for r in recipes
            if r.ingredient_ids
            and r.result_gift_id not in owned_set
            and all(ing in owned_set for ing in r.ingredient_ids)
        ]
        if ready_recipes:
            ready_recipes.sort(key=lambda r: (getattr(r, "result_tier", 0), r.result_gift_id), reverse=True)
            chosen = ready_recipes[0]
            return ShopAction(
                kind="fuse_recipe",
                target_id=chosen.result_gift_id,
                ingredient_ids=tuple(chosen.ingredient_ids),
                keyword=primary_archetype,
                reason=f"Fixed-recipe synthesis for gift #{chosen.result_gift_id}",
            )

    # Stage B: Keyword Rolling Fusion
    if cfg.fuse_mode == "off":
        return None

    fodder_candidates: list[tuple[int, int, int]] = []
    for gid in dict.fromkeys(owned_gift_ids):
        if gid in reserved:
            continue
        meta = db.get_gift(gid)
        is_arch = gift_matches_archetype(meta, primary_archetype)
        tier = max(1, _int_val({"t": getattr(meta, "tier", 1)}, "t", default=1))
        if cfg.fuse_mode == "system_only":
            if is_arch:
                continue
        elif cfg.fuse_mode == "aggressive":
            if is_arch and tier > 2:
                continue
        else:
            continue
        fodder_candidates.append((tier, 1 if is_arch else 0, gid))

    if len(fodder_candidates) >= 3:
        fodder_candidates.sort()
        chosen_ids = tuple(item[2] for item in fodder_candidates[:3])
        return ShopAction(
            kind="fuse_roll",
            ingredient_ids=chosen_ids,
            keyword=primary_archetype,
            reason=f"Keyword rolling ({cfg.fuse_mode}) toward {primary_archetype} with {chosen_ids}",
        )
    return None


def _plan_skill_replace(
    slots: list[dict[str, Any]],
    spendable: int,
    cfg: ShopStrategyConfig,
) -> ShopAction | None:
    if not cfg.skill_replacement:
        return None
    for slot in slots:
        if not isinstance(slot, dict) or _slot_is_sold_out(slot) or _slot_type(slot) != "up":
            continue
        price = _slot_price(slot)
        if price <= spendable:
            target_id = _int_val(slot, "sinner_id", "sinnerId", "slot_id", "slotId", "id", default=0)
            return ShopAction(
                kind="skill_replace",
                target_id=target_id if target_id > 0 else None,
                reason=f"Replacing skill at slot #{target_id} (price={price})",
            )
    return None


def _plan_buy(
    desirable_shop: list[tuple[tuple[int, int, int, int], int, int, str]],
    spendable: int,
    effective_reserve: int,
    primary_archetype: str,
    cfg: ShopStrategyConfig,
    *,
    avoid_white_gossypium: bool = True,
) -> ShopAction | None:
    """Select the highest-priority affordable EGO gift purchase, if any."""
    del avoid_white_gossypium  # Applied when building desirable_shop candidates.
    if cfg.do_not_buy:
        return None
    for _, gid, price, kw in desirable_shop:
        if price <= spendable:
            return ShopAction(
                kind="buy",
                target_id=gid,
                keyword=kw or primary_archetype,
                reason=f"Buying desirable EGO gift #{gid} (price={price}, reserve={effective_reserve})",
            )
    return None


def _plan_sell(
    owned_gift_ids: list[int],
    reserved: set[int],
    desirable_shop: list[tuple[tuple[int, int, int, int], int, int, str]],
    spendable: int,
    primary_archetype: str,
    cfg: ShopStrategyConfig,
    db: MasterDB,
    avoid_white_gossypium: bool = True,
) -> ShopAction | None:
    if cfg.do_not_sell:
        return None

    if avoid_white_gossypium:
        for gid in dict.fromkeys(owned_gift_ids):
            if is_blacklisted_gift(gid, db):
                return ShopAction(
                    kind="sell",
                    target_id=gid,
                    reason=f"Selling blacklisted gift #{gid}",
                )

    unaffordable = [item for item in desirable_shop if item[2] > spendable]
    if not unaffordable:
        return None

    low_tier_fodder: list[tuple[int, int]] = []
    for gid in dict.fromkeys(owned_gift_ids):
        if gid in reserved:
            continue
        meta = db.get_gift(gid)
        if gift_matches_archetype(meta, primary_archetype):
            continue
        tier = max(1, _int_val({"t": getattr(meta, "tier", 1)}, "t", default=1))
        if tier <= 2:
            low_tier_fodder.append((tier, gid))

    if not low_tier_fodder:
        return None
    low_tier_fodder.sort()
    _, sell_gid = low_tier_fodder[0]
    return ShopAction(
        kind="sell",
        target_id=sell_gid,
        reason=f"Selling low-tier off-archetype gift #{sell_gid} to fund shop purchase",
    )


def plan_shop_action(
    shop_state: dict[str, Any],
    owned_gift_ids: list[int],
    party_units: list[dict[str, Any]],
    cost: int,
    floor: int,
    primary_archetype: str,
    cfg: ShopStrategyConfig,
    db: MasterDB,
    avoid_white_gossypium: bool = True,
) -> ShopAction:
    """Select the highest-priority single action in a Mirror Dungeon Shop / Rest Stop."""
    owned_set = set(owned_gift_ids)
    effective_reserve = 0 if floor >= 5 else max(0, cfg.cost_reserve)
    spendable = max(0, cost - effective_reserve)
    slots = shop_state.get("slots") or []
    if not isinstance(slots, list):
        slots = []

    # 1. Revive / Heal
    heal_action = _plan_heal_or_revive(shop_state, party_units, cost, cfg)
    if heal_action is not None:
        return heal_action

    reserved = db.reserved_ingredients_for_archetype(primary_archetype, owned_set)
    desirable_shop = _desirable_buy_candidates(
        slots,
        owned_set,
        reserved,
        primary_archetype,
        db,
        avoid_white_gossypium=avoid_white_gossypium,
    )

    # 2. Buy EGO Gifts
    buy_action = _plan_buy(
        desirable_shop,
        spendable,
        effective_reserve,
        primary_archetype,
        cfg,
        avoid_white_gossypium=avoid_white_gossypium,
    )
    if buy_action is not None:
        return buy_action

    # 3. Refresh (free keyword -> free normal -> capped paid keyword -> capped paid normal)
    refresh_action = _plan_refresh(shop_state, spendable, primary_archetype, cfg)
    if refresh_action is not None:
        return refresh_action

    # 4. Enhance Tier 3/4 archetype gifts
    enhance_action = _plan_enhance(
        shop_state, owned_gift_ids, owned_set, reserved, spendable, primary_archetype, cfg, db
    )
    if enhance_action is not None:
        return enhance_action

    # 5 & 6. Fixed-Recipe Fusion (Stage A) -> Keyword Rolling Fusion (Stage B)
    fuse_action = _plan_fusion(
        shop_state, owned_gift_ids, owned_set, reserved, spendable, primary_archetype, cfg, db
    )
    if fuse_action is not None:
        return fuse_action

    # 7. Skill Replacement
    skill_action = _plan_skill_replace(slots, spendable, cfg)
    if skill_action is not None:
        return skill_action

    # 8. Sell
    sell_action = _plan_sell(
        owned_gift_ids,
        reserved,
        desirable_shop,
        spendable,
        primary_archetype,
        cfg,
        db,
        avoid_white_gossypium=avoid_white_gossypium,
    )
    if sell_action is not None:
        return sell_action

    # 9. Leave
    return ShopAction(kind="leave", reason="No profitable shop actions remain")

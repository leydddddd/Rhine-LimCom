"""Deterministic Mirror Dungeon scoring policies for themes, gifts, events, buffs, and clash guard."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from limbud_assist.masterdb.loader import MasterDB

_FLOOR5_EVENT_BONUS = 35.0
_WHITE_GOSSYPIUM_NAME = "white gossypium"
_BLACKLIST_PENALTY = -10000.0
_OWNED_PENALTY = -200.0
_RESERVED_INGREDIENT_BONUS = 120.0
_ARCHETYPE_EXACT_BONUS = 60.0
_ARCHETYPE_TAG_BONUS = 35.0
_TIER_SCORE_MULT = 5.0

_ENEMY_BUFF_PENALTIES: tuple[tuple[str, float], ...] = (
    ("coin power", 160.0),
    ("final power", 150.0),
    ("clash power", 140.0),
    ("base power", 130.0),
    ("attack power", 120.0),
    ("offense level", 90.0),
    ("damage dealt", 80.0),
    ("protection", 20.0),
    ("defense level", 15.0),
    ("shield", 15.0),
    ("max hp", 10.0),
)

_SIN_RATE_SCORES: dict[str, float] = {
    "VERY HIGH": 40.0,
    "VERY_HIGH": 40.0,
    "HIGH": 30.0,
    "NORMAL": 15.0,
    "LOW": 5.0,
    "VERY LOW": 0.0,
    "VERY_LOW": 0.0,
}

_DANGEROUS_WINRATES = frozenset({"IMPOSSIBLE", "HOPELESS", "STRUGGLING", "VERY_DISADVANTAGE", "FATAL"})


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _extract_int(mapping: dict[str, Any], *keys: str, default: int = 0) -> int:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return _safe_int(mapping[key], default)
    return default


def _extract_int_list(raw: Any) -> list[int]:
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[int] = []
    for item in raw:
        if isinstance(item, bool):
            continue
        if isinstance(item, int):
            out.append(item)
        else:
            try:
                out.append(int(item))
            except (TypeError, ValueError):
                continue
    return out


def gift_matches_archetype(meta: Any, archetype: str) -> bool:
    """Return True if an EGO gift metadata object matches the given archetype."""
    arch = archetype.strip().lower()
    if not arch:
        return False
    keyword = str(getattr(meta, "keyword", "") or "").strip().lower()
    if keyword == arch:
        return True
    tags = [str(tag).strip().lower() for tag in (getattr(meta, "tags", ()) or ())]
    return arch in tags


def is_blacklisted_gift(gift_id: int, db: MasterDB) -> bool:
    """Return True if the gift is blacklisted (e.g. White Gossypium) via DB or metadata."""
    checker = getattr(db, "is_blacklisted_gift", None)
    if callable(checker):
        try:
            if bool(checker(gift_id)):
                return True
        except Exception:
            pass
    meta = db.get_gift(gift_id)
    name = str(getattr(meta, "name", "") or "").strip().lower()
    if _WHITE_GOSSYPIUM_NAME in name:
        return True
    tags = [str(tag).strip().lower() for tag in (getattr(meta, "tags", ()) or ())]
    return "blacklisted" in tags


def score_ego_gift(
    gift_id: int,
    primary_archetype: str,
    owned_ids: set[int],
    db: MasterDB,
    avoid_white_gossypium: bool = True,
    *,
    reserved_ids: set[int] | None = None,
) -> float:
    """Compute deterministic desirability score for an EGO Gift ID."""
    if avoid_white_gossypium and is_blacklisted_gift(gift_id, db):
        return _BLACKLIST_PENALTY

    meta = db.get_gift(gift_id)
    score = 0.0
    if gift_id in owned_ids:
        score += _OWNED_PENALTY

    reserved = (
        reserved_ids
        if reserved_ids is not None
        else db.reserved_ingredients_for_archetype(primary_archetype, owned_ids)
    )
    if gift_id in reserved:
        score += _RESERVED_INGREDIENT_BONUS

    arch = primary_archetype.strip().lower()
    if arch:
        keyword = str(getattr(meta, "keyword", "") or "").strip().lower()
        tags = [str(tag).strip().lower() for tag in (getattr(meta, "tags", ()) or ())]
        if keyword == arch:
            score += _ARCHETYPE_EXACT_BONUS
        elif arch in tags:
            score += _ARCHETYPE_TAG_BONUS

    tier = max(1, _safe_int(getattr(meta, "tier", 1), 1))
    score += float(tier) * _TIER_SCORE_MULT
    return score


def choose_theme_pack(
    offered: list[dict[str, Any]],
    difficulty: str,
    primary_archetype: str,
    owned_gifts: set[int],
    db: MasterDB,
    preferred_threshold: float,
    free_refreshes_left: int,
    floor: int,
    floor5_event_mode: str,
) -> dict[str, Any]:
    """Score offered Mirror Dungeon theme packs and decide whether to select or refresh."""
    if not offered:
        if free_refreshes_left > 0:
            return {
                "action": "refresh",
                "theme_id": None,
                "index": None,
                "score": 0.0,
                "reason": "No theme packs offered; using free refresh",
            }
        return {
            "action": "select",
            "theme_id": None,
            "index": None,
            "score": 0.0,
            "reason": "No theme packs offered",
        }

    reserved = db.reserved_ingredients_for_archetype(primary_archetype, owned_gifts)
    best_idx = 0
    best_theme_id = _extract_int(offered[0], "theme_id", "tid", "id")
    best_score = float("-inf")

    for idx, pack in enumerate(offered):
        theme_id = _extract_int(pack, "theme_id", "tid", "id")
        is_event = bool(pack.get("is_event", pack.get("isEvent", False)))
        preview_raw = pack.get("preview_gift_ids")
        if preview_raw is None:
            preview_raw = pack.get("egs")
        if preview_raw is None:
            preview_raw = pack.get("previewGifts")
        preview_ids = _extract_int_list(preview_raw)

        score = float(db.get_theme_weight(theme_id, difficulty))

        if floor == 5 and is_event:
            mode = floor5_event_mode.strip().lower()
            if mode == "prefer":
                score += _FLOOR5_EVENT_BONUS
            elif mode == "avoid":
                score -= _FLOOR5_EVENT_BONUS

        for gid in preview_ids:
            if gid in owned_gifts:
                continue
            meta = db.get_gift(gid)
            if gid in reserved:
                score += 18.0
            if gift_matches_archetype(meta, primary_archetype):
                tier = max(1, _safe_int(getattr(meta, "tier", 1), 1))
                score += 12.0 + float(tier) * 2.0

        if score > best_score:
            best_score = score
            best_idx = idx
            best_theme_id = theme_id

    if best_score < preferred_threshold and free_refreshes_left > 0:
        return {
            "action": "refresh",
            "theme_id": None,
            "index": None,
            "score": best_score,
            "reason": (
                f"Best theme #{best_theme_id} score {best_score:.1f} < "
                f"threshold {preferred_threshold:.1f}; refreshing"
            ),
        }

    return {
        "action": "select",
        "theme_id": best_theme_id,
        "index": best_idx,
        "score": best_score,
        "reason": f"Selected theme #{best_theme_id} at index {best_idx} (score={best_score:.1f})",
    }


def choose_battle_reward_card(cards: list[dict[str, Any]], priority: list[str]) -> int:
    """Choose the index of the highest-priority battle reward card."""
    if not cards:
        return 0

    normalized_priority = [p.strip().upper() for p in priority if p.strip()]
    best_idx = 0
    best_rank = len(normalized_priority) + 1

    for idx, card in enumerate(cards):
        raw_type = card.get("type") or card.get("rewardType") or card.get("kind") or ""
        card_type = str(raw_type).strip().upper()
        try:
            rank = normalized_priority.index(card_type)
        except ValueError:
            rank = len(normalized_priority) + 1
        if rank < best_rank:
            best_rank = rank
            best_idx = idx

    return best_idx


def choose_ego_gift(
    offered_ids: list[int],
    primary_archetype: str,
    owned_ids: set[int],
    db: MasterDB,
    avoid_white_gossypium: bool,
) -> int:
    """Return the highest-scoring EGO Gift ID from offered_ids."""
    if not offered_ids:
        return 0
    reserved = db.reserved_ingredients_for_archetype(primary_archetype, owned_ids)
    best_id = offered_ids[0]
    best_score = float("-inf")
    for gid in offered_ids:
        score = score_ego_gift(
            gid,
            primary_archetype,
            owned_ids,
            db,
            avoid_white_gossypium,
            reserved_ids=reserved,
        )
        if score > best_score:
            best_score = score
            best_id = gid
    return best_id


def _enemy_buff_penalty(pair: dict[str, Any]) -> float:
    parts: list[str] = []
    for key in ("enemy_buff", "buff_text", "buffText", "buff_name", "buffName"):
        val = pair.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.lower())
        elif isinstance(val, dict):
            parts.extend(str(k).lower() + " " + str(v).lower() for k, v in val.items())
    for key in ("buff_tags", "buffTags", "buffs"):
        val = pair.get(key)
        if isinstance(val, (list, tuple)):
            parts.extend(str(item).lower() for item in val)
    text = " | ".join(parts)
    if not text:
        return 0.0

    penalty = 0.0
    for term, weight in _ENEMY_BUFF_PENALTIES:
        if term in text:
            penalty += weight
    return penalty


def choose_mounting_trial(
    pairs: list[dict[str, Any]],
    primary_archetype: str,
    owned_ids: set[int],
    db: MasterDB,
    avoid_white_gossypium: bool,
) -> int:
    """Return the index (0..len-1) of the best (EGO Gift, Enemy Buff) Mounting Trial pair."""
    if not pairs:
        return 0
    reserved = db.reserved_ingredients_for_archetype(primary_archetype, owned_ids)
    best_idx = 0
    best_score = float("-inf")

    for idx, pair in enumerate(pairs):
        gift_id = _extract_int(pair, "gift_id", "giftId", "ego_gift_id", "egoGiftId", "id")
        gift_score = score_ego_gift(
            gift_id,
            primary_archetype,
            owned_ids,
            db,
            avoid_white_gossypium,
            reserved_ids=reserved,
        )
        penalty = _enemy_buff_penalty(pair)
        total = gift_score - penalty
        if total > best_score:
            best_score = total
            best_idx = idx
    return best_idx


def _option_gift_ids(option: dict[str, Any]) -> list[int]:
    ids: list[int] = []
    for key in ("reward_gift_id", "rewardGiftId", "gift_id", "giftId"):
        if key in option and option[key] is not None:
            gid = _safe_int(option[key], 0)
            if gid > 0:
                ids.append(gid)
    for key in ("gift_ids", "giftIds", "reward_gift_ids"):
        ids.extend(_extract_int_list(option.get(key)))
    return ids


def _option_is_avoided(
    option: dict[str, Any],
    avoid_gift_ids: set[int],
    db: MasterDB,
    avoid_white_gossypium: bool,
) -> bool:
    for gid in _option_gift_ids(option):
        if gid in avoid_gift_ids:
            return True
        if avoid_white_gossypium and is_blacklisted_gift(gid, db):
            return True
    if avoid_white_gossypium:
        label = " ".join(
            str(option.get(k, "") or "")
            for k in ("label", "text", "description", "reward_text")
        ).lower()
        if _WHITE_GOSSYPIUM_NAME in label:
            return True
    return False


def choose_event_option(
    event_id: int,
    options: list[dict[str, Any]],
    party_sin_scores: dict[str, float],
    db: MasterDB,
    avoid_white_gossypium: bool,
) -> int:
    """Resolve an Abnormality/Action event choice index using MasterDB rules and Sin checks."""
    if not options:
        return 0

    rule = db.get_event_rule(event_id)
    avoid_ids: set[int] = set(getattr(rule, "avoid_gift_ids", ()) or ()) if rule is not None else set()
    preferred_idx = getattr(rule, "preferred_choice_index", None) if rule is not None else None
    prefer_sin_check = bool(getattr(rule, "prefer_sin_check", False)) if rule is not None else False

    if (
        rule is not None
        and not prefer_sin_check
        and preferred_idx is not None
        and 0 <= preferred_idx < len(options)
        and not _option_is_avoided(options[preferred_idx], avoid_ids, db, avoid_white_gossypium)
    ):
        return int(preferred_idx)

    sin_lookup = {str(k).strip().lower(): float(v) for k, v in party_sin_scores.items()}
    best_idx = 0
    best_score = float("-inf")

    for idx, opt in enumerate(options):
        if _option_is_avoided(opt, avoid_ids, db, avoid_white_gossypium):
            score = _BLACKLIST_PENALTY
        else:
            score = 0.0
            rate_raw = opt.get("predicted_rate")
            if rate_raw is None:
                rate_raw = opt.get("predictedRate")
            if isinstance(rate_raw, (int, float)) and not isinstance(rate_raw, bool):
                val = float(rate_raw)
                score += val * 40.0 if val <= 1.0 else val * 0.4
            elif isinstance(rate_raw, str) and rate_raw.strip():
                score += _SIN_RATE_SCORES.get(rate_raw.strip().upper(), 10.0)

            sin_raw = opt.get("sin_affinity") or opt.get("sin") or opt.get("sinType") or ""
            sin_key = str(sin_raw).strip().lower()
            if sin_key:
                score += sin_lookup.get(sin_key, 0.0)

            if preferred_idx is not None and idx == preferred_idx:
                score += 20.0
            if opt.get("grants_gift") or _option_gift_ids(opt):
                score += 5.0

        if score > best_score:
            best_score = score
            best_idx = idx

    return best_idx


def choose_start_buffs(
    available: list[dict[str, Any]],
    priority_ids: list[str],
    budget: int,
) -> list[int]:
    """Greedily select start buff integer IDs within Starlight budget."""
    if budget <= 0 or not available:
        return []

    remaining = int(budget)
    selected: list[int] = []
    selected_set: set[int] = set()

    entries: list[tuple[int, int, set[str]]] = []
    for item in available:
        if item.get("purchased") is True or item.get("enabled") is False:
            continue
        buff_id = _extract_int(item, "id", "buff_id", "buffId")
        if buff_id <= 0:
            continue
        cost = max(0, _extract_int(item, "cost", "price", "starlight_cost", "starlightCost"))
        aliases = {
            str(item.get(k, "")).strip().lower()
            for k in ("code", "key", "name", "id", "buff_id", "buffId")
            if item.get(k) is not None and str(item.get(k)).strip()
        }
        entries.append((buff_id, cost, aliases))

    for prio in priority_ids:
        target = prio.strip().lower()
        if not target:
            continue
        for buff_id, cost, aliases in entries:
            if buff_id in selected_set:
                continue
            if target in aliases and cost <= remaining:
                selected.append(buff_id)
                selected_set.add(buff_id)
                remaining -= cost
                break

    for buff_id, cost, _ in entries:
        if buff_id in selected_set:
            continue
        if cost <= remaining:
            selected.append(buff_id)
            selected_set.add(buff_id)
            remaining -= cost

    return selected


def evaluate_clash_guard(battle_state: dict[str, Any], mode: str) -> dict[str, Any]:
    """Inspect battle clash predictions and return clash guard intervention action."""
    if mode == "off":
        return {"action": "none", "sinner_ids": [], "reason": "Clash guard disabled"}

    clashes = (
        battle_state.get("clashes")
        or battle_state.get("allySlots")
        or battle_state.get("slots")
        or []
    )
    threatened: list[int] = []
    for entry in clashes:
        if not isinstance(entry, dict):
            continue
        winrate_raw = entry.get("winrate") or entry.get("winrateSection") or ""
        winrate = str(winrate_raw).strip().upper()
        is_fatal = bool(entry.get("isFatal") or entry.get("is_fatal"))
        if is_fatal or winrate in _DANGEROUS_WINRATES:
            sinner_id = _extract_int(entry, "sinner_id", "sinnerId", "unit_id", "unitId", "ally_id")
            if sinner_id > 0 and sinner_id not in threatened:
                threatened.append(sinner_id)

    if not threatened:
        return {"action": "none", "sinner_ids": [], "reason": "All clashes safe"}

    if mode == "pause_on_fatal":
        return {
            "action": "pause",
            "sinner_ids": threatened,
            "reason": f"Fatal/hopeless clash detected for sinner(s) {threatened}",
        }
    if mode == "defend_hopeless":
        return {
            "action": "defend",
            "sinner_ids": threatened,
            "reason": f"Switching threatened sinner(s) {threatened} to defense",
        }
    return {"action": "none", "sinner_ids": [], "reason": f"Unsupported clash guard mode: {mode}"}


def _is_ally_alive(ally: dict[str, Any]) -> bool:
    if bool(ally.get("isDead") or ally.get("is_dead")):
        return False
    hp = ally.get("hp")
    if hp is not None and not isinstance(hp, bool):
        try:
            if float(hp) <= 0.0:
                return False
        except (TypeError, ValueError):
            pass
    return True


def _pick_best_awaken_ego_id(ally: dict[str, Any]) -> int | None:
    egos = ally.get("egos")
    if not isinstance(egos, list) or not egos:
        return None
    best_id: int | None = None
    best_key: tuple[int, int] = (-1, -1)
    for ego in egos:
        if not isinstance(ego, dict):
            continue
        can_awaken = ego.get("canEquipAwaken", ego.get("can_equip_awaken", False))
        if can_awaken is not True:
            continue
        ego_id = _extract_int(ego, "egoId", "ego_id", "id", default=0)
        if ego_id <= 0:
            continue
        is_default = bool(ego.get("isDefault", ego.get("is_default", False)))
        key = (0 if is_default else 1, ego_id)
        if key > best_key:
            best_key = key
            best_id = ego_id
    return best_id


def evaluate_ego_policy(
    battle_state: dict[str, Any],
    policy: str,
    *,
    is_boss: bool = False,
) -> list[dict[str, Any]]:
    """Evaluate automated Awakening EGO actions (never selects Overclock automatically)."""
    mode = str(policy or "off").strip().lower()
    if mode not in ("boss_turn1", "clash_rescue", "both"):
        return []

    raw_allies = battle_state.get("allies")
    if not isinstance(raw_allies, list) or not raw_allies:
        return []

    alive_allies: list[tuple[int, dict[str, Any]]] = []
    ally_by_sinner: dict[int, dict[str, Any]] = {}
    for ally in raw_allies:
        if not isinstance(ally, dict) or not _is_ally_alive(ally):
            continue
        sid = _extract_int(ally, "sinnerId", "sinner_id", "characterId", "character_id", "unitId", "unit_id", "id", default=0)
        if sid <= 0:
            continue
        alive_allies.append((sid, ally))
        ally_by_sinner.setdefault(sid, ally)

    if not alive_allies:
        return []

    actions: list[dict[str, Any]] = []
    seen_sinners: set[int] = set()

    if mode in ("clash_rescue", "both"):
        guard = evaluate_clash_guard(battle_state, "defend_hopeless")
        for sid in guard.get("sinner_ids", ()):
            ally = ally_by_sinner.get(sid)
            if ally is None or sid in seen_sinners:
                continue
            ego_id = _pick_best_awaken_ego_id(ally)
            if ego_id is not None:
                actions.append(
                    {
                        "action": "ego",
                        "sinner_id": sid,
                        "ego_id": ego_id,
                        "reason": f"Clash rescue Awakening EGO #{ego_id} for threatened sinner {sid}",
                    }
                )
                seen_sinners.add(sid)

    if mode in ("boss_turn1", "both"):
        b_round = _extract_int(battle_state, "round", "roundNumber", "round_number", default=0)
        if is_boss and b_round == 1:
            ready_candidates: list[tuple[float, int, int, int]] = []
            for idx, (sid, ally) in enumerate(alive_allies):
                ego_id = _pick_best_awaken_ego_id(ally)
                if ego_id is None:
                    continue
                mp_raw = ally.get("mp", 0)
                try:
                    mp_val = float(mp_raw) if not isinstance(mp_raw, bool) and mp_raw is not None else 0.0
                except (TypeError, ValueError):
                    mp_val = 0.0
                ready_candidates.append((mp_val, -idx, sid, ego_id))
            if ready_candidates:
                ready_candidates.sort(reverse=True)
                _, _, best_sid, best_ego_id = ready_candidates[0]
                if best_sid not in seen_sinners:
                    actions.append(
                        {
                            "action": "ego",
                            "sinner_id": best_sid,
                            "ego_id": best_ego_id,
                            "reason": f"Boss turn-1 Awakening EGO #{best_ego_id} for sinner {best_sid}",
                        }
                    )
                    seen_sinners.add(best_sid)

    return actions


@dataclass(frozen=True)
class ExitRewardDecision:
    """Decision for MirrorDungeonRewardPopup when exiting a Mirror Dungeon run."""

    action: str  # "claim" | "give_up" | "to_list"
    cleared_floor: int
    module_consumption: int
    battle_pass_exp: int
    bp_per_module: float
    reason: str


def evaluate_md_exit_reward(
    mirror_state: dict[str, Any],
    *,
    min_claim_floor: int = 3,
    allow_claim: bool = True,
    available_modules: int | None = None,
) -> ExitRewardDecision:
    """Evaluate whether to claim, preserve ('to_list'), or forfeit ('give_up') MD exit rewards."""
    reward_popup = mirror_state.get("rewardPopup")
    rp = reward_popup if isinstance(reward_popup, dict) else {}

    cleared_floor = _extract_int(rp, "clearedFloor", "cleared_floor", default=0)
    if cleared_floor <= 0:
        cleared_floor = _extract_int(
            mirror_state, "currentFloor", "floor", "floorNumber", "floor_number", default=0
        )

    module_consumption = max(0, _extract_int(rp, "moduleConsumption", "module_consumption", default=0))
    battle_pass_exp = max(0, _extract_int(rp, "battlePassExp", "battle_pass_exp", default=0))
    is_confirmable = bool(rp.get("isConfirmable", rp.get("is_confirmable", True)))
    bp_per_module = (
        float(battle_pass_exp) / float(module_consumption)
        if module_consumption > 0
        else float(battle_pass_exp)
    )

    if not allow_claim:
        return ExitRewardDecision(
            action="give_up",
            cleared_floor=cleared_floor,
            module_consumption=module_consumption,
            battle_pass_exp=battle_pass_exp,
            bp_per_module=bp_per_module,
            reason="Claiming disabled (zero-cost/test mode); giving up rewards.",
        )

    if cleared_floor < min_claim_floor:
        return ExitRewardDecision(
            action="give_up",
            cleared_floor=cleared_floor,
            module_consumption=module_consumption,
            battle_pass_exp=battle_pass_exp,
            bp_per_module=bp_per_module,
            reason=(
                f"Cleared floor {cleared_floor} < min_claim_floor {min_claim_floor}; "
                "giving up rewards to save Enkephalin Modules."
            ),
        )

    if available_modules is not None and module_consumption > 0 and available_modules < module_consumption:
        return ExitRewardDecision(
            action="to_list",
            cleared_floor=cleared_floor,
            module_consumption=module_consumption,
            battle_pass_exp=battle_pass_exp,
            bp_per_module=bp_per_module,
            reason=(
                f"Insufficient Enkephalin Modules ({available_modules} < {module_consumption}) "
                f"for floor {cleared_floor} clear; returning to list to preserve rewards."
            ),
        )

    if not is_confirmable:
        return ExitRewardDecision(
            action="give_up",
            cleared_floor=cleared_floor,
            module_consumption=module_consumption,
            battle_pass_exp=battle_pass_exp,
            bp_per_module=bp_per_module,
            reason="Reward popup is not confirmable; giving up rewards.",
        )

    return ExitRewardDecision(
        action="claim",
        cleared_floor=cleared_floor,
        module_consumption=module_consumption,
        battle_pass_exp=battle_pass_exp,
        bp_per_module=bp_per_module,
        reason=(
            f"Claiming floor {cleared_floor} rewards "
            f"(+{battle_pass_exp} BP exp for {module_consumption} module(s), "
            f"{bp_per_module:.2f} BP/module)."
        ),
    )

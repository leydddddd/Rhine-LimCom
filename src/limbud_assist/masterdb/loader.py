"""MasterDB static metadata cache, UTF-8-BOM localization loader, and YAML overlays."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from limbud_assist.paths import default_cache_dir, default_data_dir, default_localize_en_dir

if TYPE_CHECKING:
    from limbud_assist.bridge.client import DirectBridgeClient

_DEFAULT_KEYWORD_ALIASES: dict[str, str] = {
    "burn": "burn",
    "combustion": "burn",
    "bleed": "bleed",
    "laceration": "bleed",
    "tremor": "tremor",
    "vibration": "tremor",
    "rupture": "rupture",
    "burst": "rupture",
    "sinking": "sinking",
    "poise": "poise",
    "breath": "poise",
    "charge": "charge",
    "slash": "slash",
    "pierce": "pierce",
    "penetrate": "pierce",
    "blunt": "blunt",
    "hit": "blunt",
}


@dataclass(frozen=True)
class EgoGiftMeta:
    """Metadata for a Mirror Dungeon EGO Gift."""

    gift_id: int
    name: str
    tier: int = 1
    keyword: str = ""
    tags: tuple[str, ...] = ()
    combine_cost: int = 0


@dataclass(frozen=True)
class CombineRecipe:
    """Fixed fusion recipe producing a target EGO Gift from ingredient IDs."""

    result_gift_id: int
    ingredient_ids: tuple[int, ...]
    result_keyword: str = ""
    result_tier: int = 1


@dataclass(frozen=True)
class ThemePackMeta:
    """Metadata and difficulty-specific preference weights for a Theme Pack."""

    theme_id: int
    name: str
    is_event: bool = False
    normal_weight: float = 0.0
    hard_weight: float = 0.0


@dataclass(frozen=True)
class EventRule:
    """Override rule for resolving a Mirror Dungeon Choice Event."""

    event_id: int
    preferred_choice_index: int | None = None
    avoid_gift_ids: tuple[int, ...] = ()
    prefer_sin_check: bool = True


def _first_present(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _to_int(value: Any, default: int | None = None) -> int | None:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped and (stripped.isdigit() or (stripped[0] in "+-" and stripped[1:].isdigit())):
            try:
                return int(stripped)
            except ValueError:
                return default
    return default


def _to_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    parsed = float(value)
    return parsed if math.isfinite(parsed) else default


def _to_str_tuple(value: Any) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item).strip() for item in value if isinstance(item, str) and item.strip())


def _to_int_tuple(value: Any) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    items: list[int] = []
    for entry in value:
        if isinstance(entry, dict):
            entry = _first_present(entry, "giftId", "gift_id", "id")
        parsed = _to_int(entry)
        if parsed is not None:
            items.append(parsed)
    return tuple(items)


def _read_json_sig(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    if not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _read_yaml_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


class MasterDB:
    """In-memory Mirror Dungeon metadata index joined from snapshot, localization, and YAML overrides."""

    def __init__(
        self,
        *,
        gifts: dict[int, EgoGiftMeta] | None = None,
        recipes: list[CombineRecipe] | None = None,
        themes: dict[int, ThemePackMeta] | None = None,
        event_rules: dict[int, EventRule] | None = None,
        blacklisted_gift_ids: set[int] | None = None,
        start_buffs: dict[str, dict[str, Any]] | None = None,
        preferred_threshold: float = 0.0,
        keyword_aliases: dict[str, str] | None = None,
    ) -> None:
        self._gifts: dict[int, EgoGiftMeta] = dict(gifts or {})
        self._recipes: list[CombineRecipe] = list(recipes or [])
        self._themes: dict[int, ThemePackMeta] = dict(themes or {})
        self._event_rules: dict[int, EventRule] = dict(event_rules or {})
        self._blacklisted_gift_ids: set[int] = set(blacklisted_gift_ids or ())
        self._start_buffs: dict[str, dict[str, Any]] = dict(start_buffs or {})
        self.preferred_threshold: float = float(preferred_threshold)
        self._keyword_aliases: dict[str, str] = dict(_DEFAULT_KEYWORD_ALIASES)
        if keyword_aliases:
            self._keyword_aliases.update(keyword_aliases)

    def _canonical_keyword(self, keyword: str) -> str:
        norm = keyword.strip().lower()
        return self._keyword_aliases.get(norm, norm)

    @classmethod
    def sync_from_bridge(cls, client: DirectBridgeClient, snapshot_path: Path) -> Path:
        """Fetch static Mirror Dungeon metadata from Direct Bridge and save formatted JSON."""
        payload = client.get_static_mirror()
        target = Path(snapshot_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return target

    @classmethod
    def load(
        cls,
        snapshot_path: Path | None = None,
        localize_en_dir: Path | None = None,
        theme_weights_path: Path | None = None,
        events_path: Path | None = None,
    ) -> MasterDB:
        """Load MasterDB from snapshot JSON, Localize/en files, and YAML overrides."""
        resolved_snapshot = (
            default_cache_dir() / "masterdb_snapshot.json"
            if snapshot_path is None
            else Path(snapshot_path)
        )
        resolved_localize = (
            default_localize_en_dir()
            if localize_en_dir is None
            else Path(localize_en_dir)
        )
        resolved_weights = (
            default_data_dir() / "md_theme_weights.yaml"
            if theme_weights_path is None
            else Path(theme_weights_path)
        )
        resolved_events = (
            default_data_dir() / "md_events.yaml"
            if events_path is None
            else Path(events_path)
        )

        gifts: dict[int, EgoGiftMeta] = {}
        recipes: list[CombineRecipe] = []
        themes: dict[int, ThemePackMeta] = {}
        event_rules: dict[int, EventRule] = {}
        blacklisted_gifts: set[int] = set()
        start_buffs: dict[str, dict[str, Any]] = {}
        keyword_aliases: dict[str, str] = {}

        snapshot = _read_json_sig(resolved_snapshot)
        if snapshot is not None:
            cls._ingest_snapshot(snapshot, gifts, recipes, themes, event_rules, start_buffs)

        if resolved_localize is not None and resolved_localize.is_dir():
            cls._ingest_localize_en(
                resolved_localize,
                gifts,
                themes,
                start_buffs,
                keyword_aliases,
            )

        # Backfill missing recipe keyword/tier metadata from resolved gift catalog.
        backfilled_recipes: list[CombineRecipe] = []
        for recipe in recipes:
            gift = gifts.get(recipe.result_gift_id)
            if gift is not None:
                kw = recipe.result_keyword or gift.keyword
                tier = recipe.result_tier if recipe.result_tier > 0 else gift.tier
                recipe = replace(recipe, result_keyword=kw, result_tier=tier)
            backfilled_recipes.append(recipe)

        preferred_threshold = cls._overlay_theme_weights(resolved_weights, themes)
        cls._overlay_events(resolved_events, event_rules, blacklisted_gifts)

        return cls(
            gifts=gifts,
            recipes=backfilled_recipes,
            themes=themes,
            event_rules=event_rules,
            blacklisted_gift_ids=blacklisted_gifts,
            start_buffs=start_buffs,
            preferred_threshold=preferred_threshold,
            keyword_aliases=keyword_aliases,
        )

    @staticmethod
    def _ingest_snapshot(
        snapshot: dict[str, Any],
        gifts: dict[int, EgoGiftMeta],
        recipes: list[CombineRecipe],
        themes: dict[int, ThemePackMeta],
        event_rules: dict[int, EventRule],
        start_buffs: dict[str, dict[str, Any]],
    ) -> None:
        raw_gifts = _first_present(snapshot, "egoGifts", "ego_gifts", "gifts")
        if isinstance(raw_gifts, list):
            for entry in raw_gifts:
                if not isinstance(entry, dict):
                    continue
                gid = _to_int(_first_present(entry, "giftId", "gift_id", "id"))
                if gid is None:
                    continue
                name = str(_first_present(entry, "name", "title") or "").strip() or f"Gift #{gid}"
                tier = _to_int(_first_present(entry, "tier", "grade", "level"), 1) or 1
                keyword = str(_first_present(entry, "keyword", "archetype", "category") or "").strip()
                tags = _to_str_tuple(_first_present(entry, "tags", "tagList", "tag_list"))
                combine_cost = _to_int(_first_present(entry, "combineCost", "combine_cost", "cost"), 0) or 0
                gifts[gid] = EgoGiftMeta(
                    gift_id=gid,
                    name=name,
                    tier=tier,
                    keyword=keyword,
                    tags=tags,
                    combine_cost=combine_cost,
                )

        raw_recipes = _first_present(
            snapshot,
            "combineRecipes",
            "combine_recipes",
            "fixedRecipes",
            "fixed_recipes",
            "recipes",
        )
        if isinstance(raw_recipes, list):
            for entry in raw_recipes:
                if not isinstance(entry, dict):
                    continue
                result_id = _to_int(
                    _first_present(
                        entry,
                        "resultGiftId",
                        "result_gift_id",
                        "resultId",
                        "result_id",
                        "targetGiftId",
                        "target_gift_id",
                    )
                )
                ingredients = _to_int_tuple(
                    _first_present(
                        entry,
                        "ingredientIds",
                        "ingredient_ids",
                        "ingredients",
                        "materialIds",
                        "material_ids",
                        "requireGiftIds",
                        "require_gift_ids",
                    )
                )
                if result_id is None or not ingredients:
                    continue
                kw = str(_first_present(entry, "resultKeyword", "result_keyword", "keyword", "archetype") or "").strip()
                tier = _to_int(_first_present(entry, "resultTier", "result_tier", "tier"), 0) or 0
                recipes.append(
                    CombineRecipe(
                        result_gift_id=result_id,
                        ingredient_ids=ingredients,
                        result_keyword=kw,
                        result_tier=tier,
                    )
                )

        raw_themes = _first_present(snapshot, "themePacks", "theme_packs", "themes")
        if isinstance(raw_themes, list):
            for entry in raw_themes:
                if not isinstance(entry, dict):
                    continue
                tid = _to_int(_first_present(entry, "themeId", "theme_id", "id"))
                if tid is None:
                    continue
                name = str(_first_present(entry, "name", "title") or "").strip() or f"Theme #{tid}"
                is_event = bool(_first_present(entry, "isEvent", "is_event", "eventPack", "event_pack") or False)
                default_weight = _to_float(_first_present(entry, "weight"), 0.0)
                normal_w = _to_float(_first_present(entry, "normalWeight", "normal_weight"), default_weight)
                hard_w = _to_float(_first_present(entry, "hardWeight", "hard_weight"), default_weight)
                themes[tid] = ThemePackMeta(
                    theme_id=tid,
                    name=name,
                    is_event=is_event,
                    normal_weight=normal_w,
                    hard_weight=hard_w,
                )

        raw_buffs = _first_present(snapshot, "startBuffs", "start_buffs")
        if isinstance(raw_buffs, list):
            for entry in raw_buffs:
                if not isinstance(entry, dict):
                    continue
                bid = _first_present(entry, "id", "buffId", "buff_id")
                if bid is None:
                    continue
                key = str(bid).strip()
                if not key:
                    continue
                start_buffs[key] = {
                    "id": key,
                    "name": str(_first_present(entry, "name", "title") or "").strip(),
                    "description": str(_first_present(entry, "description", "desc") or "").strip(),
                }

        raw_events = _first_present(snapshot, "events", "choiceEvents", "choice_events")
        if isinstance(raw_events, list):
            for entry in raw_events:
                if not isinstance(entry, dict):
                    continue
                eid = _to_int(_first_present(entry, "eventId", "event_id", "id"))
                if eid is None:
                    continue
                pref_raw = _first_present(entry, "preferredChoiceIndex", "preferred_choice_index")
                pref_idx = _to_int(pref_raw) if pref_raw is not None else None
                avoid_ids = _to_int_tuple(_first_present(entry, "avoidGiftIds", "avoid_gift_ids"))
                prefer_sin_raw = _first_present(entry, "preferSinCheck", "prefer_sin_check")
                prefer_sin = prefer_sin_raw if isinstance(prefer_sin_raw, bool) else True
                event_rules[eid] = EventRule(
                    event_id=eid,
                    preferred_choice_index=pref_idx,
                    avoid_gift_ids=avoid_ids,
                    prefer_sin_check=prefer_sin,
                )

    @staticmethod
    def _ingest_localize_en(
        localize_dir: Path,
        gifts: dict[int, EgoGiftMeta],
        themes: dict[int, ThemePackMeta],
        start_buffs: dict[str, dict[str, Any]],
        keyword_aliases: dict[str, str],
    ) -> None:
        for path in sorted(localize_dir.glob("EN_MirrorDungeonTheme*.json")):
            doc = _read_json_sig(path)
            data_list = doc.get("dataList") if doc is not None else None
            if not isinstance(data_list, list):
                continue
            for entry in data_list:
                if not isinstance(entry, dict):
                    continue
                tid = _to_int(entry.get("id"))
                if tid is None:
                    continue
                name = str(_first_present(entry, "name", "title") or "").strip()
                if tid in themes:
                    if name:
                        themes[tid] = replace(themes[tid], name=name)
                else:
                    themes[tid] = ThemePackMeta(theme_id=tid, name=name or f"Theme #{tid}")

        for path in sorted(localize_dir.glob("EN_EGOgift*.json")):
            doc = _read_json_sig(path)
            data_list = doc.get("dataList") if doc is not None else None
            if not isinstance(data_list, list):
                continue
            for entry in data_list:
                if not isinstance(entry, dict):
                    continue
                raw_id = entry.get("id")
                gid = _to_int(raw_id)
                name = str(_first_present(entry, "name", "title") or "").strip()
                if gid is None:
                    # Capture category alias mappings from files like EN_EgoGiftCategory.json.
                    if isinstance(raw_id, str) and raw_id.strip() and name:
                        keyword_aliases[raw_id.strip().lower()] = name.lower()
                    continue
                if gid in gifts:
                    if name:
                        gifts[gid] = replace(gifts[gid], name=name)
                else:
                    gifts[gid] = EgoGiftMeta(gift_id=gid, name=name or f"Gift #{gid}")

        for path in sorted(localize_dir.glob("EN_DungeonStartBuffs*.json")):
            doc = _read_json_sig(path)
            data_list = doc.get("dataList") if doc is not None else None
            if not isinstance(data_list, list):
                continue
            for entry in data_list:
                if not isinstance(entry, dict):
                    continue
                raw_id = entry.get("id")
                if raw_id is None:
                    continue
                key = str(raw_id).strip()
                if not key:
                    continue
                existing = start_buffs.get(key, {"id": key, "name": "", "description": ""})
                name = str(_first_present(entry, "name", "title") or existing["name"]).strip()
                desc = str(_first_present(entry, "description", "desc") or existing["description"]).strip()
                start_buffs[key] = {"id": key, "name": name, "description": desc}

    @staticmethod
    def _overlay_theme_weights(
        weights_path: Path,
        themes: dict[int, ThemePackMeta],
    ) -> float:
        data = _read_yaml_dict(weights_path)
        threshold = _to_float(_first_present(data, "preferred_threshold", "preferred_thresholds"), 0.0)
        for difficulty_key, attr in (("normal", "normal_weight"), ("hard", "hard_weight")):
            raw_map = data.get(difficulty_key)
            if not isinstance(raw_map, dict):
                continue
            for raw_tid, raw_weight in raw_map.items():
                tid = _to_int(raw_tid)
                if tid is None:
                    continue
                weight = _to_float(raw_weight, 0.0)
                base = themes.get(tid, ThemePackMeta(theme_id=tid, name=f"Theme #{tid}"))
                themes[tid] = replace(base, **{attr: weight})
        return threshold

    @staticmethod
    def _overlay_events(
        events_path: Path,
        event_rules: dict[int, EventRule],
        blacklisted_gifts: set[int],
    ) -> None:
        data = _read_yaml_dict(events_path)
        raw_blacklist = _first_present(data, "blacklist_gift_ids", "blacklisted_gift_ids")
        if isinstance(raw_blacklist, list):
            for item in raw_blacklist:
                gid = _to_int(item)
                if gid is not None:
                    blacklisted_gifts.add(gid)

        raw_events = data.get("events")
        if not isinstance(raw_events, dict):
            return
        for raw_eid, raw_rule in raw_events.items():
            eid = _to_int(raw_eid)
            if eid is None or not isinstance(raw_rule, dict):
                continue
            pref_raw = raw_rule.get("preferred_choice_index")
            pref_idx = _to_int(pref_raw) if pref_raw is not None else None
            avoid_ids = _to_int_tuple(raw_rule.get("avoid_gift_ids"))
            prefer_sin_raw = raw_rule.get("prefer_sin_check", True)
            prefer_sin = prefer_sin_raw if isinstance(prefer_sin_raw, bool) else True
            event_rules[eid] = EventRule(
                event_id=eid,
                preferred_choice_index=pref_idx,
                avoid_gift_ids=avoid_ids,
                prefer_sin_check=prefer_sin,
            )

    def get_gift(self, gift_id: int) -> EgoGiftMeta:
        """Return metadata for gift_id, falling back safely to a neutral default."""
        gift = self._gifts.get(gift_id)
        if gift is not None:
            return gift
        return EgoGiftMeta(gift_id=gift_id, name=f"Gift #{gift_id}", tier=1, keyword="", tags=(), combine_cost=0)

    def get_theme_pack(self, theme_id: int) -> ThemePackMeta | None:
        """Return ThemePackMeta for theme_id if known, else None."""
        return self._themes.get(theme_id)

    def get_theme_weight(self, theme_id: int, difficulty: str) -> float:
        """Return configured weight for theme_id on difficulty ('normal' or 'hard'), or 0.0 if unknown."""
        theme = self._themes.get(theme_id)
        if theme is None:
            return 0.0
        if isinstance(difficulty, str) and difficulty.strip().lower() == "hard":
            return theme.hard_weight
        return theme.normal_weight

    def get_event_rule(self, event_id: int) -> EventRule | None:
        """Return override EventRule for event_id, or None if unconfigured."""
        return self._event_rules.get(event_id)

    def get_start_buff(self, buff_id: str) -> dict[str, Any] | None:
        """Return localized/snapshot metadata for a Mirror Dungeon start buff ID."""
        return self._start_buffs.get(str(buff_id))

    def recipes_for_archetype(self, archetype: str) -> list[CombineRecipe]:
        """Return all fixed CombineRecipe entries matching archetype (case-insensitive)."""
        if not isinstance(archetype, str) or not archetype.strip():
            return []
        target = self._canonical_keyword(archetype)
        return [
            recipe
            for recipe in self._recipes
            if recipe.result_keyword and self._canonical_keyword(recipe.result_keyword) == target
        ]

    def reserved_ingredients_for_archetype(
        self,
        archetype: str,
        owned_gift_ids: set[int],
    ) -> set[int]:
        """Return ingredient gift IDs needed for unowned fixed recipes of archetype."""
        reserved: set[int] = set()
        for recipe in self.recipes_for_archetype(archetype):
            if recipe.result_gift_id in owned_gift_ids:
                continue
            reserved.update(recipe.ingredient_ids)
        return reserved

    def list_theme_packs(self) -> list[ThemePackMeta]:
        """Return all known theme packs sorted by theme_id."""
        return sorted(self._themes.values(), key=lambda pack: pack.theme_id)

    def blacklisted_gift_ids(self) -> set[int]:
        """Return a copy of blacklisted gift IDs loaded from md_events.yaml."""
        return set(self._blacklisted_gift_ids)

    def is_blacklisted_gift(self, gift_id: int) -> bool:
        """Return True if gift_id is explicitly blacklisted or resolves to White Gossypium."""
        if gift_id in self._blacklisted_gift_ids:
            return True
        gift = self._gifts.get(gift_id)
        return gift is not None and "white gossypium" in gift.name.lower()

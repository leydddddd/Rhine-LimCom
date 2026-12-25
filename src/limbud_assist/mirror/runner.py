"""Finite-state machine runner for Mirror Dungeon automation over Direct Bridge."""

from __future__ import annotations

from collections.abc import Callable
import inspect
import time
from typing import Any

from limbud_assist.battle.combat import CombatPolicy, execute_battle_tick
from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.config import AppConfig, TeamProfile
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.mirror.achievements import MirrorAchievementClaimer
from limbud_assist.mirror.pathfinder import MapNode, choose_next_node
from limbud_assist.mirror.policies import (
    choose_battle_reward_card,
    choose_ego_gift,
    choose_event_option,
    choose_mounting_trial,
    choose_start_buffs,
    choose_theme_pack,
    evaluate_md_exit_reward,
)
from limbud_assist.mirror.shop import plan_shop_action
from limbud_assist.nav.graph import NavigationGraph, ResolvedLocation
from limbud_assist.nav.navigator import NavStatus, ScreenNavigator
from limbud_assist.nav.ui_graph import (
    TransitionInfo,
    _detect_fatal_error_popup,
    _detect_network_error_popup,
    classify_transition,
    resolve_ui_graph,
)

MIRROR_DUNGEON_PROCESS_TYPES: dict[int, str] = {
    1: "SelectStartEgoGiftAsCategory",
    2: "SelectStartCharacter",
    3: "SelectThemeOfFloor",
    4: "CheckStageReward_EgoGift",
    5: "CheckStageReward_EgoGiftWithEnemyBuff",
    6: "CheckStageReward_BattleReward",
    7: "RemoveEventBuff",
    8: "SelectStartBonus",
    9: "AskEnterInfinityMirrorFloor",
    10: "SelectObservation_EgoGift",
    11: "SelectConstraint",
    12: "AskEnterExtremeMirrorFloor",
    13: "CheckStageReward_EgoGiftByStartBuff",
}

_PROCESS_NAME_TO_ID: dict[str, int] = {name.lower(): pid for pid, name in MIRROR_DUNGEON_PROCESS_TYPES.items()}
_MAX_DEFENSIVE_PROC_ATTEMPTS = 3


def _extract_int(mapping: dict[str, Any], *keys: str, default: int = 0) -> int:
    for key in keys:
        val = mapping.get(key)
        if val is not None and not isinstance(val, bool):
            try:
                return int(val)
            except (TypeError, ValueError):
                continue
    return default


def _extract_str(mapping: dict[str, Any], *keys: str, default: str = "") -> str:
    for key in keys:
        val = mapping.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return default


def _extract_int_list(raw: Any) -> list[int]:
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[int] = []
    for item in raw:
        if isinstance(item, dict):
            gid = _extract_int(item, "giftId", "gift_id", "id", default=0)
            if gid > 0:
                out.append(gid)
        elif not isinstance(item, bool):
            try:
                val = int(item)
                if val > 0:
                    out.append(val)
            except (TypeError, ValueError):
                continue
    return out


def _normalize_process_type(raw: Any) -> int:
    if isinstance(raw, dict):
        raw = raw.get(
            "type",
            raw.get(
                "rewardType",
                raw.get("reward_type", raw.get("processType", raw.get("process_type", raw.get("id", 0)))),
            ),
        )
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw if raw in MIRROR_DUNGEON_PROCESS_TYPES else 0
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.isdigit():
            val = int(stripped)
            return val if val in MIRROR_DUNGEON_PROCESS_TYPES else 0
        return _PROCESS_NAME_TO_ID.get(stripped.lower(), 0)
    return 0


def _extract_remain_events(mirror: dict[str, Any]) -> list[int]:
    for key in (
        "_RemainRewardEvents",
        "remainRewardEvents",
        "remain_reward_events",
        "rewardEvents",
        "reward_events",
    ):
        raw = mirror.get(key)
        if isinstance(raw, list) and raw:
            parsed = [_normalize_process_type(item) for item in raw]
            valid = [pid for pid in parsed if pid > 0]
            if valid:
                return valid
    for key in ("processType", "process_type"):
        if key in mirror and mirror[key] is not None:
            pid = _normalize_process_type(mirror[key])
            if pid > 0:
                return [pid]
    return []


def _extract_owned_gift_ids(mirror: dict[str, Any]) -> set[int]:
    for key in ("ownedGifts", "owned_gifts", "ownedGiftIds", "owned_gift_ids", "egoGifts", "ego_gifts"):
        if key in mirror and mirror[key] is not None:
            return set(_extract_int_list(mirror[key]))
    return set()


def _extract_offered_gift_ids(mirror: dict[str, Any]) -> list[int]:
    for key in ("offeredGifts", "offered_gifts", "offeredGiftIds", "offered_gift_ids", "giftChoices", "gift_choices"):
        if key in mirror and mirror[key] is not None:
            return _extract_int_list(mirror[key])
    return []


def _extract_party_units(mirror: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("partyUnits", "party_units", "units", "_DungeonUnitList", "dungeonUnits"):
        raw = mirror.get(key)
        if isinstance(raw, list):
            return [u for u in raw if isinstance(u, dict)]
    return []


def _party_health_summary(units: list[dict[str, Any]]) -> tuple[float, bool]:
    if not units:
        return 1.0, False
    any_dead = False
    ratios: list[float] = []
    for u in units:
        is_dead = bool(u.get("is_dead") or u.get("isDead"))
        hp = u.get("hp")
        if not is_dead and hp is not None and not isinstance(hp, bool):
            try:
                if float(hp) <= 0.0:
                    is_dead = True
            except (TypeError, ValueError):
                pass
        if is_dead:
            any_dead = True
        if "hp_ratio" in u or "hpRatio" in u:
            try:
                ratios.append(max(0.0, min(1.0, float(u.get("hp_ratio", u.get("hpRatio", 1.0))))))
                continue
            except (TypeError, ValueError):
                pass
        max_hp = float(u.get("max_hp", u.get("maxHp", 100.0)) or 100.0)
        cur_hp = float(u.get("hp", max_hp) if u.get("hp") is not None else max_hp)
        ratios.append(max(0.0, min(1.0, cur_hp / max_hp)) if max_hp > 0 else 1.0)
    avg_hp = sum(ratios) / len(ratios) if ratios else 1.0
    return avg_hp, any_dead


def _extract_sin_scores(mirror: dict[str, Any]) -> dict[str, float]:
    raw = mirror.get("partySinScores") or mirror.get("party_sin_scores") or mirror.get("sinScores") or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[str(k)] = float(v)
    return out


def _supports_target_coords(click_fn: Any) -> bool:
    try:
        sig = inspect.signature(click_fn)
    except (TypeError, ValueError):
        return False
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    return has_var_kw or ("target_x" in sig.parameters and "target_y" in sig.parameters)


def _parse_map_nodes(
    raw_nodes: Any,
    default_floor: int,
) -> tuple[list[MapNode], dict[int, str], dict[int, tuple[int, int]]]:
    if not isinstance(raw_nodes, list):
        return [], {}, {}
    nodes: list[MapNode] = []
    btn_paths: dict[int, str] = {}
    node_coords: dict[int, tuple[int, int]] = {}
    for item in raw_nodes:
        if not isinstance(item, dict):
            continue
        nid = _extract_int(item, "nodeId", "node_id", "id", default=-1)
        if nid < 0:
            continue
        floor = _extract_int(item, "floorNumber", "floor", default=default_floor)
        sector = _extract_int(item, "sectorNumber", "sector", default=0)
        encounter = _extract_int(item, "encounter", "encounterType", "encounter_type", default=0)
        encounter_id = _extract_int(item, "encounterId", "encounter_id", default=0)
        raw_next = item.get("nextNodes") if "nextNodes" in item else item.get("next_nodes", ())
        next_nodes = tuple(_extract_int_list(raw_next) if raw_next else ())
        # Also allow node ID 0 in nextNodes if present
        if isinstance(raw_next, (list, tuple)):
            parsed_next: list[int] = []
            for edge in raw_next:
                if not isinstance(edge, bool):
                    try:
                        parsed_next.append(int(edge))
                    except (TypeError, ValueError):
                        continue
            next_nodes = tuple(parsed_next)
        has_gift = bool(item.get("hasEgoGiftIcon", item.get("has_ego_gift_icon", item.get("egoGiftIcon", False))))
        bonus_cost = _extract_int(item, "bonusCost", "bonus_cost", default=0)
        nodes.append(
            MapNode(
                node_id=nid,
                floor=floor,
                sector=sector,
                encounter=encounter,
                encounter_id=encounter_id,
                next_nodes=next_nodes,
                has_ego_gift_icon=has_gift,
                bonus_cost=bonus_cost,
            )
        )
        bpath = _extract_str(item, "buttonPath", "button_path", default="")
        if bpath:
            btn_paths[nid] = bpath
        cx = _extract_int(item, "centerX", "center_x", default=0)
        cy = _extract_int(item, "centerY", "center_y", default=0)
        if cx > 0 or cy > 0:
            node_coords[nid] = (cx, cy)
    return nodes, btn_paths, node_coords


def _parse_map_node_interactability(raw_nodes: Any) -> dict[int, bool]:
    if not isinstance(raw_nodes, list):
        return {}
    out: dict[int, bool] = {}
    for item in raw_nodes:
        if not isinstance(item, dict):
            continue
        nid = _extract_int(item, "nodeId", "node_id", "id", default=-1)
        if nid < 0:
            continue
        val = item.get("isInteractable", item.get("is_interactable"))
        if isinstance(val, bool):
            out[nid] = val
    return out


def _extract_live_map_node_buttons(ui_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(ui_payload, dict):
        return []
    buttons = ui_payload.get("buttons")
    if not isinstance(buttons, list):
        return []
    out: list[dict[str, Any]] = []
    for btn in buttons:
        if not isinstance(btn, dict) or btn.get("interactable", True) is False:
            continue
        bpath = str(btn.get("path", "") or "").strip()
        bname = str(btn.get("name", "") or "").strip()
        if "[button]node" in bpath.lower() or "[button]node" in bname.lower():
            out.append(btn)
    return out


def _node_matches_live_buttons(
    node_id: int,
    btn_paths: dict[int, str],
    node_coords: dict[int, tuple[int, int]],
    live_node_btns: list[dict[str, Any]],
) -> bool:
    npath = btn_paths.get(node_id, "").strip().lower()
    ncoords = node_coords.get(node_id)
    for btn in live_node_btns:
        bpath = str(btn.get("path", "") or "").strip().lower()
        if npath and bpath and bpath == npath:
            return True
        if ncoords is not None and (ncoords[0] > 0 or ncoords[1] > 0):
            bcx = _extract_int(btn, "centerX", "center_x", default=0)
            bcy = _extract_int(btn, "centerY", "center_y", default=0)
            if (bcx > 0 or bcy > 0) and abs(ncoords[0] - bcx) <= 5 and abs(ncoords[1] - bcy) <= 5:
                return True
    return False


def _extract_coinlocker_gift_buttons(ui_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(ui_payload, dict):
        return []
    buttons = ui_payload.get("buttons")
    if not isinstance(buttons, list):
        return []
    out: list[dict[str, Any]] = []
    for btn in buttons:
        if not isinstance(btn, dict) or btn.get("interactable", True) is False:
            continue
        bpath = str(btn.get("path", "") or "").strip()
        slot_type = str(btn.get("slotType", "") or "").strip()
        if not bpath:
            continue
        if slot_type == "SelectEgoGiftScrollViewItem" or "selectegoitem_coinlocker" in bpath.lower():
            out.append(btn)
    return out


def _pick_lowest_risk_option(options: list[Any]) -> int:
    if not options:
        return 0
    best_idx = 0
    best_score = float("inf")
    for idx, opt in enumerate(options):
        if not isinstance(opt, dict):
            continue
        risk = opt.get("risk", opt.get("penalty", opt.get("severity", opt.get("tier", 0))))
        try:
            score = float(risk)
        except (TypeError, ValueError):
            score = 0.0
        if score < best_score:
            best_score = score
            best_idx = idx
    return best_idx


class MirrorDungeonRunner:
    """Executes Mirror Dungeon runs across teams, DAG floors, combat, events, and shops."""

    def __init__(
        self,
        cfg: AppConfig,
        client: Any,
        db: MasterDB,
        logger: AssistLogger,
        on_status: Callable[[str], None] | None = None,
        pause_check: Callable[[], bool] | None = None,
        stop_check: Callable[[], bool] | None = None,
        poll_interval_sec: float = 0.2,
        max_steps: int = 1000,
        stall_limit: int = 12,
        navigator: ScreenNavigator | None = None,
    ) -> None:
        self.cfg = cfg
        self.client = client
        self.db = db
        self.logger = logger
        self.on_status = on_status
        self.pause_check = pause_check
        self.stop_check = stop_check
        self.poll_interval_sec = max(0.0, float(poll_interval_sec))
        self.max_steps = max(1, int(max_steps))
        self.stall_limit = max(2, int(stall_limit))
        self.navigator = navigator
        self._default_nav: ScreenNavigator | None = None
        self._last_status: str | None = None
        self._fatal_error_detected = False
        self._last_async_transition_ts: float = 0.0
        self._last_proc_confirm: tuple[tuple[int, int, int, tuple[int, ...]], float] | None = None
        self._shop_refresh_usage: dict[tuple[int, int], dict[str, int]] = {}
        self._shop_submodal_attempts: dict[tuple[int, int, str], int] = {}
        self._start_buffs_selected_for_run: bool = False
        self._formation_start_clicks: int = 0
        self._last_formation_start_ts: float = 0.0
        self._formation_clear_counts: dict[tuple[int, int], int] = {}
        self._formation_stall_state: dict[tuple[int, int], tuple[tuple[int, ...], int]] = {}

    def _in_proc_confirm_cooldown(self, proc_key: tuple[int, int, int, tuple[int, ...]]) -> bool:
        if self.poll_interval_sec <= 0.0 or self._last_proc_confirm is None:
            return False
        last_key, last_ts = self._last_proc_confirm
        return last_key == proc_key and (time.monotonic() - last_ts) < 2.5

    def _record_proc_confirm(self, proc_key: tuple[int, int, int, tuple[int, ...]]) -> None:
        if self.poll_interval_sec > 0.0:
            self._last_proc_confirm = (proc_key, time.monotonic())

    def _in_async_transition_cooldown(self) -> bool:
        if self.poll_interval_sec <= 0.0 or self._last_async_transition_ts <= 0.0:
            return False
        return (time.monotonic() - self._last_async_transition_ts) < 2.0

    def _after_async_transition_click(self) -> None:
        if self.poll_interval_sec > 0.0:
            self._last_async_transition_ts = time.monotonic()
            settle = min(1.5, max(self.poll_interval_sec * 4.0, 1.0))
            time.sleep(settle)

    def _get_navigator(self) -> ScreenNavigator:
        if self.navigator is not None:
            return self.navigator
        if self._default_nav is None:
            self._default_nav = ScreenNavigator(NavigationGraph.load_default(), self.client, self.logger)
        return self._default_nav

    def _resolve_ui_button_path(
        self,
        candidates: tuple[str, ...],
        fallback_path: str,
        *,
        text_hint: str | None = None,
        ui_payload: dict[str, Any] | None = None,
    ) -> str:
        ui = ui_payload
        if ui is None:
            if not hasattr(self.client, "get_ui"):
                return fallback_path
            try:
                ui = self.client.get_ui()
            except BridgeError:
                return fallback_path
        if not isinstance(ui, dict):
            return fallback_path
        buttons = ui.get("buttons")
        if not isinstance(buttons, list) or not buttons:
            return fallback_path
        hint_low = text_hint.strip().lower() if text_hint else ""
        for cand in candidates:
            cand_low = cand.lower()
            matched_without_hint: str | None = None
            for btn in buttons:
                if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                    continue
                bpath = str(btn.get("path", "") or "").strip()
                bpath_low = bpath.lower()
                bname = str(btn.get("name", "") or "").strip()
                btext = str(btn.get("text", "") or "").strip().lower()
                seg_match = bool(
                    bpath
                    and (
                        bpath_low == cand_low
                        or bpath_low.endswith("/" + cand_low)
                        or bpath_low.startswith(cand_low + "/")
                        or f"/{cand_low}/" in bpath_low
                        or bname.lower() == cand_low
                    )
                )
                if seg_match:
                    if hint_low:
                        if hint_low in btext:
                            return bpath
                        if matched_without_hint is None:
                            matched_without_hint = bpath
                    else:
                        return bpath
            if matched_without_hint is not None:
                return matched_without_hint
        return fallback_path

    def _click_button_with_coords(
        self,
        path: str,
        text: str,
        target_x: int | None = None,
        target_y: int | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"path": path, "text": text}
        if target_x is not None and target_y is not None and (target_x > 0 or target_y > 0):
            if _supports_target_coords(self.client.click_button):
                kwargs["target_x"] = int(target_x)
                kwargs["target_y"] = int(target_y)
                kwargs["fallback_x"] = int(target_x)
                kwargs["fallback_y"] = int(target_y)
        return self.client.click_button(**kwargs)

    def _configure_dungeon_formation(
        self,
        mirror: dict[str, Any] | None,
        team: TeamProfile,
        ui_payload: dict[str, Any] | None = None,
    ) -> bool:
        """Configure MD_DungeonFormation participants dynamically or fall back to StartBattle."""
        formation = mirror.get("formation") if isinstance(mirror, dict) else None
        raw_units = formation.get("units") if isinstance(formation, dict) else None
        if not isinstance(formation, dict) or formation.get("active") is not True or not isinstance(raw_units, list) or not raw_units:
            buttons = ui_payload.get("buttons") if isinstance(ui_payload, dict) else None
            if not isinstance(buttons, list):
                return False
            formation_btn = self._find_live_ui_button(ui_payload, "dungeonformationuipanel", "[button]startbattle")
            if formation_btn is None:
                return False
            if self._in_async_transition_cooldown():
                return True
            if self.poll_interval_sec > 0.0 and self._formation_start_clicks > 0:
                cooldown = min(8.0, 2.5 + 1.5 * (self._formation_start_clicks - 1))
                if (time.monotonic() - self._last_formation_start_ts) < cooldown:
                    return True
            self.logger.info("MD", "MD_DungeonFormation detected; starting battle.")
            self._formation_start_clicks += 1
            self._last_formation_start_ts = time.monotonic()
            self.client.click_button(path=str(formation_btn.get("path", "")), text="To Battle!")
            self._after_async_transition_click()
            return True

        floor = _extract_int(mirror, "currentFloor", "floor", "floorNumber", "floor_number", default=1)
        node_id = _extract_int(mirror, "currentNodeId", "current_node_id", "currentNode", default=-1)
        stage_key = (floor, node_id)

        max_p = max(1, _extract_int(formation, "maxParticipants", "max_participants", default=1))
        min_p = max(1, min(max_p, _extract_int(formation, "minParticipants", "min_participants", default=1)))
        if team.deploy_mode == "fixed":
            target_count = max(min_p, min(int(team.deploy_count), max_p))
        else:
            target_count = max_p

        available_units: list[tuple[int, int, dict[str, Any]]] = []
        unit_by_cid: dict[int, dict[str, Any]] = {}
        for idx, unit in enumerate(raw_units):
            if not isinstance(unit, dict):
                continue
            cid = _extract_int(unit, "characterId", "character_id", "sinnerId", "sinner_id", "id", default=0)
            if cid <= 0:
                continue
            is_dead = bool(unit.get("isDead") or unit.get("is_dead"))
            is_banned = bool(unit.get("isBanned") or unit.get("is_banned"))
            is_non_clickable = bool(unit.get("isNonClickable") or unit.get("is_non_clickable"))
            if is_dead or is_banned or is_non_clickable:
                continue
            if cid not in unit_by_cid:
                unit_by_cid[cid] = unit
                unit_idx = _extract_int(unit, "index", default=idx)
                available_units.append((unit_idx, cid, unit))

        if not unit_by_cid:
            return False

        available_units.sort(key=lambda item: (item[0], item[1]))

        must_raw = formation.get("mustIncludeIds") or formation.get("must_include_ids") or []
        desired_order: list[int] = []
        seen: set[int] = set()
        if isinstance(must_raw, (list, tuple)):
            for raw_id in must_raw:
                if isinstance(raw_id, bool):
                    continue
                try:
                    cid = int(raw_id)
                except (TypeError, ValueError):
                    continue
                if cid in unit_by_cid and cid not in seen:
                    desired_order.append(cid)
                    seen.add(cid)

        preferred_order = team.sinner_order if team.sinner_order else list(range(1, 13))
        for cid in preferred_order:
            if cid in unit_by_cid and cid not in seen:
                desired_order.append(cid)
                seen.add(cid)

        for _, cid, _ in available_units:
            if cid not in seen:
                desired_order.append(cid)
                seen.add(cid)

        desired_order = desired_order[:target_count]
        if not desired_order:
            return False

        participating = [
            unit for unit in raw_units if isinstance(unit, dict) and unit.get("isParticipated") is True
        ]
        participating.sort(
            key=lambda u: (
                _extract_int(u, "participateOrder", "participate_order", default=0),
                _extract_int(u, "index", default=0),
            )
        )
        current_order = [
            _extract_int(u, "characterId", "character_id", "sinnerId", "sinner_id", "id", default=0)
            for u in participating
        ]

        start_path = _extract_str(formation, "startButtonPath", "start_button_path")
        if not start_path:
            start_path = self._resolve_ui_button_path(
                (
                    "DungeonFormationUIPanel (Ver 2.0)/[Script]EnterManager/[Button]StartBattle",
                    "DungeonFormationUIPanel/[Button]StartBattle",
                    "[Button]StartBattle",
                ),
                "DungeonFormationUIPanel (Ver 2.0)/[Script]EnterManager/[Button]StartBattle",
                ui_payload=ui_payload,
            )
        is_confirm_clickable = formation.get("isConfirmClickable", formation.get("is_confirm_clickable"))

        def _click_start() -> bool:
            if self._in_async_transition_cooldown():
                return True
            if self.poll_interval_sec > 0.0 and self._formation_start_clicks > 0:
                cooldown = min(8.0, 2.5 + 1.5 * (self._formation_start_clicks - 1))
                if (time.monotonic() - self._last_formation_start_ts) < cooldown:
                    return True
            self._formation_clear_counts.pop(stage_key, None)
            self._formation_stall_state.pop(stage_key, None)
            self.logger.info(
                "MD",
                f"MD_DungeonFormation: starting battle with participants {current_order} (target={desired_order}).",
            )
            self._formation_start_clicks += 1
            self._last_formation_start_ts = time.monotonic()
            self.client.click_button(path=start_path, text="To Battle!")
            self._after_async_transition_click()
            return True

        if current_order == desired_order and is_confirm_clickable is not False:
            return _click_start()

        current_fp = tuple(current_order)
        prev_fp, stall_count = self._formation_stall_state.get(stage_key, (None, 0))
        if prev_fp == current_fp:
            stall_count += 1
        else:
            stall_count = 1
        self._formation_stall_state[stage_key] = (current_fp, stall_count)

        if stall_count > 3:
            self.logger.warning(
                "MD",
                f"MD_DungeonFormation: formation adjustment hit retry cap (3) at {current_order}; falling back.",
            )
            if is_confirm_clickable is not False and current_order:
                return _click_start()
            return False

        selected_count = _extract_int(formation, "selectedCount", "selected_count", default=len(current_order))
        clear_path = _extract_str(formation, "clearButtonPath", "clear_button_path")
        is_valid_prefix = (
            len(current_order) <= len(desired_order)
            and current_order == desired_order[: len(current_order)]
            and selected_count == len(current_order)
        )

        if not is_valid_prefix and selected_count > 0 and clear_path:
            clears = self._formation_clear_counts.get(stage_key, 0)
            if clears >= 3:
                self.logger.warning(
                    "MD",
                    "MD_DungeonFormation: clear attempts reached cap (3); falling back to StartBattle.",
                )
                if is_confirm_clickable is not False and current_order:
                    return _click_start()
                return False
            self._formation_clear_counts[stage_key] = clears + 1
            self.logger.info(
                "MD",
                f"MD_DungeonFormation: clearing mismatched selection {current_order} (desired={desired_order}).",
            )
            self.client.click_button(path=clear_path, text="Clear")
            return True

        next_cid: int | None = None
        if len(current_order) < len(desired_order) and current_order == desired_order[: len(current_order)]:
            next_cid = desired_order[len(current_order)]
        else:
            current_set = set(current_order)
            for cid in desired_order:
                if cid not in current_set:
                    next_cid = cid
                    break

        if next_cid is not None:
            unit = unit_by_cid[next_cid]
            bpath = _extract_str(unit, "buttonPath", "button_path") or f"DungeonFormationUIPanel/Unit_{next_cid}"
            cx = _extract_int(unit, "centerX", "center_x", default=0)
            cy = _extract_int(unit, "centerY", "center_y", default=0)
            self.logger.info("MD", f"MD_DungeonFormation: selecting Sinner #{next_cid} at ({cx}, {cy}).")
            self._click_button_with_coords(
                bpath,
                f"Sinner_{next_cid}",
                target_x=cx if cx > 0 or cy > 0 else None,
                target_y=cy if cx > 0 or cy > 0 else None,
            )
            return True

        if is_confirm_clickable is not False:
            return _click_start()
        return False

    def _handle_ui_overlays(
        self,
        ui_payload: dict[str, Any] | None = None,
        *,
        mirror: dict[str, Any] | None = None,
        team: TeamProfile | None = None,
    ) -> bool:
        """Handle transient UI overlays (NetworkError, EgoGiftInfoPopup, ReEntry, StageInfo, DungeonFormation).

        Returns True if an overlay action was dispatched and the loop should wait for the next poll.
        """
        ui = ui_payload
        if ui is None:
            if not hasattr(self.client, "get_ui"):
                return False
            try:
                ui = self.client.get_ui()
            except BridgeError:
                return False
        if not isinstance(ui, dict):
            return False

        raw_buttons = ui.get("buttons")
        buttons = raw_buttons if isinstance(raw_buttons, list) else []

        def _find_btn(*needles: str) -> dict[str, Any] | None:
            lows = tuple(n.lower() for n in needles if n)
            for btn in buttons:
                if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                    continue
                bpath = str(btn.get("path", "") or "").strip()
                if bpath and all(n in bpath.lower() for n in lows):
                    return btn
            return None

        if buttons:
            retry_btn = _find_btn("[rect]errorui", "[button]retry")
            if retry_btn is not None:
                self.logger.warning("MD", "NetworkErrorPopup detected; clicking Retry.")
                self.client.click_button(path=str(retry_btn.get("path", "")), text="Retry")
                return True

            if _detect_fatal_error_popup(ui):
                self._fatal_error_detected = True
                self.logger.error(
                    "MD",
                    "Non-retryable Limbus ErrorUI detected; pausing safely without clicking Quit.",
                )
                self._emit_status("PAUSED · ERROR UI")
                return True

            gift_info_btn = _find_btn("egogiftinfopopup/mainpanel", "[button]thickblackbase")
            if gift_info_btn is None:
                gift_info_btn = _find_btn("egogiftinfopopup", "thickblackbase")
            if gift_info_btn is not None:
                self.logger.info("MD", "Dismissing EgoGiftInfoPopup.")
                self.client.click_button(path=str(gift_info_btn.get("path", "")), text="")
                return True

            bp_exp_btn = _find_btn("battlepasslevelexppopup", "button_typea_ok")
            if bp_exp_btn is None:
                bp_exp_btn = _find_btn("battlepasslevelexppopup", "[button]confirm")
            if bp_exp_btn is not None:
                self.logger.info("MD", "BattlePassLevelExpPopup detected; clicking Confirm.")
                self.client.click_button(path=str(bp_exp_btn.get("path", "")), text="Confirm")
                return True

            elem_list_btn = _find_btn("elementlistpopup", "button_typea_ok")
            if elem_list_btn is None:
                elem_list_btn = _find_btn("elementlistuipopup", "[button]confirm")
            if elem_list_btn is not None:
                self.logger.info("MD", "ElementListPopup detected; clicking Confirm.")
                self.client.click_button(path=str(elem_list_btn.get("path", "")), text="Confirm")
                return True

            battle_result_btn = _find_btn("battleresultpanel_renewal", "button_ok")
            if battle_result_btn is not None:
                self.logger.info("MD", "BattleResultPanel_renewal detected; clicking Confirm.")
                self.client.click_button(path=str(battle_result_btn.get("path", "")), text="Confirm")
                return True

            active_panels = ui.get("activePanels") if isinstance(ui.get("activePanels"), list) else []
            reward_modal_tokens = (
                "mirrordungeonrewardpopup",
                "textokpopup",
                "elementlistpopup",
                "elementlistuipopup",
                "battlepasslevelexppopup",
            )
            reward_modal_open = any(
                isinstance(b, dict)
                and b.get("interactable", True) is not False
                and any(tok in str(b.get("path", "") or "").lower() for tok in reward_modal_tokens)
                for b in buttons
            ) or any(
                isinstance(p, dict)
                and p.get("isOpened", True) is not False
                and any(
                    tok in str(p.get("typeName", "") or "").lower()
                    or tok in str(p.get("path", "") or "").lower()
                    for tok in reward_modal_tokens
                )
                for p in active_panels
            )
            if not reward_modal_open:
                finished_btn = _find_btn("mirrordungeonfinishedpanel", "[button]confirm")
                if finished_btn is not None:
                    self.logger.info("MD", "MirrorDungeonFinishedPanel detected; clicking Claim Rewards.")
                    self.client.click_button(path=str(finished_btn.get("path", "")), text="Claim Rewards")
                    return True

            reentry_btn = _find_btn("[script]reentrypanel", "[button]confirmreenter")
            if reentry_btn is not None:
                if self._in_async_transition_cooldown():
                    return True
                self.logger.info("MD", "MD_ReEntryPopup detected; resuming suspended run.")
                self.client.click_button(path=str(reentry_btn.get("path", "")), text="Resume")
                self._after_async_transition_click()
                return True

        scene_low = str(ui.get("scene", "") or "").strip().lower()
        if not scene_low or "mirrordungeon" in scene_low:
            formation_state = mirror.get("formation") if isinstance(mirror, dict) else None
            has_active_formation = (
                isinstance(formation_state, dict)
                and formation_state.get("active") is True
                and isinstance(formation_state.get("units"), list)
                and bool(formation_state.get("units"))
            )
            if has_active_formation:
                if self._configure_dungeon_formation(mirror, team or TeamProfile(), ui):
                    return True

            formation_btn = _find_btn("dungeonformationuipanel", "[button]startbattle") if buttons else None
            if formation_btn is not None:
                return self._configure_dungeon_formation(mirror, team or TeamProfile(), ui)
            self._formation_start_clicks = 0
            self._last_formation_start_ts = 0.0

            stage_info_btn = _find_btn("stageinfoui", "[button]enterbutton") if buttons else None
            if stage_info_btn is None and buttons:
                stage_info_btn = _find_btn("[button]enterbutton")
            if stage_info_btn is not None:
                if self._in_async_transition_cooldown():
                    return True
                self.logger.info("MD", "MD_StageInfo detected; entering stage formation.")
                self.client.click_button(path=str(stage_info_btn.get("path", "")), text="To Battle!")
                self._after_async_transition_click()
                return True
        else:
            self._formation_start_clicks = 0
            self._last_formation_start_ts = 0.0

        return False

    @staticmethod
    def _ui_has_token(ui_payload: dict[str, Any] | None, tokens: tuple[str, ...]) -> bool:
        if not isinstance(ui_payload, dict):
            return False
        buttons = ui_payload.get("buttons")
        if isinstance(buttons, list):
            for btn in buttons:
                if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                    continue
                bpath = str(btn.get("path", "") or "").strip().lower()
                if bpath and any(tok in bpath for tok in tokens):
                    return True
        panels = ui_payload.get("activePanels")
        if isinstance(panels, list):
            for panel in panels:
                if not isinstance(panel, dict) or panel.get("isOpened", True) is False:
                    continue
                tname = str(panel.get("typeName", "") or "").strip().lower()
                ppath = str(panel.get("path", "") or "").strip().lower()
                if any(tok in tname or tok in ppath for tok in tokens):
                    return True
        return False

    def _is_personality_formation_ui(self, ui_payload: dict[str, Any] | None) -> bool:
        if not isinstance(ui_payload, dict):
            return False
        if self._ui_has_token(ui_payload, ("personalityformationuipanel",)):
            return True
        scene_low = str(ui_payload.get("scene", "") or "").strip().lower()
        if "mainui" in scene_low:
            nav = ui_payload.get("nav")
            open_panels = nav.get("openPanels") if isinstance(nav, dict) else None
            if isinstance(open_panels, list) and any("FORMATION" in str(p).upper() for p in open_panels):
                if (
                    self._find_live_ui_button(ui_payload, "[script]entermanager", "[button]startbattle") is not None
                    or self._find_live_ui_button(ui_payload, "[toggle]teamtoggle") is not None
                    or self._find_live_ui_button(ui_payload, "textokpopup_canvas variant", "[button]ok") is not None
                ):
                    return True
        return False

    def _is_formation_confirm_popup(self, ui_payload: dict[str, Any] | None) -> bool:
        if not self._is_personality_formation_ui(ui_payload):
            return False
        return self._find_live_ui_button(ui_payload, "textokpopup", "[button]ok") is not None

    def _is_reward_popup_ui(self, ui_payload: dict[str, Any] | None) -> bool:
        return self._ui_has_token(
            ui_payload,
            ("mirrordungeonrewardpopup_season7_md7", "mirrordungeonrewardpopup_season4", "mirrordungeonrewardpopup"),
        )

    def _has_fresh_entry_ui(
        self,
        ui_payload: dict[str, Any] | None,
        mirror: dict[str, Any] | None = None,
    ) -> bool:
        if not isinstance(ui_payload, dict):
            return False
        scene_low = str(ui_payload.get("scene", "") or "").strip().lower()
        if scene_low and "mainui" not in scene_low:
            return False
        if self._is_personality_formation_ui(ui_payload):
            return True
        if self._ui_has_token(
            ui_payload,
            (
                "[script]entrypanel",
                "[button]enteranimationskip",
                "restbuffpurchasemodalui",
                "mirrordungeonstartbuffcarduipanel",
                "selectegogiftcategorysetuipanel",
                "egogiftinfopopup",
            ),
        ):
            return True
        if "mainui" in scene_low:
            probe_match = resolve_ui_graph(
                ui_payload, mirror, graph=self._get_navigator().graph
            )
            if probe_match.node in (
                "MD_StartBuff",
                "MD_StartGift",
                "MD_Observation",
                "MD_Formation",
                "MD_EntryPopup",
                "MD_RestBuffPurchasePopup",
                "MD_EgoGiftInfoPopup",
            ):
                return True
        return False

    def _has_live_mainui_entry_panel(self, ui_payload: dict[str, Any] | None) -> bool:
        if not isinstance(ui_payload, dict):
            return False
        scene_low = str(ui_payload.get("scene", "") or "").strip().lower()
        if scene_low and "mainui" not in scene_low:
            return False
        if self._is_personality_formation_ui(ui_payload):
            return True
        return self._ui_has_token(
            ui_payload,
            (
                "textokpopup",
                "mirrordungeonstartbuffcarduipanel",
                "restbuffpurchasemodalui",
                "selectegogiftcategorysetuipanel",
                "[button]enteranimationskip",
                "[script]entrypanel",
            ),
        )

    @staticmethod
    def _popup_summary(ui_payload: dict[str, Any] | None) -> tuple[str, ...]:
        if not isinstance(ui_payload, dict):
            return ()
        tags: set[str] = set()
        raw_panels = ui_payload.get("activePanels")
        if isinstance(raw_panels, list):
            for p in raw_panels:
                if not isinstance(p, dict) or p.get("isOpened", True) is False:
                    continue
                tname = str(p.get("typeName", "") or "").strip()
                ptype = str(p.get("popupType", "") or "").strip()
                if tname and tname.lower() != "unitaskfadeeffectuipanel":
                    tags.add(tname)
                if ptype and ptype.upper() not in ("NONE", "NULL", "0"):
                    tags.add(ptype)
        raw_buttons = ui_payload.get("buttons")
        if isinstance(raw_buttons, list):
            for b in raw_buttons:
                if not isinstance(b, dict) or b.get("interactable", True) is False:
                    continue
                bp = str(b.get("path", "") or "").lower()
                for tok in (
                    "textokpopup",
                    "[script]entrypanel",
                    "[script]reentrypanel",
                    "[button]enteranimationskip",
                    "restbuffpurchasemodalui",
                    "mirrordungeonstartbuffcarduipanel",
                    "selectegogiftcategorysetuipanel",
                    "personalityformationuipanel",
                    "egogiftinfopopup",
                ):
                    if tok in bp:
                        tags.add(tok)
        return tuple(sorted(tags))

    def _has_end_of_run_ui(self, ui_payload: dict[str, Any] | None) -> bool:
        if not isinstance(ui_payload, dict):
            return False
        if self._ui_has_token(
            ui_payload,
            (
                "mirrordungeonrewardpopup",
                "elementlistpopup",
                "elementlistuipopup",
                "battlepasslevelexppopup",
            ),
        ):
            return True
        scene_low = str(ui_payload.get("scene", "") or "").strip().lower()
        if not scene_low or "mirrordungeon" in scene_low:
            return self._ui_has_token(
                ui_payload,
                (
                    "battleresultpanel_renewal",
                    "mirrordungeonfinishedpanel",
                    "textokpopup",
                ),
            )
        return False

    def _handle_fresh_entry_panels(
        self,
        team: TeamProfile,
        ui_payload: dict[str, Any] | None = None,
    ) -> bool:
        """Handle live fresh-start MD setup panels on MainUIScene.

        Returns True if an action was dispatched or awaiting async transition cooldown.
        """
        ui = ui_payload
        if ui is None or not isinstance(ui, dict):
            return False
        scene_low = str(ui.get("scene", "") or "").strip().lower()
        if scene_low and "mainui" not in scene_low:
            return False
        buttons = ui.get("buttons")
        if not isinstance(buttons, list) or not buttons:
            return False

        # Step A (animation skip): click immediately when visible.
        skip_btn = self._find_live_ui_button(ui, "[button]enteranimationskip")
        if skip_btn is not None:
            self.logger.info("MD", "Clicking EnterAnimationSkip.")
            self.client.click_button(path=str(skip_btn.get("path", "")), text="Skip")
            return True

        # Step C modal: RestBuffPurchaseModalUI (must take precedence over underlying StartBuff panel).
        rest_confirm_btn = self._find_live_ui_button(ui, "restbuffpurchasemodalui", "[button]confirm")
        if rest_confirm_btn is not None:
            if self._in_async_transition_cooldown():
                return True
            self._emit_status("MD START BUFFS")
            self.logger.info("MD", "RestBuffPurchaseModalUI detected; clicking Confirm.")
            self.client.click_button(path=str(rest_confirm_btn.get("path", "")), text="Confirm")
            self._after_async_transition_click()
            return True

        # Step C panel: MD_StartBuff (Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)).
        start_buff_confirm = self._find_live_ui_button(ui, "mirrordungeonstartbuffcarduipanel", "[button]confirm")
        if start_buff_confirm is not None:
            self._emit_status("MD START BUFFS")
            if self.cfg.mirror.use_starlight_buffs and not self._start_buffs_selected_for_run:
                card_btns = [
                    btn
                    for btn in buttons
                    if isinstance(btn, dict)
                    and btn.get("interactable", True) is not False
                    and "startbuffcarduiwithlevel_md7" in str(btn.get("path", "") or "").lower()
                    and "[canvasgroup]front/[button]panel" in str(btn.get("path", "") or "").lower()
                    and str(btn.get("path", "") or "").strip().lower().endswith("/[button]panel")
                    and "levelbutton" not in str(btn.get("path", "") or "").lower()
                ]
                if card_btns:
                    if self.cfg.mirror.start_buff_priority:
                        selected_cards: list[dict[str, Any]] = []
                        seen_keys: set[tuple[str, int, int]] = set()
                        for pref in self.cfg.mirror.start_buff_priority:
                            pref_low = str(pref).strip().lower()
                            if not pref_low:
                                continue
                            for card in card_btns:
                                cx = _extract_int(card, "centerX", "center_x", default=0)
                                cy = _extract_int(card, "centerY", "center_y", default=0)
                                cpath = str(card.get("path", "") or "")
                                ckey = (cpath, cx, cy)
                                if ckey in seen_keys:
                                    continue
                                ctext = str(card.get("text", "") or "").lower()
                                cid = str(card.get("id", "") or "").strip().lower()
                                if pref_low in ctext or (cid and cid == pref_low):
                                    seen_keys.add(ckey)
                                    selected_cards.append(card)
                        to_click = selected_cards[:2]
                    else:
                        to_click = sorted(
                            card_btns,
                            key=lambda b: (
                                _extract_int(b, "centerX", "center_x", default=0),
                                -_extract_int(b, "centerY", "center_y", default=0),
                            ),
                        )[:2]
                    for card in to_click:
                        cx = _extract_int(card, "centerX", "center_x", default=0)
                        cy = _extract_int(card, "centerY", "center_y", default=0)
                        ctext = str(card.get("text", "") or "")
                        self.logger.info("MD", f"Selecting start buff card '{ctext}' at ({cx}, {cy}).")
                        self._click_button_with_coords(
                            str(card.get("path", "")),
                            ctext,
                            target_x=cx if cx > 0 or cy > 0 else None,
                            target_y=cy if cx > 0 or cy > 0 else None,
                        )
                    self._start_buffs_selected_for_run = True
            self.logger.info("MD", "Confirming start buff selection (Enter).")
            self.client.click_button(path=str(start_buff_confirm.get("path", "")), text="Enter")
            return True

        # Step D: MD_StartGift (Prefab_SelectEgoGiftCategorySetUIPanel(Clone)).
        if self._ui_has_token(ui, ("selectegogiftcategorysetuipanel",)):
            self._emit_status("MD START GIFT")
            select_btn = self._find_live_ui_button(
                ui, "selectegogiftcategorysetuipanel", "[rect]description/[button]confirm"
            )
            if select_btn is not None:
                if self._in_async_transition_cooldown():
                    return True
                self.logger.info("MD", "MD_StartGift: clicking Select.")
                self.client.click_button(path=str(select_btn.get("path", "")), text="Select")
                self._after_async_transition_click()
                return True

            gift_toggles = [
                btn
                for btn in buttons
                if isinstance(btn, dict)
                and btn.get("interactable", True) is not False
                and btn.get("isToggle") is True
                and btn.get("isOn") is False
                and "egogiftdescription_selectcategorypanel" in str(btn.get("path", "") or "").lower()
                and "/[text]description" not in str(btn.get("path", "") or "").lower()
            ]
            if self.cfg.mirror.avoid_white_gossypium:
                gift_toggles = [
                    btn
                    for btn in gift_toggles
                    if "white gossypium" not in str(btn.get("text", "") or "").lower()
                ]
            if gift_toggles:
                gift_btn = gift_toggles[0]
                gx = _extract_int(gift_btn, "centerX", "center_x", default=0)
                gy = _extract_int(gift_btn, "centerY", "center_y", default=0)
                gtext = str(gift_btn.get("text", "") or "")
                self.logger.info("MD", f"MD_StartGift: toggling gift '{gtext}' at ({gx}, {gy}).")
                self._click_button_with_coords(
                    str(gift_btn.get("path", "")),
                    gtext,
                    target_x=gx if gx > 0 or gy > 0 else None,
                    target_y=gy if gx > 0 or gy > 0 else None,
                )
                return True

            arch_low = team.primary_archetype.strip().lower()
            cat_btns = [
                btn
                for btn in buttons
                if isinstance(btn, dict)
                and btn.get("interactable", True) is not False
                and "egogiftcategorysetuitogglebutton" in str(btn.get("path", "") or "").lower()
            ]
            if not cat_btns:
                cat_btns = [
                    btn
                    for btn in buttons
                    if isinstance(btn, dict)
                    and btn.get("interactable", True) is not False
                    and "egogiftcategorysetui" in str(btn.get("path", "") or "").lower()
                    and "selectegogiftcategorysetuipanel" in str(btn.get("path", "") or "").lower()
                    and "[button]confirm" not in str(btn.get("path", "") or "").lower()
                    and "egogiftdescription_selectcategorypanel" not in str(btn.get("path", "") or "").lower()
                ]
            if cat_btns:
                chosen_cat: dict[str, Any] | None = None
                if arch_low:
                    for btn in cat_btns:
                        if str(btn.get("text", "") or "").strip().lower() == arch_low:
                            chosen_cat = btn
                            break
                    if chosen_cat is None:
                        for btn in cat_btns:
                            if arch_low in str(btn.get("text", "") or "").strip().lower():
                                chosen_cat = btn
                                break
                if chosen_cat is None:
                    chosen_cat = cat_btns[0]
                cx = _extract_int(chosen_cat, "centerX", "center_x", default=0)
                cy = _extract_int(chosen_cat, "centerY", "center_y", default=0)
                ctext = str(chosen_cat.get("text", "") or team.primary_archetype)
                self.logger.info("MD", f"MD_StartGift: selecting category '{ctext}'.")
                self._click_button_with_coords(
                    str(chosen_cat.get("path", "")),
                    ctext,
                    target_x=cx if cx > 0 or cy > 0 else None,
                    target_y=cy if cx > 0 or cy > 0 else None,
                )
                return True

        # Step B: MD_Formation (PersonalityFormationUIPanel(Clone)).
        if self._is_personality_formation_ui(ui):
            confirm_popup_btn = self._find_live_ui_button(ui, "textokpopup_canvas variant", "[button]ok")
            if confirm_popup_btn is None:
                confirm_popup_btn = self._find_live_ui_button(ui, "textokpopup", "[button]ok")
            if confirm_popup_btn is not None:
                if self._in_async_transition_cooldown():
                    return True
                self._emit_status("MD FORMATION")
                self.logger.info("MD", "MD_Formation confirm popup detected; clicking Confirm.")
                self.client.click_button(path=str(confirm_popup_btn.get("path", "")), text="Confirm")
                self._after_async_transition_click()
                return True

            slot = 1 if team.formation_id == 0 else team.formation_id
            toggle_needle = f"[toggle]teamtoggle ({slot})"
            team_toggle = self._find_live_ui_button(ui, "personalityformationuipanel", toggle_needle)
            if team_toggle is None:
                team_toggle = self._find_live_ui_button(ui, toggle_needle)
            if team_toggle is not None and team_toggle.get("isOn") is False:
                self._emit_status("MD FORMATION")
                tx = _extract_int(team_toggle, "centerX", "center_x", default=0)
                ty = _extract_int(team_toggle, "centerY", "center_y", default=0)
                self.logger.info("MD", f"MD_Formation: selecting TeamToggle ({slot}).")
                self._click_button_with_coords(
                    str(team_toggle.get("path", "")),
                    team.name,
                    target_x=tx if tx > 0 or ty > 0 else None,
                    target_y=ty if tx > 0 or ty > 0 else None,
                )
                return True

            start_battle_btn = self._find_live_ui_button(
                ui, "personalityformationuipanel", "[script]entermanager/[button]startbattle"
            )
            if start_battle_btn is None:
                start_battle_btn = self._find_live_ui_button(ui, "personalityformationuipanel", "[button]startbattle")
            if start_battle_btn is None:
                start_battle_btn = self._find_live_ui_button(ui, "[script]entermanager", "[button]startbattle")
            if start_battle_btn is not None:
                if self._in_async_transition_cooldown():
                    return True
                self._emit_status("MD FORMATION")
                self.logger.info("MD", "MD_Formation: clicking StartBattle (Confirm).")
                self.client.click_button(path=str(start_battle_btn.get("path", "")), text="Confirm")
                self._after_async_transition_click()
                return True

        # Step A: MD_EntryPopup ([Script]EntryPanel/[Button]Ok).
        entry_ok_btn = self._find_live_ui_button(ui, "[script]entrypanel", "[button]ok")
        if entry_ok_btn is not None:
            if self._in_async_transition_cooldown():
                return True
            self._emit_status("MD ENTRANCE")
            self.logger.info("MD", "MD_EntryPopup detected; clicking Enter.")
            self.client.click_button(path=str(entry_ok_btn.get("path", "")), text="Enter")
            self._after_async_transition_click()
            return True

        # Fallback: standalone TextOkPopup on MainUIScene during fresh entry.
        standalone_ok_btn = self._find_live_ui_button(ui, "textokpopup_canvas variant", "[button]ok")
        if standalone_ok_btn is None:
            standalone_ok_btn = self._find_live_ui_button(ui, "textokpopup", "[button]ok")
        if standalone_ok_btn is not None:
            if self._in_async_transition_cooldown():
                return True
            self._emit_status("MD FORMATION")
            self.logger.info("MD", "MainUI entry TextOkPopup detected; clicking Confirm.")
            self.client.click_button(path=str(standalone_ok_btn.get("path", "")), text="Confirm")
            self._after_async_transition_click()
            return True

        return False

    def _get_available_modules(self) -> int | None:
        if not hasattr(self.client, "get_account"):
            return None
        try:
            acct = self.client.get_account()
        except BridgeError:
            return None
        if not isinstance(acct, dict):
            return None
        currencies = acct.get("currencies")
        if isinstance(currencies, dict):
            for key in ("enkephalinModules", "modules", "moduleCount"):
                val = currencies.get(key)
                if isinstance(val, int) and not isinstance(val, bool):
                    return val
        val = acct.get("enkephalinModules")
        if isinstance(val, int) and not isinstance(val, bool):
            return val
        enk = acct.get("enkephalin")
        if isinstance(enk, dict):
            for key in ("modules", "moduleCount", "module"):
                val = enk.get(key)
                if isinstance(val, int) and not isinstance(val, bool):
                    return val
        for key in ("modules", "moduleCount"):
            val = acct.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        return None

    def _resolve_exact_button_path(
        self,
        candidates: tuple[str, ...],
        fallback_path: str,
        *,
        ui_payload: dict[str, Any] | None = None,
    ) -> str:
        ui = ui_payload
        if ui is None:
            if not hasattr(self.client, "get_ui"):
                return fallback_path
            try:
                ui = self.client.get_ui()
            except BridgeError:
                return fallback_path
        if not isinstance(ui, dict):
            return fallback_path
        buttons = ui.get("buttons")
        if not isinstance(buttons, list) or not buttons:
            return fallback_path
        for cand in candidates:
            cand_low = cand.lower()
            for btn in buttons:
                if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                    continue
                bpath = str(btn.get("path", "") or "").strip()
                bname = str(btn.get("name", "") or "").strip()
                if not bpath:
                    continue
                bp_low = bpath.lower()
                if bp_low == cand_low or bp_low.endswith("/" + cand_low) or bname.lower() == cand_low:
                    return bpath
        return fallback_path

    def _handle_reward_popup(self, mirror: dict[str, Any], ui_payload: dict[str, Any] | None = None) -> str:
        """Handle MirrorDungeonRewardPopup_Season4/Season7_MD7 using evaluate_md_exit_reward."""
        self._emit_status("MD EXIT REWARD")

        def _resolve_reward_btn(suffix: str, fallback: str) -> str:
            low_suffix = suffix.lower()
            buttons = ui_payload.get("buttons") if isinstance(ui_payload, dict) else None
            if isinstance(buttons, list):
                for scope in ("mirrordungeonrewardpopup_season7_md7", "mirrordungeonrewardpopup_season4", "rewardpopup"):
                    for btn in buttons:
                        if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                            continue
                        bpath = str(btn.get("path", "") or "").strip()
                        bp_low = bpath.lower()
                        if scope in bp_low and (bp_low == low_suffix or bp_low.endswith("/" + low_suffix)):
                            return bpath
            return self._resolve_exact_button_path((suffix,), fallback, ui_payload=ui_payload)

        if self.cfg.mirror.save_without_claiming:
            self.logger.info("MD", "save_without_claiming enabled; clicking To List on reward popup.")
            to_list_path = _resolve_reward_btn(
                "[Button]Cancel (1)",
                "MirrorDungeonRewardPopup_Season4/[Button]Cancel (1)",
            )
            self.client.click_button(path=to_list_path, text="To List")
            return "completed"

        available_modules = self._get_available_modules()
        decision = evaluate_md_exit_reward(
            mirror,
            min_claim_floor=3,
            allow_claim=bool(self.cfg.mirror.claim_rewards_after_run),
            available_modules=available_modules,
        )
        self.logger.info("MD", decision.reason)

        if decision.action == "to_list":
            to_list_path = _resolve_reward_btn(
                "[Button]Cancel (1)",
                "MirrorDungeonRewardPopup_Season4/[Button]Cancel (1)",
            )
            self.client.click_button(path=to_list_path, text="To List")
            return "completed"

        if decision.action == "give_up":
            cancel_path = _resolve_reward_btn(
                "[Button]Cancel",
                "MirrorDungeonRewardPopup_Season4/[Button]Cancel",
            )
            self.client.click_button(path=cancel_path, text="Give Up Rewards")
            confirm_path = self._resolve_exact_button_path(
                ("TextOkPopup Variant/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok", "TextOkPopup/[Button]Ok", "[Button]Ok"),
                "TextOkPopup/[Button]Ok",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
            return "completed"

        # decision.action == "claim"
        claim_path = _resolve_reward_btn(
            "[Button]Confirm",
            "MirrorDungeonRewardPopup_Season4/[Button]Confirm",
        )
        self.client.click_button(path=claim_path, text="Claim")

        non_transition_checks = 0
        transition_waits = 0
        while non_transition_checks < 6 and transition_waits < 20:
            if not hasattr(self.client, "get_ui"):
                break
            try:
                followup_ui = self.client.get_ui()
            except BridgeBusyError:
                self._emit_status("TRANSITION · CONNECTING")
                transition_waits += 1
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            except BridgeError:
                break
            if not isinstance(followup_ui, dict):
                break
            t_info = classify_transition(followup_ui)
            if t_info.active:
                self._emit_status(f"TRANSITION · {t_info.status.upper()}")
                transition_waits += 1
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            non_transition_checks += 1
            text_ok_btn = self._find_live_ui_button(followup_ui, "textokpopup", "[button]ok")
            if text_ok_btn is not None:
                self.logger.info("MD", "Reward claim follow-up: confirming TextOkPopup.")
                self.client.click_button(path=str(text_ok_btn.get("path", "")), text="Confirm")
                continue
            elem_ok_btn = self._find_live_ui_button(followup_ui, "elementlistpopup", "button_typea_ok")
            if elem_ok_btn is None:
                elem_ok_btn = self._find_live_ui_button(followup_ui, "elementlistuipopup", "[button]confirm")
            if elem_ok_btn is not None:
                self.logger.info("MD", "Reward claim follow-up: dismissing ElementListPopup.")
                self.client.click_button(path=str(elem_ok_btn.get("path", "")), text="Confirm")
                continue
            bp_ok_btn = self._find_live_ui_button(followup_ui, "battlepasslevelexppopup", "button_typea_ok")
            if bp_ok_btn is None:
                bp_ok_btn = self._find_live_ui_button(followup_ui, "battlepasslevelexppopup", "[button]confirm")
            if bp_ok_btn is not None:
                self.logger.info("MD", "Reward claim follow-up: dismissing BattlePassLevelExpPopup.")
                self.client.click_button(path=str(bp_ok_btn.get("path", "")), text="Confirm")
                continue

            match = resolve_ui_graph(followup_ui, mirror, graph=self._get_navigator().graph)
            if match.node == "ConfirmPopup":
                ok_path = self._resolve_exact_button_path(
                    (
                        "TextOkPopup Variant/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok",
                        "TextOkPopup/[Button]Ok",
                        "[Button]Ok",
                    ),
                    "TextOkPopup/[Button]Ok",
                    ui_payload=followup_ui,
                )
                self.client.click_button(path=ok_path, text="Confirm")
            elif match.node == "MD_RewardItemListPopup":
                ok_path = self._resolve_exact_button_path(
                    (
                        "ElementListPopup/MainPanel/Button_TypeA_Ok",
                        "ElementListUIPopup/[Button]Confirm",
                        "Button_TypeA_Ok",
                        "[Button]Confirm",
                        "[Button]Ok",
                    ),
                    "ElementListUIPopup/[Button]Confirm",
                    ui_payload=followup_ui,
                )
                self.client.click_button(path=ok_path, text="Confirm")
            elif match.node == "MD_BattlePassExpPopup":
                ok_path = self._resolve_exact_button_path(
                    (
                        "BattlePassLevelExpPopup Variant/MainPanel/[Rect]LayoutGroup/Button_TypeA_Ok",
                        "BattlePassLevelExpPopup/[Button]Confirm",
                        "Button_TypeA_Ok",
                        "[Button]Confirm",
                        "[Button]Ok",
                    ),
                    "BattlePassLevelExpPopup/[Button]Confirm",
                    ui_payload=followup_ui,
                )
                self.client.click_button(path=ok_path, text="Confirm")
            else:
                break

        return "completed"

    def _ensure_at_entrance(
        self,
        mirror: dict[str, Any],
        ui_payload: dict[str, Any] | None = None,
    ) -> str:
        """Use ScreenNavigator to reach MirrorDungeonEntrance when outside an active run.

        Returns 'ready' when already at entrance, unknown, or inside an active-run barrier;
        'stepped' or 'wait' when a navigation action or wait occurred;
        'completed' when a reward popup was handled.
        """
        if ui_payload is None:
            if not hasattr(self.client, "get_ui"):
                return "ready"
            ui_payload = self.client.get_ui()
        if not isinstance(ui_payload, dict):
            return "ready"
        nav = self._get_navigator()
        match = resolve_ui_graph(ui_payload, mirror, graph=nav.graph)
        if match.node == "FatalErrorPopup":
            self._fatal_error_detected = True
            self.logger.error(
                "MD",
                "Non-retryable Limbus ErrorUI detected; pausing safely without clicking Quit.",
            )
            self._emit_status("PAUSED · ERROR UI")
            return "stopped"
        if match.node == "MD_RewardPopup":
            return self._handle_reward_popup(mirror, ui_payload=ui_payload)
        if match.node == "MD_ReEntryPopup":
            if self._in_async_transition_cooldown():
                return "wait"
            reentry_path = self._resolve_ui_button_path(
                ("[Script]ReEntryPanel/[Button]ConfirmReEnter", "[Button]ConfirmReEnter"),
                "[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]ReEntryPanel/[Button]ConfirmReEnter",
                ui_payload=ui_payload,
            )
            self.logger.info("MD", "MD_ReEntryPopup at entrance -> clicking Resume.")
            self.client.click_button(path=reentry_path, text="Resume")
            self._after_async_transition_click()
            return "stepped"
        if match.node in ("MirrorDungeonEntrance", "Unknown"):
            return "ready"
        if match.is_active_run_barrier:
            return "ready"

        loc = ResolvedLocation(
            node=match.node,
            confidence=match.confidence,
            source=match.source,
            in_transition=match.in_transition,
            transition_status=match.transition_status,
            transition_reasons=match.transition_reasons,
            is_active_run_barrier=match.is_active_run_barrier,
            matched_signatures=match.matched_signatures,
            active_panels=match.active_panels,
            active_popups=match.active_popups,
            available_edges=nav.graph.outgoing(match.node),
            details={"bound_buttons": match.bound_buttons},
        )
        res = nav.step_toward("MirrorDungeonEntrance", location=loc)
        if res.status == NavStatus.WAIT:
            return "wait"
        if res.status == NavStatus.STEPPED:
            if (
                self.poll_interval_sec > 0.0
                and res.edge is not None
                and res.edge.src == "Login"
                and res.edge.dst == "Lobby"
            ):
                time.sleep(1.5)
            return "stepped"
        return "ready"

    def _emit_status(self, status: str) -> None:
        if self.on_status is not None and status != self._last_status:
            self._last_status = status
            self.on_status(status)

    def _is_stopped(self) -> bool:
        return self.stop_check is not None and bool(self.stop_check())

    def _wait_if_paused(self) -> bool:
        """Block while pause_check is active; return True if stopped while paused."""
        if self.pause_check is None:
            return False
        while self.pause_check():
            self._emit_status("PAUSED")
            if self._is_stopped():
                return True
            self.client.assert_actk_safe()
            if self.poll_interval_sec > 0.0:
                time.sleep(self.poll_interval_sec)
        return False

    def _enabled_teams(self) -> list[TeamProfile]:
        enabled = [t for t in self.cfg.mirror.teams if t.enabled]
        if enabled:
            return enabled
        return list(self.cfg.mirror.teams[:1]) if self.cfg.mirror.teams else [TeamProfile()]

    def _handle_process_event(
        self,
        proc: int,
        mirror: dict[str, Any],
        team: TeamProfile,
        floor: int,
        *,
        ui_payload: dict[str, Any] | None = None,
        remain_events: tuple[int, ...] | list[int] | None = None,
    ) -> str | None:
        """Handle a single MIRROR_DUNGEON_PROCESS_TYPES state.

        Returns 'completed' to exit immediately, 'wait' when awaiting popup transition,
        else None to continue loop.
        """
        current_node_id = _extract_int(mirror, "currentNodeId", "current_node_id", "currentNode", default=-1)
        events_tuple = (
            tuple(remain_events)
            if remain_events is not None
            else tuple(_extract_remain_events(mirror) or [proc])
        )
        proc_key = (floor, current_node_id, proc, events_tuple)
        if proc in (3, 4, 5, 6, 13) and self._in_proc_confirm_cooldown(proc_key):
            return "wait"
        if proc == 9:
            self.logger.info("MD", "AskEnterInfinityMirrorFloor (9) -> declining & exiting cleanly (v1 floor cap).")
            self._emit_status(f"MD F{floor} · EXIT")
            self.client.click_button(path="AskEnterInfinityMirrorPopup/_btnNo", text="No")
            return "completed"

        if proc == 12:
            self.logger.info("MD", "AskEnterExtremeMirrorFloor (12) -> declining & exiting cleanly (v1 floor cap).")
            self._emit_status(f"MD F{floor} · EXIT")
            self.client.click_button(path="AskEnterExtremeMirrorPopup/_btnNo", text="No")
            return "completed"

        if proc == 8:
            self._emit_status("MD START BUFFS")
            if self.cfg.mirror.use_starlight_buffs:
                available = (
                    mirror.get("startBuffs")
                    or mirror.get("start_buffs")
                    or mirror.get("availableStartBuffs")
                    or []
                )
                budget = _extract_int(mirror, "starlight", "starlightBudget", "starlight_budget", "restBonus", default=0)
                chosen = choose_start_buffs(available, self.cfg.mirror.start_buff_priority, budget)
                for bid in chosen:
                    self.client.click_button(path=f"SelectStartBonusPanel/Buff_{bid}", text=str(bid))
                self.logger.info("MD", f"Selected start buffs: {chosen}")
            confirm_path = self._resolve_ui_button_path(
                ("Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)/[Button]Confirm", "[Button]Confirm"),
                "SelectStartBonusPanel/_btnConfirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
            return None

        if proc == 2:
            if self._in_async_transition_cooldown():
                return "wait"
            self._emit_status("MD FORMATION")
            if isinstance(ui_payload, dict):
                ok_btn = self._find_live_ui_button(ui_payload, "textokpopup", "[button]ok")
                if ok_btn is not None:
                    ox = _extract_int(ok_btn, "centerX", "center_x", default=0)
                    oy = _extract_int(ok_btn, "centerY", "center_y", default=0)
                    self.logger.info("MD", "MD_Formation confirm popup detected; clicking Confirm.")
                    self._click_button_with_coords(
                        str(ok_btn.get("path", "")),
                        "Confirm",
                        target_x=ox if ox > 0 or oy > 0 else None,
                        target_y=oy if ox > 0 or oy > 0 else None,
                    )
                    self._after_async_transition_click()
                    return None

            slot = 1 if team.formation_id == 0 else team.formation_id
            team_toggle: dict[str, Any] | None = None
            if isinstance(ui_payload, dict):
                team_toggle = self._find_live_ui_button(ui_payload, f"[toggle]teamtoggle ({slot})")
                if team_toggle is None:
                    team_toggle = self._find_live_ui_button(ui_payload, f"formation_{slot}")

            if team_toggle is not None and team_toggle.get("isOn") is True:
                self.logger.info("MD", f"Formation #{slot} ({team.name}) already selected; confirming.")
            else:
                self.logger.info("MD", f"Selecting formation #{team.formation_id} ({team.name}).")
                team_path = (
                    str(team_toggle.get("path", "") or "")
                    if team_toggle is not None
                    else self._resolve_ui_button_path(
                        (f"[Toggle]TeamToggle ({slot})", f"Formation_{slot}"),
                        f"MirrorDungeonSelectCharacterUI/Formation_{slot}",
                        ui_payload=ui_payload,
                    )
                )
                tx = _extract_int(team_toggle, "centerX", "center_x", default=0) if team_toggle is not None else 0
                ty = _extract_int(team_toggle, "centerY", "center_y", default=0) if team_toggle is not None else 0
                self._click_button_with_coords(
                    team_path,
                    team.name,
                    target_x=tx if tx > 0 or ty > 0 else None,
                    target_y=ty if tx > 0 or ty > 0 else None,
                )

            start_btn: dict[str, Any] | None = None
            if isinstance(ui_payload, dict):
                start_btn = self._find_live_ui_button(ui_payload, "[script]entermanager", "[button]startbattle")
                if start_btn is None:
                    start_btn = self._find_live_ui_button(ui_payload, "[button]startbattle")
                if start_btn is None:
                    start_btn = self._find_live_ui_button(ui_payload, "[button]confirm")
            start_path = (
                str(start_btn.get("path", "") or "")
                if start_btn is not None
                else self._resolve_ui_button_path(
                    ("[Script]EnterManager/[Button]StartBattle", "[Button]StartBattle", "[Button]Confirm"),
                    "MirrorDungeonSelectCharacterUI/_btnConfirm",
                    ui_payload=ui_payload,
                )
            )
            sx = _extract_int(start_btn, "centerX", "center_x", default=0) if start_btn is not None else 0
            sy = _extract_int(start_btn, "centerY", "center_y", default=0) if start_btn is not None else 0
            self._click_button_with_coords(
                start_path,
                "Confirm",
                target_x=sx if sx > 0 or sy > 0 else None,
                target_y=sy if sx > 0 or sy > 0 else None,
            )
            self._after_async_transition_click()
            return None

        if proc == 1:
            self._emit_status("MD START GIFT")
            self.client.click_button(
                path=f"SelectStartEgoGiftPanel/Category_{team.primary_archetype}",
                text=team.primary_archetype,
            )
            offered = _extract_offered_gift_ids(mirror)
            if offered:
                owned = _extract_owned_gift_ids(mirror)
                chosen_gid = choose_ego_gift(
                    offered, team.primary_archetype, owned, self.db, self.cfg.mirror.avoid_white_gossypium
                )
                self.client.click_button(path=f"SelectStartEgoGiftPanel/Gift_{chosen_gid}", text=str(chosen_gid))
                self.logger.info("MD", f"Selected start EGO gift #{chosen_gid} ({team.primary_archetype}).")
            self.client.click_button(path="SelectStartEgoGiftPanel/_btnConfirm", text="Confirm")
            return None

        if proc == 10:
            self._emit_status("MD OBSERVATION")
            for gid in self.cfg.mirror.observe_gift_ids[:3]:
                self.client.click_button(path=f"SelectObservationEgoGiftPanel/Gift_{gid}", text=str(gid))
            self.client.click_button(path="SelectObservationEgoGiftPanel/_btnConfirm", text="Confirm")
            return None

        if proc == 3:
            next_floor = _extract_int(mirror, "nextFloor", "next_floor", default=floor)
            boss_cleared = bool(mirror.get("bossCleared", mirror.get("boss_cleared", False)))
            if self.cfg.mirror.floor_3_exit and (floor >= 4 or next_floor >= 4 or (floor == 3 and boss_cleared)):
                self.logger.info("MD", "Floor-3 early exit active; exiting cleanly after Floor 3 boss.")
                self._emit_status("MD F3 · EARLY EXIT")
                self.client.click_button(path="MirrorDungeonFloorClearPopup/_btnExit", text="Exit")
                return "completed"

            self._emit_status(f"MD F{floor} · THEME")
            if isinstance(mirror.get("themeSelection"), dict):
                raw_theme_sel = mirror["themeSelection"]
                if raw_theme_sel.get("active") is not True or raw_theme_sel.get("panelActive") is False:
                    self.logger.info("MD", "Waiting for MirrorDungeonSelectThemeUIPanel to open...")
                    return "wait"
            theme_sel = mirror.get("themeSelection") if isinstance(mirror.get("themeSelection"), dict) else {}
            raw_themes = (
                mirror.get("themePacks")
                or mirror.get("theme_packs")
                or mirror.get("selectThemeData")
                or mirror.get("_selectThemeData")
                or theme_sel.get("candidates")
                or []
            )
            target_diff = self.cfg.mirror.difficulty.strip().upper()
            if isinstance(raw_themes, list) and raw_themes:
                diff_matched = [
                    p
                    for p in raw_themes
                    if isinstance(p, dict) and str(p.get("difficulty", "") or "").strip().upper() == target_diff
                ]
                offered_themes = diff_matched if diff_matched else raw_themes
            else:
                offered_themes = []

            if not offered_themes:
                self.logger.info("MD", "Waiting for theme pack candidates to load...")
                return "wait"

            free_refreshes = _extract_int(
                mirror,
                "freeThemeRefreshes",
                "free_theme_refreshes",
                "freeRefreshesLeft",
                "free_refreshes_left",
                default=-1,
            )
            if free_refreshes < 0:
                free_refreshes = _extract_int(theme_sel, "freeRefreshesLeft", "free_refreshes_left", default=0)

            owned = _extract_owned_gift_ids(mirror)
            threshold = (
                self.cfg.mirror.theme_preferred_threshold
                if self.cfg.mirror.theme_preferred_threshold > 0
                else self.db.preferred_threshold
            )
            decision = choose_theme_pack(
                offered_themes,
                self.cfg.mirror.difficulty,
                team.primary_archetype,
                owned,
                self.db,
                threshold,
                free_refreshes,
                floor,
                self.cfg.mirror.floor5_event_pack_mode,
            )
            self.logger.info("MD", decision["reason"])
            if decision["action"] == "refresh":
                refresh_path = (
                    _extract_str(theme_sel, "refreshButtonPath", "refresh_button_path")
                    or "MirrorDungeonSelectThemeUIPanel/btn_refresh"
                )
                self.client.click_button(path=refresh_path, text="Refresh")
            else:
                tid = decision.get("theme_id")
                idx = decision.get("index")
                chosen_cand = (
                    offered_themes[idx]
                    if isinstance(idx, int) and 0 <= idx < len(offered_themes) and isinstance(offered_themes[idx], dict)
                    else {}
                )
                pool_idx_or_index = _extract_int(chosen_cand, "poolIdx", "pool_idx", "index", default=idx or 0)
                if hasattr(self.client, "select_mirror_theme") and tid is not None:
                    self.client.select_mirror_theme(pool_idx_or_index, int(tid))
                else:
                    self.client.click_button(
                        path=f"MirrorDungeonSelectThemeUIPanel/Theme_{tid}",
                        text=f"Theme_{idx}",
                    )
                    self.client.click_button(path="MirrorDungeonSelectThemeUIPanel/_btnConfirm", text="Confirm")
            self._record_proc_confirm(proc_key)
            return None

        if proc == 6:
            self._emit_status(f"MD F{floor} · REWARD")
            if isinstance(mirror.get("battleRewardPopup"), dict):
                raw_br = mirror["battleRewardPopup"]
                if raw_br.get("active") is not True or not raw_br.get("cards"):
                    self.logger.info("MD", "Waiting for MirrorDungeonBattleRewardCardPopup to open...")
                    return "wait"
            br_popup = mirror.get("battleRewardPopup") if isinstance(mirror.get("battleRewardPopup"), dict) else {}
            cards = (
                mirror.get("rewardCards")
                or mirror.get("reward_cards")
                or mirror.get("battleRewards")
                or br_popup.get("cards")
                or []
            )
            card_idx = choose_battle_reward_card(cards, self.cfg.mirror.reward_card_priority)
            chosen_card = (
                cards[card_idx]
                if isinstance(cards, list) and 0 <= card_idx < len(cards) and isinstance(cards[card_idx], dict)
                else {}
            )
            card_path = (
                _extract_str(chosen_card, "buttonPath", "button_path")
                or f"MirrorDungeonBattleRewardPopup/Card_{card_idx}"
            )
            self.logger.info("MD", f"Selected battle reward card index {card_idx}.")
            self.client.click_button(path=card_path, text=f"Card_{card_idx}")
            confirm_ui = self._fetch_ui_for_confirm(ui_payload)
            confirm_path = self._resolve_popup_confirm_path(
                (
                    "MirrorDungeonBattleRewardCardPopup/PanelGroup/PopupBase/Button_Confirm",
                    "MirrorDungeonBattleRewardCardPopup/Button_Confirm",
                    "MirrorDungeonBattleRewardPopup/Button_Confirm",
                    "MirrorDungeonBattleRewardPopup/btn_confirm",
                ),
                ("MirrorDungeonBattleRewardCardPopup", "MirrorDungeonBattleRewardPopup"),
                "MirrorDungeonBattleRewardPopup/_btnConfirm",
                ui_payload=confirm_ui,
            )
            if confirm_path is None:
                self.logger.info("MD", "BattleRewardPopup confirm button not yet active; waiting.")
                return "wait"
            confirm_text = (
                ""
                if confirm_path != "MirrorDungeonBattleRewardPopup/_btnConfirm"
                else "Confirm"
            )
            self.client.click_button(path=confirm_path, text=confirm_text)
            self._record_proc_confirm(proc_key)
            return None

        if proc in (4, 13):
            self._emit_status(f"MD F{floor} · GIFT")
            ego_sel = mirror.get("egoGiftSelect") if isinstance(mirror.get("egoGiftSelect"), dict) else {}
            coinlocker_btns = _extract_coinlocker_gift_buttons(ui_payload)
            if isinstance(mirror.get("egoGiftSelect"), dict):
                raw_ego_sel = mirror["egoGiftSelect"]
                if raw_ego_sel.get("active") is not True or (not raw_ego_sel.get("items") and not coinlocker_btns):
                    self.logger.info("MD", "Waiting for SelectEgoGiftPanel to open...")
                    return "wait"
            offered = _extract_offered_gift_ids(mirror)
            gift_btn_paths: dict[int, str] = {}
            ego_items = ego_sel.get("items")
            if isinstance(ego_items, list):
                for item in ego_items:
                    if not isinstance(item, dict):
                        continue
                    gid = _extract_int(item, "egoGiftId", "giftId", "gift_id", "id", default=0)
                    bpath = _extract_str(item, "buttonPath", "button_path")
                    if gid > 0:
                        if not offered or gid not in offered:
                            if not _extract_offered_gift_ids(mirror):
                                offered.append(gid)
                        if bpath:
                            gift_btn_paths[gid] = bpath
            owned = _extract_owned_gift_ids(mirror)
            if not offered and coinlocker_btns:
                first_btn = coinlocker_btns[0]
                gift_path = str(first_btn.get("path", "") or "")
                gift_text = str(first_btn.get("text", "") or "")
                self.logger.info("MD", f"Selected CoinLocker EGO gift button '{gift_path}'.")
            else:
                chosen_gid = choose_ego_gift(
                    offered, team.primary_archetype, owned, self.db, self.cfg.mirror.avoid_white_gossypium
                )
                self.logger.info("MD", f"Selected stage EGO gift #{chosen_gid}.")
                gift_path = gift_btn_paths.get(chosen_gid, f"SelectEgoGiftPanel/Gift_{chosen_gid}")
                gift_text = str(chosen_gid)
            self.client.click_button(path=gift_path, text=gift_text)
            confirm_ui = self._fetch_ui_for_confirm(ui_payload)
            confirm_path = self._resolve_popup_confirm_path(
                (
                    "SelectEgoGiftPanel/[Button]Confirm",
                    "SelectEgoGiftPanel/btn_confirm",
                    "SelectEgoGiftPanel_CoinLocker/[Button]Confirm",
                ),
                ("SelectEgoGiftPanel", "SelectEgoGiftPanel_CoinLocker"),
                "SelectEgoGiftPanel/_btnConfirm",
                ui_payload=confirm_ui,
            )
            if confirm_path is None:
                self.logger.info("MD", "SelectEgoGiftPanel confirm button not yet active; waiting.")
                return "wait"
            confirm_text = "" if confirm_path != "SelectEgoGiftPanel/_btnConfirm" else "Confirm"
            self.client.click_button(path=confirm_path, text=confirm_text)
            self._record_proc_confirm(proc_key)
            return None

        if proc == 5:
            self._emit_status(f"MD F{floor} · TRIAL")
            if isinstance(mirror.get("egoGiftSelect"), dict):
                raw_ego_sel = mirror["egoGiftSelect"]
                if (
                    raw_ego_sel.get("active") is not True
                    or raw_ego_sel.get("isMountingTrial") is not True
                    or not raw_ego_sel.get("items")
                ):
                    self.logger.info("MD", "Waiting for SelectEgoGiftWithEnemyBuffPanel to open...")
                    return "wait"
            ego_sel = mirror.get("egoGiftSelect") if isinstance(mirror.get("egoGiftSelect"), dict) else {}
            pairs = (
                mirror.get("mountingTrials")
                or mirror.get("mounting_trials")
                or mirror.get("pairs")
                or mirror.get("rewardPairs")
                or ego_sel.get("items")
                or []
            )
            owned = _extract_owned_gift_ids(mirror)
            pair_idx = choose_mounting_trial(
                pairs, team.primary_archetype, owned, self.db, self.cfg.mirror.avoid_white_gossypium
            )
            chosen_pair = (
                pairs[pair_idx]
                if isinstance(pairs, list) and 0 <= pair_idx < len(pairs) and isinstance(pairs[pair_idx], dict)
                else {}
            )
            pair_path = (
                _extract_str(chosen_pair, "buttonPath", "button_path")
                or f"SelectEgoGiftWithEnemyBuffPanel/Pair_{pair_idx}"
            )
            self.logger.info("MD", f"Selected Mounting Trial pair index {pair_idx}.")
            self.client.click_button(path=pair_path, text=f"Pair_{pair_idx}")
            confirm_ui = self._fetch_ui_for_confirm(ui_payload)
            confirm_path = self._resolve_popup_confirm_path(
                ("SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm", "SelectEgoGiftWithEnemyBuffPanel/btn_confirm"),
                ("SelectEgoGiftWithEnemyBuffPanel",),
                "SelectEgoGiftWithEnemyBuffPanel/_btnConfirm",
                ui_payload=confirm_ui,
            )
            if confirm_path is None:
                self.logger.info("MD", "SelectEgoGiftWithEnemyBuffPanel confirm button not yet active; waiting.")
                return "wait"
            confirm_text = "" if confirm_path != "SelectEgoGiftWithEnemyBuffPanel/_btnConfirm" else "Confirm"
            self.client.click_button(path=confirm_path, text=confirm_text)
            self._record_proc_confirm(proc_key)
            return None

        if proc == 11:
            self._emit_status(f"MD F{floor} · CONSTRAINT")
            options = mirror.get("constraints") or mirror.get("options") or []
            opt_idx = _pick_lowest_risk_option(options)
            self.logger.warning("MD", f"Defensive SelectConstraint (11) handler: picking option {opt_idx}.")
            self.client.click_button(path=f"SelectConstraintPanel/Option_{opt_idx}", text=f"Option_{opt_idx}")
            self.client.click_button(path="SelectConstraintPanel/_btnConfirm", text="Confirm")
            return None

        if proc == 7:
            self._emit_status(f"MD F{floor} · BUFF")
            options = mirror.get("eventBuffs") or mirror.get("event_buffs") or mirror.get("options") or []
            opt_idx = _pick_lowest_risk_option(options)
            self.logger.warning("MD", f"Defensive RemoveEventBuff (7) handler: picking option {opt_idx}.")
            self.client.click_button(path=f"RemoveEventBuffPanel/Option_{opt_idx}", text=f"Option_{opt_idx}")
            self.client.click_button(path="RemoveEventBuffPanel/_btnConfirm", text="Confirm")
            return None

        self.logger.warning("MD", f"Unhandled process type {proc}; confirming.")
        self.client.click_button(path="MirrorDungeonPopup/_btnConfirm", text="Confirm")
        return None

    def _fetch_ui_for_confirm(self, ui_payload: dict[str, Any] | None) -> dict[str, Any] | None:
        if not hasattr(self.client, "get_ui"):
            return ui_payload
        last_valid = ui_payload
        for attempt in range(5):
            try:
                fresh = self.client.get_ui()
            except BridgeBusyError:
                self._emit_status("TRANSITION · CONNECTING")
                if attempt < 4 and self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            except BridgeError:
                break
            if not isinstance(fresh, dict):
                break
            last_valid = fresh
            t_info = classify_transition(fresh)
            if t_info.active:
                self._emit_status(f"TRANSITION · {t_info.status.upper()}")
                if attempt < 4 and self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            return fresh
        return last_valid

    def _mark_shop_kind_exhausted(self, floor: int, node_id: int, *kinds: str) -> None:
        for kind in kinds:
            self._shop_submodal_attempts[(floor, node_id, kind)] = max(
                2, self._shop_submodal_attempts.get((floor, node_id, kind), 0)
            )

    def _resolve_popup_confirm_path(
        self,
        candidates: tuple[str, ...],
        required_substrings: tuple[str, ...],
        fallback_path: str,
        *,
        ui_payload: dict[str, Any] | None = None,
    ) -> str | None:
        """Resolve a popup-scoped confirm button; never bleed onto another popup when live UI has buttons."""
        buttons = ui_payload.get("buttons") if isinstance(ui_payload, dict) else None
        has_live_buttons = isinstance(buttons, list) and len(buttons) > 0
        resolved = self._resolve_ui_button_path(
            candidates,
            fallback_path,
            text_hint="Confirm",
            ui_payload=ui_payload,
        )
        if not has_live_buttons:
            return resolved
        req_lows = tuple(s.lower() for s in required_substrings)
        if resolved != fallback_path and any(r in resolved.lower() for r in req_lows):
            return resolved
        # Check if any live button matches the required popup scope + Confirm
        for btn in buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            bpath = str(btn.get("path", "") or "").strip()
            bpath_low = bpath.lower()
            if bpath and any(r in bpath_low for r in req_lows) and "confirm" in bpath_low:
                return bpath
        return None

    @staticmethod
    def _season5_ego_gift_buttons(ui_payload: dict[str, Any] | None) -> list[str]:
        if not isinstance(ui_payload, dict):
            return []
        buttons = ui_payload.get("buttons")
        if not isinstance(buttons, list):
            return []
        matched: list[tuple[int, str]] = []
        for btn in buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            bpath = str(btn.get("path", "") or "").strip()
            bname = str(btn.get("name", "") or "").strip()
            if "DungeonShop_ProductItem_Season5_EgoGift" not in bpath:
                continue
            if "btn_egogift" in bpath.lower():
                continue
            segment = bname if "DungeonShop_ProductItem_Season5_EgoGift" in bname else ""
            if not segment:
                idx = bpath.find("DungeonShop_ProductItem_Season5_EgoGift")
                end = bpath.find("/", idx)
                segment = bpath[idx:end] if end > idx else bpath[idx:]
            suffix = 0
            open_p = segment.rfind("(")
            close_p = segment.rfind(")")
            if open_p >= 0 and close_p > open_p + 1:
                inner = segment[open_p + 1 : close_p].strip()
                if inner.isdigit():
                    suffix = int(inner)
            matched.append((suffix, bpath))
        matched.sort(key=lambda item: (item[0], item[1]))
        out: list[str] = []
        seen: set[str] = set()
        for _, path in matched:
            if path not in seen:
                seen.add(path)
                out.append(path)
        return out

    def _find_live_ui_button(
        self,
        ui_payload: dict[str, Any] | None,
        *needles: str,
    ) -> dict[str, Any] | None:
        if not isinstance(ui_payload, dict):
            return None
        buttons = ui_payload.get("buttons")
        if not isinstance(buttons, list):
            return None
        lows = tuple(n.lower() for n in needles if n)
        for btn in buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            bpath = str(btn.get("path", "") or "").strip()
            if bpath and all(n in bpath.lower() for n in lows):
                return btn
        return None

    def _click_shop_leave(self, ui_payload: dict[str, Any] | None, has_live_ui: bool) -> None:
        leave_path = self._resolve_ui_button_path(
            (
                "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel",
                "MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel",
                "JudgeButton/[Button]ButtonPanel",
                "btn_leave",
            ),
            "MirrorDungeonShopUIController/btn_leave",
            text_hint="Leave",
            ui_payload=ui_payload if has_live_ui else None,
        )
        self.client.click_button(path=leave_path, text="Leave")

    def _handle_shop(
        self,
        mirror: dict[str, Any],
        team: TeamProfile,
        floor: int,
        cost: int,
        *,
        ui_payload: dict[str, Any] | None = None,
    ) -> None:
        self._emit_status(f"MD F{floor} · SHOP")
        buttons = ui_payload.get("buttons") if isinstance(ui_payload, dict) else None
        has_live_ui = isinstance(buttons, list) and len(buttons) > 0
        current_node_id = _extract_int(mirror, "currentNodeId", "current_node_id", "currentNode", default=-1)
        shop_usage = self._shop_refresh_usage.setdefault(
            (floor, current_node_id), {"keyword": 0, "normal": 0}
        )

        # 1. Handle open Season 5 shop sub-popups before planning a new shop action.
        if has_live_ui:
            assert isinstance(ui_payload, dict) and isinstance(buttons, list)
            kw_popup_open = any(
                isinstance(b, dict)
                and b.get("interactable", True) is not False
                and "MirrorDungeonKeywordRefreshPopup" in str(b.get("path", "") or "")
                for b in buttons
            )
            if kw_popup_open:
                arch_low = team.primary_archetype.strip().lower()
                exact_kw_btn: dict[str, Any] | None = None
                partial_kw_btn: dict[str, Any] | None = None
                for btn in buttons:
                    if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                        continue
                    bpath = str(btn.get("path", "") or "")
                    if "MirrorDungeonKeywordRefreshPopup" not in bpath or "[Button]MirrorDungeonKeywordButton" not in bpath:
                        continue
                    btext = str(btn.get("text", "") or "").strip().lower()
                    if btext == arch_low:
                        exact_kw_btn = btn
                        break
                    if arch_low and arch_low in btext and partial_kw_btn is None:
                        partial_kw_btn = btn
                chosen_kw = exact_kw_btn or partial_kw_btn
                if chosen_kw is not None:
                    self.logger.info("Shop", f"KeywordRefreshPopup: selecting archetype '{team.primary_archetype}'.")
                    self.client.click_button(path=str(chosen_kw.get("path", "")), text=team.primary_archetype)
                kw_confirm = self._find_live_ui_button(
                    ui_payload,
                    "MirrorDungeonKeywordRefreshPopup",
                    "[Button]Confirm",
                )
                if kw_confirm is not None:
                    self.logger.info("Shop", "KeywordRefreshPopup: clicking Refresh.")
                    res = self.client.click_button(path=str(kw_confirm.get("path", "")), text="Refresh")
                    if not (isinstance(res, dict) and res.get("ok") is False):
                        shop_usage["keyword"] += 1
                return

            purchase_confirm = self._find_live_ui_button(
                ui_payload,
                "EgoGiftPurchasePopup",
                "[Button]Confirm",
            )
            if purchase_confirm is not None:
                self.logger.info("Shop", "EgoGiftPurchasePopup: clicking Purchase.")
                self.client.click_button(path=str(purchase_confirm.get("path", "")), text="Purchase")
                return

            ok_popup_btn = self._find_live_ui_button(
                ui_payload,
                "TextOkPopup",
                "[Button]Ok",
            )
            if ok_popup_btn is not None:
                self.logger.info("Shop", "TextOkPopup: confirming shop leave.")
                self.client.click_button(path=str(ok_popup_btn.get("path", "")), text="Confirm")
                return

        shop_state = mirror.get("shop")
        if not isinstance(shop_state, dict):
            shop_state = {}
        sub_modals = shop_state.get("subModals")
        has_submodal_bridge = isinstance(sub_modals, dict)
        sub_modals_dict = sub_modals if isinstance(sub_modals, dict) else {}
        effective_shop_state = dict(shop_state)
        if "keywordRefreshesUsed" not in effective_shop_state and "keyword_refreshes_used" not in effective_shop_state:
            effective_shop_state["keywordRefreshesUsed"] = shop_usage["keyword"]
        if "normalRefreshesUsed" not in effective_shop_state and "normal_refreshes_used" not in effective_shop_state:
            effective_shop_state["normalRefreshesUsed"] = shop_usage["normal"]
        if (
            "giftLevels" not in effective_shop_state
            and "gift_levels" not in effective_shop_state
            and isinstance(mirror.get("ownedGiftLevels"), dict)
        ):
            effective_shop_state["giftLevels"] = mirror["ownedGiftLevels"]
        owned_list = _extract_int_list(
            mirror.get("ownedGifts") or mirror.get("owned_gifts") or mirror.get("ownedGiftIds") or []
        )
        party_units = _extract_party_units(mirror)

        def _compute_action() -> Any:
            return plan_shop_action(
                effective_shop_state,
                owned_list,
                party_units,
                cost,
                floor,
                team.primary_archetype,
                self.cfg.mirror.shop,
                self.db,
                avoid_white_gossypium=self.cfg.mirror.avoid_white_gossypium,
            )

        # 1b. Handle Season 5 Fusion / Enhance / Heal sub-modals when active.
        fusion_modal = sub_modals_dict.get("fusion") if isinstance(sub_modals_dict.get("fusion"), dict) else {}
        fusion_ui_btn = (
            self._find_live_ui_button(ui_payload, "EgoGiftCombinePanelUIForMirror4", "Button_close")
            if has_live_ui
            else None
        )
        if fusion_ui_btn is None and has_live_ui:
            fusion_ui_btn = self._find_live_ui_button(ui_payload, "EgoGiftCombinePanelUIForMirror4")
        if fusion_modal.get("active") is True or fusion_ui_btn is not None:
            fusion_exhausted = False
            if fusion_modal.get("confirmActive") is True:
                ok_path = _extract_str(fusion_modal, "confirmOkButtonPath", "confirm_ok_button_path")
                if not ok_path and has_live_ui:
                    ok_btn = self._find_live_ui_button(ui_payload, "EgoGiftCombineConfirmUI", "btn_ok")
                    if ok_btn is None:
                        ok_btn = self._find_live_ui_button(ui_payload, "EgoGiftCombinePanelUIForMirror4", "Confirm")
                    ok_path = str(ok_btn.get("path", "") or "") if ok_btn is not None else ""
                confirm_key = (floor, current_node_id, "fusion_confirm")
                confirm_attempts = self._shop_submodal_attempts.get(confirm_key, 0)
                if ok_path and confirm_attempts < 3:
                    self._shop_submodal_attempts[confirm_key] = confirm_attempts + 1
                    self.logger.info("Shop", "Fusion sub-modal: confirming combine.")
                    self.client.click_button(path=ok_path, text="Confirm")
                    return
                if confirm_attempts >= 3:
                    self.logger.warning(
                        "Shop",
                        "Fusion sub-modal: confirm hit attempt cap (3); closing fusion modal.",
                    )
                    self._mark_shop_kind_exhausted(floor, current_node_id, "fuse_roll", "fuse_recipe")
                    fusion_exhausted = True

            if not fusion_exhausted and fusion_modal.get("keywordSelectActive") is True:
                arch_low = team.primary_archetype.strip().lower()
                if has_live_ui and isinstance(buttons, list):
                    exact_kw_btn: dict[str, Any] | None = None
                    partial_kw_btn: dict[str, Any] | None = None
                    for btn in buttons:
                        if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                            continue
                        bpath = str(btn.get("path", "") or "")
                        if "MirrorDungeonKeywordButton" not in bpath:
                            continue
                        if "MirrorDungeonKeywordRefreshPopup" in bpath:
                            continue
                        btext = str(btn.get("text", "") or "").strip().lower()
                        if btext == arch_low:
                            exact_kw_btn = btn
                            break
                        if arch_low and arch_low in btext and partial_kw_btn is None:
                            partial_kw_btn = btn
                    chosen_kw = exact_kw_btn or partial_kw_btn
                    if chosen_kw is not None:
                        self.logger.info("Shop", f"Fusion keyword select: picking '{team.primary_archetype}'.")
                        self.client.click_button(path=str(chosen_kw.get("path", "")), text=team.primary_archetype)
                kw_ok_path = _extract_str(fusion_modal, "keywordOkButtonPath", "keyword_ok_button_path")
                if not kw_ok_path and has_live_ui:
                    kw_ok_btn = self._find_live_ui_button(ui_payload, "KeywordSelect", "ok")
                    kw_ok_path = str(kw_ok_btn.get("path", "") or "") if kw_ok_btn is not None else ""
                if kw_ok_path:
                    self.logger.info("Shop", "Fusion keyword select: clicking OK.")
                    self.client.click_button(path=kw_ok_path, text="Confirm")
                return

            if not fusion_exhausted:
                action = _compute_action()
                raw_owned_slots = fusion_modal.get("ownedSlots")
                slot_by_gid: dict[int, dict[str, Any]] = {}
                if isinstance(raw_owned_slots, list):
                    for slot in raw_owned_slots:
                        if not isinstance(slot, dict):
                            continue
                        if slot.get("allowCombine", True) is False:
                            continue
                        gid = _extract_int(slot, "giftId", "gift_id", "id", default=0)
                        bpath = _extract_str(slot, "buttonPath", "button_path")
                        if gid > 0 and bpath:
                            slot_by_gid.setdefault(gid, slot)

                if (
                    action.kind in ("fuse_recipe", "fuse_roll")
                    and action.ingredient_ids
                    and all(gid in slot_by_gid for gid in action.ingredient_ids)
                ):
                    for gid in action.ingredient_ids:
                        slot = slot_by_gid[gid]
                        if slot.get("isSelected") is not True:
                            sel_key = (floor, current_node_id, f"fusion_select_{gid}")
                            sel_attempts = self._shop_submodal_attempts.get(sel_key, 0)
                            if sel_attempts >= 3:
                                self.logger.warning(
                                    "Shop",
                                    f"Fusion sub-modal: ingredient #{gid} selection hit attempt cap (3); closing fusion modal.",
                                )
                                self._mark_shop_kind_exhausted(floor, current_node_id, "fuse_roll", "fuse_recipe")
                                fusion_exhausted = True
                                break
                            self._shop_submodal_attempts[sel_key] = sel_attempts + 1
                            sx = _extract_int(slot, "centerX", "center_x", default=0)
                            sy = _extract_int(slot, "centerY", "center_y", default=0)
                            self.logger.info("Shop", f"Fusion sub-modal: selecting ingredient gift #{gid}.")
                            self._click_button_with_coords(
                                str(slot["buttonPath"]),
                                str(gid),
                                target_x=sx if sx > 0 or sy > 0 else None,
                                target_y=sy if sx > 0 or sy > 0 else None,
                            )
                            return

                    if not fusion_exhausted:
                        target_kw = (action.keyword or team.primary_archetype).strip().lower()
                        selected_kw = _extract_str(fusion_modal, "selectedKeyword", "selected_keyword").lower()
                        kw_select_path = _extract_str(
                            fusion_modal, "keywordSelectButtonPath", "keyword_select_button_path"
                        )
                        kw_attempt_key = (floor, current_node_id, "fusion_keyword")
                        kw_attempts = self._shop_submodal_attempts.get(kw_attempt_key, 0)
                        if (
                            action.kind == "fuse_roll"
                            and target_kw
                            and selected_kw != target_kw
                            and kw_select_path
                            and kw_attempts < 2
                        ):
                            self._shop_submodal_attempts[kw_attempt_key] = kw_attempts + 1
                            self.logger.info(
                                "Shop",
                                f"Fusion sub-modal: opening keyword select for '{action.keyword or team.primary_archetype}'.",
                            )
                            self.client.click_button(
                                path=kw_select_path, text=action.keyword or team.primary_archetype
                            )
                            return
                        combine_path = _extract_str(fusion_modal, "combineButtonPath", "combine_button_path")
                        if not combine_path and has_live_ui:
                            combine_btn = self._find_live_ui_button(
                                ui_payload, "EgoGiftCombinePanelUIForMirror4", "btn_combine"
                            )
                            if combine_btn is None:
                                combine_btn = self._find_live_ui_button(
                                    ui_payload, "EgoGiftCombinePanelUIForMirror4", "Combine"
                                )
                            combine_path = str(combine_btn.get("path", "") or "") if combine_btn is not None else ""
                        if combine_path:
                            comb_key = (floor, current_node_id, "fusion_combine")
                            comb_attempts = self._shop_submodal_attempts.get(comb_key, 0)
                            if comb_attempts >= 3:
                                self.logger.warning(
                                    "Shop",
                                    "Fusion sub-modal: Combine hit attempt cap (3); closing fusion modal.",
                                )
                                self._mark_shop_kind_exhausted(floor, current_node_id, "fuse_roll", "fuse_recipe")
                            else:
                                self._shop_submodal_attempts[comb_key] = comb_attempts + 1
                                self.logger.info("Shop", f"Fusion sub-modal: clicking Combine ({action.kind}).")
                                self.client.click_button(path=combine_path, text="Combine")
                                return

            close_path = _extract_str(fusion_modal, "closeButtonPath", "close_button_path")
            if not close_path and has_live_ui:
                close_btn = self._find_live_ui_button(ui_payload, "EgoGiftCombinePanelUIForMirror4", "Button_close")
                if close_btn is None:
                    close_btn = self._find_live_ui_button(ui_payload, "EgoGiftCombinePanelUIForMirror4", "btn_close")
                close_path = str(close_btn.get("path", "") or "") if close_btn is not None else ""
            if not close_path:
                close_path = "EgoGiftCombinePanelUIForMirror4/Button_close"
            self.logger.info("Shop", "EgoGiftCombinePanelUIForMirror4 open; closing via Button_close.")
            self.client.click_button(path=close_path, text="Close")
            return

        enhance_modal = sub_modals_dict.get("enhance") if isinstance(sub_modals_dict.get("enhance"), dict) else {}
        enhance_ui_btn = (
            self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI", "Button_close")
            if has_live_ui
            else None
        )
        if enhance_ui_btn is None and has_live_ui:
            enhance_ui_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI")
        if enhance_modal.get("active") is True or enhance_ui_btn is not None:
            enhance_exhausted = False
            if enhance_modal.get("confirmActive") is True:
                ok_path = _extract_str(enhance_modal, "confirmOkButtonPath", "confirm_ok_button_path")
                if not ok_path and has_live_ui:
                    ok_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradeConfirmUI", "btn_ok")
                    if ok_btn is None:
                        ok_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI", "Confirm")
                    ok_path = str(ok_btn.get("path", "") or "") if ok_btn is not None else ""
                confirm_key = (floor, current_node_id, "enhance_confirm")
                confirm_attempts = self._shop_submodal_attempts.get(confirm_key, 0)
                if ok_path and confirm_attempts < 3:
                    self._shop_submodal_attempts[confirm_key] = confirm_attempts + 1
                    self.logger.info("Shop", "Enhance sub-modal: confirming upgrade.")
                    self.client.click_button(path=ok_path, text="Confirm")
                    return
                if confirm_attempts >= 3:
                    self.logger.warning(
                        "Shop",
                        "Enhance sub-modal: confirm hit attempt cap (3); closing enhance modal.",
                    )
                    self._mark_shop_kind_exhausted(floor, current_node_id, "enhance")
                    enhance_exhausted = True

            if not enhance_exhausted:
                action = _compute_action()
                raw_slots = enhance_modal.get("slots")
                target_slot: dict[str, Any] | None = None
                if action.kind == "enhance" and action.target_id and isinstance(raw_slots, list):
                    for slot in raw_slots:
                        if not isinstance(slot, dict):
                            continue
                        gid = _extract_int(slot, "giftId", "gift_id", "id", default=0)
                        lvl = _extract_int(slot, "upgradeLevel", "upgrade_level", default=0)
                        bpath = _extract_str(slot, "buttonPath", "button_path")
                        if gid == action.target_id and lvl < 2 and bpath:
                            target_slot = slot
                            break
                if target_slot is not None and action.target_id is not None:
                    selected_gid = _extract_int(enhance_modal, "selectedGiftId", "selected_gift_id", default=0)
                    if selected_gid != action.target_id:
                        sel_key = (floor, current_node_id, f"enhance_select_{action.target_id}")
                        sel_attempts = self._shop_submodal_attempts.get(sel_key, 0)
                        if sel_attempts >= 3:
                            self.logger.warning(
                                "Shop",
                                f"Enhance sub-modal: gift #{action.target_id} selection hit attempt cap (3); closing enhance modal.",
                            )
                            self._mark_shop_kind_exhausted(floor, current_node_id, "enhance")
                        else:
                            self._shop_submodal_attempts[sel_key] = sel_attempts + 1
                            sx = _extract_int(target_slot, "centerX", "center_x", default=0)
                            sy = _extract_int(target_slot, "centerY", "center_y", default=0)
                            self.logger.info("Shop", f"Enhance sub-modal: selecting gift #{action.target_id}.")
                            self._click_button_with_coords(
                                str(target_slot["buttonPath"]),
                                str(action.target_id),
                                target_x=sx if sx > 0 or sy > 0 else None,
                                target_y=sy if sx > 0 or sy > 0 else None,
                            )
                            return
                    else:
                        upgrade_path = _extract_str(enhance_modal, "upgradeButtonPath", "upgrade_button_path")
                        if not upgrade_path and has_live_ui:
                            up_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI", "btn_upgrade")
                            if up_btn is None:
                                up_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI", "Upgrade")
                            upgrade_path = str(up_btn.get("path", "") or "") if up_btn is not None else ""
                        if upgrade_path:
                            up_key = (floor, current_node_id, f"enhance_upgrade_{action.target_id}")
                            up_attempts = self._shop_submodal_attempts.get(up_key, 0)
                            if up_attempts >= 3:
                                self.logger.warning(
                                    "Shop",
                                    f"Enhance sub-modal: Upgrade for gift #{action.target_id} hit attempt cap (3); closing enhance modal.",
                                )
                                self._mark_shop_kind_exhausted(floor, current_node_id, "enhance")
                            else:
                                self._shop_submodal_attempts[up_key] = up_attempts + 1
                                self.logger.info(
                                    "Shop",
                                    f"Enhance sub-modal: clicking Upgrade for gift #{action.target_id}.",
                                )
                                self.client.click_button(path=upgrade_path, text="Upgrade")
                                return

            close_path = _extract_str(enhance_modal, "closeButtonPath", "close_button_path")
            if not close_path and has_live_ui:
                close_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI", "Button_close")
                if close_btn is None:
                    close_btn = self._find_live_ui_button(ui_payload, "EgoGiftUpgradePanelUI", "btn_close")
                close_path = str(close_btn.get("path", "") or "") if close_btn is not None else ""
            if not close_path:
                close_path = "EgoGiftUpgradePanelUI/Button_close"
            self.logger.info("Shop", "EgoGiftUpgradePanelUI open; closing via Button_close.")
            self.client.click_button(path=close_path, text="Close")
            return

        heal_modal = sub_modals_dict.get("heal") if isinstance(sub_modals_dict.get("heal"), dict) else {}
        if heal_modal.get("active") is True:
            heal_key = (floor, current_node_id, "heal_confirm")
            heal_attempts = self._shop_submodal_attempts.get(heal_key, 0)
            if heal_attempts >= 3:
                self.logger.warning(
                    "Shop",
                    "Heal sub-modal: hit attempt cap (3); closing/leaving shop cleanly.",
                )
                self._mark_shop_kind_exhausted(floor, current_node_id, "heal", "revive")
                heal_close_path = _extract_str(heal_modal, "closeButtonPath", "close_button_path")
                if heal_close_path:
                    self.client.click_button(path=heal_close_path, text="Close")
                else:
                    self._click_shop_leave(ui_payload, has_live_ui=has_live_ui)
                return
            self._shop_submodal_attempts[heal_key] = heal_attempts + 1

            heal_confirm_path = _extract_str(heal_modal, "confirmButtonPath", "confirm_button_path")
            if not heal_confirm_path and has_live_ui:
                heal_confirm_path = self._resolve_ui_button_path(
                    (
                        "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel",
                        "MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel",
                        "JudgeButton/[Button]ButtonPanel",
                    ),
                    "",
                    ui_payload=ui_payload,
                )
            action = _compute_action()
            if heal_modal.get("personalitySelectActive") is True:
                if has_live_ui and isinstance(buttons, list):
                    portrait_btns = [
                        b
                        for b in buttons
                        if isinstance(b, dict)
                        and b.get("interactable", True) is not False
                        and (
                            "personalitychoice" in str(b.get("path", "") or "").lower()
                            or "personalitybutton" in str(b.get("path", "") or "").lower()
                        )
                    ]
                    if portrait_btns:
                        preferred_sid: int | None = None
                        if action.kind == "revive":
                            if action.target_id:
                                preferred_sid = action.target_id
                            else:
                                for u in party_units:
                                    if bool(u.get("is_dead") or u.get("isDead")) or (
                                        u.get("hp") is not None
                                        and not isinstance(u.get("hp"), bool)
                                        and float(u.get("hp") or 0) <= 0
                                    ):
                                        sid = _extract_int(u, "sinnerId", "sinner_id", "unitId", "unit_id", default=0)
                                        if sid > 0:
                                            preferred_sid = sid
                                            break
                        else:
                            living_hp: list[tuple[float, int]] = []
                            for u in party_units:
                                if bool(u.get("is_dead") or u.get("isDead")):
                                    continue
                                sid = _extract_int(u, "sinnerId", "sinner_id", "unitId", "unit_id", default=0)
                                if sid <= 0:
                                    continue
                                if "hpRatio" in u or "hp_ratio" in u:
                                    ratio = float(u.get("hpRatio", u.get("hp_ratio", 1.0)) or 1.0)
                                else:
                                    max_hp = float(u.get("maxHp", u.get("max_hp", 100.0)) or 100.0)
                                    cur_hp = float(u.get("hp", max_hp) if u.get("hp") is not None else max_hp)
                                    ratio = cur_hp / max_hp if max_hp > 0 else 1.0
                                living_hp.append((ratio, sid))
                            if living_hp:
                                living_hp.sort()
                                preferred_sid = living_hp[0][1]

                        chosen_portrait = portrait_btns[0]
                        if preferred_sid is not None:
                            sid_str = str(preferred_sid)
                            for btn in portrait_btns:
                                btn_sid = _extract_int(btn, "sinnerId", "sinner_id", default=0)
                                bpath = str(btn.get("path", "") or "").lower()
                                btext = str(btn.get("text", "") or "").lower()
                                if btn_sid == preferred_sid or f"({sid_str})" in bpath or f"_{sid_str}" in bpath or btext == sid_str:
                                    chosen_portrait = btn
                                    break
                        self.logger.info("Shop", f"Heal sub-modal: selecting sinner portrait ({preferred_sid}).")
                        self.client.click_button(
                            path=str(chosen_portrait.get("path", "")),
                            text=str(chosen_portrait.get("text", "") or f"Sinner_{preferred_sid or 0}"),
                        )
                if heal_confirm_path:
                    self.logger.info("Shop", "Heal sub-modal: confirming personality selection.")
                    self.client.click_button(path=heal_confirm_path, text="Confirm")
                else:
                    self._click_shop_leave(ui_payload, has_live_ui=has_live_ui)
                return

            if has_live_ui and isinstance(buttons, list):
                want_revive = action.kind == "revive"
                choice_btn: dict[str, Any] | None = None
                fallback_choice: dict[str, Any] | None = None
                for btn in buttons:
                    if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                        continue
                    bpath_low = str(btn.get("path", "") or "").lower()
                    btext_low = str(btn.get("text", "") or "").lower()
                    if "actionchoice" in bpath_low or "heal all" in btext_low or "revive" in btext_low:
                        if fallback_choice is None:
                            fallback_choice = btn
                        if want_revive and "revive" in btext_low:
                            choice_btn = btn
                            break
                        if not want_revive and ("heal all" in btext_low or "heal" in btext_low):
                            choice_btn = btn
                            break
                chosen_choice = choice_btn or fallback_choice
                if chosen_choice is not None:
                    label = str(chosen_choice.get("text", "") or ("Revive" if want_revive else "Heal"))
                    self.logger.info("Shop", f"Heal sub-modal: selecting choice '{label}'.")
                    self.client.click_button(path=str(chosen_choice.get("path", "")), text=label)
                    if heal_confirm_path:
                        self.client.click_button(path=heal_confirm_path, text="Confirm")
                    return

            if heal_confirm_path:
                self.logger.info("Shop", "Heal sub-modal: confirming.")
                self.client.click_button(path=heal_confirm_path, text="Confirm")
            else:
                self._click_shop_leave(ui_payload, has_live_ui=has_live_ui)
            return

        action = _compute_action()
        self.logger.info("Shop", f"{action.kind}: {action.reason}")

        if action.kind == "buy":
            gift_path = ""
            slots = shop_state.get("slots")
            eg_ordinal = 0
            matched_ordinal = -1
            if isinstance(slots, list):
                for slot in slots:
                    if not isinstance(slot, dict):
                        continue
                    slot_type = str(slot.get("type", "") or "").lower()
                    if slot_type and slot_type != "eg":
                        continue
                    sid = _extract_int(slot, "giftId", "gift_id", "id", default=0)
                    if sid == action.target_id:
                        gift_path = _extract_str(slot, "buttonPath", "button_path")
                        matched_ordinal = eg_ordinal
                        break
                    eg_ordinal += 1
            if not gift_path and has_live_ui:
                season5_btns = self._season5_ego_gift_buttons(ui_payload)
                if 0 <= matched_ordinal < len(season5_btns):
                    gift_path = season5_btns[matched_ordinal]
            if not gift_path:
                gift_path = f"MirrorDungeonShopUIController/Slot_{action.target_id}"
            self.client.click_button(path=gift_path, text=str(action.target_id))
            if not has_live_ui:
                confirm_path = self._resolve_ui_button_path(
                    ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                    "MirrorDungeonShopUIController/_btnConfirm",
                    text_hint="Confirm",
                )
                self.client.click_button(path=confirm_path, text="Confirm")
            return

        if action.kind == "refresh_keyword":
            rk_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/Item_RefreshKeyword", "Item_RefreshKeyword", "btn_refresh_keyword"),
                "MirrorDungeonShopUIController/btn_refresh_keyword",
                ui_payload=ui_payload if has_live_ui else None,
            )
            res = self.client.click_button(
                path=rk_path,
                text=action.keyword or team.primary_archetype,
            )
            if not has_live_ui and not (isinstance(res, dict) and res.get("ok") is False):
                shop_usage["keyword"] += 1
            return

        if action.kind == "refresh_normal":
            rn_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/Item_Refresh", "Item_Refresh", "btn_refresh_normal"),
                "MirrorDungeonShopUIController/btn_refresh_normal",
                text_hint="Refresh",
                ui_payload=ui_payload if has_live_ui else None,
            )
            res = self.client.click_button(path=rn_path, text="Refresh")
            if not (isinstance(res, dict) and res.get("ok") is False):
                shop_usage["normal"] += 1
            return

        if action.kind in ("enhance", "fuse_recipe", "fuse_roll", "skill_replace", "sell", "heal", "revive"):
            is_season5_shop = has_live_ui and any(
                isinstance(b, dict) and "MirrorDungeonShopUI_Season5" in str(b.get("path", "") or "")
                for b in buttons  # type: ignore[union-attr]
            )
            if is_season5_shop or (
                has_submodal_bridge
                and action.kind in ("heal", "revive", "enhance", "fuse_recipe", "fuse_roll")
                and self._shop_submodal_attempts.get((floor, current_node_id, action.kind), 0) >= 2
            ):
                if has_submodal_bridge and action.kind in (
                    "heal",
                    "revive",
                    "enhance",
                    "fuse_recipe",
                    "fuse_roll",
                ):
                    opener_candidates: dict[str, tuple[str, ...]] = {
                        "heal": ("MirrorDungeonShopUI_Season5/Item_Heal", "Item_Heal"),
                        "revive": ("MirrorDungeonShopUI_Season5/Item_Heal", "Item_Heal"),
                        "enhance": (
                            "MirrorDungeonShopUI_Season5/Item_EgoGiftUpgrade",
                            "Item_EgoGiftUpgrade",
                            "MirrorDungeonShopUI_Season5/Item_Enhance",
                            "Item_Enhance",
                        ),
                        "fuse_recipe": (
                            "MirrorDungeonShopUI_Season5/Item_EgoGiftComposite",
                            "Item_EgoGiftComposite",
                            "MirrorDungeonShopUI_Season5/Item_Combine",
                            "Item_Combine",
                        ),
                        "fuse_roll": (
                            "MirrorDungeonShopUI_Season5/Item_EgoGiftComposite",
                            "Item_EgoGiftComposite",
                            "MirrorDungeonShopUI_Season5/Item_Combine",
                            "Item_Combine",
                        ),
                    }
                    attempt_key = (floor, current_node_id, action.kind)
                    attempts = self._shop_submodal_attempts.get(attempt_key, 0)
                    opener_path = self._resolve_ui_button_path(
                        opener_candidates[action.kind], "", ui_payload=ui_payload
                    )
                    if opener_path and attempts < 2:
                        self._shop_submodal_attempts[attempt_key] = attempts + 1
                        self.logger.info(
                            "Shop",
                            f"Opening Season 5 sub-modal for '{action.kind}' (attempt {attempts + 1}/2): {opener_path}.",
                        )
                        self.client.click_button(path=opener_path, text=action.kind)
                        if self.poll_interval_sec > 0.0:
                            time.sleep(max(1.2, self.poll_interval_sec * 2.0))
                        return
                    if attempts >= 2:
                        self.logger.warning(
                            "Shop",
                            f"Season 5 sub-modal opener for '{action.kind}' hit attempt cap (2); leaving shop cleanly.",
                        )
                        self._click_shop_leave(ui_payload, has_live_ui=True)
                        return
                required_legacy_cands: dict[str, tuple[str, ...]] = {
                    "revive": (f"Revive_{action.target_id or 0}",),
                    "heal": ("btn_heal",),
                    "enhance": (f"Enhance_{action.target_id}",),
                    "fuse_recipe": (
                        tuple(f"FuseGift_{gid}" for gid in action.ingredient_ids)
                        if action.ingredient_ids
                        else ("FuseGift_",)
                    ),
                    "fuse_roll": (
                        tuple(f"FuseGift_{gid}" for gid in action.ingredient_ids)
                        if action.ingredient_ids
                        else ("FuseGift_",)
                    ),
                    "skill_replace": (f"SkillReplace_{action.target_id or 0}", "SkillReplace"),
                    "sell": (f"Sell_{action.target_id}",),
                }
                cands = required_legacy_cands[action.kind]
                if action.kind in ("fuse_recipe", "fuse_roll") and action.ingredient_ids:
                    has_required_slots = all(
                        bool(self._resolve_ui_button_path((cand,), "", ui_payload=ui_payload))
                        for cand in cands
                    )
                elif action.kind in ("fuse_recipe", "fuse_roll"):
                    has_required_slots = self._find_live_ui_button(ui_payload, "FuseGift_") is not None
                else:
                    has_required_slots = bool(self._resolve_ui_button_path(cands, "", ui_payload=ui_payload))
                if not has_required_slots:
                    self.logger.warning(
                        "Shop",
                        f"Season 5 live sub-modal for '{action.kind}' not wired yet; leaving shop cleanly.",
                    )
                    self._click_shop_leave(ui_payload, has_live_ui=True)
                    return
            elif has_live_ui:
                target_candidates: dict[str, tuple[str, ...]] = {
                    "revive": (f"Revive_{action.target_id or 0}",),
                    "heal": ("MirrorDungeonShopUI_Season5/Item_Heal", "Item_Heal", "btn_heal"),
                    "enhance": (f"Enhance_{action.target_id}",),
                    "fuse_recipe": ("MirrorDungeonShopUI_Season5/Item_EgoGiftComposite", "Item_EgoGiftComposite", "btn_fuse"),
                    "fuse_roll": ("MirrorDungeonShopUI_Season5/Item_EgoGiftComposite", "Item_EgoGiftComposite", "btn_fuse"),
                    "skill_replace": ("MirrorDungeonShopUI_Season5/Item_ChangeFormation", "Item_ChangeFormation", "SkillReplace"),
                    "sell": (f"Sell_{action.target_id}",),
                }
                cands = target_candidates[action.kind]
                found_live = self._resolve_ui_button_path(cands, "", ui_payload=ui_payload)
                if not found_live:
                    self.logger.warning(
                        "Shop",
                        f"Season 5 shop UI for '{action.kind}' is not wired/visible; leaving shop cleanly.",
                    )
                    self._click_shop_leave(ui_payload, has_live_ui=True)
                    return

        if action.kind == "revive":
            self.client.click_button(
                path=f"MirrorDungeonShopUIController/Revive_{action.target_id or 0}",
                text="Revive",
            )
            confirm_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                "MirrorDungeonShopUIController/_btnConfirm",
                text_hint="Confirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
        elif action.kind == "heal":
            heal_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/Item_Heal", "Item_Heal", "btn_heal"),
                "MirrorDungeonShopUIController/btn_heal",
                text_hint="Heal",
                ui_payload=ui_payload if has_live_ui else None,
            )
            self.client.click_button(path=heal_path, text="Heal")
            confirm_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                "MirrorDungeonShopUIController/_btnConfirm",
                text_hint="Confirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
        elif action.kind == "enhance":
            self.client.click_button(
                path=f"MirrorDungeonShopUIController/Enhance_{action.target_id}",
                text=str(action.target_id),
            )
            confirm_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                "MirrorDungeonShopUIController/_btnConfirm",
                text_hint="Confirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
        elif action.kind in ("fuse_recipe", "fuse_roll"):
            for gid in action.ingredient_ids:
                self.client.click_button(path=f"MirrorDungeonShopUIController/FuseGift_{gid}", text=str(gid))
            fuse_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/Item_EgoGiftComposite", "Item_EgoGiftComposite", "btn_fuse"),
                "MirrorDungeonShopUIController/btn_fuse",
                text_hint="Fuse",
                ui_payload=ui_payload if has_live_ui else None,
            )
            self.client.click_button(path=fuse_path, text="Fuse")
            confirm_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                "MirrorDungeonShopUIController/_btnConfirm",
                text_hint="Confirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
        elif action.kind == "skill_replace":
            sr_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/Item_ChangeFormation", "Item_ChangeFormation", "SkillReplace"),
                f"MirrorDungeonShopUIController/SkillReplace_{action.target_id or 0}",
                ui_payload=ui_payload if has_live_ui else None,
            )
            self.client.click_button(
                path=sr_path,
                text="SkillReplace",
            )
            confirm_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                "MirrorDungeonShopUIController/_btnConfirm",
                text_hint="Confirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
        elif action.kind == "sell":
            self.client.click_button(
                path=f"MirrorDungeonShopUIController/Sell_{action.target_id}",
                text=str(action.target_id),
            )
            confirm_path = self._resolve_ui_button_path(
                ("MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "[Button]Confirm"),
                "MirrorDungeonShopUIController/_btnConfirm",
                text_hint="Confirm",
            )
            self.client.click_button(path=confirm_path, text="Confirm")
        else:
            self._click_shop_leave(ui_payload, has_live_ui=has_live_ui)

    def _handle_event(self, mirror: dict[str, Any], floor: int) -> None:
        self._emit_status(f"MD F{floor} · EVENT")
        choice_ev = mirror.get("choiceEvent")
        is_live_choice_ev = isinstance(choice_ev, dict) and choice_ev.get("active") is True
        if is_live_choice_ev:
            event_data = choice_ev
        elif isinstance(mirror.get("event"), dict):
            event_data = mirror["event"]
        else:
            event_data = mirror
        event_id = _extract_int(event_data, "eventId", "event_id", "id", default=0)
        options = event_data.get("options") or event_data.get("choices") or []
        personalities = event_data.get("personalities") or []
        confirm_path = _extract_str(event_data, "confirmButtonPath", "confirm_button_path")
        confirm_text = _extract_str(event_data, "confirmButtonText", "confirm_button_text")
        confirm_kind = _extract_str(event_data, "confirmButtonKind", "confirm_button_kind").lower()
        confirm_interactable = event_data.get("confirmButtonInteractable")
        is_result_phase = event_data.get("isResultPhase") is True
        is_personality_active = event_data.get("isPersonalitySelectionActive")

        # 1. Interactable result / advance confirm button (never blind-click unready "Commence").
        if (
            confirm_path
            and confirm_interactable is True
            and (
                confirm_kind == "result"
                or confirm_text.strip().lower()
                in {"continue", "proceed", "leave", "to battle", "to battle!", "confirm", "next", "quit"}
            )
        ):
            label = confirm_text or "Continue"
            self.logger.info("Event", f"Event #{event_id}: clicking result confirm button ({label}).")
            self.client.click_button(path=confirm_path, text=label)
            return

        # 2. Action choice options
        if isinstance(options, list) and options:
            sin_scores = _extract_sin_scores(mirror)
            opt_idx = choose_event_option(
                event_id,
                options,
                sin_scores,
                self.db,
                self.cfg.mirror.avoid_white_gossypium,
            )
            chosen_opt = (
                options[opt_idx]
                if 0 <= opt_idx < len(options) and isinstance(options[opt_idx], dict)
                else {}
            )
            opt_path = _extract_str(chosen_opt, "buttonPath", "button_path") or f"ChoiceEventController/Option_{opt_idx}"
            self.logger.info("Event", f"Event #{event_id}: choosing option {opt_idx}.")
            self.client.click_button(path=opt_path, text=f"Option_{opt_idx}")
            proceed_path = (
                confirm_path
                if (confirm_path and confirm_interactable is not False)
                else self._resolve_ui_button_path(
                    ("ChoiceEventController/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "_btnProceed"),
                    "ChoiceEventController/_btnProceed",
                    text_hint="Proceed",
                )
            )
            self.client.click_button(path=proceed_path, text="Proceed")
            return

        # 3. Personality selection (only when actually active, never during post-Commence result narration).
        if (
            isinstance(personalities, list)
            and personalities
            and is_personality_active is not False
            and not is_result_phase
            and confirm_kind != "result"
        ):
            if (
                any(isinstance(p, dict) and bool(p.get("isSelected", False)) for p in personalities)
                and confirm_interactable is True
                and confirm_path
            ):
                label = confirm_text or "Commence"
                self.logger.info("Event", f"Event #{event_id} COIN_EVENT: sinner already selected; clicking {label}.")
                self.client.click_button(path=confirm_path, text=label)
                return

            selectable = [
                p
                for p in personalities
                if isinstance(p, dict) and not bool(p.get("cantSelect", False))
            ]
            pool = selectable or [p for p in personalities if isinstance(p, dict)]
            if pool:
                best_p = max(
                    pool,
                    key=lambda p: (
                        float(p.get("successRate", 0.0) or 0.0),
                        -int(p.get("index", 0) or 0),
                    ),
                )
                p_idx = _extract_int(best_p, "index", default=0)
                sinner_id = _extract_int(best_p, "sinnerId", "sinner_id", default=0)
                p_path = _extract_str(best_p, "buttonPath", "button_path") or f"ChoiceEventController/Personality_{p_idx}"
                px = _extract_int(best_p, "centerX", "center_x", default=0)
                py = _extract_int(best_p, "centerY", "center_y", default=0)
                self.logger.info(
                    "Event",
                    f"Event #{event_id} COIN_EVENT: choosing sinnerId={sinner_id} (idx={p_idx}, rate={best_p.get('successRate')}).",
                )
                self._click_button_with_coords(
                    p_path,
                    f"Sinner_{sinner_id}" if sinner_id > 0 else f"Personality_{p_idx}",
                    target_x=px if px > 0 or py > 0 else None,
                    target_y=py if px > 0 or py > 0 else None,
                )
                proceed_path = confirm_path or self._resolve_ui_button_path(
                    ("ChoiceEventController/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "_btnProceed"),
                    "ChoiceEventController/_btnProceed",
                    text_hint="Commence",
                )
                self.client.click_button(path=proceed_path, text="Commence")
                return

        # 4. Narration / consequence wait (Step 1, Step 3, Step 5 post-Commence narration).
        if is_live_choice_ev and hasattr(self.client, "advance_choice_event"):
            self.logger.info("Event", f"Event #{event_id}: advancing narration/result via advance_choice_event.")
            self.client.advance_choice_event()
            return

        proceed_path = self._resolve_ui_button_path(
            ("ChoiceEventController/JudgeButton/[Button]ButtonPanel", "JudgeButton/[Button]ButtonPanel", "_btnProceed"),
            "ChoiceEventController/_btnProceed",
            text_hint="Proceed",
        )
        self.client.click_button(path=proceed_path, text="Proceed")

    def _handle_battle(self, team: TeamProfile, floor: int, *, is_boss: bool = False) -> str | None:
        """Handle one combat poll tick. Returns 'stopped'/'defeat' or None."""
        self._emit_status(f"MD F{floor} · COMBAT")
        if self.cfg.mirror.use_shared_battle_config:
            b = self.cfg.battle
            policy = CombatPolicy(
                strategy=b.strategy,
                combat_auto_mode=b.combat_auto_mode,
                clash_guard=b.clash_guard,
                ego_policy=b.ego_policy,
                round1_defense_for_solo=b.round1_defense_for_solo,
                handle_abnormality_events=b.handle_abnormality_events,
                avoid_white_gossypium=b.avoid_white_gossypium,
                auto_confirm_result=b.auto_confirm_result,
            )
        else:
            policy = CombatPolicy(
                strategy="smart",
                combat_auto_mode=team.combat_auto_mode or self.cfg.mirror.combat_auto_mode,
                clash_guard=self.cfg.mirror.clash_guard,
                ego_policy=self.cfg.mirror.ego_policy,
                round1_defense_for_solo=team.round1_defense_for_solo,
                handle_abnormality_events=True,
                avoid_white_gossypium=self.cfg.mirror.avoid_white_gossypium,
                auto_confirm_result=True,
            )

        outcome = execute_battle_tick(
            self.client,
            self.db,
            self.logger,
            policy,
            is_boss=is_boss,
            on_status=self._emit_status,
            pause_check=self.pause_check,
            wait_if_paused=self._wait_if_paused,
            resolve_button_path=self._resolve_ui_button_path,
        )
        if outcome in ("stopped", "defeat"):
            return outcome
        return None

    def _run_single_dungeon(self, team: TeamProfile, run_idx: int) -> str:
        run_entered = False
        last_fingerprint: Any = None
        stall_count = 0
        wait_stall_count = 0
        defensive_proc_counts: dict[int, int] = {}
        self._fatal_error_detected = False
        self._last_async_transition_ts = 0.0
        self._last_proc_confirm = None
        self._shop_refresh_usage.clear()
        self._shop_submodal_attempts.clear()
        self._start_buffs_selected_for_run = False
        self._formation_start_clicks = 0
        self._last_formation_start_ts = 0.0
        self._formation_clear_counts.clear()
        self._formation_stall_state.clear()
        active_transition_episode: str | None = None
        last_proc_stall_key: Any = None
        proc_stall_count = 0

        for _step in range(self.max_steps):
            if self._is_stopped():
                return "stopped"
            if self._wait_if_paused():
                return "stopped"

            try:
                self.client.assert_actk_safe()
                mirror = self.client.get_mirror_state()
            except BridgeBusyError:
                self._emit_status("TRANSITION · CONNECTING")
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue

            ui_payload: dict[str, Any] | None = None
            if hasattr(self.client, "get_ui"):
                try:
                    raw_ui = self.client.get_ui()
                    if isinstance(raw_ui, dict):
                        ui_payload = raw_ui
                except BridgeBusyError:
                    self._emit_status("TRANSITION · CONNECTING")
                    if self.poll_interval_sec > 0.0:
                        time.sleep(self.poll_interval_sec)
                    continue
                except BridgeError:
                    ui_payload = None

            t_info = classify_transition(ui_payload)
            scene_low = str(
                (ui_payload.get("scene") if isinstance(ui_payload, dict) else None)
                or mirror.get("scene")
                or ""
            ).strip().lower()
            has_err_popup = isinstance(ui_payload, dict) and (
                _detect_network_error_popup(ui_payload) or _detect_fatal_error_popup(ui_payload)
            )
            if not t_info.active and "loading" in scene_low and not has_err_popup:
                t_info = TransitionInfo(active=True, status="loading", reasons=("loading_scene",))
            if t_info.active:
                self._emit_status(f"TRANSITION · {t_info.status.upper()}")
                if active_transition_episode != t_info.status:
                    active_transition_episode = t_info.status
                    reasons_txt = ", ".join(t_info.reasons) if t_info.reasons else t_info.status
                    self.logger.info("MD", f"Transition in progress ({t_info.status}: {reasons_txt}); waiting.")
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            active_transition_episode = None

            floor = _extract_int(mirror, "currentFloor", "floor", "floorNumber", "floor_number", default=1)
            cost = _extract_int(mirror, "cost", "_Cost", "currency", default=0)
            phase = _extract_str(mirror, "phase", "state", "screen", default="").upper()
            active_panel = _extract_str(mirror, "activePanel", "active_panel", "panel", default="")
            dungeon_id = _extract_int(mirror, "dungeonId", "dungeon_id", default=1)
            is_running = mirror.get("isRunning", mirror.get("is_running"))
            if dungeon_id == -1:
                is_running = False
            is_cleared = bool(mirror.get("isCleared", mirror.get("is_cleared", False)))
            is_defeated = bool(mirror.get("isDefeated", mirror.get("is_defeated", False)))
            remain_events = _extract_remain_events(mirror)
            if not remain_events:
                ego_sel = mirror.get("egoGiftSelect")
                br_popup = mirror.get("battleRewardPopup")
                theme_sel = mirror.get("themeSelection")
                if isinstance(ego_sel, dict) and ego_sel.get("active"):
                    remain_events = [5 if ego_sel.get("isMountingTrial") else 4]
                elif isinstance(br_popup, dict) and br_popup.get("active"):
                    remain_events = [6]
                elif (
                    isinstance(theme_sel, dict)
                    and theme_sel.get("active")
                    and theme_sel.get("panelActive") is not False
                    and (dungeon_id != -1 or theme_sel.get("panelActive") is True)
                ):
                    remain_events = [3]

            current_node_id = _extract_int(mirror, "currentNodeId", "current_node_id", "currentNode", default=-1)

            # 1. Defeat
            if is_defeated or phase == "DEFEAT":
                self.logger.warning("MD", f"Run #{run_idx + 1} defeated on Floor {floor}; exiting.")
                self.client.click_button(path="MirrorDungeonDefeatPopup/_btnConfirm", text="Confirm")
                return "completed"

            # 1b. Live MirrorDungeonRewardPopup (Season4/Season7)
            reward_popup = mirror.get("rewardPopup")
            if isinstance(reward_popup, dict) and reward_popup.get("active") is True:
                self.logger.info("MD", f"Run #{run_idx + 1} rewardPopup active; evaluating exit reward policy.")
                return self._handle_reward_popup(mirror, ui_payload=ui_payload)

            # 2. Clear / Exit
            if is_cleared or phase in ("CLEAR", "EXIT", "MIRROR_CLEAR") or active_panel == "MirrorDungeonClearUI":
                self._emit_status("MD COMPLETE")
                if self.cfg.mirror.save_without_claiming:
                    self.client.click_button(path="MirrorDungeonClearUI/_btnSaveExit", text="SaveWithoutClaiming")
                elif self.cfg.mirror.claim_rewards_after_run:
                    self.client.click_button(path="MirrorDungeonClearUI/_btnClaim", text="Claim")
                    self.client.click_button(path="MirrorDungeonClearUI/_btnConfirm", text="Confirm")
                else:
                    self.client.click_button(path="MirrorDungeonClearUI/_btnExit", text="Exit")
                self.logger.info("MD", f"Run #{run_idx + 1} cleared cleanly.")
                return "completed"

            # 3. Entrance / Lobby (also catch suspended runs when live UI is still on MainUIScene/LoginScene)
            has_fresh_entry_ui = self._has_fresh_entry_ui(ui_payload, mirror)
            at_main_ui_entrance = (
                not has_fresh_entry_ui
                and (
                    is_running is False
                    or phase in ("ENTRANCE", "LOBBY", "IDLE")
                    or active_panel == "MirrorDungeonEntranceScrollUIPanel"
                )
            )
            if not at_main_ui_entrance and not has_fresh_entry_ui and not run_entered and isinstance(ui_payload, dict):
                probe_scene = str(ui_payload.get("scene", "") or "").strip().lower()
                if "login" in probe_scene:
                    at_main_ui_entrance = True
                elif "mainui" in probe_scene:
                    probe_match = resolve_ui_graph(
                        ui_payload, mirror, graph=self._get_navigator().graph
                    )
                    if probe_match.node == "MD_RewardPopup":
                        return self._handle_reward_popup(mirror, ui_payload=ui_payload)
                    if probe_match.node not in (
                        "MD_StartBuff",
                        "MD_StartGift",
                        "MD_Observation",
                        "MD_Formation",
                        "MD_EntryPopup",
                        "MD_RestBuffPurchasePopup",
                        "MD_EgoGiftInfoPopup",
                    ) and not self._is_formation_confirm_popup(ui_payload):
                        at_main_ui_entrance = True

            if at_main_ui_entrance:
                if run_entered and is_running is False and not remain_events:
                    if self._has_end_of_run_ui(ui_payload):
                        if self._is_reward_popup_ui(ui_payload):
                            return self._handle_reward_popup(mirror, ui_payload=ui_payload)
                        if self._handle_ui_overlays(ui_payload=ui_payload, mirror=mirror, team=team):
                            if self._fatal_error_detected:
                                return "stopped"
                            if self.poll_interval_sec > 0.0:
                                time.sleep(self.poll_interval_sec)
                            continue
                        text_ok_btn = self._find_live_ui_button(ui_payload, "textokpopup", "[button]ok")
                        if text_ok_btn is not None:
                            self.logger.info("MD", "End-of-run TextOkPopup detected; clicking Confirm.")
                            self.client.click_button(path=str(text_ok_btn.get("path", "")), text="Confirm")
                            if self.poll_interval_sec > 0.0:
                                time.sleep(self.poll_interval_sec)
                            continue
                    self._emit_status("MD COMPLETE")
                    return "completed"
                if run_entered and self._handle_ui_overlays(ui_payload=ui_payload):
                    if self._fatal_error_detected:
                        return "stopped"
                    if self.poll_interval_sec > 0.0:
                        time.sleep(self.poll_interval_sec)
                    continue
                if not run_entered:
                    try:
                        nav_state = self._ensure_at_entrance(mirror, ui_payload=ui_payload)
                    except BridgeBusyError:
                        nav_state = "wait"
                    if nav_state == "stopped":
                        return "stopped"
                    if nav_state == "completed":
                        return "completed"
                    if nav_state != "ready":
                        if self.poll_interval_sec > 0.0:
                            time.sleep(self.poll_interval_sec)
                        continue
                self._emit_status("MD ENTRANCE")
                diff = self.cfg.mirror.difficulty.strip().lower()
                diff_btn = "btn_hard" if diff == "hard" else "btn_normal"
                self.client.click_button(
                    path=f"MirrorDungeonEntranceScrollUIPanel/{diff_btn}",
                    text=diff.capitalize(),
                )
                bonus_mode = self.cfg.mirror.weekly_bonus_mode.strip().lower()
                self.client.click_button(
                    path=f"MirrorDungeonEntranceScrollUIPanel/WeeklyBonus_{bonus_mode}",
                    text=bonus_mode,
                )
                enter_path = self._resolve_ui_button_path(
                    ("MirrorDungeonEntranceScrollUIPanel/button_enter", "button_enter"),
                    "MirrorDungeonEntranceScrollUIPanel/button_enter",
                    ui_payload=ui_payload,
                )
                self.client.click_button(
                    path=enter_path,
                    text="Enter",
                )
                run_entered = True
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue

            run_entered = True

            # 3b. Handle transient UI overlays (NetworkErrorPopup, FatalErrorPopup, EgoGiftInfoPopup, ReEntry, StageInfo, DungeonFormation, Victory/Claim chain)
            # and fresh-start entry panels on MainUIScene (EntryPopup, AnimationSkip, Formation, StartBuff, RestBuffPurchaseModalUI, StartGift).
            if self._handle_ui_overlays(ui_payload=ui_payload, mirror=mirror, team=team):
                if self._fatal_error_detected:
                    return "stopped"
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            if not (remain_events and remain_events[0] in (2, 8)) or self._has_live_mainui_entry_panel(ui_payload):
                if self._handle_fresh_entry_panels(team, ui_payload=ui_payload):
                    if remain_events:
                        proc_stall_key = (
                            floor,
                            current_node_id,
                            tuple(remain_events),
                            self._popup_summary(ui_payload),
                        )
                        if proc_stall_key == last_proc_stall_key:
                            proc_stall_count += 1
                            if proc_stall_count >= self.stall_limit:
                                self.logger.warning(
                                    "MD",
                                    f"Entry/process state {proc_stall_key} stalled for {proc_stall_count} polls; exiting cleanly.",
                                )
                                return "completed"
                        else:
                            proc_stall_count = 0
                            last_proc_stall_key = proc_stall_key
                    if self.poll_interval_sec > 0.0:
                        time.sleep(self.poll_interval_sec)
                    continue

            # 4. Pending MIRROR_DUNGEON_PROCESS_TYPES
            if remain_events:
                proc = remain_events[0]
                if proc in (7, 11):
                    defensive_proc_counts[proc] = defensive_proc_counts.get(proc, 0) + 1
                    if defensive_proc_counts[proc] > _MAX_DEFENSIVE_PROC_ATTEMPTS:
                        self.logger.warning(
                            "MD",
                            f"Defensive process {proc} ({MIRROR_DUNGEON_PROCESS_TYPES[proc]}) repeated "
                            f"{_MAX_DEFENSIVE_PROC_ATTEMPTS} times; exiting cleanly to prevent loop.",
                        )
                        return "completed"
                else:
                    defensive_proc_counts.clear()

                proc_key = (floor, current_node_id, proc, tuple(remain_events))
                in_confirm_cooldown = proc in (3, 4, 5, 6, 13) and self._in_proc_confirm_cooldown(proc_key)
                outcome = self._handle_process_event(
                    proc,
                    mirror,
                    team,
                    floor,
                    ui_payload=ui_payload,
                    remain_events=remain_events,
                )
                if outcome == "completed":
                    return "completed"
                if outcome == "wait":
                    if in_confirm_cooldown:
                        if self.poll_interval_sec > 0.0:
                            time.sleep(self.poll_interval_sec)
                        continue
                    wait_stall_count += 1
                    if wait_stall_count >= self.stall_limit:
                        self.logger.warning(
                            "MD",
                            f"Waited {wait_stall_count} polls for process {proc} popup to open; exiting cleanly.",
                        )
                        return "completed"
                    if self.poll_interval_sec > 0.0:
                        time.sleep(self.poll_interval_sec)
                    continue
                wait_stall_count = 0
                proc_stall_key = (
                    floor,
                    current_node_id,
                    tuple(remain_events),
                    self._popup_summary(ui_payload),
                )
                if proc_stall_key == last_proc_stall_key:
                    proc_stall_count += 1
                    if proc_stall_count >= self.stall_limit:
                        self.logger.warning(
                            "MD",
                            f"Process state {proc_stall_key} stalled for {proc_stall_count} polls; exiting cleanly.",
                        )
                        return "completed"
                else:
                    proc_stall_count = 0
                    last_proc_stall_key = proc_stall_key
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue

            wait_stall_count = 0
            proc_stall_count = 0
            last_proc_stall_key = None

            # 5. Floor-3 Early Exit check outside theme selection
            boss_cleared = bool(mirror.get("bossCleared", mirror.get("boss_cleared", False)))
            if self.cfg.mirror.floor_3_exit and (floor >= 4 or (floor == 3 and boss_cleared)):
                self.logger.info("MD", "Floor-3 early exit active; exiting after Floor 3 boss.")
                self._emit_status("MD F3 · EARLY EXIT")
                self.client.click_button(path="MirrorDungeonClearUI/_btnExit", text="Exit")
                return "completed"

            choice_ev = mirror.get("choiceEvent")
            choice_ev_active = isinstance(choice_ev, dict) and choice_ev.get("active") is True
            raw_shop = mirror.get("shop")
            shop_active = isinstance(raw_shop, dict) and raw_shop.get("active", True) is True

            # 6. Stall Watchdog for non-process UI states
            if shop_active:
                shop_refresh_count = _extract_int(raw_shop, "refreshCount", "refresh_count", default=0)
                owned_gift_count = len(_extract_owned_gift_ids(mirror))
                open_popups_fp: tuple[str, ...] = ()
                if isinstance(ui_payload, dict):
                    raw_panels = ui_payload.get("activePanels")
                    if isinstance(raw_panels, list):
                        open_popups_fp = tuple(
                            str(p.get("typeName", "") or "")
                            for p in raw_panels
                            if isinstance(p, dict) and p.get("kind") == "UIPopup"
                        )
                    if not open_popups_fp and isinstance(ui_payload.get("buttons"), list):
                        popup_tags: set[str] = set()
                        for btn in ui_payload["buttons"]:
                            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                                continue
                            bp = str(btn.get("path", "") or "")
                            for tag in (
                                "MirrorDungeonKeywordRefreshPopup",
                                "EgoGiftPurchasePopup",
                                "TextOkPopup",
                                "EgoGiftCombinePanelUIForMirror4",
                                "EgoGiftUpgradePanelUI",
                            ):
                                if tag in bp:
                                    popup_tags.add(tag)
                        open_popups_fp = tuple(sorted(popup_tags))
                submodal_fp: Any = ()
                raw_sm = raw_shop.get("subModals")
                if isinstance(raw_sm, dict):
                    fm = raw_sm.get("fusion") if isinstance(raw_sm.get("fusion"), dict) else {}
                    em = raw_sm.get("enhance") if isinstance(raw_sm.get("enhance"), dict) else {}
                    hm = raw_sm.get("heal") if isinstance(raw_sm.get("heal"), dict) else {}
                    f_selected = tuple(
                        sorted(
                            _extract_int(s, "giftId", "gift_id", "id", default=0)
                            for s in (fm.get("ownedSlots") or [])
                            if isinstance(s, dict) and s.get("isSelected") is True
                        )
                    )
                    submodal_fp = (
                        bool(fm.get("active")),
                        bool(fm.get("confirmActive")),
                        bool(fm.get("keywordSelectActive")),
                        _extract_str(fm, "selectedKeyword", "selected_keyword"),
                        f_selected,
                        bool(em.get("active")),
                        bool(em.get("confirmActive")),
                        _extract_int(em, "selectedGiftId", "selected_gift_id", default=0),
                        bool(hm.get("active")),
                        bool(hm.get("personalitySelectActive")),
                    )
                fingerprint: Any = (
                    floor,
                    phase,
                    active_panel,
                    current_node_id,
                    tuple(remain_events),
                    cost,
                    shop_refresh_count,
                    owned_gift_count,
                    open_popups_fp,
                    submodal_fp,
                )
            else:
                fingerprint = (floor, phase, active_panel, current_node_id, tuple(remain_events))

            is_battle_playback = (
                phase in ("BATTLE", "COMBAT")
                or bool(mirror.get("inBattle", mirror.get("in_battle", False)))
                or "battle" in scene_low
            )
            if not is_battle_playback:
                if fingerprint == last_fingerprint:
                    stall_count += 1
                    if stall_count >= self.stall_limit:
                        self.logger.warning("MD", f"State stalled on {fingerprint} for {stall_count} polls; exiting.")
                        return "completed"
                else:
                    stall_count = 0
                    last_fingerprint = fingerprint
            else:
                stall_count = 0
                last_fingerprint = None

            # 7. Combat
            if is_battle_playback:
                cur_encounter = _extract_str(mirror, "currentEncounter", "current_encounter", default="").upper()
                is_boss = cur_encounter == "BOSS"
                try:
                    battle_res = self._handle_battle(team, floor, is_boss=is_boss)
                except BridgeBusyError:
                    battle_res = None
                if battle_res == "stopped":
                    return "stopped"
                if battle_res == "defeat":
                    return "completed"

            # 8. Choice Event
            elif phase in ("EVENT", "CHOICE_EVENT", "ABNORMALITY_CHOICE") or choice_ev_active or isinstance(mirror.get("event"), dict):
                self._handle_event(mirror, floor)

            # 9. Shop / Rest Stop
            elif phase in ("SHOP", "MIRROR_SHOP", "REST_STOP") or shop_active:
                self._handle_shop(mirror, team, floor, cost, ui_payload=ui_payload)

            # 10. DAG Floor Map
            else:
                self._emit_status(f"MD F{floor} · MAP")
                raw_nodes = mirror.get("nodes") or mirror.get("mapNodes") or []
                if not raw_nodes and isinstance(mirror.get("map"), dict):
                    raw_nodes = mirror["map"].get("nodes") or []
                if not raw_nodes and isinstance(mirror.get("dungeonMap"), dict):
                    raw_nodes = mirror["dungeonMap"].get("nodes") or []
                nodes, btn_paths, node_coords = _parse_map_nodes(raw_nodes, floor)
                node_interactable = _parse_map_node_interactability(raw_nodes)
                if nodes and current_node_id >= 0:
                    party_units = _extract_party_units(mirror)
                    avg_hp, any_dead = _party_health_summary(party_units)
                    decision = choose_next_node(
                        current_node_id,
                        nodes,
                        self.cfg.mirror.encounter_weights,
                        avg_hp,
                        any_dead,
                        cost,
                        heal_hp_threshold=self.cfg.mirror.shop.heal_hp_threshold,
                    )
                    if decision is not None:
                        target_node_id = decision.next_node_id
                        target_reason = decision.reason
                        next_inter = node_interactable.get(decision.next_node_id)
                        cur_inter = node_interactable.get(current_node_id)
                        live_node_btns = _extract_live_map_node_buttons(ui_payload)
                        next_locked = next_inter is False or (
                            next_inter is None
                            and bool(live_node_btns)
                            and not _node_matches_live_buttons(
                                decision.next_node_id, btn_paths, node_coords, live_node_btns
                            )
                        )
                        cur_open = cur_inter is True or (
                            cur_inter is None
                            and bool(live_node_btns)
                            and _node_matches_live_buttons(
                                current_node_id, btn_paths, node_coords, live_node_btns
                            )
                        )
                        if next_locked and cur_open:
                            target_node_id = current_node_id
                            target_reason = (
                                f"Current node #{current_node_id} is still uncleared/interactable; re-entering."
                            )
                        self.logger.info("MD", target_reason)
                        bpath = btn_paths.get(
                            target_node_id,
                            f"MirrorDungeonManager/Node_{target_node_id}/btn_node",
                        )
                        coords = node_coords.get(target_node_id)
                        self._click_button_with_coords(
                            bpath,
                            f"Node_{target_node_id}",
                            target_x=coords[0] if coords else None,
                            target_y=coords[1] if coords else None,
                        )

            if self.poll_interval_sec > 0.0:
                time.sleep(self.poll_interval_sec)

        self.logger.warning("MD", f"Reached max_steps={self.max_steps}; ending run cleanly.")
        return "completed"

    def run(self) -> int:
        """Execute configured Mirror Dungeon runs; return 0 on clean exit, 1 on error/ACTk abort."""
        teams = self._enabled_teams()
        target_runs: int | None = None if self.cfg.mirror.infinite_runs else max(1, self.cfg.mirror.run_count)

        try:
            self.client.assert_actk_safe()
            self.client.set_speed(self.cfg.bridge.time_scale)

            run_idx = 0
            while target_runs is None or run_idx < target_runs:
                if self._is_stopped():
                    self._emit_status("STOPPED")
                    return 0

                team = teams[run_idx % len(teams)]
                self.logger.info(
                    "MD",
                    f"Starting Mirror Dungeon run {run_idx + 1}"
                    + (f"/{target_runs}" if target_runs is not None else "")
                    + f" with {team.name} (formation_id={team.formation_id}, archetype={team.primary_archetype}).",
                )

                outcome = self._run_single_dungeon(team, run_idx)
                if outcome == "stopped":
                    self._emit_status("STOPPED")
                    return 0

                if self.cfg.mirror.auto_claim_achievements:
                    ach_res = MirrorAchievementClaimer(
                        self.client,
                        self.logger,
                        poll_interval_sec=self.poll_interval_sec,
                    ).run(stop_check=self.stop_check)
                    if not ach_res.get("ok", False):
                        return 1

                run_idx += 1

            self._emit_status("MD COMPLETE")
            return 0
        except (SpeedHackTrippedError, BridgeError) as exc:
            self.logger.error("Bridge", f"Mirror Dungeon aborted due to bridge/ACTk error: {exc}")
            self._emit_status("BRIDGE ERROR")
            return 1
        finally:
            try:
                self.client.reset_speed()
            except BridgeError:
                pass

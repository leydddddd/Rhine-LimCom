"""Live `/ui` and `/mirror/state` resolution onto the NavigationGraph."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import time
from typing import Any

from limbud_assist.bridge.client import BridgeBusyError
from limbud_assist.nav.graph import ACTIVE_RUN_BARRIER_NODES, NavEdge, NavigationGraph

_POPUP_TYPE_TO_NODE: dict[str, str] = {
    "ASK_SETTINGS": "AskSettingsPopup",
    "SETTINGS": "SettingsPopup",
    "MAILBOX": "MailboxPopup",
    "BATTLEPASS": "BattlePassPopup",
    "BATTLE_PASS": "BattlePassPopup",
    "ACHIEVEMENT": "MirrorAchievementPopup",
    "MIRROR_ACHIEVEMENT": "MirrorAchievementPopup",
    "MIRRORDUNGEON_ACHIEVEMENT": "MirrorAchievementPopup",
    "MIRRORDUNGEONACHIEVEMENTUIPOPUP": "MirrorAchievementPopup",
    "PURCHASE_ENKEPHALIN": "EnkephalinModulePopup",
    "PURCHASE_ENKEPHALIN_MODULE": "EnkephalinModulePopup",
    "ENKEPHALIN_MODULE": "EnkephalinModulePopup",
    "BONUSUNITDESCPOPUP": "MD_BonusUnitPopup",
    "NOTICE": "NoticePopup",
    "ATTENDANCE_REWARDS": "AttendancePopup",
    "DAILY_LOGIN_EVENT": "AttendancePopup",
    "ATTENDANCE": "AttendancePopup",
    "TEXT_OK": "ConfirmPopup",
    "TEXTOKPOPUP": "ConfirmPopup",
    "TEXTOKPOPUP VARIANT": "ConfirmPopup",
    "TEXTOKPOPUP_CANVAS VARIANT": "ConfirmPopup",
    "ALARM_POPUP": "ConfirmPopup",
    "CONFIRM": "ConfirmPopup",
    "EGO_GIFT_INFO": "MD_EgoGiftInfoPopup",
    "EGOGIFTINFOPOPUP": "MD_EgoGiftInfoPopup",
    "MIRRORDUNGEONREWARDPOPUP_SEASON4": "MD_RewardPopup",
    "MIRRORDUNGEONREWARDPOPUP_SEASON7_MD7": "MD_RewardPopup",
    "MIRROR_DUNGEON_REWARD": "MD_RewardPopup",
    "ELEMENTLISTUIPOPUP": "MD_RewardItemListPopup",
    "ELEMENTLISTPOPUP": "MD_RewardItemListPopup",
    "ELEMENTLISTPOPUP VARIANT": "MD_RewardItemListPopup",
    "ELEMENT_LIST": "MD_RewardItemListPopup",
    "BATTLEPASSLEVELEXPPOPUP": "MD_BattlePassExpPopup",
    "BATTLEPASSLEVELEXPPOPUP VARIANT": "MD_BattlePassExpPopup",
    "BATTLE_PASS_LEVEL_EXP": "MD_BattlePassExpPopup",
    "RESTBUFFPURCHASEMODALUI": "MD_RestBuffPurchasePopup",
    "MIRRORDUNGEONEXITPOPUP": "MD_ExitPopup",
    "STORY_DUNGEON_EXIT": "MD_ExitPopup",
}

_PANEL_TYPE_TO_NODE: dict[str, str] = {
    "MIRRORDUNGEONENTRANCE": "MirrorDungeonEntrance",
    "MIRRORDUNGEONENTRANCESCROLLUIPANEL": "MirrorDungeonEntrance",
    "MIRROR_DUNGEON_ENTRANCE": "MirrorDungeonEntrance",
    "MIRROR_DUNGEON": "MirrorDungeonEntrance",
    "STAGECHAPTERSELECTIONSCREEN": "Drive",
    "STAGE_CHAPTER_SELECTION_SCREEN": "Drive",
    "STAGE_CHAPTER_SELECTION": "Drive",
    "CHAPTERSELECTIONUIPANEL": "Drive",
    "DRIVE": "Drive",
    "REWARD_DUNGEON": "Luxcavation",
    "REWARDDUNGEONUIPANEL": "Luxcavation",
    "EXP_DUNGEON": "LuxcavationExp",
    "LUXCAVATION_EXP": "LuxcavationExp",
    "THREAD_DUNGEON": "LuxcavationThread",
    "LUXCAVATION_THREAD": "LuxcavationThread",
    "RAILWAY_DUNGEON": "RefractionRailway",
    "REFRACTION_RAILWAY": "RefractionRailway",
    "RAILWAYDUNGEONENTRANCEUIPANEL_MULTIPLELINE": "RefractionRailway",
    "EVENT_CULTIVATION_MAIN": "EventHub",
    "CULTIVATION_MAINEVENT": "EventHub",
    "FORMATION": "Sinners",
    "FORMATIONUIPANEL": "Sinners",
    "SINNER_LIST": "Sinners",
    "PERSONALITY": "Sinners",
    "STORY": "Theater",
    "GACHA": "Gacha",
    "STORE": "Store",
    "MAINLOBBYUIPANEL": "Lobby",
    "LOBBY": "Lobby",
    "MAIN": "Lobby",
    "WINDOW": "Lobby",
}

_PHASE_TYPE_TO_NODE: dict[str, str] = {
    "LOBBY": "Lobby",
    "STAGE": "Drive",
    "PERSONALITY": "Sinners",
    "STORY": "Theater",
    "GACHA": "Gacha",
    "STORE": "Store",
    "BATTLE": "Combat",
}

_PROCESS_TYPE_TO_NODE: dict[str, str] = {
    "SELECTSTARTEGOGIFTASCATEGORY": "MD_StartGift",
    "SELECTSTARTCHARACTER": "MD_Formation",
    "SELECTTHEMEOFFLOOR": "MD_ThemeSelect",
    "CHECKSTAGEREWARD_EGOGIFT": "MD_EgoGiftSelect",
    "CHECKSTAGEREWARD_EGOGIFTBYSTARTBUFF": "MD_EgoGiftSelect",
    "CHECKSTAGEREWARD_EGOGIFTWITHENEMYBUFF": "MD_MountingTrial",
    "CHECKSTAGEREWARD_BATTLEREWARD": "MD_BattleReward",
    "SELECTSTARTBONUS": "MD_StartBuff",
    "SELECTOBSERVATION_EGOGIFT": "MD_Observation",
    "SELECTCONSTRAINT": "MD_Constraint",
}

_IGNORED_ENUM_VALUES: frozenset[str] = frozenset({"", "NONE", "NULL", "0"})
_IGNORED_PANEL_NAMES: frozenset[str] = frozenset({"FADEEFFECT", "FADEEFFECTUIPANEL", "UNITASKFADEEFFECTUIPANEL"})
_IGNORED_POPUP_NAMES: frozenset[str] = frozenset({"ELEMENTTOOLTIP", "SIDE_NOTICE"})

_MD_START_BUFF_TOKENS: frozenset[str] = frozenset(
    {"MIRROR_DUNGEON_START_BUFF", "MIRRORDUNGEONSTARTBUFFCARDUIPANEL"}
)
_MD_START_GIFT_TOKENS: frozenset[str] = frozenset(
    {"SELECT_EGO_GIFT_AS_CATEGORY", "SELECTEGOGIFTCATEGORYSETUIPANEL"}
)
_MD_OBSERVATION_TOKENS: frozenset[str] = frozenset(
    {"OBSERVATION_EGOGIFT", "OBSERVATIONEGOGIFTUI", "SELECT_OBSERVATION_EGOGIFT"}
)
_MD_FORMATION_TOKENS: frozenset[str] = frozenset(
    {"FORMATION", "FORMATIONUIPANEL", "SELECT_PERSONALITY_FOR_DUNGEON"}
)


_TRANSITION_STATUS_PRIORITY: dict[str, int] = {
    "progress_bar": 6,
    "loading": 5,
    "connecting": 4,
    "fade": 3,
    "input_blocked": 2,
    "scene_transition": 1,
    "none": 0,
}


@dataclass(frozen=True)
class TransitionInfo:
    """Structured classification of an active UI, scene, or network transition."""

    active: bool = False
    status: str = "none"
    reasons: tuple[str, ...] = ()
    progress: float | None = None
    label: str = ""


@dataclass(frozen=True)
class UiNodeMatch:
    """Result of resolving `/ui` and `/mirror/state` onto a NavigationGraph node."""

    node: str
    confidence: float = 1.0
    source: str = ""
    in_transition: bool = False
    transition_status: str = "none"
    transition_reasons: tuple[str, ...] = ()
    is_active_run_barrier: bool = False
    matched_signatures: tuple[str, ...] = ()
    active_panels: tuple[str, ...] = ()
    active_popups: tuple[str, ...] = ()
    bound_buttons: dict[str, dict[str, Any]] = field(default_factory=dict)


def _norm_token(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    return str(value).strip().upper()


def classify_transition(ui_payload: dict[str, Any] | None) -> TransitionInfo:
    """Classify active scene loading, network connecting, fade, or input-blocked transitions.

    Safety invariant: NetworkErrorPopup and FatalErrorPopup are NEVER masked as transitions.
    """
    if not isinstance(ui_payload, dict):
        return TransitionInfo()

    if _detect_network_error_popup(ui_payload) or _detect_fatal_error_popup(ui_payload):
        return TransitionInfo()

    candidates: list[tuple[str, tuple[str, ...]]] = []
    progress: float | None = None
    label = ""

    def _add_signal(status: str, *reasons: str) -> None:
        norm_status = status if status in _TRANSITION_STATUS_PRIORITY and status != "none" else "scene_transition"
        clean_reasons = tuple(r.strip() for r in reasons if isinstance(r, str) and r.strip())
        candidates.append((norm_status, clean_reasons or (norm_status,)))

    nav = ui_payload.get("nav")
    if isinstance(nav, dict):
        nav_trans = nav.get("transition")
        if isinstance(nav_trans, dict):
            raw_label = nav_trans.get("label")
            if isinstance(raw_label, str) and raw_label.strip():
                label = raw_label.strip()
            raw_prog = nav_trans.get("progress")
            if isinstance(raw_prog, (int, float)) and not isinstance(raw_prog, bool):
                progress = float(raw_prog)
            if nav_trans.get("active") is True:
                raw_status = str(nav_trans.get("status", "") or "").strip().lower()
                raw_reasons = nav_trans.get("reasons")
                parsed_reasons = (
                    tuple(str(r).strip() for r in raw_reasons if isinstance(r, str) and r.strip())
                    if isinstance(raw_reasons, (list, tuple))
                    else ()
                )
                _add_signal(raw_status, *parsed_reasons)

        if nav.get("isNetworking") is True:
            _add_signal("connecting", "is_networking")
        if bool(nav.get("inputBlocked") or nav.get("input_blocked")):
            _add_signal("input_blocked", "input_blocked")
        if bool(nav.get("inTransition") or nav.get("in_transition")):
            _add_signal("scene_transition", "in_transition")

    if bool(ui_payload.get("inputBlocked") or ui_payload.get("input_blocked")):
        _add_signal("input_blocked", "input_blocked")
    if bool(ui_payload.get("inTransition") or ui_payload.get("in_transition")):
        _add_signal("scene_transition", "in_transition")

    scene_low = str(ui_payload.get("scene", "") or "").strip().lower()
    if "loading" in scene_low:
        _add_signal("loading", "loading_scene")

    for fade_key in ("FadeEffect", "fadeEffect", "fade_effect"):
        fade = ui_payload.get(fade_key)
        if isinstance(fade, bool) and fade:
            _add_signal("fade", "fade_effect")
        elif isinstance(fade, dict) and bool(fade.get("active") or fade.get("isFading") or fade.get("isOpened")):
            _add_signal("fade", "fade_effect")

    raw_panels = ui_payload.get("activePanels", ())
    if isinstance(raw_panels, list):
        for panel in raw_panels:
            if not isinstance(panel, dict) or panel.get("isOpened", True) is False:
                continue
            type_name = str(panel.get("typeName", "") or "").strip()
            panel_path = str(panel.get("path", "") or "").strip()
            comb = f"{type_name} {panel_path}".lower()
            panel_prog = panel.get("progress")
            has_panel_prog = isinstance(panel_prog, (int, float)) and not isinstance(panel_prog, bool)
            if has_panel_prog and progress is None:
                progress = float(panel_prog)

            if any(tok in comb for tok in ("addressablepopup", "updatemoviescreen", "datadownloadpopupui")):
                _add_signal("progress_bar", type_name or "progress_bar")
            elif "loadingscenemanager" in comb:
                _add_signal("progress_bar" if has_panel_prog else "loading", type_name or "LoadingSceneManager")
            elif type_name in ("FadeEffectUIPanel", "FadeEffect", "BlackFadePanelUI") or "blackfadepanelui" in comb:
                _add_signal("fade", type_name or "fade")
            elif type_name == "UniTaskFadeEffectUIPanel" and bool(panel.get("isFading") or panel.get("active")):
                _add_signal("fade", "UniTaskFadeEffectUIPanel")

    if not candidates:
        return TransitionInfo()

    best_status = max(
        (status for status, _ in candidates),
        key=lambda status: _TRANSITION_STATUS_PRIORITY.get(status, 0),
    )
    ordered_reasons: list[str] = []
    seen_reasons: set[str] = set()
    for _, reasons in sorted(
        candidates,
        key=lambda item: -_TRANSITION_STATUS_PRIORITY.get(item[0], 0),
    ):
        for reason in reasons:
            if reason not in seen_reasons:
                seen_reasons.add(reason)
                ordered_reasons.append(reason)

    return TransitionInfo(
        active=True,
        status=best_status,
        reasons=tuple(ordered_reasons),
        progress=progress,
        label=label,
    )


def _detect_transition(ui_payload: dict[str, Any]) -> bool:
    return classify_transition(ui_payload).active


def wait_until_not_transitioning(
    client: Any,
    logger: Any = None,
    max_polls: int = 10,
    poll_interval: float = 0.2,
    stop_check: Callable[[], bool] | None = None,
    on_status: Callable[[str], None] | None = None,
) -> dict[str, Any] | None:
    """Poll `client.get_ui()` until transition/busy state clears or `max_polls` is reached."""
    if not hasattr(client, "get_ui"):
        return None

    polls = max(1, int(max_polls))
    interval = max(0.0, float(poll_interval))
    last_ui: dict[str, Any] | None = None
    logged_status: str | None = None

    for attempt in range(polls):
        if stop_check is not None and stop_check():
            return None
        try:
            ui = client.get_ui()
        except BridgeBusyError:
            if on_status is not None:
                on_status("TRANSITION · CONNECTING")
            if logger is not None and logged_status != "connecting":
                logged_status = "connecting"
                logger.info("Nav", "Bridge busy during transition; waiting...")
            if attempt + 1 < polls and interval > 0.0:
                time.sleep(interval)
            continue

        if not isinstance(ui, dict):
            return None

        last_ui = ui
        t_info = classify_transition(ui)
        if not t_info.active:
            return ui

        if on_status is not None:
            on_status(f"TRANSITION · {t_info.status.upper()}")
        if logger is not None and logged_status != t_info.status:
            logged_status = t_info.status
            logger.info("Nav", f"Transition in progress ({t_info.status}); waiting...")
        if attempt + 1 < polls and interval > 0.0:
            time.sleep(interval)

    return last_ui


def _extract_opened_panels_and_popups(
    ui_payload: dict[str, Any],
) -> tuple[list[str], list[str], list[str], list[str]]:
    raw_panel_labels: list[str] = []
    raw_popup_labels: list[str] = []
    panel_candidates: list[str] = []
    popup_candidates: list[str] = []

    for key in ("MAINUI_POPUP_TYPE", "mainUiPopupType", "popupType", "popup_type"):
        tok = _norm_token(ui_payload.get(key))
        if tok not in _IGNORED_ENUM_VALUES and tok not in _IGNORED_POPUP_NAMES:
            raw_popup_labels.append(str(ui_payload[key]).strip())
            popup_candidates.append(tok)

    for key in ("MAINUI_PANEL_TYPE", "mainUiPanelType", "panelType", "panel_type"):
        tok = _norm_token(ui_payload.get(key))
        if tok not in _IGNORED_ENUM_VALUES and tok not in _IGNORED_PANEL_NAMES:
            raw_panel_labels.append(str(ui_payload[key]).strip())
            panel_candidates.append(tok)

    nav = ui_payload.get("nav")
    if isinstance(nav, dict):
        nav_popups = nav.get("openPopups")
        if isinstance(nav_popups, list):
            for entry in nav_popups:
                tok = _norm_token(entry)
                if tok not in _IGNORED_ENUM_VALUES and tok not in _IGNORED_POPUP_NAMES:
                    raw_popup_labels.append(str(entry).strip())
                    popup_candidates.append(tok)

        nav_panels = nav.get("openPanels")
        if isinstance(nav_panels, list):
            for entry in nav_panels:
                tok = _norm_token(entry)
                if tok not in _IGNORED_ENUM_VALUES and tok not in _IGNORED_PANEL_NAMES:
                    raw_panel_labels.append(str(entry).strip())
                    panel_candidates.append(tok)

    raw_panels = ui_payload.get("activePanels", ())
    if isinstance(raw_panels, list):
        for entry in raw_panels:
            if not isinstance(entry, dict):
                continue
            if entry.get("isOpened", True) is False:
                continue
            kind = str(entry.get("kind", "") or "").strip()
            type_name = str(entry.get("typeName", "") or "").strip()
            panel_type = str(entry.get("panelType", "") or "").strip()
            popup_type = str(entry.get("popupType", "") or "").strip()

            if kind == "UIPopup" or (_norm_token(popup_type) not in _IGNORED_ENUM_VALUES):
                if _norm_token(popup_type) in _IGNORED_POPUP_NAMES or _norm_token(type_name) in _IGNORED_POPUP_NAMES:
                    continue
                label = popup_type if _norm_token(popup_type) not in _IGNORED_ENUM_VALUES else type_name
                if label:
                    raw_popup_labels.append(label)
                for val in (popup_type, type_name):
                    tok = _norm_token(val)
                    if tok not in _IGNORED_ENUM_VALUES and tok not in _IGNORED_POPUP_NAMES:
                        popup_candidates.append(tok)
            else:
                if _norm_token(type_name) in _IGNORED_PANEL_NAMES or _norm_token(panel_type) in _IGNORED_PANEL_NAMES:
                    continue
                label = panel_type if _norm_token(panel_type) not in _IGNORED_ENUM_VALUES else type_name
                if label:
                    raw_panel_labels.append(label)
                for val in (panel_type, type_name):
                    tok = _norm_token(val)
                    if tok not in _IGNORED_ENUM_VALUES and tok not in _IGNORED_PANEL_NAMES:
                        panel_candidates.append(tok)

    return raw_panel_labels, raw_popup_labels, panel_candidates, popup_candidates


def _lookup_node_from_candidates(
    candidates: list[str],
    builtin_map: dict[str, str],
    graph: NavigationGraph | None,
    graph_attr: str,
    *,
    deprioritize: tuple[str, ...] | frozenset[str] = (),
) -> str | None:
    resolved: list[str] = []
    for tok in candidates:
        compact = tok.replace("-", "_")
        matched_node: str | None = None
        if graph is not None:
            for node in graph.nodes.values():
                values = {_norm_token(v) for v in getattr(node, graph_attr, ())}
                if tok in values or compact in values:
                    matched_node = node.name
                    break
        if matched_node is None:
            matched_node = builtin_map.get(tok) or builtin_map.get(compact) or builtin_map.get(tok.replace("_", ""))
        if matched_node is None and graph_attr == "panel_types" and tok.startswith("EVENT_") and tok.endswith("_MAIN"):
            matched_node = "EventHub"
        if matched_node:
            resolved.append(matched_node)

    if not resolved:
        return None
    deprio_set = set(deprioritize)
    for candidate in reversed(resolved):
        if candidate not in deprio_set:
            return candidate
    if isinstance(deprioritize, tuple):
        for low_prio in deprioritize:
            if low_prio in resolved:
                return low_prio
    return resolved[-1]


def _detect_network_error_popup(ui_payload: dict[str, Any]) -> bool:
    raw_buttons = ui_payload.get("buttons", ())
    if isinstance(raw_buttons, list):
        for btn in raw_buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            path = str(btn.get("path", "") or "").strip().lower()
            if "errorui" in path and "[button]retry" in path:
                return True
    return False


def _detect_fatal_error_popup(ui_payload: dict[str, Any]) -> bool:
    """Detect a non-retryable ErrorUI overlay (visible without an interactable Retry button)."""
    if _detect_network_error_popup(ui_payload):
        return False
    raw_panels = ui_payload.get("activePanels", ())
    if isinstance(raw_panels, list):
        for panel in raw_panels:
            if not isinstance(panel, dict) or panel.get("isOpened", True) is False:
                continue
            type_name = str(panel.get("typeName", "") or "").strip().lower()
            path = str(panel.get("path", "") or "").strip().lower()
            if type_name == "errorui" or path == "errorui" or path.endswith("/errorui") or path.endswith("[rect]errorui"):
                return True
    raw_buttons = ui_payload.get("buttons", ())
    if isinstance(raw_buttons, list):
        for btn in raw_buttons:
            if not isinstance(btn, dict):
                continue
            path = str(btn.get("path", "") or "").strip().lower()
            if "[rect]errorui" in path and (
                "[button]report" in path or "[button]quit" in path or btn.get("interactable", True) is not False
            ):
                return True
    return False


def _has_active_panel_match(ui_payload: dict[str, Any], *needles: str) -> bool:
    raw_panels = ui_payload.get("activePanels", ())
    if not isinstance(raw_panels, list):
        return False
    lows = tuple(n.lower() for n in needles if n)
    for panel in raw_panels:
        if not isinstance(panel, dict) or panel.get("isOpened", True) is False:
            continue
        type_name = str(panel.get("typeName", "") or "").strip().lower()
        path = str(panel.get("path", "") or "").strip().lower()
        popup_type = str(panel.get("popupType", "") or "").strip().lower()
        if any(n in type_name or n in path or n in popup_type for n in lows):
            return True
    return False


def _detect_reentry_popup(ui_payload: dict[str, Any]) -> bool:
    if _has_active_panel_match(ui_payload, "[script]reentrypanel"):
        return True
    raw_buttons = ui_payload.get("buttons", ())
    if isinstance(raw_buttons, list):
        for btn in raw_buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            path = str(btn.get("path", "") or "").strip().lower()
            if "[script]reentrypanel" in path and "[button]confirmreenter" in path:
                return True
    return False


def _detect_entry_popup(ui_payload: dict[str, Any]) -> bool:
    if _detect_reentry_popup(ui_payload):
        return False
    if _has_active_panel_match(ui_payload, "[script]entrypanel"):
        return True
    raw_buttons = ui_payload.get("buttons", ())
    if isinstance(raw_buttons, list):
        for btn in raw_buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            path = str(btn.get("path", "") or "").strip().lower()
            if "[script]entrypanel" in path:
                return True
    return False


def _detect_reward_popup(ui_payload: dict[str, Any], mirror_payload: dict[str, Any] | None = None) -> bool:
    if isinstance(mirror_payload, dict) and mirror_payload.get("available", True) is not False:
        rp = mirror_payload.get("rewardPopup")
        if isinstance(rp, dict) and rp.get("active") is True:
            return True
    return _has_active_panel_match(
        ui_payload,
        "mirrordungeonrewardpopup_season4",
        "mirrordungeonrewardpopup_season7_md7",
    )


def _detect_reward_item_list_popup(ui_payload: dict[str, Any]) -> bool:
    if _has_active_panel_match(ui_payload, "elementlistuipopup", "elementlistpopup"):
        return True
    return _has_button_path(ui_payload, "elementlistpopup", "button_typea_ok")


def _detect_battle_pass_exp_popup(ui_payload: dict[str, Any]) -> bool:
    if _has_active_panel_match(ui_payload, "battlepasslevelexppopup"):
        return True
    return _has_button_path(ui_payload, "battlepasslevelexppopup", "button_typea_ok") or _has_button_path(
        ui_payload, "battlepasslevelexppopup", "[button]confirm"
    )


def _detect_rest_buff_purchase_popup(ui_payload: dict[str, Any]) -> bool:
    if _has_active_panel_match(ui_payload, "restbuffpurchasemodalui"):
        return True
    return _has_button_path(ui_payload, "[script]restbuffpurchasemodalui")


def _detect_exit_popup(ui_payload: dict[str, Any]) -> bool:
    if _has_active_panel_match(ui_payload, "mirrordungeonexitpopup", "[popup]storydungeonexit"):
        return True
    return _has_button_path(ui_payload, "[popup]storydungeonexit")


def _detect_ego_gift_info_popup(ui_payload: dict[str, Any]) -> bool:
    raw_panels = ui_payload.get("activePanels", ())
    if isinstance(raw_panels, list):
        for panel in raw_panels:
            if not isinstance(panel, dict) or panel.get("isOpened", True) is False:
                continue
            type_name = str(panel.get("typeName", "") or "").strip().lower()
            popup_type = str(panel.get("popupType", "") or "").strip().lower()
            if type_name == "egogiftinfopopup" or popup_type in ("ego_gift_info", "egogiftinfopopup"):
                return True
    raw_buttons = ui_payload.get("buttons", ())
    if isinstance(raw_buttons, list):
        for btn in raw_buttons:
            if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                continue
            path = str(btn.get("path", "") or "").strip().lower()
            if "egogiftinfopopup" in path and "thickblackbase" in path:
                return True
    return False


def _has_button_path(ui_payload: dict[str, Any], *substrings: str) -> bool:
    raw_buttons = ui_payload.get("buttons", ())
    if not isinstance(raw_buttons, list):
        return False
    needles = tuple(s.lower() for s in substrings if s)
    for btn in raw_buttons:
        if not isinstance(btn, dict) or btn.get("interactable", True) is False:
            continue
        path = str(btn.get("path", "") or "").strip().lower()
        if path and all(needle in path for needle in needles):
            return True
    return False


def _resolve_barrier(
    ui_payload: dict[str, Any],
    mirror_payload: dict[str, Any] | None,
    panel_cands: list[str] | None = None,
) -> tuple[str, str] | None:
    scene = str(ui_payload.get("scene", "") or "").strip().lower()
    if "battle" in scene:
        return "Combat", "scene"

    if panel_cands is None:
        _, _, panel_cands, _ = _extract_opened_panels_and_popups(ui_payload)
    panel_tokens = {tok.replace("-", "_") for tok in panel_cands}

    mirror_valid = isinstance(mirror_payload, dict) and mirror_payload.get("available", True) is not False
    dungeon_id = mirror_payload.get("dungeonId", 1) if mirror_valid and isinstance(mirror_payload, dict) else 1
    has_valid_dungeon = dungeon_id != -1

    # When explicitly on MainUIScene, suspended MD runs (mirror.isRunning=True) must NOT
    # block Lobby/Drive/MirrorDungeonEntrance navigation; only active MD setup panels count.
    if scene and "mainui" in scene:
        if panel_tokens & _MD_START_BUFF_TOKENS:
            return "MD_StartBuff", "panel"
        if panel_tokens & _MD_START_GIFT_TOKENS:
            return "MD_StartGift", "panel"
        if panel_tokens & _MD_OBSERVATION_TOKENS:
            return "MD_Observation", "panel"
        if (
            (panel_tokens & _MD_FORMATION_TOKENS)
            and mirror_valid
            and isinstance(mirror_payload, dict)
            and mirror_payload.get("isRunning")
            and has_valid_dungeon
            and _norm_token(mirror_payload.get("processType")) == "SELECTSTARTCHARACTER"
        ):
            return "MD_Formation", "mirror_state"
        return None

    if mirror_valid and isinstance(mirror_payload, dict) and (not scene or "mirrordungeon" in scene):
        ego_gift = mirror_payload.get("egoGiftSelect")
        if isinstance(ego_gift, dict) and ego_gift.get("active") and (has_valid_dungeon or ego_gift.get("panelActive")):
            if ego_gift.get("isMountingTrial"):
                return "MD_MountingTrial", "mirror_state"
            return "MD_EgoGiftSelect", "mirror_state"

        battle_reward = mirror_payload.get("battleRewardPopup")
        if isinstance(battle_reward, dict) and battle_reward.get("active") and has_valid_dungeon:
            return "MD_BattleReward", "mirror_state"

        choice_event = mirror_payload.get("choiceEvent")
        if isinstance(choice_event, dict) and choice_event.get("active") and has_valid_dungeon:
            return "MD_ChoiceEvent", "mirror_state"

        shop = mirror_payload.get("shop")
        if isinstance(shop, dict) and shop.get("active") and has_valid_dungeon:
            return "MD_Shop", "mirror_state"

        theme_sel = mirror_payload.get("themeSelection")
        if (
            isinstance(theme_sel, dict)
            and theme_sel.get("active")
            and theme_sel.get("panelActive") is not False
            and (has_valid_dungeon or theme_sel.get("panelActive") is True)
        ):
            return "MD_ThemeSelect", "mirror_state"

        if "mirrordungeon" in scene:
            if _has_button_path(ui_payload, "dungeonformationuipanel", "[button]startbattle"):
                return "MD_DungeonFormation", "signature"
            if _has_button_path(ui_payload, "stageinfoui", "[button]enterbutton"):
                return "MD_StageInfo", "signature"

        if mirror_payload.get("isRunning") and has_valid_dungeon:
            proc_tok = _norm_token(mirror_payload.get("processType"))
            if proc_tok in _PROCESS_TYPE_TO_NODE:
                return _PROCESS_TYPE_TO_NODE[proc_tok], "mirror_state"
            return "MD_Map", "mirror_state"

    return None


def _score_button_for_edge(btn: dict[str, Any], edge: NavEdge) -> int:
    path = str(btn.get("path", "") or "").strip()
    name = str(btn.get("name", "") or "").strip()
    text = str(btn.get("text", "") or "").strip()
    target_path = edge.button_path.strip()
    target_text = edge.button_text.strip()

    score = 0
    if target_path:
        p_low = path.lower()
        n_low = name.lower()
        tp_low = target_path.lower()
        if p_low == tp_low:
            score += 1000
        elif p_low.endswith("/" + tp_low) or n_low == tp_low:
            score += 900
        elif f"/{tp_low}/" in p_low:
            score += 850
        elif tp_low in p_low:
            score += 500
    if target_text and text:
        t_low = text.lower()
        tt_low = target_text.lower()
        if t_low == tt_low:
            score += 600
        elif tt_low in t_low:
            score += 300
    return score


def _bind_ego_buttons(
    node: str,
    ui_payload: dict[str, Any],
    graph: NavigationGraph | None,
) -> dict[str, dict[str, Any]]:
    if graph is None or not graph.has_node(node):
        return {}
    raw_buttons = ui_payload.get("buttons", ())
    if not isinstance(raw_buttons, list) or not raw_buttons:
        return {}

    ego = graph.ego_graph(node, radius=1)
    bound: dict[str, dict[str, Any]] = {}
    for edge in ego.edges:
        if edge.src != node:
            continue
        best_rank: tuple[int, int, int] = (0, -1, -10**9)
        best_btn: dict[str, Any] | None = None
        for btn in raw_buttons:
            if not isinstance(btn, dict):
                continue
            if btn.get("interactable", True) is False:
                continue
            score = _score_button_for_edge(btn, edge)
            if score <= 0:
                continue
            on_screen_flag = 1 if btn.get("onScreen", True) is not False else 0
            canvas_order = int(btn.get("canvasOrder", 0) or 0)
            rank = (score, on_screen_flag, canvas_order)
            if rank > best_rank:
                best_rank = rank
                best_btn = btn
        if best_btn is not None:
            bound[edge.dst] = {
                "path": str(best_btn.get("path", "") or ""),
                "name": str(best_btn.get("name", "") or ""),
                "text": str(best_btn.get("text", "") or ""),
                "centerX": int(best_btn.get("centerX", 0) or 0),
                "centerY": int(best_btn.get("centerY", 0) or 0),
                "canvasOrder": int(best_btn.get("canvasOrder", 0) or 0),
                "onScreen": bool(best_btn.get("onScreen", True)),
                "interactable": bool(best_btn.get("interactable", True)),
            }
    return bound


def resolve_ui_graph(
    ui_payload: dict[str, Any],
    mirror_payload: dict[str, Any] | None = None,
    graph: NavigationGraph | None = None,
) -> UiNodeMatch:
    """Resolve `/ui` and optional `/mirror/state` into a NavigationGraph node.

    Enforces precedence: transition > popup > active-run barrier > panel > phase > signature.
    When `graph` is provided, binds interactable `/ui` buttons scoped to the 1-hop ego graph.
    """
    payload = ui_payload if isinstance(ui_payload, dict) else {}
    panel_labels, popup_labels, panel_cands, popup_cands = _extract_opened_panels_and_popups(payload)

    def _is_barrier(node_name: str) -> bool:
        if node_name in ACTIVE_RUN_BARRIER_NODES:
            return True
        return graph is not None and graph.is_active_run_barrier(node_name)

    t_info = classify_transition(payload)
    if t_info.active:
        return UiNodeMatch(
            node="Loading" if t_info.status in ("loading", "progress_bar") else "Transition",
            confidence=1.0,
            source=f"transition:{t_info.status}",
            in_transition=True,
            transition_status=t_info.status,
            transition_reasons=t_info.reasons,
            is_active_run_barrier=False,
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
        )

    scene_name = str(payload.get("scene", "") or "").strip()

    # 1. Popup precedence (NetworkErrorPopup auto-retries; FatalErrorPopup pauses safely without Quit)
    if _detect_network_error_popup(payload):
        return UiNodeMatch(
            node="NetworkErrorPopup",
            confidence=0.99,
            source="popup",
            in_transition=False,
            is_active_run_barrier=False,
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons=_bind_ego_buttons("NetworkErrorPopup", payload, graph),
        )

    if _detect_fatal_error_popup(payload):
        return UiNodeMatch(
            node="FatalErrorPopup",
            confidence=0.99,
            source="popup",
            in_transition=False,
            is_active_run_barrier=False,
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons={},
        )

    popup_node = _lookup_node_from_candidates(popup_cands, _POPUP_TYPE_TO_NODE, graph, "popup_types")
    if popup_node is None:
        if _detect_reward_popup(payload, mirror_payload):
            popup_node = "MD_RewardPopup"
        elif _detect_reward_item_list_popup(payload):
            popup_node = "MD_RewardItemListPopup"
        elif _detect_battle_pass_exp_popup(payload):
            popup_node = "MD_BattlePassExpPopup"
        elif _detect_reentry_popup(payload):
            popup_node = "MD_ReEntryPopup"
        elif _detect_entry_popup(payload):
            popup_node = "MD_EntryPopup"
        elif _detect_rest_buff_purchase_popup(payload):
            popup_node = "MD_RestBuffPurchasePopup"
        elif _detect_exit_popup(payload):
            popup_node = "MD_ExitPopup"
        elif _detect_ego_gift_info_popup(payload):
            popup_node = "MD_EgoGiftInfoPopup"
    if popup_node is not None:
        return UiNodeMatch(
            node=popup_node,
            confidence=0.98,
            source="popup",
            in_transition=False,
            is_active_run_barrier=_is_barrier(popup_node),
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons=_bind_ego_buttons(popup_node, payload, graph),
        )

    # 2. Active-run barrier precedence
    barrier = _resolve_barrier(payload, mirror_payload, panel_cands=panel_cands)
    if barrier is not None:
        barrier_node, barrier_src = barrier
        return UiNodeMatch(
            node=barrier_node,
            confidence=0.95,
            source=barrier_src,
            in_transition=False,
            is_active_run_barrier=True,
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons=_bind_ego_buttons(barrier_node, payload, graph),
        )

    # 3. Panel precedence (prefer specific sub-panels over Drive and Lobby)
    panel_node = _lookup_node_from_candidates(
        panel_cands,
        _PANEL_TYPE_TO_NODE,
        graph,
        "panel_types",
        deprioritize=("Drive", "Lobby"),
    )
    if panel_node is not None:
        return UiNodeMatch(
            node=panel_node,
            confidence=0.92,
            source="panel",
            in_transition=False,
            is_active_run_barrier=_is_barrier(panel_node),
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons=_bind_ego_buttons(panel_node, payload, graph),
        )

    # 4. Phase precedence
    phase_cands: list[str] = []
    nav = payload.get("nav")
    if isinstance(nav, dict):
        for key in ("currentOpenPhase", "currentPhase"):
            tok = _norm_token(nav.get(key))
            if tok not in _IGNORED_ENUM_VALUES:
                phase_cands.append(tok)
    for key in ("MAINUI_PHASE_TYPE", "mainUiPhaseType", "phaseType", "phase_type", "phase"):
        tok = _norm_token(payload.get(key))
        if tok not in _IGNORED_ENUM_VALUES:
            phase_cands.append(tok)
    phase_node = _lookup_node_from_candidates(phase_cands, _PHASE_TYPE_TO_NODE, graph, "phase_types")
    if phase_node is not None:
        return UiNodeMatch(
            node=phase_node,
            confidence=0.85,
            source="phase",
            in_transition=False,
            is_active_run_barrier=_is_barrier(phase_node),
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons=_bind_ego_buttons(phase_node, payload, graph),
        )

    # 4b. Login scene check (before generic signature matching so Button_AllCacheClear is never matched)
    if scene_name.lower() == "loginscene":
        return UiNodeMatch(
            node="Login",
            confidence=0.98,
            source="scene",
            in_transition=False,
            is_active_run_barrier=False,
            active_panels=tuple(panel_labels),
            active_popups=tuple(popup_labels),
            bound_buttons=_bind_ego_buttons("Login", payload, graph),
        )

    # 5. Signature path fallback when graph is available
    if graph is not None:
        sig_matches = graph.match_by_signature_paths(payload)
        if sig_matches:
            best_node, score, matched_sigs = sig_matches[0]
            return UiNodeMatch(
                node=best_node,
                confidence=min(1.0, score),
                source="signature",
                in_transition=False,
                is_active_run_barrier=_is_barrier(best_node),
                matched_signatures=matched_sigs,
                active_panels=tuple(panel_labels),
                active_popups=tuple(popup_labels),
                bound_buttons=_bind_ego_buttons(best_node, payload, graph),
            )

    return UiNodeMatch(
        node="Unknown",
        confidence=0.0,
        source="unknown",
        in_transition=False,
        is_active_run_barrier=False,
        active_panels=tuple(panel_labels),
        active_popups=tuple(popup_labels),
    )

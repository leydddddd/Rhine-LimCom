"""Shared combat tick engine used by both Mirror Dungeon and standalone Auto Battle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from limbud_assist.bridge.client import BridgeError
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.mirror.policies import (
    choose_event_option,
    evaluate_clash_guard,
    evaluate_ego_policy,
)


@dataclass(frozen=True)
class CombatPolicy:
    """Mode-independent combat behavior policy for a single battle poll tick."""

    strategy: str = "smart"
    combat_auto_mode: str = "win_rate"
    clash_guard: str = "off"
    ego_policy: str = "off"
    round1_defense_for_solo: bool = False
    handle_abnormality_events: bool = True
    avoid_white_gossypium: bool = True
    auto_confirm_result: bool = True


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


def _extract_sin_scores(mapping: dict[str, Any]) -> dict[str, float]:
    raw = mapping.get("partySinScores") or mapping.get("party_sin_scores") or mapping.get("sinScores") or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, val in raw.items():
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            out[str(key)] = float(val)
    return out


def _default_resolve_button_path(
    client: Any,
    candidates: tuple[str, ...],
    fallback_path: str,
    *,
    text_hint: str | None = None,
) -> str:
    if not hasattr(client, "get_ui"):
        return fallback_path
    try:
        ui = client.get_ui()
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
            if not seg_match and "/" in cand_low:
                parts = [p for p in cand_low.split("/") if p]
                if parts and all(part in bpath_low for part in parts):
                    seg_match = True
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


def _resolve_button(
    client: Any,
    resolve_button_path: Callable[..., str] | None,
    candidates: tuple[str, ...],
    fallback_path: str,
    *,
    text_hint: str | None = None,
) -> str:
    if resolve_button_path is not None:
        resolved = resolve_button_path(candidates, fallback_path, text_hint=text_hint)
        if resolved != fallback_path:
            return resolved
    return _default_resolve_button_path(client, candidates, fallback_path, text_hint=text_hint)


def _handle_wait_command(
    client: Any,
    logger: AssistLogger,
    policy: CombatPolicy,
    battle: dict[str, Any],
    *,
    is_boss: bool,
    on_status: Callable[[str], None] | None,
    pause_check: Callable[[], bool] | None,
    wait_if_paused: Callable[[], bool] | None,
) -> str | None:
    auto_mode = policy.combat_auto_mode if policy.combat_auto_mode in ("win_rate", "damage") else "win_rate"
    if policy.strategy == "static":
        client.battle_auto(auto_mode, start_battle=True)
        return None

    client.battle_auto(auto_mode, start_battle=False)

    b_round = _extract_int(battle, "round", "roundNumber", "round_number", default=1)
    allies = [a for a in (battle.get("allies") or []) if isinstance(a, dict)]
    if policy.round1_defense_for_solo and b_round == 1 and len(allies) == 1:
        sid = _extract_int(allies[0], "sinnerId", "sinner_id", "unitId", "unit_id", "id", default=0)
        if sid > 0:
            logger.info("Combat", f"Round-1 solo defense for sinner {sid}.")
            client.battle_action("defense", sinner_id=sid)
        client.battle_auto("none", start_battle=True)
        return None

    ego_actions = evaluate_ego_policy(battle, policy.ego_policy, is_boss=is_boss)
    ego_sinner_ids: set[int] = set()
    for act in ego_actions:
        sid = int(act["sinner_id"])
        ego_id = int(act["ego_id"])
        logger.info("Combat", f"EGO policy: {act.get('reason', f'sinner {sid} ego {ego_id}')}.")
        client.battle_action("ego", sinner_id=sid, ego_id=ego_id)
        ego_sinner_ids.add(sid)

    guard = evaluate_clash_guard(battle, policy.clash_guard)
    defended = False
    if guard["action"] == "defend":
        for sid in guard["sinner_ids"]:
            if sid in ego_sinner_ids:
                continue
            logger.warning("Combat", f"Clash Guard: defending threatened sinner {sid}.")
            client.battle_action("defense", sinner_id=sid)
            defended = True
        client.battle_auto("none" if (ego_sinner_ids or defended) else auto_mode, start_battle=True)
    elif guard["action"] == "pause":
        unrescued = [sid for sid in guard["sinner_ids"] if sid not in ego_sinner_ids]
        if unrescued:
            logger.warning("Combat", f"Clash Guard pause_on_fatal: {guard['reason']}")
            if on_status is not None:
                on_status("PAUSED · CLASH GUARD")
            if pause_check is not None and pause_check():
                if wait_if_paused is not None and wait_if_paused():
                    return "stopped"
            else:
                return "stopped"
        else:
            client.battle_auto("none" if ego_sinner_ids else auto_mode, start_battle=True)
    else:
        client.battle_auto("none" if ego_sinner_ids else auto_mode, start_battle=True)
    return None


def _handle_abnormality_choice(
    client: Any,
    db: MasterDB,
    logger: AssistLogger,
    policy: CombatPolicy,
    battle: dict[str, Any],
    resolve_button_path: Callable[..., str] | None,
) -> None:
    if not policy.handle_abnormality_events:
        return

    event_id = _extract_int(battle, "eventId", "event_id", default=0)
    options = battle.get("options") or battle.get("choices") or []
    choice_ev: dict[str, Any] = {}
    if not options and hasattr(client, "get_mirror_state"):
        mirror_state = client.get_mirror_state()
        if isinstance(mirror_state, dict) and isinstance(mirror_state.get("choiceEvent"), dict):
            choice_ev = mirror_state["choiceEvent"]
            if event_id <= 0:
                event_id = _extract_int(choice_ev, "eventId", "event_id", "id", default=0)
            options = choice_ev.get("options") or choice_ev.get("choices") or []

    if not options:
        if hasattr(client, "advance_choice_event"):
            logger.info("Event", f"In-battle event #{event_id}: advancing narration via advance_choice_event.")
            client.advance_choice_event()
        return

    sin_scores = _extract_sin_scores(battle)
    opt_idx = choose_event_option(
        event_id,
        options,
        sin_scores,
        db,
        policy.avoid_white_gossypium,
    )
    chosen_opt = options[opt_idx] if 0 <= opt_idx < len(options) and isinstance(options[opt_idx], dict) else {}
    opt_path = _extract_str(chosen_opt, "buttonPath", "button_path") or f"ChoiceEventController/Option_{opt_idx}"
    logger.info("Event", f"In-battle event #{event_id}: choosing option {opt_idx}.")
    client.click_button(path=opt_path, text=f"Option_{opt_idx}")

    confirm_path = _extract_str(choice_ev, "confirmButtonPath", "confirm_button_path")
    if confirm_path and choice_ev.get("confirmButtonInteractable") is not False:
        proceed_path = confirm_path
    else:
        proceed_path = _resolve_button(
            client,
            resolve_button_path,
            ("ChoiceEventController/JudgeButton/[Button]ButtonPanel", "ChoiceEventController/_btnProceed"),
            "ChoiceEventController/_btnProceed",
            text_hint="Proceed",
        )
    client.click_button(path=proceed_path, text="Proceed")


def _handle_end_stage(
    client: Any,
    logger: AssistLogger,
    policy: CombatPolicy,
    battle: dict[str, Any],
    resolve_button_path: Callable[..., str] | None,
) -> str:
    result = _extract_str(battle, "result", "outcome", default="victory").lower()
    if not policy.auto_confirm_result:
        return "defeat" if result == "defeat" else "victory_unconfirmed"

    confirm_path = _resolve_button(
        client,
        resolve_button_path,
        (
            "battleresultpanel_renewal/button_ok",
            "BattleResultPanel/[Button]Confirm",
            "[Button]Confirm",
            "btn_confirm",
        ),
        "BattleResultPopup/_btnConfirm",
        text_hint="Confirm",
    )
    if result == "defeat":
        logger.warning("Combat", "Battle ended in defeat.")
        client.click_button(path=confirm_path, text="Confirm")
        return "defeat"
    client.click_button(path=confirm_path, text="Confirm")
    return "victory"


def execute_battle_tick(
    client: Any,
    db: MasterDB,
    logger: AssistLogger,
    policy: CombatPolicy,
    *,
    is_boss: bool = False,
    battle_state: dict[str, Any] | None = None,
    on_status: Callable[[str], None] | None = None,
    pause_check: Callable[[], bool] | None = None,
    wait_if_paused: Callable[[], bool] | None = None,
    resolve_button_path: Callable[..., str] | None = None,
) -> str | None:
    """Execute one combat poll tick against `/battle/state` and return an outcome tag or None."""
    battle = client.get_battle_state() if battle_state is None else battle_state
    if not isinstance(battle, dict):
        return None

    b_phase = _extract_str(battle, "phase", "stagePhase", "stage_phase", default="").upper()
    stage_type = _extract_str(battle, "stageType", "stage_type", default="").upper()
    effective_is_boss = is_boss or ("BOSS" in stage_type) or (battle.get("isBoss") is True)

    if b_phase == "WAIT_COMMAND":
        return _handle_wait_command(
            client,
            logger,
            policy,
            battle,
            is_boss=effective_is_boss,
            on_status=on_status,
            pause_check=pause_check,
            wait_if_paused=wait_if_paused,
        )

    if b_phase == "ABNORMALITY_CHOICE":
        _handle_abnormality_choice(client, db, logger, policy, battle, resolve_button_path)
        return None

    if b_phase == "END_STAGE":
        return _handle_end_stage(client, logger, policy, battle, resolve_button_path)

    return None

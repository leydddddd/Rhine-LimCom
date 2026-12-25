"""Standalone Auto Battle standby/execution runner."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from limbud_assist.battle.combat import CombatPolicy, execute_battle_tick
from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.config import AppConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.nav.ui_graph import (
    _detect_fatal_error_popup,
    _detect_network_error_popup,
    classify_transition,
)


def _extract_round(battle: dict[str, Any]) -> int:
    for key in ("round", "roundNumber", "round_number"):
        val = battle.get(key)
        if val is not None and not isinstance(val, bool):
            try:
                return int(val)
            except (TypeError, ValueError):
                continue
    return 1


class BattleRunner:
    """Watches `/battle/state` and automates combat in `continuous` or `single` mode."""

    def __init__(
        self,
        cfg: AppConfig,
        client: Any,
        db: MasterDB,
        logger: AssistLogger,
        on_status: Callable[[str], None] | None = None,
        pause_check: Callable[[], bool] | None = None,
        stop_check: Callable[[], bool] | None = None,
        poll_interval_sec: float = 0.25,
        max_steps: int | None = None,
    ) -> None:
        self.cfg = cfg
        self.client = client
        self.db = db
        self.logger = logger
        self.on_status = on_status
        self.pause_check = pause_check
        self.stop_check = stop_check
        self.poll_interval_sec = max(0.0, float(poll_interval_sec))
        self.max_steps = None if max_steps is None else max(1, int(max_steps))
        self._last_status: str | None = None

    def _emit_status(self, status: str) -> None:
        if self.on_status is not None and status != self._last_status:
            self._last_status = status
            self.on_status(status)

    def _is_stopped(self) -> bool:
        return self.stop_check is not None and bool(self.stop_check())

    def _sleep(self) -> None:
        if self.poll_interval_sec > 0.0:
            time.sleep(self.poll_interval_sec)

    def _wait_if_paused(self) -> bool:
        if self.pause_check is None:
            return False
        while self.pause_check():
            self._emit_status("PAUSED")
            if self._is_stopped():
                return True
            self.client.assert_actk_safe()
            self._sleep()
        return False

    def _build_policy(self) -> CombatPolicy:
        b = self.cfg.battle
        return CombatPolicy(
            strategy=b.strategy,
            combat_auto_mode=b.combat_auto_mode,
            clash_guard=b.clash_guard,
            ego_policy=b.ego_policy,
            round1_defense_for_solo=b.round1_defense_for_solo,
            handle_abnormality_events=b.handle_abnormality_events,
            avoid_white_gossypium=b.avoid_white_gossypium,
            auto_confirm_result=b.auto_confirm_result,
        )

    def _handle_ui_transition(self) -> str:
        """Check UI transition/error overlays. Returns 'ok', 'wait', or 'fatal'."""
        if not hasattr(self.client, "get_ui"):
            return "ok"
        try:
            ui = self.client.get_ui()
        except BridgeBusyError:
            self._emit_status("TRANSITION · CONNECTING")
            return "wait"
        except BridgeError:
            return "ok"
        if not isinstance(ui, dict):
            return "ok"
        if _detect_fatal_error_popup(ui):
            self.logger.error("Battle", "Fatal ErrorUI detected; pausing safely without clicking Quit.")
            self._emit_status("PAUSED · ERROR UI")
            return "fatal"
        if _detect_network_error_popup(ui):
            buttons = ui.get("buttons")
            if isinstance(buttons, list):
                for btn in buttons:
                    if not isinstance(btn, dict) or btn.get("interactable", True) is False:
                        continue
                    bpath = str(btn.get("path", "") or "").lower()
                    if "[rect]errorui" in bpath and "[button]retry" in bpath:
                        self.logger.warning("Battle", "NetworkErrorPopup detected; clicking Retry.")
                        self.client.click_button(path=str(btn.get("path", "")), text="Retry")
                        return "wait"
        t_info = classify_transition(ui)
        if t_info.active:
            self._emit_status(f"TRANSITION · {t_info.status.upper()}")
            return "wait"
        return "ok"

    def run(self) -> int:
        """Run standalone battle automation until single battle completes or stopped."""
        policy = self._build_policy()
        watch_mode = self.cfg.battle.watch_mode
        steps = 0
        in_battle_active = False
        speed_applied = False

        try:
            while self.max_steps is None or steps < self.max_steps:
                steps += 1
                if self._is_stopped():
                    self._emit_status("STOPPED")
                    return 0
                if self._wait_if_paused():
                    self._emit_status("STOPPED")
                    return 0

                try:
                    self.client.assert_actk_safe()
                except BridgeBusyError:
                    self._emit_status("TRANSITION · CONNECTING")
                    self._sleep()
                    continue

                ui_status = self._handle_ui_transition()
                if ui_status == "fatal":
                    return 0
                if ui_status == "wait":
                    self._sleep()
                    continue

                try:
                    battle = self.client.get_battle_state()
                except BridgeBusyError:
                    self._emit_status("TRANSITION · CONNECTING")
                    self._sleep()
                    continue

                if not isinstance(battle, dict):
                    battle = {}

                if "inBattle" in battle or "in_battle" in battle:
                    in_battle = bool(battle.get("inBattle", battle.get("in_battle", False)))
                else:
                    in_battle = bool(battle.get("phase") or battle.get("stagePhase"))

                if not in_battle:
                    if speed_applied:
                        self.client.reset_speed()
                        speed_applied = False
                    if in_battle_active:
                        in_battle_active = False
                        if watch_mode == "single":
                            self._emit_status("BATTLE · COMPLETE")
                            return 0
                    self._emit_status("BATTLE · STANDBY")
                    self._sleep()
                    continue

                in_battle_active = True
                if self.cfg.battle.apply_time_scale and not speed_applied:
                    self.client.set_speed(self.cfg.bridge.time_scale)
                    speed_applied = True

                b_round = _extract_round(battle)
                self._emit_status(f"BATTLE · R{b_round}")

                try:
                    outcome = execute_battle_tick(
                        self.client,
                        self.db,
                        self.logger,
                        policy,
                        battle_state=battle,
                        on_status=self._emit_status,
                        pause_check=self.pause_check,
                        wait_if_paused=self._wait_if_paused,
                    )
                except BridgeBusyError:
                    self._emit_status("TRANSITION · CONNECTING")
                    self._sleep()
                    continue

                if outcome == "stopped":
                    self._emit_status("STOPPED")
                    return 0

                if outcome in ("victory", "defeat") and watch_mode == "single":
                    if speed_applied:
                        self.client.reset_speed()
                        speed_applied = False
                    self._emit_status("BATTLE · COMPLETE")
                    return 0

                self._sleep()

            return 0
        except (SpeedHackTrippedError, BridgeError) as exc:
            self.logger.error("Bridge", f"Auto Battle aborted due to bridge/ACTk error: {exc}")
            self._emit_status("BRIDGE ERROR")
            return 1
        finally:
            try:
                self.client.reset_speed()
            except BridgeError:
                pass

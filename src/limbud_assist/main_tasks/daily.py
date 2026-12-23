"""Sequential Daily Routine orchestrator across Main Tab and Mirror Dungeon stages."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.config import AppConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.main_tasks.claims import AutoClaimRunner
from limbud_assist.main_tasks.enkephalin import EnkephalinRunner
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.mirror.runner import MirrorDungeonRunner
from limbud_assist.nav.graph import NavigationGraph, ResolvedLocation
from limbud_assist.nav.navigator import NavStatus, ScreenNavigator
from limbud_assist.nav.ui_graph import resolve_ui_graph, wait_until_not_transitioning


class DailyRoutineRunner:
    """Runs enabled stages: 1. Enkephalin -> 2. Luxcavation (skip) -> 3. Mirror Dungeon -> 4. Auto Claim."""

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
        self.navigator = navigator
        self._default_nav: ScreenNavigator | None = None

    def _get_navigator(self) -> ScreenNavigator:
        if self.navigator is not None:
            return self.navigator
        if self._default_nav is None:
            self._default_nav = ScreenNavigator(NavigationGraph.load_default(), self.client, self.logger)
        return self._default_nav

    def _navigate_to(self, target_node: str, max_nav_steps: int = 10) -> None:
        """Return to `target_node` via ScreenNavigator when live `/ui` indicates a non-barrier screen."""
        if not hasattr(self.client, "get_ui"):
            return
        nav = self._get_navigator()
        steps_taken = 0
        busy_retries = 0
        while steps_taken < max_nav_steps:
            if self.stop_check is not None and self.stop_check():
                return
            ui_payload = wait_until_not_transitioning(
                self.client,
                self.logger,
                max_polls=10,
                poll_interval=self.poll_interval_sec,
                stop_check=self.stop_check,
                on_status=self._emit_status,
            )
            if not isinstance(ui_payload, dict):
                return
            match = resolve_ui_graph(ui_payload, graph=nav.graph)
            if match.in_transition:
                return
            if match.node in (target_node, "Unknown") or match.is_active_run_barrier:
                return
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
            try:
                res = nav.step_toward(target_node, location=loc)
            except BridgeBusyError:
                busy_retries += 1
                self._emit_status("TRANSITION · CONNECTING")
                if busy_retries >= 5:
                    return
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            if res.status == NavStatus.WAIT:
                busy_retries += 1
                if busy_retries >= 10:
                    return
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
                continue
            steps_taken += 1
            if res.status in (NavStatus.ARRIVED, NavStatus.BLOCKED_IN_ACTIVE_RUN, NavStatus.UNREACHABLE, NavStatus.STUCK):
                return
            if self.poll_interval_sec > 0.0:
                time.sleep(self.poll_interval_sec)

    def _emit_status(self, status: str) -> None:
        if self.on_status is not None:
            self.on_status(status)

    def _assert_actk_safe_with_wait(self) -> None:
        for attempt in range(5):
            if self.stop_check is not None and self.stop_check():
                return
            try:
                self.client.assert_actk_safe()
                return
            except BridgeBusyError:
                self._emit_status("TRANSITION · CONNECTING")
                if attempt >= 4:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)

    def _check_pause_or_stop(self) -> bool:
        """Wait while paused; return True if stopped."""
        if self.stop_check is not None and self.stop_check():
            return True
        if self.pause_check is not None:
            while self.pause_check():
                self._emit_status("PAUSED")
                if self.stop_check is not None and self.stop_check():
                    return True
                self._assert_actk_safe_with_wait()
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        self._assert_actk_safe_with_wait()
        return self.stop_check is not None and bool(self.stop_check())

    def run(self) -> int:
        """Execute enabled Daily Routine stages in order; return 0 on clean exit, 1 on error."""
        try:
            # Stage 1: Enkephalin Exchange
            if self._check_pause_or_stop():
                self._emit_status("STOPPED")
                return 0
            if self.cfg.daily.run_enkephalin:
                self._emit_status("DAILY · ENKEPHALIN")
                self.logger.info("Main", "Daily Routine Stage 1: Enkephalin Exchange.")
                self._navigate_to("Lobby")
                res = EnkephalinRunner(
                    self.cfg.enkephalin,
                    self.client,
                    self.logger,
                    poll_interval_sec=self.poll_interval_sec,
                ).run(stop_check=self.stop_check)
                if not res.get("ok", False):
                    return 1

            # Stage 2: Luxcavation (Coming Soon in v1)
            if self._check_pause_or_stop():
                self._emit_status("STOPPED")
                return 0
            if self.cfg.daily.run_luxcavation:
                self._emit_status("DAILY · LUXCAVATION (SKIP)")
                self.logger.info("Main", "Daily Routine Stage 2: Luxcavation is Coming Soon in v1; skipping.")
            else:
                self.logger.info("Main", "Daily Routine Stage 2: Luxcavation disabled (Coming Soon); skipped.")

            # Stage 3: Mirror Dungeon
            if self._check_pause_or_stop():
                self._emit_status("STOPPED")
                return 0
            if self.cfg.daily.run_mirror:
                self._emit_status("DAILY · MIRROR DUNGEON")
                self.logger.info("Main", "Daily Routine Stage 3: Mirror Dungeon.")
                md_code = MirrorDungeonRunner(
                    self.cfg,
                    self.client,
                    self.db,
                    self.logger,
                    on_status=self.on_status,
                    pause_check=self.pause_check,
                    stop_check=self.stop_check,
                    poll_interval_sec=self.poll_interval_sec,
                    navigator=self.navigator,
                ).run()
                if md_code != 0:
                    return 1

            # Stage 4: Auto Claim Rewards
            if self._check_pause_or_stop():
                self._emit_status("STOPPED")
                return 0
            if self.cfg.daily.run_auto_claim:
                self._emit_status("DAILY · AUTO CLAIM")
                self.logger.info("Main", "Daily Routine Stage 4: Auto Claim Rewards.")
                self._navigate_to("Lobby")
                claim_res = AutoClaimRunner(
                    self.cfg.auto_claim,
                    self.client,
                    self.logger,
                    poll_interval_sec=self.poll_interval_sec,
                ).run(stop_check=self.stop_check)
                if not claim_res.get("ok", False):
                    return 1

            self._emit_status("DAILY COMPLETE")
            return 0
        except (SpeedHackTrippedError, BridgeError) as exc:
            self.logger.error("Bridge", f"Daily Routine aborted due to bridge/ACTk error: {exc}")
            try:
                self.client.reset_speed()
            except BridgeError:
                pass
            self._emit_status("BRIDGE ERROR")
            return 1

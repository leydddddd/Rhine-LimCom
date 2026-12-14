"""Sequential Daily Routine orchestrator across Main Tab and Mirror Dungeon stages."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from limbud_assist.bridge.client import BridgeError, SpeedHackTrippedError
from limbud_assist.config import AppConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.main_tasks.claims import AutoClaimRunner
from limbud_assist.main_tasks.enkephalin import EnkephalinRunner
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.mirror.runner import MirrorDungeonRunner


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
    ) -> None:
        self.cfg = cfg
        self.client = client
        self.db = db
        self.logger = logger
        self.on_status = on_status
        self.pause_check = pause_check
        self.stop_check = stop_check
        self.poll_interval_sec = max(0.0, float(poll_interval_sec))

    def _emit_status(self, status: str) -> None:
        if self.on_status is not None:
            self.on_status(status)

    def _check_pause_or_stop(self) -> bool:
        """Wait while paused; return True if stopped."""
        if self.stop_check is not None and self.stop_check():
            return True
        if self.pause_check is not None:
            while self.pause_check():
                self._emit_status("PAUSED")
                if self.stop_check is not None and self.stop_check():
                    return True
                self.client.assert_actk_safe()
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        self.client.assert_actk_safe()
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
                res = EnkephalinRunner(self.cfg.enkephalin, self.client, self.logger).run(
                    stop_check=self.stop_check
                )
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
                claim_res = AutoClaimRunner(self.cfg.auto_claim, self.client, self.logger).run(
                    stop_check=self.stop_check
                )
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

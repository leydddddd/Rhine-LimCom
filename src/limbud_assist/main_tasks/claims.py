"""Auto Claim Reward runner for Battle Pass, Mailbox, Attendance, and MD Achievements."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.config import AutoClaimConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.mirror.achievements import MirrorAchievementClaimer
from limbud_assist.nav.ui_graph import wait_until_not_transitioning


def _pending_count(account: dict[str, Any], keys: tuple[str, ...], nested_keys: tuple[str, ...]) -> int:
    sources: list[dict[str, Any]] = [account]
    for nk in nested_keys:
        sub = account.get(nk)
        if isinstance(sub, dict):
            sources.append(sub)

    best = 0
    for src in sources:
        for key in keys:
            val = src.get(key)
            if val is None:
                continue
            if isinstance(val, bool):
                candidate = 1 if val else 0
            elif isinstance(val, (int, float)):
                candidate = max(0, int(val))
            elif isinstance(val, (list, tuple, dict)):
                candidate = len(val)
            else:
                continue
            if candidate > best:
                best = candidate
    return best


class AutoClaimRunner:
    """Navigates only to enabled reward screens whose live /account count or red-dot > 0."""

    def __init__(
        self,
        cfg: AutoClaimConfig,
        client: Any,
        logger: AssistLogger,
        poll_interval_sec: float = 0.2,
    ) -> None:
        self.cfg = cfg
        self.client = client
        self.logger = logger
        self.poll_interval_sec = max(0.0, float(poll_interval_sec))

    def _assert_actk_safe_with_wait(self, stop_check: Callable[[], bool] | None = None) -> None:
        for attempt in range(5):
            if stop_check is not None and stop_check():
                return
            try:
                self.client.assert_actk_safe()
                return
            except BridgeBusyError:
                if attempt >= 4:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)

    def _get_account_with_wait(self, stop_check: Callable[[], bool] | None = None) -> dict[str, Any]:
        for attempt in range(5):
            if stop_check is not None and stop_check():
                return {}
            try:
                return self.client.get_account()
            except BridgeBusyError:
                if attempt >= 4:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        return {}

    def _click_button_after_transition(
        self,
        path: str,
        text: str,
        stop_check: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        wait_until_not_transitioning(
            self.client,
            self.logger,
            max_polls=10,
            poll_interval=self.poll_interval_sec,
            stop_check=stop_check,
        )
        for attempt in range(3):
            try:
                return self.client.click_button(path=path, text=text)
            except BridgeBusyError:
                if attempt >= 2:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        return {}

    def run(self, stop_check: Callable[[], bool] | None = None) -> dict[str, Any]:
        """Claim all enabled pending rewards while skipping zero-work screens."""
        claimed: list[str] = []
        skipped: list[str] = []

        try:
            if stop_check is not None and stop_check():
                return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}

            self._assert_actk_safe_with_wait(stop_check)
            account = self._get_account_with_wait(stop_check)

            # 1. Battle Pass Missions
            bp_missions_pending = _pending_count(
                account,
                (
                    "bpMissionsCount",
                    "bp_missions_count",
                    "bpMissionsRedDot",
                    "bp_missions_red_dot",
                    "missionRedDot",
                    "mission_red_dot",
                    "claimableMissions",
                    "claimable_missions",
                    "claimableMissionTotal",
                    "claimableDailyCount",
                    "claimableWeeklyCount",
                    "claimableSeasonCount",
                    "hasMissionRedDot",
                    "dailyRedDot",
                    "weeklyRedDot",
                    "seasonRedDot",
                ),
                ("battlePass", "battle_pass", "missions"),
            )
            if self.cfg.bp_missions and bp_missions_pending > 0:
                if stop_check is not None and stop_check():
                    return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}
                self._assert_actk_safe_with_wait(stop_check)
                self._click_button_after_transition("MainUIScene/_battlePassBtn", "BattlePassUIPopup", stop_check)
                self._click_button_after_transition("BattlePassUIPopup/_missionTabBtn", "Mission", stop_check)
                self._click_button_after_transition(
                    "BattlePassUIPopup/_missionClaimAllBtn",
                    "BattlePassMissionRewardAll",
                    stop_check,
                )
                self._click_button_after_transition("BattlePassUIPopup/_closeBtn", "Close", stop_check)
                claimed.append("bp_missions")
                self.logger.info("Main", f"Claimed Battle Pass Missions ({bp_missions_pending} pending).")
            else:
                skipped.append("bp_missions")
                self.logger.info("Main", "Skipping Battle Pass Missions (disabled or 0 pending).")

            # 2. Battle Pass Rewards & EX Levels
            bp_rewards_pending = _pending_count(
                account,
                (
                    "bpRewardsCount",
                    "bp_rewards_count",
                    "bpRewardsRedDot",
                    "bp_rewards_red_dot",
                    "rewardRedDot",
                    "reward_red_dot",
                    "claimableRewards",
                    "claimable_rewards",
                    "exRewardRedDot",
                    "ex_reward_red_dot",
                    "hasRewardRedDot",
                    "isExRewardExist",
                    "isOverLevelRewardRemain",
                ),
                ("battlePass", "battle_pass"),
            )
            if self.cfg.bp_rewards and bp_rewards_pending > 0:
                if stop_check is not None and stop_check():
                    return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}
                self._assert_actk_safe_with_wait(stop_check)
                self._click_button_after_transition("MainUIScene/_battlePassBtn", "BattlePassUIPopup", stop_check)
                self._click_button_after_transition("BattlePassUIPopup/_rewardTabBtn", "Reward", stop_check)
                self._click_button_after_transition(
                    "BattlePassUIPopup/_rewardClaimAllBtn",
                    "BattlePassRewardAll",
                    stop_check,
                )
                self._click_button_after_transition(
                    "BattlePassUIPopup/_exRewardBtn",
                    "BattlePassExLevelReward",
                    stop_check,
                )
                self._click_button_after_transition("BattlePassUIPopup/_closeBtn", "Close", stop_check)
                claimed.append("bp_rewards")
                self.logger.info("Main", f"Claimed Battle Pass Rewards ({bp_rewards_pending} pending).")
            else:
                skipped.append("bp_rewards")
                self.logger.info("Main", "Skipping Battle Pass Rewards (disabled or 0 pending).")

            # 3. Mailbox
            mail_pending = _pending_count(
                account,
                (
                    "claimableMailCount",
                    "claimable_mail_count",
                    "mailCount",
                    "mail_count",
                    "mailboxCount",
                    "mailRedDot",
                    "mail_red_dot",
                    "collectableCount",
                ),
                ("mailbox", "mail"),
            )
            if self.cfg.mail and mail_pending > 0:
                if stop_check is not None and stop_check():
                    return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}
                self._assert_actk_safe_with_wait(stop_check)
                self._click_button_after_transition("MainUIScene/_mailboxBtn", "Mailbox", stop_check)
                self._click_button_after_transition("MailboxPopup/_unsealAllBtn", "UnsealMails", stop_check)
                self._click_button_after_transition("MailboxPopup/_closeBtn", "Close", stop_check)
                claimed.append("mail")
                self.logger.info("Main", f"Claimed Mailbox ({mail_pending} item(s)).")
            else:
                skipped.append("mail")
                self.logger.info("Main", "Skipping Mailbox (disabled or 0 claimable).")

            # 4. Daily Attendance
            attendance_pending = _pending_count(
                account,
                (
                    "attendanceCount",
                    "attendance_count",
                    "attendanceRedDot",
                    "attendance_red_dot",
                    "claimableAttendance",
                    "hasClaimableReward",
                ),
                ("attendance", "attendanceRewardData"),
            )
            if self.cfg.attendance and attendance_pending > 0:
                if stop_check is not None and stop_check():
                    return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}
                self._assert_actk_safe_with_wait(stop_check)
                self._click_button_after_transition("MainUIScene/_attendanceBtn", "Attendance", stop_check)
                self._click_button_after_transition("AttendancePopup/_claimBtn", "Claim", stop_check)
                self._click_button_after_transition("AttendancePopup/_closeBtn", "Close", stop_check)
                claimed.append("attendance")
                self.logger.info("Main", f"Claimed Attendance rewards ({attendance_pending} pending).")
            else:
                skipped.append("attendance")
                self.logger.info("Main", "Skipping Attendance (disabled or 0 pending).")

            # 5. Mirror Dungeon Achievements
            if self.cfg.md_achievements:
                if stop_check is not None and stop_check():
                    return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}
                ach_result = MirrorAchievementClaimer(
                    self.client,
                    self.logger,
                    poll_interval_sec=self.poll_interval_sec,
                ).run(stop_check=stop_check)
                if not ach_result.get("ok", False):
                    return {
                        "ok": False,
                        "claimed": claimed,
                        "skipped": skipped,
                        "error": ach_result.get("error", "Achievement claim failed"),
                    }
                if ach_result.get("claimed"):
                    claimed.append("md_achievements")
                else:
                    skipped.append("md_achievements")
            else:
                skipped.append("md_achievements")
                self.logger.info("Main", "Skipping Mirror Dungeon Achievements (disabled).")

            return {"ok": True, "claimed": claimed, "skipped": skipped}
        except (SpeedHackTrippedError, BridgeError) as exc:
            self.logger.error("Bridge", f"Auto Claim aborted due to bridge/ACTk error: {exc}")
            try:
                self.client.reset_speed()
            except BridgeError:
                pass
            return {"ok": False, "claimed": claimed, "skipped": skipped, "error": str(exc)}

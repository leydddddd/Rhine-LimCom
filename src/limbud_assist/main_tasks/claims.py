"""Auto Claim Reward runner for Battle Pass, Mailbox, Attendance, and MD Achievements."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from limbud_assist.bridge.client import BridgeError, SpeedHackTrippedError
from limbud_assist.config import AutoClaimConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.mirror.achievements import MirrorAchievementClaimer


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

    def __init__(self, cfg: AutoClaimConfig, client: Any, logger: AssistLogger) -> None:
        self.cfg = cfg
        self.client = client
        self.logger = logger

    def run(self, stop_check: Callable[[], bool] | None = None) -> dict[str, Any]:
        """Claim all enabled pending rewards while skipping zero-work screens."""
        claimed: list[str] = []
        skipped: list[str] = []

        try:
            if stop_check is not None and stop_check():
                return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}

            self.client.assert_actk_safe()
            account = self.client.get_account()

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
                self.client.assert_actk_safe()
                self.client.click_button(path="MainUIScene/_battlePassBtn", text="BattlePassUIPopup")
                self.client.click_button(path="BattlePassUIPopup/_missionTabBtn", text="Mission")
                self.client.click_button(
                    path="BattlePassUIPopup/_missionClaimAllBtn",
                    text="BattlePassMissionRewardAll",
                )
                self.client.click_button(path="BattlePassUIPopup/_closeBtn", text="Close")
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
                self.client.assert_actk_safe()
                self.client.click_button(path="MainUIScene/_battlePassBtn", text="BattlePassUIPopup")
                self.client.click_button(path="BattlePassUIPopup/_rewardTabBtn", text="Reward")
                self.client.click_button(
                    path="BattlePassUIPopup/_rewardClaimAllBtn",
                    text="BattlePassRewardAll",
                )
                self.client.click_button(
                    path="BattlePassUIPopup/_exRewardBtn",
                    text="BattlePassExLevelReward",
                )
                self.client.click_button(path="BattlePassUIPopup/_closeBtn", text="Close")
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
                self.client.assert_actk_safe()
                self.client.click_button(path="MainUIScene/_mailboxBtn", text="Mailbox")
                self.client.click_button(path="MailboxPopup/_unsealAllBtn", text="UnsealMails")
                self.client.click_button(path="MailboxPopup/_closeBtn", text="Close")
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
                self.client.assert_actk_safe()
                self.client.click_button(path="MainUIScene/_attendanceBtn", text="Attendance")
                self.client.click_button(path="AttendancePopup/_claimBtn", text="Claim")
                self.client.click_button(path="AttendancePopup/_closeBtn", text="Close")
                claimed.append("attendance")
                self.logger.info("Main", f"Claimed Attendance rewards ({attendance_pending} pending).")
            else:
                skipped.append("attendance")
                self.logger.info("Main", "Skipping Attendance (disabled or 0 pending).")

            # 5. Mirror Dungeon Achievements
            if self.cfg.md_achievements:
                if stop_check is not None and stop_check():
                    return {"ok": True, "claimed": claimed, "skipped": skipped, "reason": "stopped"}
                ach_result = MirrorAchievementClaimer(self.client, self.logger).run(stop_check=stop_check)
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

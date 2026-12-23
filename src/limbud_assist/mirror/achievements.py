"""Mirror Dungeon Achievement reward claimer with strict Lunacy-purchase guardrails."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.nav.ui_graph import wait_until_not_transitioning

FORBIDDEN_ACHIEVEMENT_BUTTON = "btn_purchaseLevel"


def _is_forbidden_button(path: str, text: str) -> bool:
    combined = f"{path} {text}".lower()
    return "btn_purchaselevel" in combined or "purchaselevel" in combined


def _extract_red_dot(payload: Any) -> bool | None:
    if not isinstance(payload, dict):
        return None
    for key in (
        "achievement_red_dot",
        "achievementRedDot",
        "rewardRedDot",
        "reward_red_dot",
        "md_achievement_red_dot",
        "mdAchievementRedDot",
        "_achievementRedDot",
        "_rewardRedDot",
    ):
        if key in payload and payload[key] is not None:
            return bool(payload[key])
    for nested_key in ("mirror", "mirrorDungeon", "achievement", "achievements"):
        nested = payload.get(nested_key)
        found = _extract_red_dot(nested)
        if found is not None:
            return found
    return None


def _find_ui_buttons(ui_snapshot: dict[str, Any], *, keywords: tuple[str, ...]) -> list[dict[str, str]]:
    buttons = ui_snapshot.get("buttons")
    if not isinstance(buttons, list):
        return []
    matches: list[dict[str, str]] = []
    for btn in buttons:
        if not isinstance(btn, dict):
            continue
        path = str(btn.get("path") or btn.get("name") or "")
        text = str(btn.get("text") or btn.get("label") or "")
        if _is_forbidden_button(path, text):
            continue
        haystack = f"{path} {text}".lower()
        if any(kw in haystack for kw in keywords):
            matches.append({"path": path, "text": text})
    return matches


class MirrorAchievementClaimer:
    """Claims pending Mirror Dungeon Achievement rewards without ever spending Lunacy."""

    def __init__(self, client: Any, logger: AssistLogger, poll_interval_sec: float = 0.2) -> None:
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

    def _safe_click_button(self, path: str = "", text: str = "") -> dict[str, Any]:
        if _is_forbidden_button(path, text):
            self.logger.error("MD", f"Blocked forbidden achievement button click: path={path!r}, text={text!r}")
            raise ValueError(f"Refused forbidden button: {FORBIDDEN_ACHIEVEMENT_BUTTON}")
        for attempt in range(3):
            try:
                return self.client.click_button(path=path, text=text)
            except BridgeBusyError:
                if attempt >= 2:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        return {}

    def _has_pending_rewards(self) -> bool:
        for attempt in range(5):
            try:
                account = self.client.get_account()
                flag = _extract_red_dot(account)
                if flag is not None:
                    return flag
                if hasattr(self.client, "get_mirror_state"):
                    mirror = self.client.get_mirror_state()
                    mirror_flag = _extract_red_dot(mirror)
                    if mirror_flag is not None:
                        return mirror_flag
                return False
            except BridgeBusyError:
                if attempt >= 4:
                    raise
                if self.poll_interval_sec > 0.0:
                    time.sleep(self.poll_interval_sec)
        return False

    def run(self, stop_check: Callable[[], bool] | None = None) -> dict[str, Any]:
        """Claim pending Mirror Dungeon achievement rewards if red-dot is active."""
        try:
            if stop_check is not None and stop_check():
                return {"ok": True, "claimed": False, "skipped": True, "reason": "stopped"}

            self._assert_actk_safe_with_wait(stop_check)
            if not self._has_pending_rewards():
                self.logger.info("MD", "No Mirror Dungeon achievement rewards pending; skipping.")
                return {"ok": True, "claimed": False, "skipped": True}

            clicks = 0
            self.logger.info("MD", "Achievement red-dot active; claiming Mirror Dungeon rewards.")

            initial_ui = wait_until_not_transitioning(
                self.client,
                self.logger,
                max_polls=10,
                poll_interval=self.poll_interval_sec,
                stop_check=stop_check,
            )
            open_path = "MirrorDungeonEntranceScrollUIPanel/_achievementBtn"
            if isinstance(initial_ui, dict):
                ach_btns = _find_ui_buttons(
                    initial_ui,
                    keywords=("_achievementbtn", "[button]achievement"),
                )
                if ach_btns:
                    open_path = ach_btns[0]["path"]

            # 1. Open Achievement popup
            self._safe_click_button(
                path=open_path,
                text="Achievements",
            )
            clicks += 1

            if stop_check is not None and stop_check():
                return {"ok": True, "claimed": False, "skipped": True, "reason": "stopped"}
            self._assert_actk_safe_with_wait(stop_check)
            wait_until_not_transitioning(
                self.client,
                self.logger,
                max_polls=10,
                poll_interval=self.poll_interval_sec,
                stop_check=stop_check,
            )

            # 2. Switch to Reward Page via _rewardPageBtn
            self._safe_click_button(
                path="MirrordungeonAchievementUIPopup/_rewardPageBtn",
                text="Reward",
            )
            clicks += 1

            # 3. Inspect UI for claimable buttons (strictly ignoring btn_purchaseLevel) or click Claim All
            claimed_via_ui = False
            if hasattr(self.client, "get_ui"):
                ui = wait_until_not_transitioning(
                    self.client,
                    self.logger,
                    max_polls=10,
                    poll_interval=self.poll_interval_sec,
                    stop_check=stop_check,
                )
                if isinstance(ui, dict):
                    claim_btns = _find_ui_buttons(ui, keywords=("claim", "rewardall", "_claim"))
                    for btn in claim_btns:
                        self._safe_click_button(path=btn["path"], text=btn["text"])
                        clicks += 1
                        claimed_via_ui = True

            if not claimed_via_ui:
                self._safe_click_button(
                    path="MirrordungeonAchievementUIPopup/_claimAllBtn",
                    text="Claim All",
                )
                clicks += 1

            # 4. Dismiss reward modal and close popup
            wait_until_not_transitioning(
                self.client,
                self.logger,
                max_polls=10,
                poll_interval=self.poll_interval_sec,
                stop_check=stop_check,
            )
            self._safe_click_button(
                path="MirrordungeonAchievementUIPopup/RewardModal/_confirmBtn",
                text="Confirm",
            )
            clicks += 1
            close_path = "MirrordungeonAchievementUIPopup/_closeBtn"
            if hasattr(self.client, "get_ui"):
                close_ui = wait_until_not_transitioning(
                    self.client,
                    self.logger,
                    max_polls=10,
                    poll_interval=self.poll_interval_sec,
                    stop_check=stop_check,
                )
                if isinstance(close_ui, dict):
                    back_btns = _find_ui_buttons(
                        close_ui,
                        keywords=("mirrordungeonachievementuipopup/mainpanel", "[button]back"),
                    )
                    for btn in back_btns:
                        if "mirrordungeonachievement" in btn["path"].lower():
                            close_path = btn["path"]
                            break
            self._safe_click_button(
                path=close_path,
                text="Close",
            )
            clicks += 1

            self.logger.info("MD", f"Claimed Mirror Dungeon achievement rewards ({clicks} clicks).")
            return {"ok": True, "claimed": True, "skipped": False, "clicks": clicks}
        except (SpeedHackTrippedError, BridgeError) as exc:
            self.logger.error("Bridge", f"Achievement claim aborted due to bridge/ACTk error: {exc}")
            try:
                self.client.reset_speed()
            except BridgeError:
                pass
            return {"ok": False, "claimed": False, "skipped": False, "error": str(exc)}

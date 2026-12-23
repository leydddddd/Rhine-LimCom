"""Unit tests for Main tab runners (Enkephalin, AutoClaim, DailyRoutine) and MD Achievement Claimer."""

from __future__ import annotations

from typing import Any

import pytest

from limbud_assist.bridge.client import BridgeError, SpeedHackTrippedError
from limbud_assist.config import (
    AppConfig,
    AutoClaimConfig,
    DailyRoutineConfig,
    EnkephalinConfig,
    MirrorConfig,
)
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.main_tasks import AutoClaimRunner, DailyRoutineRunner, EnkephalinRunner
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.mirror.achievements import MirrorAchievementClaimer


class FakeMainClient:
    """In-memory fake bridge client recording UI clicks and supporting ACTk/account state."""

    def __init__(
        self,
        *,
        account: dict[str, Any] | None = None,
        ui: dict[str, Any] | None = None,
        mirror_states: list[dict[str, Any]] | None = None,
        cheat_detected: bool = False,
        raise_on_get_account: Exception | None = None,
    ) -> None:
        self.account: dict[str, Any] = dict(account or {})
        self.ui: dict[str, Any] = dict(ui or {})
        self.mirror_states: list[dict[str, Any]] = list(mirror_states or [{"isCleared": True}])
        self.cheat_detected = cheat_detected
        self.raise_on_get_account = raise_on_get_account
        self.clicks: list[tuple[str, str]] = []
        self.speed_calls: list[float] = []
        self.reset_speed_calls = 0

    def assert_actk_safe(self, health: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.cheat_detected:
            self.reset_speed()
            raise SpeedHackTrippedError("ACTk SpeedHackDetector tripped (isCheatDetected=True).")
        return {"status": "ok", "components": {"speedHackDetector": {"isCheatDetected": False}}}

    def get_account(self) -> dict[str, Any]:
        if self.raise_on_get_account is not None:
            raise self.raise_on_get_account
        return dict(self.account)

    def get_ui(self) -> dict[str, Any]:
        return dict(self.ui)

    def get_mirror_state(self) -> dict[str, Any]:
        if len(self.mirror_states) > 1:
            return dict(self.mirror_states.pop(0))
        return dict(self.mirror_states[0])

    def set_speed(self, scale: float) -> dict[str, Any]:
        self.speed_calls.append(float(scale))
        return {"status": "ok", "targetCoefficient": scale}

    def reset_speed(self) -> dict[str, Any]:
        self.reset_speed_calls += 1
        return {"status": "ok", "targetCoefficient": 1.0}

    def click_button(
        self,
        path: str = "",
        text: str = "",
        fallback_x: int = 0,
        fallback_y: int = 0,
    ) -> dict[str, Any]:
        self.clicks.append((path, text))
        if "ChargeEnkephalinByLunacyPanel/_btnConfirm" in path:
            self.account["lunacyRefillCount"] = int(self.account.get("lunacyRefillCount", 0)) + 1
            self.account["stamina"] = int(self.account.get("stamina", 0)) + 100
        return {"ok": True, "path": path, "text": text}


def test_enkephalin_module_conversion_math_with_reserve_and_cap() -> None:
    logs: list[str] = []
    logger = AssistLogger(on_line=logs.append)
    # (135 - 30) // 20 = 5 convertible, capped to max_modules_per_run=3
    client = FakeMainClient(account={"stamina": 135, "modules": 4, "boxes": 10, "lunacyRefillCount": 0})
    cfg = EnkephalinConfig(
        convert_modules=True,
        reserve_enkephalin=30,
        max_modules_per_run=3,
        lunacy_refill_limit=0,
        allow_enkephalin_box=False,
        box_min_modules=20,
    )

    result = EnkephalinRunner(cfg, client, logger).run()
    assert result["ok"] is True
    assert result["modules_converted"] == 3
    assert result["lunacy_refills"] == 0
    assert result["boxes_used"] == 0
    # 1 open + 2 plus + 1 confirm = 4 clicks in PurchaseEnkephalinModulePopup flow
    assert any("PurchaseEnkephalinModulePopup" in path or "PurchaseEnkephalinModulePopup" in text for path, text in client.clicks)
    assert sum(1 for path, _ in client.clicks if "_btnPlus" in path) == 2
    assert not any("ChargeEnkephalinByLunacyPanel" in p or "ChargeEnkephalinByLunacyPanel" in t for p, t in client.clicks)
    assert not any("EnkephalinBoxPopup" in p or "EnkephalinBoxPopup" in t for p, t in client.clicks)


def test_enkephalin_lunacy_refill_cap_and_zero_guard() -> None:
    logger = AssistLogger()

    # Limit = 0 -> NEVER opens ChargeEnkephalinByLunacyPanel
    client_zero = FakeMainClient(account={"stamina": 0, "modules": 0, "lunacyRefillCount": 0})
    res_zero = EnkephalinRunner(
        EnkephalinConfig(convert_modules=False, lunacy_refill_limit=0),
        client_zero,
        logger,
    ).run()
    assert res_zero["ok"] is True
    assert res_zero["lunacy_refills"] == 0
    assert client_zero.clicks == []

    # Limit = 2, already used 0 -> stops strictly at 2 refills
    client_cap2 = FakeMainClient(account={"stamina": 0, "modules": 0, "lunacyRefillCount": 0})
    res_cap2 = EnkephalinRunner(
        EnkephalinConfig(convert_modules=False, lunacy_refill_limit=2),
        client_cap2,
        logger,
    ).run()
    assert res_cap2["ok"] is True
    assert res_cap2["lunacy_refills"] == 2
    assert client_cap2.account["lunacyRefillCount"] == 2

    # Limit = 2, already used 1 -> only 1 additional refill
    client_partial = FakeMainClient(account={"stamina": 0, "modules": 0, "lunacyRefillCount": 1})
    res_partial = EnkephalinRunner(
        EnkephalinConfig(convert_modules=False, lunacy_refill_limit=2),
        client_partial,
        logger,
    ).run()
    assert res_partial["ok"] is True
    assert res_partial["lunacy_refills"] == 1
    assert client_partial.account["lunacyRefillCount"] == 2


def test_enkephalin_box_only_when_explicitly_allowed_and_below_threshold() -> None:
    logger = AssistLogger()

    # allow_enkephalin_box=False -> NEVER touches boxes
    client_disabled = FakeMainClient(account={"stamina": 0, "modules": 2, "boxes": 5})
    res_disabled = EnkephalinRunner(
        EnkephalinConfig(convert_modules=False, allow_enkephalin_box=False, box_min_modules=10),
        client_disabled,
        logger,
    ).run()
    assert res_disabled["boxes_used"] == 0
    assert client_disabled.clicks == []

    # allow_enkephalin_box=True and modules (3) < box_min_modules (6), boxes=2 -> uses 2 boxes
    client_enabled = FakeMainClient(account={"stamina": 0, "modules": 3, "boxes": 2})
    res_enabled = EnkephalinRunner(
        EnkephalinConfig(convert_modules=False, allow_enkephalin_box=True, box_min_modules=6),
        client_enabled,
        logger,
    ).run()
    assert res_enabled["ok"] is True
    assert res_enabled["boxes_used"] == 2
    assert any("EnkephalinBoxPopup" in p or "EnkephalinBoxPopup" in t for p, t in client_enabled.clicks)


def test_auto_claim_skips_zero_count_and_disabled_categories() -> None:
    logger = AssistLogger()
    client = FakeMainClient(
        account={
            "bpMissionsCount": 3,
            "bpRewardsCount": 0,
            "claimableMailCount": 2,
            "attendanceCount": 1,
            "achievementRedDot": False,
        }
    )
    cfg = AutoClaimConfig(
        bp_missions=True,
        bp_rewards=True,
        mail=True,
        attendance=False,  # disabled despite count=1
        md_achievements=True,
    )

    result = AutoClaimRunner(cfg, client, logger).run()
    assert result["ok"] is True
    assert result["claimed"] == ["bp_missions", "mail"]
    assert set(result["skipped"]) == {"bp_rewards", "attendance", "md_achievements"}
    assert any("BattlePassMissionRewardAll" in text for _, text in client.clicks)
    assert any("UnsealMails" in text for _, text in client.clicks)
    assert not any("BattlePassRewardAll" in text for _, text in client.clicks)
    assert not any("Attendance" in path for path, _ in client.clicks)


def test_mirror_achievement_claimer_guard_and_flow() -> None:
    logger = AssistLogger()

    # Red-dot false -> skips cleanly with zero clicks
    client_skip = FakeMainClient(account={"achievementRedDot": False})
    res_skip = MirrorAchievementClaimer(client_skip, logger).run()
    assert res_skip == {"ok": True, "claimed": False, "skipped": True}
    assert client_skip.clicks == []

    # Red-dot true, UI includes forbidden btn_purchaseLevel -> NEVER clicks btn_purchaseLevel
    client_claim = FakeMainClient(
        account={"achievement_red_dot": True},
        ui={
            "buttons": [
                {"path": "MirrordungeonAchievementUIPopup/btn_purchaseLevel", "text": "Purchase Level"},
                {"path": "MirrordungeonAchievementUIPopup/_claimRewardBtn", "text": "Claim All"},
            ]
        },
    )
    res_claim = MirrorAchievementClaimer(client_claim, logger).run()
    assert res_claim["ok"] is True
    assert res_claim["claimed"] is True
    paths = [p for p, _ in client_claim.clicks]
    assert any("_achievementBtn" in p for p in paths)
    assert any("_rewardPageBtn" in p for p in paths)
    assert any("_claimRewardBtn" in p for p in paths)
    assert not any("btn_purchaseLevel" in p or "purchaselevel" in p.lower() for p in paths)

    # Direct forbidden guard check
    claimer = MirrorAchievementClaimer(client_claim, logger)
    with pytest.raises(ValueError, match="btn_purchaseLevel"):
        claimer._safe_click_button(path="MirrordungeonAchievementUIPopup/btn_purchaseLevel")


def test_daily_routine_executes_stages_in_order_and_honors_stop() -> None:
    logs: list[str] = []
    statuses: list[str] = []
    logger = AssistLogger(on_line=logs.append)
    client = FakeMainClient(
        account={
            "stamina": 40,
            "modules": 5,
            "claimableMailCount": 1,
            "achievementRedDot": False,
        },
        mirror_states=[{"isCleared": True}],
    )
    cfg = AppConfig(
        enkephalin=EnkephalinConfig(convert_modules=True),
        auto_claim=AutoClaimConfig(bp_missions=False, bp_rewards=False, mail=True, attendance=False, md_achievements=False),
        daily=DailyRoutineConfig(run_enkephalin=True, run_luxcavation=True, run_mirror=True, run_auto_claim=True),
        mirror=MirrorConfig(run_count=1, auto_claim_achievements=False),
    )

    code = DailyRoutineRunner(
        cfg,
        client,
        MasterDB(),
        logger,
        on_status=statuses.append,
        poll_interval_sec=0.0,
    ).run()
    assert code == 0

    # Verify exact stage ordering in statuses
    daily_stages = [s for s in statuses if s.startswith("DAILY")]
    assert daily_stages == [
        "DAILY · ENKEPHALIN",
        "DAILY · LUXCAVATION (SKIP)",
        "DAILY · MIRROR DUNGEON",
        "DAILY · AUTO CLAIM",
        "DAILY COMPLETE",
    ]
    assert any("Coming Soon" in line for line in logs)
    assert any("UnsealMails" in text for _, text in client.clicks)

    # Stop check interrupts before Stage 3
    stop_calls = 0

    def stop_on_third() -> bool:
        nonlocal stop_calls
        stop_calls += 1
        return stop_calls >= 3

    statuses_stopped: list[str] = []
    client_stopped = FakeMainClient(account={"stamina": 40, "claimableMailCount": 1})
    code_stopped = DailyRoutineRunner(
        cfg,
        client_stopped,
        MasterDB(),
        AssistLogger(),
        on_status=statuses_stopped.append,
        stop_check=stop_on_third,
        poll_interval_sec=0.0,
    ).run()
    assert code_stopped == 0
    assert "STOPPED" in statuses_stopped
    assert "DAILY · MIRROR DUNGEON" not in statuses_stopped


def test_daily_routine_aborts_cleanly_on_actk_or_bridge_error() -> None:
    logs: list[str] = []
    logger = AssistLogger(on_line=logs.append)
    client = FakeMainClient(cheat_detected=True)
    cfg = AppConfig()

    code = DailyRoutineRunner(cfg, client, MasterDB(), logger, poll_interval_sec=0.0).run()
    assert code == 1
    assert client.reset_speed_calls >= 1
    assert any("[Bridge]" in line and "[ERROR]" in line for line in logs)

    client_err = FakeMainClient(raise_on_get_account=BridgeError("connection refused"))
    code_err = DailyRoutineRunner(cfg, client_err, MasterDB(), AssistLogger(), poll_interval_sec=0.0).run()
    assert code_err == 1
    assert client_err.reset_speed_calls >= 1


def test_daily_routine_navigates_to_lobby_when_on_other_screen() -> None:
    client = FakeMainClient(
        account={"stamina": 40, "modules": 5, "claimableMailCount": 0, "achievementRedDot": False},
        ui={"nav": {"openPanels": ["CHAPTERSELECTIONUIPANEL"]}},
    )

    # First get_ui() returns Drive, second returns Lobby
    ui_steps = [
        {"nav": {"openPanels": ["CHAPTERSELECTIONUIPANEL"]}},
        {"nav": {"openPanels": ["MAINLOBBYUIPANEL"]}},
    ]
    client.get_ui = lambda: dict(ui_steps.pop(0) if len(ui_steps) > 1 else ui_steps[0])  # type: ignore[method-assign]

    cfg = AppConfig(
        enkephalin=EnkephalinConfig(convert_modules=True),
        auto_claim=AutoClaimConfig(bp_missions=False, bp_rewards=False, mail=False, attendance=False, md_achievements=False),
        daily=DailyRoutineConfig(run_enkephalin=True, run_luxcavation=False, run_mirror=False, run_auto_claim=False),
    )

    code = DailyRoutineRunner(cfg, client, MasterDB(), AssistLogger(), poll_interval_sec=0.0).run()
    assert code == 0
    assert ("[Button]Back", "Back") in client.clicks


def test_auto_claim_with_live_nested_account_service_schema() -> None:
    logger = AssistLogger()
    cfg = AutoClaimConfig(
        bp_missions=True,
        bp_rewards=True,
        mail=True,
        attendance=True,
        md_achievements=True,
    )

    # Case 1: Full nested AccountService.cs payload where mailbox.totalCount=5 but collectableCount=0
    client = FakeMainClient(
        account={
            "userInfo": {"stamina": 90, "enkephalin": 90, "maxStamina": 140, "maxEnkephalin": 140},
            "currencies": {"enkephalinModules": 12, "enkephalinBoxes": 3, "totalLunacy": 500, "paidLunacy": 100, "freeLunacy": 400},
            "battlePass": {
                "level": 45,
                "exp": 7,
                "dailyRedDot": False,
                "weeklyRedDot": False,
                "seasonRedDot": False,
                "hasMissionRedDot": True,
                "hasRewardRedDot": True,
                "isExRewardExist": False,
                "isOverLevelRewardRemain": False,
                "claimableDailyCount": 2,
                "claimableWeeklyCount": 1,
                "claimableSeasonCount": 0,
                "claimableMissionTotal": 3,
            },
            "mailbox": {"collectableCount": 0, "totalCount": 5},
            "attendance": {"hasClaimableReward": True},
            "mirrorDungeon": {
                "isRunning": True,
                "isEndDungeon": False,
                "difficulty": "NORMAL",
                "currentFloor": 2,
                "currentNodeId": 14,
                "cost": 250,
                "weeklyBonusRemaining": 2,
                "weeklyBonusTotal": 3,
                "achievementRedDot": True,
            },
        }
    )

    result = AutoClaimRunner(cfg, client, logger).run()
    assert result["ok"] is True
    assert result["claimed"] == ["bp_missions", "bp_rewards", "attendance", "md_achievements"]
    assert result["skipped"] == ["mail"]
    assert not any("UnsealMails" in text for _, text in client.clicks)
    assert any("BattlePassMissionRewardAll" in text for _, text in client.clicks)
    assert any("BattlePassRewardAll" in text for _, text in client.clicks)
    assert any("AttendancePopup/_claimBtn" in path for path, _ in client.clicks)

    # Case 2: claimableMissionTotal=0 must NOT mask hasMissionRedDot=True; collectableCount=2 claims mail
    client_red_dot = FakeMainClient(
        account={
            "battlePass": {
                "level": 50,
                "exp": 0,
                "claimableDailyCount": 0,
                "claimableWeeklyCount": 0,
                "claimableSeasonCount": 0,
                "claimableMissionTotal": 0,
                "dailyRedDot": False,
                "weeklyRedDot": False,
                "seasonRedDot": False,
                "hasMissionRedDot": True,
                "hasRewardRedDot": False,
                "isExRewardExist": False,
                "isOverLevelRewardRemain": True,
            },
            "mailbox": {"collectableCount": 2, "totalCount": 4},
            "attendance": {"hasClaimableReward": False},
            "mirrorDungeon": {"achievementRedDot": False},
        }
    )

    res_red_dot = AutoClaimRunner(cfg, client_red_dot, logger).run()
    assert res_red_dot["ok"] is True
    assert res_red_dot["claimed"] == ["bp_missions", "bp_rewards", "mail"]
    assert set(res_red_dot["skipped"]) == {"attendance", "md_achievements"}


def test_sibling_runners_wait_through_transition_and_bridge_busy() -> None:
    from limbud_assist.bridge.client import BridgeBusyError

    logger = AssistLogger()

    class TransitioningMainClient(FakeMainClient):
        def __init__(self, ui_seq: list[dict[str, Any] | Exception], **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self._ui_seq = list(ui_seq)
            self.health_calls = 0

        def assert_actk_safe(self, health: dict[str, Any] | None = None) -> dict[str, Any]:
            self.health_calls += 1
            if self.health_calls == 1:
                raise BridgeBusyError("GET /health timed out")
            return super().assert_actk_safe(health)

        def get_ui(self) -> dict[str, Any]:
            nxt = self._ui_seq.pop(0) if len(self._ui_seq) > 1 else self._ui_seq[0]
            if isinstance(nxt, Exception):
                raise nxt
            return dict(nxt)

    # 1. EnkephalinRunner waits out BridgeBusyError and fade transition before converting
    enk_client = TransitioningMainClient(
        ui_seq=[
            {"scene": "MainUIScene", "nav": {"inTransition": True}},
            BridgeBusyError("503"),
            {"scene": "MainUIScene", "nav": {"inTransition": False}, "buttons": []},
        ],
        account={"stamina": 40, "modules": 5},
    )
    enk_res = EnkephalinRunner(EnkephalinConfig(convert_modules=True), enk_client, logger, poll_interval_sec=0.0).run()
    assert enk_res["ok"] is True
    assert enk_res["modules_converted"] == 2

    # 2. AutoClaimRunner waits out transition + BridgeBusyError before clicking
    claim_client = TransitioningMainClient(
        ui_seq=[
            {"scene": "MainUIScene", "nav": {"isNetworking": True}},
            {"scene": "MainUIScene", "nav": {"isNetworking": False}},
        ],
        account={"claimableMailCount": 1, "achievementRedDot": False},
    )
    claim_res = AutoClaimRunner(
        AutoClaimConfig(bp_missions=False, bp_rewards=False, mail=True, attendance=False, md_achievements=False),
        claim_client,
        logger,
        poll_interval_sec=0.0,
    ).run()
    assert claim_res["ok"] is True
    assert claim_res["claimed"] == ["mail"]

    # 3. MirrorAchievementClaimer waits out transition before claiming
    ach_client = TransitioningMainClient(
        ui_seq=[
            {"activePanels": [{"kind": "UIPanel", "typeName": "DataDownloadPopupUI", "isOpened": True}]},
            {
                "scene": "MainUIScene",
                "buttons": [{"path": "MirrordungeonAchievementUIPopup/_claimRewardBtn", "text": "Claim All"}],
            },
        ],
        account={"achievementRedDot": True},
    )
    ach_res = MirrorAchievementClaimer(ach_client, logger, poll_interval_sec=0.0).run()
    assert ach_res["ok"] is True
    assert ach_res["claimed"] is True

    # 4. DailyRoutineRunner waits through transition in _navigate_to and BridgeBusyError in assert_actk_safe
    daily_client = TransitioningMainClient(
        ui_seq=[
            {"scene": "LoadingScene"},
            {"scene": "MainUIScene", "nav": {"openPanels": ["CHAPTERSELECTIONUIPANEL"]}},
            {"scene": "MainUIScene", "nav": {"openPanels": ["MAINLOBBYUIPANEL"]}},
        ],
        account={"stamina": 40, "modules": 5, "claimableMailCount": 0, "achievementRedDot": False},
    )
    statuses: list[str] = []
    cfg = AppConfig(
        enkephalin=EnkephalinConfig(convert_modules=True),
        auto_claim=AutoClaimConfig(bp_missions=False, bp_rewards=False, mail=False, attendance=False, md_achievements=False),
        daily=DailyRoutineConfig(run_enkephalin=True, run_luxcavation=False, run_mirror=False, run_auto_claim=False),
    )
    daily_code = DailyRoutineRunner(
        cfg, daily_client, MasterDB(), logger, on_status=statuses.append, poll_interval_sec=0.0
    ).run()
    assert daily_code == 0
    assert "TRANSITION · LOADING" in statuses
    assert ("[Button]Back", "Back") in daily_client.clicks

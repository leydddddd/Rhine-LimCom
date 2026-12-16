"""Unit tests for MirrorDungeonRunner FSM, safety guards, and floor caps."""

from __future__ import annotations

from typing import Any

from limbud_assist.bridge.client import BridgeError, SpeedHackTrippedError
from limbud_assist.config import AppConfig, MirrorConfig, ShopStrategyConfig, TeamProfile
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import EgoGiftMeta, MasterDB, ThemePackMeta
from limbud_assist.mirror.runner import MIRROR_DUNGEON_PROCESS_TYPES, MirrorDungeonRunner


class ScriptedMirrorClient:
    """Deterministic in-memory Direct Bridge double serving scripted /mirror/state & /battle/state."""

    def __init__(
        self,
        *,
        mirror_sequence: list[dict[str, Any]],
        battle_sequence: list[dict[str, Any]] | None = None,
        account: dict[str, Any] | None = None,
        cheat_on_poll: int | None = None,
        bridge_error_on_poll: int | None = None,
    ) -> None:
        self._mirror_seq = list(mirror_sequence)
        self._battle_seq = list(battle_sequence or [{"phase": "WAIT_COMMAND", "round": 1, "clashes": []}])
        self.account = dict(account or {"achievementRedDot": False})
        self.cheat_on_poll = cheat_on_poll
        self.bridge_error_on_poll = bridge_error_on_poll
        self.poll_count = 0

        self.clicks: list[tuple[str, str]] = []
        self.battle_autos: list[tuple[str, bool]] = []
        self.battle_actions: list[dict[str, Any]] = []
        self.speed_calls: list[float] = []
        self.reset_speed_calls = 0

    def assert_actk_safe(self, health: dict[str, Any] | None = None) -> dict[str, Any]:
        self.poll_count += 1
        if self.cheat_on_poll is not None and self.poll_count >= self.cheat_on_poll:
            self.reset_speed()
            raise SpeedHackTrippedError("ACTk SpeedHackDetector tripped (isCheatDetected=True).")
        if self.bridge_error_on_poll is not None and self.poll_count >= self.bridge_error_on_poll:
            raise BridgeError("GET /health timed out")
        return {"status": "ok", "components": {"speedHackDetector": {"isCheatDetected": False}}}

    def get_account(self) -> dict[str, Any]:
        return dict(self.account)

    def get_ui(self) -> dict[str, Any]:
        return {"buttons": []}

    def get_mirror_state(self) -> dict[str, Any]:
        if len(self._mirror_seq) > 1:
            return dict(self._mirror_seq.pop(0))
        return dict(self._mirror_seq[0])

    def get_battle_state(self) -> dict[str, Any]:
        if len(self._battle_seq) > 1:
            return dict(self._battle_seq.pop(0))
        return dict(self._battle_seq[0])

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
        return {"ok": True, "path": path, "text": text}

    def battle_auto(self, mode: str, start_battle: bool = False) -> dict[str, Any]:
        self.battle_autos.append((mode, start_battle))
        return {"ok": True, "mode": mode, "startBattle": start_battle}

    def battle_action(
        self,
        action: str,
        sinner_id: int | None = None,
        slot_index: int = 0,
        target_unit_id: int | None = None,
        target_part_id: int | None = None,
        ego_id: int | None = None,
    ) -> dict[str, Any]:
        self.battle_actions.append(
            {
                "action": action,
                "sinner_id": sinner_id,
                "slot_index": slot_index,
            }
        )
        return {"ok": True, "action": action}


def _build_test_db() -> MasterDB:
    return MasterDB(
        gifts={
            101: EgoGiftMeta(gift_id=101, name="Hellterfly's Dream", tier=2, keyword="Burn"),
            102: EgoGiftMeta(gift_id=102, name="Phlebotomy Pack", tier=2, keyword="Bleed"),
            401: EgoGiftMeta(gift_id=401, name="White Gossypium", tier=3, keyword="Bleed", tags=("blacklisted",)),
        },
        themes={
            501: ThemePackMeta(theme_id=501, name="Faith & Erosion", normal_weight=10.0),
            502: ThemePackMeta(theme_id=502, name="The Evil Defining", normal_weight=50.0),
        },
        preferred_threshold=20.0,
    )


def test_full_mirror_dungeon_lifecycle_and_team_rotation() -> None:
    db = _build_test_db()
    statuses: list[str] = []
    logs: list[str] = []
    logger = AssistLogger(on_line=logs.append)

    cfg = AppConfig(
        mirror=MirrorConfig(
            difficulty="normal",
            run_count=2,
            clash_guard="defend_hopeless",
            auto_claim_achievements=True,
            start_buff_priority=["cost_up"],
            teams=[
                TeamProfile(formation_id=1, name="Burn Squad", enabled=True, primary_archetype="Burn"),
                TeamProfile(formation_id=2, name="Bleed Squad", enabled=True, primary_archetype="Bleed"),
                TeamProfile(formation_id=3, name="Disabled Team", enabled=False, primary_archetype="Poise"),
            ],
            shop=ShopStrategyConfig(cost_reserve=50, max_normal_refresh=0, max_keyword_refresh=0),
        )
    )

    dag_nodes = [
        {"nodeId": 1, "floor": 1, "sector": 0, "encounter": 0, "encounterId": 0, "nextNodes": [2, 3]},
        {"nodeId": 2, "floor": 1, "sector": 1, "encounter": 3, "encounterId": 9001, "nextNodes": [4]},
        {"nodeId": 3, "floor": 1, "sector": 1, "encounter": 2, "encounterId": 9002, "nextNodes": [4]},
        {"nodeId": 4, "floor": 1, "sector": 2, "encounter": 6, "encounterId": 9999, "nextNodes": []},
    ]

    mirror_sequence: list[dict[str, Any]] = [
        # Run 1
        {"phase": "ENTRANCE", "isRunning": False},
        {"floor": 1, "_RemainRewardEvents": [8], "starlight": 100, "startBuffs": [{"id": 11, "code": "cost_up", "cost": 40}]},
        {"floor": 1, "_RemainRewardEvents": [2]},
        {"floor": 1, "_RemainRewardEvents": [1], "offeredGifts": [101, 102]},
        {"floor": 1, "_RemainRewardEvents": [10]},
        # Theme pack refresh then select
        {"floor": 1, "_RemainRewardEvents": [3], "freeThemeRefreshes": 1, "themePacks": [{"tid": 501}]},
        {"floor": 1, "_RemainRewardEvents": [3], "freeThemeRefreshes": 0, "themePacks": [{"tid": 502}]},
        # DAG map node selection (EVENT node 2 > HARD_BATTLE node 3)
        {"floor": 1, "phase": "MAP", "currentNodeId": 1, "nodes": dag_nodes, "cost": 200},
        # Choice event
        {"floor": 1, "phase": "EVENT", "event": {"eventId": 9001, "options": [{"predictedRate": "HIGH", "sin": "Wrath"}, {"predictedRate": "LOW"}]}},
        # Battle (WAIT_COMMAND -> defend_hopeless -> RUN_BATTLE -> END_STAGE)
        {"floor": 1, "phase": "BATTLE"},
        {"floor": 1, "phase": "BATTLE"},
        # Post-battle rewards: BattleRewardCard (6) -> EgoGift (4) -> MountingTrial (5)
        {"floor": 1, "_RemainRewardEvents": [6], "rewardCards": [{"type": "COST"}, {"type": "EGO_GIFT"}]},
        {"floor": 1, "_RemainRewardEvents": [4], "offeredGifts": [401, 101]},
        {"floor": 1, "_RemainRewardEvents": [5], "mountingTrials": [{"giftId": 102, "buffText": "+2 Coin Power"}, {"giftId": 101, "buffText": "+10% Max HP"}]},
        # Shop (buy 101 then leave)
        {"floor": 1, "phase": "SHOP", "cost": 300, "ownedGifts": [], "shop": {"slots": [{"type": "eg", "gift_id": 101, "price": 120, "is_sold_out": False}]}},
        {"floor": 1, "phase": "SHOP", "cost": 180, "ownedGifts": [101], "shop": {"slots": [{"type": "eg", "gift_id": 101, "price": 120, "is_sold_out": True}]}},
        # Clear Run 1
        {"floor": 5, "isCleared": True},
        # Run 2 (rotates to Formation 2 - Bleed Squad)
        {"phase": "ENTRANCE", "isRunning": False},
        {"floor": 1, "_RemainRewardEvents": [2]},
        {"floor": 5, "isCleared": True},
    ]

    battle_sequence = [
        {
            "phase": "WAIT_COMMAND",
            "round": 1,
            "clashes": [
                {"sinnerId": 3, "winrate": "HOPELESS", "isFatal": True},
                {"sinnerId": 4, "winrate": "DOMINATING", "isFatal": False},
            ],
        },
        {"phase": "RUN_BATTLE", "round": 1},
    ]

    client = ScriptedMirrorClient(
        mirror_sequence=mirror_sequence,
        battle_sequence=battle_sequence,
        account={"achievementRedDot": True},
    )

    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        logger,
        on_status=statuses.append,
        poll_interval_sec=0.0,
    ).run()

    assert code == 0
    assert client.speed_calls == [cfg.bridge.time_scale]
    assert client.reset_speed_calls >= 1

    paths = [p for p, _ in client.clicks]
    # Team rotation verified across Run 1 & Run 2; disabled team #3 never chosen
    assert "MirrorDungeonSelectCharacterUI/Formation_1" in paths
    assert "MirrorDungeonSelectCharacterUI/Formation_2" in paths
    assert "MirrorDungeonSelectCharacterUI/Formation_3" not in paths

    # Start buffs, theme refresh + select, DAG node 2, event option 0, shop buy + leave
    assert "SelectStartBonusPanel/Buff_11" in paths
    assert "MirrorDungeonSelectThemeUIPanel/btn_refresh" in paths
    assert "MirrorDungeonSelectThemeUIPanel/Theme_502" in paths
    assert "MirrorDungeonManager/Node_2/btn_node" in paths
    assert "ChoiceEventController/Option_0" in paths
    assert "MirrorDungeonBattleRewardPopup/Card_1" in paths
    assert "SelectEgoGiftPanel/Gift_101" in paths
    assert "SelectEgoGiftWithEnemyBuffPanel/Pair_1" in paths
    assert "MirrorDungeonShopUIController/Slot_101" in paths
    assert "MirrorDungeonShopUIController/btn_leave" in paths

    # Clash guard triggered defend_hopeless for sinner 3
    assert {"action": "defense", "sinner_id": 3, "slot_index": 0} in client.battle_actions
    assert ("win_rate", True) in client.battle_autos

    # Post-run Achievement claimer ran and never touched btn_purchaseLevel
    assert any("_achievementBtn" in p for p in paths)
    assert not any("btn_purchaseLevel" in p for p in paths)
    assert "MD COMPLETE" in statuses


def test_review_focus_2_actk_trip_and_bridge_error_abort_cleanly() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    # 1. ACTk trip mid-run
    logs_actk: list[str] = []
    client_actk = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 1, "phase": "MAP", "nodes": []}],
        cheat_on_poll=2,
    )
    code_actk = MirrorDungeonRunner(
        cfg,
        client_actk,
        db,
        AssistLogger(on_line=logs_actk.append),
        poll_interval_sec=0.0,
    ).run()
    assert code_actk == 1
    assert client_actk.reset_speed_calls >= 1
    assert client_actk.clicks == []
    assert any("[Bridge]" in line and "[ERROR]" in line for line in logs_actk)

    # 2. BridgeError mid-run
    logs_err: list[str] = []
    client_err = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 1, "phase": "MAP", "nodes": []}],
        bridge_error_on_poll=2,
    )
    code_err = MirrorDungeonRunner(
        cfg,
        client_err,
        db,
        AssistLogger(on_line=logs_err.append),
        poll_interval_sec=0.0,
    ).run()
    assert code_err == 1
    assert client_err.reset_speed_calls >= 1
    assert any("[Bridge]" in line and "[ERROR]" in line for line in logs_err)


def test_review_focus_3_infinity_extreme_decline_and_defensive_resume() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    # 1. AskEnterInfinityMirrorFloor (9) -> declined & exits cleanly
    client_inf = ScriptedMirrorClient(mirror_sequence=[{"floor": 5, "_RemainRewardEvents": [9]}])
    assert MirrorDungeonRunner(cfg, client_inf, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert ("AskEnterInfinityMirrorPopup/_btnNo", "No") in client_inf.clicks

    # 2. AskEnterExtremeMirrorFloor (12) -> declined & exits cleanly
    client_ext = ScriptedMirrorClient(mirror_sequence=[{"floor": 10, "_RemainRewardEvents": [12]}])
    assert MirrorDungeonRunner(cfg, client_ext, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert ("AskEnterExtremeMirrorPopup/_btnNo", "No") in client_ext.clicks

    # 3. Resumed Floor 6+ hitting SelectConstraint (11) & RemoveEventBuff (7) -> handled defensively & exits cleanly
    client_resumed = ScriptedMirrorClient(
        mirror_sequence=[
            {"floor": 6, "_RemainRewardEvents": [11], "constraints": [{"risk": 50}, {"risk": 5}]},
            {"floor": 6, "_RemainRewardEvents": [7], "eventBuffs": [{"risk": 10}]},
            {"floor": 6, "isCleared": True},
        ]
    )
    assert MirrorDungeonRunner(cfg, client_resumed, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    paths = [p for p, _ in client_resumed.clicks]
    assert "SelectConstraintPanel/Option_1" in paths
    assert "RemoveEventBuffPanel/Option_0" in paths

    # 4. Stuck repeating SelectConstraint (11) -> breaks defensively without infinite looping
    client_stuck = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 7, "_RemainRewardEvents": [11], "constraints": [{"risk": 5}]}]
    )
    assert (
        MirrorDungeonRunner(cfg, client_stuck, db, AssistLogger(), poll_interval_sec=0.0, max_steps=100).run() == 0
    )
    assert client_stuck.poll_count <= 5


def test_floor_3_early_exit() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, floor_3_exit=True, auto_claim_achievements=False))
    statuses: list[str] = []

    client = ScriptedMirrorClient(
        mirror_sequence=[
            {"floor": 3, "bossCleared": False, "phase": "MAP", "currentNodeId": -1, "nodes": []},
            {"floor": 4, "_RemainRewardEvents": [3], "themePacks": [{"tid": 502}]},
        ]
    )
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(),
        on_status=statuses.append,
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    assert "MD F3 · EARLY EXIT" in statuses
    assert not any("Theme_502" in p for p, _ in client.clicks)
    assert any("MirrorDungeonFloorClearPopup/_btnExit" in p for p, _ in client.clicks)


def test_all_process_types_mapped() -> None:
    assert set(MIRROR_DUNGEON_PROCESS_TYPES.keys()) == set(range(1, 14))


def test_runner_contract_with_live_mirror_service_payloads() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            difficulty="normal",
            run_count=1,
            auto_claim_achievements=False,
        )
    )

    class LiveContractClient(ScriptedMirrorClient):
        def __init__(self, mirror_seq: list[dict[str, Any]], ui_seq: list[dict[str, Any]]) -> None:
            super().__init__(mirror_sequence=mirror_seq)
            self._ui_seq = list(ui_seq)
            self.selected_themes: list[tuple[int, int]] = []

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def select_mirror_theme(self, index: int, theme_id: int) -> dict[str, Any]:
            self.selected_themes.append((index, theme_id))
            return {"ok": True, "index": index, "themeId": theme_id}

    # Starts on Drive, navigates to MirrorDungeonEntrance, enters MD, handles MirrorService schema
    ui_seq = [
        {"nav": {"openPanels": ["CHAPTERSELECTIONUIPANEL"]}},
        {"nav": {"openPanels": ["MIRRORDUNGEONENTRANCESCROLLUIPANEL"]}},
        {
            "buttons": [
                {"path": "MirrorDungeonEntranceScrollUIPanel/button_enter", "name": "button_enter", "interactable": True}
            ]
        },
        {
            "buttons": [
                {"path": "MirrorDungeonSelectCharacterUIPanel/[Toggle]TeamToggle (1)", "interactable": True},
                {"path": "MirrorDungeonSelectCharacterUIPanel/[Script]EnterManager/[Button]StartBattle", "interactable": True},
            ]
        },
        {
            "buttons": [
                {"path": "MirrorDungeonSelectCharacterUIPanel/[Toggle]TeamToggle (1)", "interactable": True},
                {"path": "MirrorDungeonSelectCharacterUIPanel/[Script]EnterManager/[Button]StartBattle", "interactable": True},
            ]
        },
        {"buttons": []},
    ]
    mirror_seq: list[dict[str, Any]] = [
        # Entrance state (dungeonId=-1 even if stale isRunning=True, shop.active=False must NOT trigger shop)
        {"available": True, "isRunning": True, "dungeonId": -1, "shop": {"active": False, "slots": []}},
        {"available": True, "isRunning": False, "dungeonId": -1, "shop": {"active": False, "slots": []}},
        # Formation (proc 2)
        {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "remainRewardEvents": [{"rewardType": "SelectStartCharacter"}]},
        # Theme selection with mixed NORMAL/HARD candidates -> picks NORMAL poolIdx=2 (tid=502) via select_mirror_theme
        {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 2,
            "remainRewardEvents": [{"rewardType": "SelectThemeOfFloor"}],
            "themeSelection": {
                "active": True,
                "panelActive": True,
                "freeRefreshesLeft": 0,
                "refreshButtonPath": "/ThemePanel/btn_refresh",
                "candidates": [
                    {"index": 0, "poolIdx": 7, "tid": 502, "difficulty": "HARD"},
                    {"index": 1, "poolIdx": 2, "tid": 502, "difficulty": "NORMAL"},
                    {"index": 2, "poolIdx": 1, "tid": 501, "difficulty": "NORMAL"},
                ],
            },
        },
        # Map using MirrorService's map.nodes + shop.active=False must go to MAP, not SHOP
        {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 2,
            "currentNodeId": 10,
            "cost": 150,
            "shop": {"active": False, "slots": []},
            "choiceEvent": {"active": False, "options": []},
            "map": {
                "nodes": [
                    {"nodeId": 10, "floor": 2, "sector": 0, "encounter": 0, "nextNodes": [11]},
                    {
                        "nodeId": 11,
                        "floor": 2,
                        "sector": 1,
                        "encounter": 3,
                        "nextNodes": [],
                        "buttonPath": "/Map/Node_11/btn_node",
                    },
                ]
            },
        },
        # Choice event with choiceEvent.active=True & real buttonPath
        {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 2,
            "shop": {"active": False},
            "choiceEvent": {
                "active": True,
                "eventId": 9001,
                "options": [{"buttonPath": "/Choice/Btn0", "predictedRate": "HIGH"}],
            },
        },
        # Battle reward popup with real buttonPath
        {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 2,
            "battleRewardPopup": {
                "active": True,
                "cards": [{"rewardType": "EGO_GIFT", "buttonPath": "/Reward/CardSlot0"}],
            },
        },
        # Shop active=True
        {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 2,
            "cost": 50,
            "shop": {"active": True, "slots": []},
        },
        {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
    ]

    client = LiveContractClient(mirror_seq=mirror_seq, ui_seq=ui_seq)
    code = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0).run()
    assert code == 0

    paths = [p for p, _ in client.clicks]
    assert "[Button]EnterMirrorDungeon/[Rect]Items/[Button]DungeonBanner" in paths
    assert "MirrorDungeonEntranceScrollUIPanel/button_enter" in paths
    assert "MirrorDungeonSelectCharacterUIPanel/[Toggle]TeamToggle (1)" in paths
    assert "MirrorDungeonSelectCharacterUIPanel/[Script]EnterManager/[Button]StartBattle" in paths
    assert client.selected_themes == [(2, 502)]
    assert "/Map/Node_11/btn_node" in paths
    assert "/Choice/Btn0" in paths
    assert "/Reward/CardSlot0" in paths
    assert "MirrorDungeonShopUIController/btn_leave" in paths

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
        entry: dict[str, Any] = {
            "action": action,
            "sinner_id": sinner_id,
            "slot_index": slot_index,
        }
        if ego_id is not None:
            entry["ego_id"] = ego_id
        self.battle_actions.append(entry)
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

    # Clash guard triggered defend_hopeless for sinner 3 and started with auto='none' to preserve Defense
    assert {"action": "defense", "sinner_id": 3, "slot_index": 0} in client.battle_actions
    assert ("win_rate", False) in client.battle_autos
    assert ("none", True) in client.battle_autos
    assert ("win_rate", True) not in client.battle_autos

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
        {
            "nav": {"openPanels": ["MIRRORDUNGEONENTRANCESCROLLUIPANEL"]},
            "buttons": [
                {"path": "MirrorDungeonEntranceScrollUIPanel/button_enter", "name": "button_enter", "interactable": True}
            ],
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


def test_live_v2_overlays_coords_coin_event_narration_and_shop_paths() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(difficulty="normal", run_count=1, auto_claim_achievements=False))

    class LiveV2Client:
        def __init__(self) -> None:
            self.clicks: list[dict[str, Any]] = []
            self.advance_calls = 0
            self.battle_autos: list[tuple[str, bool]] = []
            self.battle_actions: list[dict[str, Any]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Suspended run seen from MainUIScene Entrance -> enters then hits MD_ReEntryPopup
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 0},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 0},
                # Inside MirrorDungeonScene: Map with coords -> StageInfo -> DungeonFormation
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "currentNodeId": 0,
                    "cost": 100,
                    "map": {
                        "nodes": [
                            {"nodeId": 0, "floor": 1, "sector": 0, "encounter": 0, "nextNodes": [1]},
                            {
                                "nodeId": 1,
                                "floor": 1,
                                "sector": 1,
                                "encounter": 3,
                                "nextNodes": [2],
                                "buttonPath": "/Canvas/Node_1/btn_node",
                                "centerX": 512,
                                "centerY": 384,
                                "onScreen": True,
                                "isReachable": True,
                            },
                        ]
                    },
                },
                # StageInfo overlay tick
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 0},
                # DungeonFormation overlay tick
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 0},
                # ChoiceEvent narration advance (options=[] & personalities=[])
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "choiceEvent": {"active": True, "eventId": 9001, "eventType": "COIN_EVENT", "options": [], "personalities": []},
                },
                # ChoiceEvent COIN_EVENT portrait selection (picks highest successRate: sinnerId=4 at 0.88)
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "choiceEvent": {
                        "active": True,
                        "eventId": 9001,
                        "eventType": "COIN_EVENT",
                        "options": [],
                        "personalities": [
                            {"index": 0, "sinnerId": 1, "successRate": 0.45, "cantSelect": False, "buttonPath": "/Choice/P0", "centerX": 200, "centerY": 150},
                            {"index": 1, "sinnerId": 4, "successRate": 0.88, "cantSelect": False, "buttonPath": "/Choice/P1", "centerX": 400, "centerY": 150},
                            {"index": 2, "sinnerId": 5, "successRate": 0.99, "cantSelect": True, "buttonPath": "/Choice/P2", "centerX": 600, "centerY": 150},
                        ],
                    },
                },
                # NetworkErrorPopup tick during run
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 1},
                # EgoGiftInfoPopup tick
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 1},
                # Live BattleRewardPopup & MountingTrial & Shop Leave with live paths
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "battleRewardPopup": {"active": True, "cards": [{"rewardType": "EGO_GIFT", "buttonPath": "/Reward/Card0"}]},
                },
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "egoGiftSelect": {"active": True, "isMountingTrial": True, "items": [{"egoGiftId": 101, "buttonPath": "/Trial/Item0"}]},
                },
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "cost": 10,
                    "shop": {"active": True, "slots": []},
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                # Entrance tick (single get_ui() reused for probe, _ensure_at_entrance, and button_enter resolve)
                {
                    "scene": "MainUIScene",
                    "nav": {"openPanels": ["MIRRORDUNGEONENTRANCESCROLLUIPANEL"]},
                    "buttons": [{"path": "MirrorDungeonEntranceScrollUIPanel/button_enter", "interactable": True}],
                },
                # Overlay check -> MD_ReEntryPopup
                {
                    "scene": "MainUIScene",
                    "buttons": [
                        {"path": "[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]ReEntryPanel/[Button]ConfirmReEnter", "text": "Resume", "interactable": True},
                        {"path": "[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]ReEntryPanel/[Button]StopDungeon", "text": "Give Up", "interactable": True},
                    ],
                },
                # Map tick (no overlay)
                {"scene": "MirrorDungeonScene", "buttons": []},
                # StageInfo tick
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "StageInfoUI/[Button]EnterButton", "text": "To Battle!", "interactable": True}]},
                # DungeonFormation tick
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "DungeonFormationUIPanel (Ver 2.0)/[Script]EnterManager/[Button]StartBattle", "text": "To Battle!", "interactable": True}]},
                # ChoiceEvent narration tick
                {"scene": "MirrorDungeonScene", "buttons": []},
                # ChoiceEvent COIN_EVENT tick + JudgeButton resolve
                {"scene": "MirrorDungeonScene", "buttons": []},
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "ChoiceEventController/JudgeButton/[Button]ButtonPanel", "text": "Commence", "interactable": True}]},
                # NetworkErrorPopup tick
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Retry", "text": "Retry", "interactable": True}]},
                # EgoGiftInfoPopup tick
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "EgoGiftInfoPopup/MainPanel/[Button]ThickBlackBase", "text": "", "interactable": True}]},
                # BattleRewardPopup tick + confirm resolve
                {"scene": "MirrorDungeonScene", "buttons": []},
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "MirrorDungeonBattleRewardCardPopup/Button_Confirm", "text": "Confirm", "interactable": True}]},
                # MountingTrial tick + confirm resolve
                {"scene": "MirrorDungeonScene", "buttons": []},
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm", "text": "Confirm", "interactable": True}]},
                # Shop tick + Leave resolve
                {"scene": "MirrorDungeonScene", "buttons": []},
                {"scene": "MirrorDungeonScene", "buttons": [{"path": "MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel", "text": "Leave", "interactable": True}]},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok", "components": {"speedHackDetector": {"isCheatDetected": False}}}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(
            self,
            path: str = "",
            text: str = "",
            fallback_x: int = 0,
            fallback_y: int = 0,
            target_x: int | None = None,
            target_y: int | None = None,
        ) -> dict[str, Any]:
            self.clicks.append(
                {
                    "path": path,
                    "text": text,
                    "target_x": target_x,
                    "target_y": target_y,
                }
            )
            return {"ok": True}

        def advance_choice_event(self) -> dict[str, Any]:
            self.advance_calls += 1
            return {"ok": True}

    client = LiveV2Client()
    code = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0).run()
    assert code == 0

    clicked_paths = [c["path"] for c in client.clicks]
    assert "[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]ReEntryPanel/[Button]ConfirmReEnter" in clicked_paths
    assert not any("StopDungeon" in p for p in clicked_paths)
    assert "StageInfoUI/[Button]EnterButton" in clicked_paths
    assert "DungeonFormationUIPanel (Ver 2.0)/[Script]EnterManager/[Button]StartBattle" in clicked_paths
    assert "[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Retry" in clicked_paths
    assert "EgoGiftInfoPopup/MainPanel/[Button]ThickBlackBase" in clicked_paths
    assert "MirrorDungeonBattleRewardCardPopup/Button_Confirm" in clicked_paths
    assert "SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm" in clicked_paths
    assert "MirrorDungeonShopUI_Season5/JudgeButton/[Button]ButtonPanel" in clicked_paths
    assert client.advance_calls == 1

    # Map node click passed live target_x/target_y coordinates
    node_clicks = [c for c in client.clicks if c["path"] == "/Canvas/Node_1/btn_node"]
    assert node_clicks == [{"path": "/Canvas/Node_1/btn_node", "text": "Node_1", "target_x": 512, "target_y": 384}]

    # COIN_EVENT picked sinnerId=4 (rate 0.88, skipping cantSelect=True sinnerId=5) and clicked JudgeButton
    p_clicks = [c for c in client.clicks if c["path"] == "/Choice/P1"]
    assert p_clicks == [{"path": "/Choice/P1", "text": "Sinner_4", "target_x": 400, "target_y": 150}]
    assert "ChoiceEventController/JudgeButton/[Button]ButtonPanel" in clicked_paths


def test_runner_handles_reward_popup_give_up_and_confirm() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            claim_rewards_after_run=False,
            save_without_claiming=False,
            auto_claim_achievements=False,
            teams=[TeamProfile(name="Burn", formation_id=1, primary_archetype="Burn")],
        )
    )

    class RewardPopupClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._ui_seq: list[dict[str, Any]] = [
                {
                    "scene": "MainUIScene",
                    "activePanels": [
                        {
                            "kind": "UIPopup",
                            "typeName": "MirrorDungeonRewardPopup_Season4",
                            "popupType": "NONE",
                            "isOpened": True,
                        }
                    ],
                    "buttons": [
                        {
                            "path": "/Canvas/RewardPopup/[Button]Cancel (1)",
                            "name": "[Button]Cancel (1)",
                            "text": "To List",
                            "interactable": True,
                        },
                        {
                            "path": "/Canvas/RewardPopup/[Button]Cancel",
                            "name": "[Button]Cancel",
                            "text": "Give Up Rewards",
                            "interactable": True,
                        },
                    ],
                },
                {
                    "scene": "MainUIScene",
                    "activePanels": [
                        {"kind": "UIPopup", "typeName": "TextOkPopup", "popupType": "TEXT_OK", "isOpened": True}
                    ],
                    "buttons": [
                        {
                            "path": "/Canvas/TextOkPopup/[Button]Ok",
                            "name": "[Button]Ok",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_account(self) -> dict[str, Any]:
            return {"enkephalin": {"modules": 20}}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            return {
                "available": True,
                "isRunning": False,
                "isEndDungeon": True,
                "dungeonId": 0,
                "currentFloor": 2,
                "rewardPopup": {
                    "active": True,
                    "clearedFloor": 2,
                    "moduleConsumption": 5,
                    "battlePassExp": 20,
                    "isConfirmable": True,
                },
            }

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = RewardPopupClient()
    code = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0).run()
    assert code == 0
    assert client.clicks == [
        ("/Canvas/RewardPopup/[Button]Cancel", "Give Up Rewards"),
        ("/Canvas/TextOkPopup/[Button]Ok", "Confirm"),
    ]


def test_runner_handles_reward_popup_to_list_and_claim() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            claim_rewards_after_run=True,
            save_without_claiming=False,
            auto_claim_achievements=False,
            teams=[TeamProfile(name="Burn", formation_id=1, primary_archetype="Burn")],
        )
    )

    class RewardClaimClient:
        def __init__(self, modules: int) -> None:
            self.modules = modules
            self.clicks: list[tuple[str, str]] = []
            self._ui_seq: list[dict[str, Any]] = [
                {
                    "scene": "MainUIScene",
                    "buttons": [
                        {
                            "path": "/Canvas/RewardPopup/[Button]Confirm",
                            "name": "[Button]Confirm",
                            "text": "Claim",
                            "interactable": True,
                        },
                        {
                            "path": "/Canvas/RewardPopup/[Button]Cancel (1)",
                            "name": "[Button]Cancel (1)",
                            "text": "To List",
                            "interactable": True,
                        },
                    ],
                },
                {
                    "scene": "MainUIScene",
                    "activePanels": [
                        {"kind": "UIPopup", "typeName": "ElementListUIPopup", "popupType": "NONE", "isOpened": True}
                    ],
                    "buttons": [
                        {
                            "path": "/Canvas/ElementListUIPopup/[Button]Confirm",
                            "name": "[Button]Confirm",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
                {
                    "scene": "MainUIScene",
                    "activePanels": [
                        {
                            "kind": "UIPopup",
                            "typeName": "BattlePassLevelExpPopup",
                            "popupType": "NONE",
                            "isOpened": True,
                        }
                    ],
                    "buttons": [
                        {
                            "path": "/Canvas/BattlePassLevelExpPopup/[Button]Confirm",
                            "name": "[Button]Confirm",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
                {"scene": "MainUIScene", "activePanels": [], "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_account(self) -> dict[str, Any]:
            return {"enkephalin": {"modules": self.modules}}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            return {
                "available": True,
                "isRunning": False,
                "currentFloor": 3,
                "rewardPopup": {
                    "active": True,
                    "clearedFloor": 3,
                    "moduleConsumption": 5,
                    "battlePassExp": 30,
                    "isConfirmable": True,
                },
            }

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    # Insufficient modules -> To List
    low_mod_client = RewardClaimClient(modules=2)
    assert MirrorDungeonRunner(cfg, low_mod_client, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert low_mod_client.clicks == [("/Canvas/RewardPopup/[Button]Cancel (1)", "To List")]

    # Sufficient modules -> Claim + dismiss ElementListUIPopup & BattlePassLevelExpPopup
    claim_client = RewardClaimClient(modules=10)
    assert MirrorDungeonRunner(cfg, claim_client, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert claim_client.clicks == [
        ("/Canvas/RewardPopup/[Button]Confirm", "Claim"),
        ("/Canvas/ElementListUIPopup/[Button]Confirm", "Confirm"),
        ("/Canvas/BattlePassLevelExpPopup/[Button]Confirm", "Confirm"),
    ]


def test_v4_handle_event_phases_post_commence_and_continue() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class EventClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self.advances = 0

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

        def advance_choice_event(self) -> dict[str, Any]:
            self.advances += 1
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            return {"scene": "MirrorDungeonScene", "buttons": []}

    client = EventClient()
    runner = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0)

    # Step 3: narration wait (no options, no personalities) -> advance_choice_event
    runner._handle_event(
        {
            "choiceEvent": {
                "active": True,
                "eventId": 9001,
                "confirmButtonPath": "/Choice/Confirm",
                "confirmButtonText": "Commence",
                "confirmButtonKind": "judgement",
                "confirmButtonInteractable": False,
                "isResultPhase": False,
                "isPersonalitySelectionActive": False,
                "options": [],
                "personalities": [],
            }
        },
        floor=1,
    )
    assert client.advances == 1
    assert client.clicks == []

    # Step 4: personality selection active -> picks highest successRate non-cantSelect sinner + Commence
    personalities = [
        {"index": 0, "sinnerId": 1, "successRate": 0.99, "isSelected": False, "cantSelect": True, "buttonPath": "/Choice/P0"},
        {"index": 1, "sinnerId": 7, "successRate": 0.85, "isSelected": False, "cantSelect": False, "buttonPath": "/Choice/P1"},
    ]
    runner._handle_event(
        {
            "choiceEvent": {
                "active": True,
                "eventId": 9001,
                "confirmButtonPath": "/Choice/JudgeBtn",
                "confirmButtonText": "Commence",
                "confirmButtonKind": "judgement",
                "confirmButtonInteractable": False,
                "isResultPhase": False,
                "isPersonalitySelectionActive": True,
                "options": [],
                "personalities": personalities,
            }
        },
        floor=1,
    )
    assert client.clicks == [("/Choice/P1", "Sinner_7"), ("/Choice/JudgeBtn", "Commence")]
    client.clicks.clear()

    # Step 4b: sinner already selected + Commence interactable -> clicks Commence only
    runner._handle_event(
        {
            "choiceEvent": {
                "active": True,
                "eventId": 9001,
                "confirmButtonPath": "/Choice/JudgeBtn",
                "confirmButtonText": "Commence",
                "confirmButtonKind": "judgement",
                "confirmButtonInteractable": True,
                "isResultPhase": False,
                "isPersonalitySelectionActive": True,
                "options": [],
                "personalities": [
                    {"index": 1, "sinnerId": 7, "successRate": 0.85, "isSelected": True, "cantSelect": False, "buttonPath": "/Choice/P1"},
                ],
            }
        },
        floor=1,
    )
    assert client.clicks == [("/Choice/JudgeBtn", "Commence")]
    client.clicks.clear()

    # Step 5: post-Commence narration with 12 stale personalities & isPersonalitySelectionActive=False -> advance_choice_event
    runner._handle_event(
        {
            "choiceEvent": {
                "active": True,
                "eventId": 9001,
                "confirmButtonPath": "",
                "confirmButtonText": "",
                "confirmButtonKind": "",
                "confirmButtonInteractable": False,
                "isResultPhase": True,
                "isPersonalitySelectionActive": False,
                "options": [],
                "personalities": personalities,
            }
        },
        floor=1,
    )
    assert client.advances == 2
    assert client.clicks == []

    # Step 5b: Continue button ready -> clicks confirmButtonPath directly
    runner._handle_event(
        {
            "choiceEvent": {
                "active": True,
                "eventId": 9001,
                "confirmButtonPath": "/Choice/ResultConfirm",
                "confirmButtonText": "Continue",
                "confirmButtonKind": "result",
                "confirmButtonInteractable": True,
                "isResultPhase": True,
                "isPersonalitySelectionActive": False,
                "options": [],
                "personalities": personalities,
            }
        },
        floor=1,
    )
    assert client.clicks == [("/Choice/ResultConfirm", "Continue")]
    assert client.advances == 2


def test_v4_get_available_modules_currencies_and_fallbacks() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class AcctClient:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def get_account(self) -> dict[str, Any]:
            return self._payload

    assert MirrorDungeonRunner(cfg, AcctClient({"currencies": {"enkephalinModules": 11}}), db, AssistLogger())._get_available_modules() == 11
    assert MirrorDungeonRunner(cfg, AcctClient({"enkephalinModules": 7}), db, AssistLogger())._get_available_modules() == 7
    assert MirrorDungeonRunner(cfg, AcctClient({"enkephalin": {"modules": 5}}), db, AssistLogger())._get_available_modules() == 5
    assert MirrorDungeonRunner(cfg, AcctClient({"moduleCount": 3}), db, AssistLogger())._get_available_modules() == 3
    assert MirrorDungeonRunner(cfg, AcctClient({"currencies": {"enkephalinModules": True}, "modules": 4}), db, AssistLogger())._get_available_modules() == 4

    # Sibling check: enkephalin._extract_int reads currencies.enkephalinModules / enkephalinBoxes
    from limbud_assist.main_tasks.enkephalin import _extract_int as enk_extract_int

    live_acct = {"currencies": {"enkephalinModules": 11, "enkephalinBoxes": 9}}
    assert enk_extract_int(live_acct, "modules", "enkephalinModules") == 11
    assert enk_extract_int(live_acct, "boxes", "enkephalinBoxes") == 9


def test_v4_fatal_error_popup_pauses_without_clicking_quit_and_ego_info_exact_path() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class FatalUiClient:
        def __init__(self, ui_payload: dict[str, Any], mirror_payload: dict[str, Any]) -> None:
            self.ui_payload = ui_payload
            self.mirror_payload = mirror_payload
            self.clicks: list[tuple[str, str]] = []

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            return dict(self.ui_payload)

        def get_mirror_state(self) -> dict[str, Any]:
            return dict(self.mirror_payload)

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    fatal_ui = {
        "scene": "MirrorDungeonScene",
        "activePanels": [{"kind": "UIPopup", "typeName": "ErrorUI", "path": "/APIRequester/Canvas/NetworkingUI/[Rect]ErrorUI", "isOpened": True}],
        "buttons": [
            {
                "path": "/APIRequester/Canvas/NetworkingUI/[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Report",
                "name": "[Button]Report",
                "text": "Report",
                "interactable": True,
            },
            {
                "path": "/APIRequester/Canvas/NetworkingUI/[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Quit",
                "name": "[Button]Quit",
                "text": "Quit",
                "interactable": True,
            },
        ],
    }

    statuses: list[str] = []
    logs: list[str] = []
    in_run_client = FatalUiClient(fatal_ui, {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1})
    code = MirrorDungeonRunner(
        cfg,
        in_run_client,
        db,
        AssistLogger(on_line=logs.append),
        on_status=statuses.append,
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    assert in_run_client.clicks == []
    assert "PAUSED · ERROR UI" in statuses
    assert any("Non-retryable Limbus ErrorUI" in line for line in logs)

    entrance_client = FatalUiClient(fatal_ui, {"available": False, "isRunning": False})
    statuses2: list[str] = []
    code2 = MirrorDungeonRunner(
        cfg,
        entrance_client,
        db,
        AssistLogger(),
        on_status=statuses2.append,
        poll_interval_sec=0.0,
    ).run()
    assert code2 == 0
    assert entrance_client.clicks == []
    assert "PAUSED · ERROR UI" in statuses2

    # MD_EgoGiftInfoPopup uses exact ThickBlackBase path even when background BattleReward Confirm is present
    overlay_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {
                "path": "/Canvas/MirrorDungeonBattleRewardCardPopup/Button_Confirm",
                "name": "Button_Confirm",
                "text": "Confirm",
                "interactable": True,
            },
            {
                "path": "/Canvas/EgoGiftInfoPopup/MainPanel/[Button]ThickBlackBase",
                "name": "[Button]ThickBlackBase",
                "text": "",
                "interactable": True,
            },
        ],
    }
    gift_client = FatalUiClient(overlay_ui, {"available": True, "isRunning": True, "dungeonId": 1})
    runner = MirrorDungeonRunner(cfg, gift_client, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner._handle_ui_overlays(overlay_ui) is True
    assert gift_client.clicks == [("/Canvas/EgoGiftInfoPopup/MainPanel/[Button]ThickBlackBase", "")]

    # SelectEgoGiftPanel Confirm does not bleed onto background BattleRewardCardPopup/Button_Confirm
    gift_client.clicks.clear()
    runner._handle_process_event(4, {"offeredGifts": [101]}, TeamProfile(primary_archetype="Burn"), floor=1)
    assert not any("BattleRewardCardPopup" in p for p, _ in gift_client.clicks)


def test_round1_defense_and_clash_guard_start_with_auto_none() -> None:
    db = _build_test_db()

    # 1. round1_defense_for_solo=True on round 1 -> defense + battle_auto("none", start_battle=True)
    cfg_solo = AppConfig(
        mirror=MirrorConfig(
            clash_guard="off",
            combat_auto_mode="win_rate",
            teams=[TeamProfile(formation_id=1, name="Solo", round1_defense_for_solo=True)],
        )
    )
    client_solo = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 1, "phase": "BATTLE"}],
        battle_sequence=[{"phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 5}]}],
    )
    runner_solo = MirrorDungeonRunner(cfg_solo, client_solo, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner_solo._handle_battle(cfg_solo.mirror.teams[0], floor=1) is None
    assert client_solo.battle_actions == [{"action": "defense", "sinner_id": 5, "slot_index": 0}]
    assert client_solo.battle_autos == [("win_rate", False), ("none", True)]

    # 2. clash_guard="defend_hopeless" -> defense + battle_auto("none", start_battle=True)
    cfg_guard = AppConfig(
        mirror=MirrorConfig(
            clash_guard="defend_hopeless",
            combat_auto_mode="damage",
            teams=[TeamProfile(formation_id=1, name="Team", combat_auto_mode="damage")],
        )
    )
    client_guard = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 1, "phase": "BATTLE"}],
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 2,
                "clashes": [{"sinnerId": 7, "winrate": "IMPOSSIBLE", "isFatal": True}],
            }
        ],
    )
    runner_guard = MirrorDungeonRunner(cfg_guard, client_guard, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner_guard._handle_battle(cfg_guard.mirror.teams[0], floor=1) is None
    assert client_guard.battle_actions == [{"action": "defense", "sinner_id": 7, "slot_index": 0}]
    assert client_guard.battle_autos == [("damage", False), ("none", True)]

    # 3. Normal turn without defense -> preserves configured auto mode on start
    client_normal = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 1, "phase": "BATTLE"}],
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 2,
                "clashes": [{"sinnerId": 7, "winrate": "DOMINATING", "isFatal": False}],
            }
        ],
    )
    runner_normal = MirrorDungeonRunner(cfg_guard, client_normal, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner_normal._handle_battle(cfg_guard.mirror.teams[0], floor=1) is None
    assert client_normal.battle_actions == []
    assert client_normal.battle_autos == [("damage", False), ("damage", True)]


def test_loading_and_transition_skip_stall_and_map_clicks() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class LoadingClient:
        def __init__(self, ui_seq: list[dict[str, Any]], mirror_seq: list[dict[str, Any]]) -> None:
            self._ui_seq = list(ui_seq)
            self._mirror_seq = list(mirror_seq)
            self.clicks: list[tuple[str, str]] = []

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    dag_map = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "currentFloor": 1,
        "currentNodeId": 1,
        "nodes": [
            {"nodeId": 1, "floor": 1, "sector": 0, "encounter": 0, "nextNodes": [2]},
            {"nodeId": 2, "floor": 1, "sector": 1, "encounter": 1, "nextNodes": []},
        ],
    }
    # 4 LoadingScene ticks + 2 inTransition ticks (> stall_limit=3), then cleared
    ui_seq = [
        {"scene": "LoadingScene", "nav": {"inTransition": False}, "buttons": []},
        {"scene": "LoadingScene", "nav": {"inTransition": False}, "buttons": []},
        {"scene": "LoadingScene", "nav": {"inTransition": False}, "buttons": []},
        {"scene": "LoadingScene", "nav": {"inTransition": False}, "buttons": []},
        {"scene": "MirrorDungeonScene", "nav": {"inTransition": True}, "buttons": []},
        {"scene": "MirrorDungeonScene", "nav": {"inTransition": True}, "buttons": []},
        {"scene": "MirrorDungeonScene", "nav": {"inTransition": False}, "buttons": []},
    ]
    mirror_seq = [dag_map] * 6 + [{"isCleared": True}]
    client = LoadingClient(ui_seq, mirror_seq)
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(),
        poll_interval_sec=0.0,
        stall_limit=3,
    ).run()
    assert code == 0
    # Clear button clicked, NO map node clicked during loading/transition
    assert not any("Node_2" in p for p, _ in client.clicks)
    assert any("ClearUI" in p for p, _ in client.clicks)


def test_battle_scene_and_in_battle_prevent_stall_and_route_to_combat() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class BattleSceneClient:
        def __init__(self, ui_scene: str, mirror_extra: dict[str, Any]) -> None:
            self.ui_scene = ui_scene
            self.mirror_seq = [
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, **mirror_extra},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, **mirror_extra},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, **mirror_extra},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, **mirror_extra},
                {"isCleared": True},
            ]
            self.battle_state_calls = 0
            self.clicks: list[tuple[str, str]] = []

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            return {"scene": self.ui_scene, "nav": {"inTransition": False}, "buttons": []}

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self.mirror_seq) > 1:
                return dict(self.mirror_seq.pop(0))
            return dict(self.mirror_seq[0])

        def get_battle_state(self) -> dict[str, Any]:
            self.battle_state_calls += 1
            return {"phase": "RUN_BATTLE", "round": 1}

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    # Case A: BattleScene from /ui even when /mirror/state has no phase="BATTLE"
    c_scene = BattleSceneClient("BattleScene", {})
    assert MirrorDungeonRunner(cfg, c_scene, db, AssistLogger(), poll_interval_sec=0.0, stall_limit=2).run() == 0
    assert c_scene.battle_state_calls == 4

    # Case B: inBattle=True from /mirror/state even with generic scene
    c_flag = BattleSceneClient("MirrorDungeonScene", {"inBattle": True})
    assert MirrorDungeonRunner(cfg, c_flag, db, AssistLogger(), poll_interval_sec=0.0, stall_limit=2).run() == 0
    assert c_flag.battle_state_calls == 4


def test_login_scene_triggers_navigation_to_entrance() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class LoginFlowClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._ui_seq = [
                {
                    "scene": "LoginScene",
                    "nav": {"inTransition": False, "openPanels": [], "openPopups": []},
                    "buttons": [
                        {
                            "path": "/[Script]LoginSceneManager/[Canvas]/Button_AllCacheClear",
                            "name": "Button_AllCacheClear",
                            "text": "Clear All Caches",
                            "interactable": True,
                        },
                        {
                            "path": "/[Script]LoginSceneManager/[Canvas]/[Trigger]TouchArea",
                            "name": "[Trigger]TouchArea",
                            "text": "Touch to Start",
                            "interactable": True,
                            "centerX": 960,
                            "centerY": 540,
                            "onScreen": True,
                        },
                    ],
                },
                {
                    "scene": "MainUIScene",
                    "nav": {"inTransition": False, "openPanels": ["MAINLOBBYUIPANEL"], "openPopups": []},
                    "buttons": [
                        {"path": "/[Script]LowerMenuButtonSlot (2)", "text": "Drive", "interactable": True},
                    ],
                },
                {
                    "scene": "MainUIScene",
                    "nav": {"inTransition": False, "openPanels": ["CHAPTERSELECTIONUIPANEL"], "openPopups": []},
                    "buttons": [
                        {"path": "/[Button]EnterMirrorDungeon/[Rect]Items/[Button]DungeonBanner", "text": "Mirror Dungeon", "interactable": True},
                    ],
                },
                {
                    "scene": "MainUIScene",
                    "nav": {"inTransition": False, "openPanels": ["MIRRORDUNGEONENTRANCESCROLLUIPANEL"], "openPopups": []},
                    "buttons": [
                        {"path": "MirrorDungeonEntranceScrollUIPanel/button_enter", "text": "Enter", "interactable": True},
                    ],
                },
            ]
            self._mirror_seq = [
                {"available": False, "isRunning": True, "scene": "LoginScene"},
                {"available": True, "isRunning": False, "scene": "MainUIScene"},
                {"available": True, "isRunning": False, "scene": "MainUIScene"},
                {"available": True, "isRunning": False, "scene": "MainUIScene"},
                {"isCleared": True, "scene": "MirrorDungeonScene"},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = LoginFlowClient()
    assert MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    paths = [p for p, _ in client.clicks]
    assert not any("Button_AllCacheClear" in p for p in paths)
    assert any("[Trigger]TouchArea" in p for p in paths)
    assert any("LowerMenuButtonSlot (2)" in p for p in paths)
    assert any("EnterMirrorDungeon" in p for p in paths)
    assert "MirrorDungeonEntranceScrollUIPanel/button_enter" in paths


def test_popup_transition_race_guard_mounting_trial_waits_without_bleeding_confirm() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Team #1", primary_archetype="Burn")],
        )
    )

    class RaceClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Race tick 1: remainRewardEvents already moved to [5], but egoGiftSelect is NOT active yet
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "remainRewardEvents": [{"rewardType": "CheckStageReward_EgoGiftWithEnemyBuff"}],
                    "battleRewardPopup": {"active": False, "cards": []},
                    "egoGiftSelect": {"active": False, "isMountingTrial": False, "items": []},
                },
                # Race tick 2: still closing BattleRewardCardPopup while egoGiftSelect is still inactive
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "remainRewardEvents": [{"rewardType": "CheckStageReward_EgoGiftWithEnemyBuff"}],
                    "battleRewardPopup": {"active": False, "cards": []},
                    "egoGiftSelect": {"active": True, "isMountingTrial": False, "items": []},
                },
                # Ready tick: Mounting Trial panel is active with items
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 1,
                    "remainRewardEvents": [{"rewardType": "CheckStageReward_EgoGiftWithEnemyBuff"}],
                    "egoGiftSelect": {
                        "active": True,
                        "isMountingTrial": True,
                        "items": [
                            {"egoGiftId": 102, "buttonPath": "SelectEgoGiftWithEnemyBuffPanel/Item_0"},
                            {"egoGiftId": 101, "buttonPath": "SelectEgoGiftWithEnemyBuffPanel/Item_1"},
                        ],
                    },
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                # Still-closing MirrorDungeonBattleRewardCardPopup visible on race tick 1
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {
                            "path": "MirrorDungeonBattleRewardCardPopup/PanelGroup/PopupBase/Button_Confirm",
                            "name": "Button_Confirm",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
                # Still-closing MirrorDungeonBattleRewardCardPopup visible on race tick 2
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {
                            "path": "MirrorDungeonBattleRewardCardPopup/PanelGroup/PopupBase/Button_Confirm",
                            "name": "Button_Confirm",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
                # Ready tick: SelectEgoGiftWithEnemyBuffPanel confirm visible
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {
                            "path": "SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm",
                            "name": "[Button]Confirm",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {
                            "path": "SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm",
                            "name": "[Button]Confirm",
                            "text": "Confirm",
                            "interactable": True,
                        }
                    ],
                },
                {"scene": "MirrorDungeonScene", "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = RaceClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    # Must NEVER bleed onto MirrorDungeonBattleRewardCardPopup/Button_Confirm
    assert not any("BattleRewardCardPopup" in p for p, _ in client.clicks)
    assert ("SelectEgoGiftWithEnemyBuffPanel/Item_1", "Pair_1") in client.clicks
    assert ("SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm", "") in client.clicks
    assert any("Waiting for SelectEgoGiftWithEnemyBuffPanel to open" in line for line in logs)


def test_season5_shop_multistep_flow_completes_without_stalls() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=50,
                max_normal_refresh=0,
                max_keyword_refresh=1,
                do_not_enhance=True,
                do_not_fuse=True,
                skill_replacement=False,
                do_not_sell=True,
            ),
        )
    )

    gift_slot_path = (
        "MirrorDungeonShopUI_Season5/[Rect]ShopUI/[Script]ProductListScrollView/rect_shop/"
        "Scroll View/Viewport/Buttons/DungeonShop_ProductItem_Season5_EgoGift (1)"
    )
    kw_burn_btn = (
        "[Rect]MirrorDungeonKeywordRefreshPopup/MainPanel/Grid/[Button]MirrorDungeonKeywordButton (0)"
    )
    kw_confirm_btn = "[Rect]MirrorDungeonKeywordRefreshPopup/MainPanel/[Button]Confirm"
    purchase_confirm_btn = "[Rect]EgoGiftPurchasePopup/MainPanel/[Button]Confirm"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    ok_leave_btn = "TextOkPopup Variant/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok"

    base_shop_buttons = [
        {"path": "MirrorDungeonShopUI_Season5/Item_RefreshKeyword", "text": "Keyword Refresh", "interactable": True},
        {"path": gift_slot_path, "name": "DungeonShop_ProductItem_Season5_EgoGift (1)", "text": "", "interactable": True},
        {"path": leave_btn, "text": "Leave", "interactable": True},
    ]

    class Season5ShopClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Step 1: free keyword refresh available -> click Item_RefreshKeyword
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "cost": 300,
                    "ownedGiftIds": [],
                    "shop": {
                        "active": True,
                        "refreshCount": 0,
                        "fre": 0,
                        "fkre": 1,
                        "slots": [],
                    },
                },
                # Step 2: MirrorDungeonKeywordRefreshPopup open -> Burn + Refresh
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "cost": 300,
                    "ownedGiftIds": [],
                    "shop": {
                        "active": True,
                        "refreshCount": 0,
                        "fre": 0,
                        "fkre": 1,
                        "slots": [],
                    },
                },
                # Step 3: Burn gift 101 now stocked with live buttonPath -> click slot
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "cost": 300,
                    "ownedGiftIds": [],
                    "shop": {
                        "active": True,
                        "refreshCount": 1,
                        "keywordRefreshesUsed": 1,
                        "fre": 0,
                        "fkre": 0,
                        "slots": [
                            {
                                "type": "eg",
                                "giftId": 101,
                                "price": 120,
                                "isSoldOut": False,
                                "buttonPath": gift_slot_path,
                            }
                        ],
                    },
                },
                # Step 4: EgoGiftPurchasePopup open -> Purchase
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "cost": 300,
                    "ownedGiftIds": [],
                    "shop": {
                        "active": True,
                        "refreshCount": 1,
                        "keywordRefreshesUsed": 1,
                        "fre": 0,
                        "fkre": 0,
                        "slots": [
                            {
                                "type": "eg",
                                "giftId": 101,
                                "price": 120,
                                "isSoldOut": False,
                                "buttonPath": gift_slot_path,
                            }
                        ],
                    },
                },
                # Step 5: Purchased! Sold out -> click Leave
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "cost": 180,
                    "ownedGiftIds": [101],
                    "shop": {
                        "active": True,
                        "refreshCount": 1,
                        "keywordRefreshesUsed": 1,
                        "fre": 0,
                        "fkre": 0,
                        "slots": [
                            {
                                "type": "eg",
                                "giftId": 101,
                                "price": 120,
                                "isSoldOut": True,
                                "buttonPath": gift_slot_path,
                            }
                        ],
                    },
                },
                # Step 6: TextOkPopup open -> confirm Leave
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "cost": 180,
                    "ownedGiftIds": [101],
                    "shop": {
                        "active": True,
                        "refreshCount": 1,
                        "keywordRefreshesUsed": 1,
                        "fre": 0,
                        "fkre": 0,
                        "slots": [],
                    },
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {
                            "path": "[Rect]MirrorDungeonKeywordRefreshPopup/MainPanel/Grid/[Button]MirrorDungeonKeywordButton (1)",
                            "text": "Bleed",
                            "interactable": True,
                        },
                        {"path": kw_burn_btn, "text": "Burn", "interactable": True},
                        {"path": kw_confirm_btn, "text": "Refresh", "interactable": True},
                    ],
                },
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": purchase_confirm_btn, "text": "Purchase", "interactable": True}],
                },
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": ok_leave_btn, "text": "Confirm", "interactable": True}],
                },
                {"scene": "MirrorDungeonScene", "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = Season5ShopClient()
    logs: list[str] = []
    # Use a tight stall_limit=2 to confirm open popup / cost / refreshCount changes prevent false stalls
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
        stall_limit=2,
    ).run()
    assert code == 0
    assert not any("State stalled" in line for line in logs)
    assert client.clicks[:7] == [
        ("MirrorDungeonShopUI_Season5/Item_RefreshKeyword", "Burn"),
        (kw_burn_btn, "Burn"),
        (kw_confirm_btn, "Refresh"),
        (gift_slot_path, "101"),
        (purchase_confirm_btn, "Purchase"),
        (leave_btn, "Leave"),
        (ok_leave_btn, "Confirm"),
    ]


def test_config_allows_formation_id_zero(tmp_path: Any) -> None:
    from limbud_assist.config import load_config, save_config

    cfg = AppConfig(
        mirror=MirrorConfig(
            teams=[TeamProfile(formation_id=0, name="Team #1", primary_archetype="Burn")]
        )
    )
    cfg_path = tmp_path / "config.yaml"
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded.mirror.teams[0].formation_id == 0


def test_runner_tracks_per_shop_node_refresh_counters() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=50,
                max_normal_refresh=1,
                max_keyword_refresh=1,
                do_not_enhance=True,
                do_not_fuse=True,
                skill_replacement=False,
                do_not_sell=True,
            ),
        )
    )

    kw_burn_btn = "[Rect]MirrorDungeonKeywordRefreshPopup/MainPanel/Grid/[Button]MirrorDungeonKeywordButton (0)"
    kw_confirm_btn = "[Rect]MirrorDungeonKeywordRefreshPopup/MainPanel/[Button]Confirm"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    ok_leave_btn = "TextOkPopup Variant/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok"
    base_shop_buttons = [
        {"path": "MirrorDungeonShopUI_Season5/Item_RefreshKeyword", "text": "Keyword Refresh", "interactable": True},
        {"path": "MirrorDungeonShopUI_Season5/Item_Refresh", "text": "Refresh", "interactable": True},
        {"path": leave_btn, "text": "Leave", "interactable": True},
    ]

    class PerNodeShopClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            # NOTE: mirror payloads deliberately omit keywordRefreshesUsed / normalRefreshesUsed,
            # matching live MirrorService.cs output.
            self._mirror_seq: list[dict[str, Any]] = [
                # Shop node (2, 5): step 1 opens keyword refresh popup (paid, fkre=0)
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 5, "cost": 300, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 0, "fre": 0, "fkre": 0, "slots": []},
                },
                # Shop node (2, 5): step 2 confirms popup -> keyword usage becomes 1
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 5, "cost": 300, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 0, "fre": 0, "fkre": 0, "slots": []},
                },
                # Shop node (2, 5): step 3 must NOT keyword-refresh again; falls back to normal refresh (count -> 1)
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 5, "cost": 240, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 1, "fre": 0, "fkre": 0, "slots": []},
                },
                # Shop node (2, 5): step 4 must NOT refresh again; leaves shop
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 5, "cost": 200, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 2, "fre": 0, "fkre": 0, "slots": []},
                },
                # Shop node (2, 5): step 5 confirms TextOkPopup
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 5, "cost": 200, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 2, "fre": 0, "fkre": 0, "slots": []},
                },
                # Different shop node (2, 9): fresh counter -> allowed 1 paid keyword refresh again
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 9, "cost": 300, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 0, "fre": 0, "fkre": 0, "slots": []},
                },
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 9, "cost": 300, "ownedGiftIds": [],
                    "shop": {"active": True, "refreshCount": 0, "fre": 0, "fkre": 0, "slots": []},
                },
                # Shop node (2, 9): now keyword=1, stocks Burn gift 101 -> buys instead of re-refreshing
                {
                    "available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 2,
                    "currentNodeId": 9, "cost": 240, "ownedGiftIds": [],
                    "shop": {
                        "active": True, "refreshCount": 1, "fre": 0, "fkre": 0,
                        "slots": [{"type": "eg", "giftId": 101, "price": 120, "isSoldOut": False}],
                    },
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {"path": kw_burn_btn, "text": "Burn", "interactable": True},
                        {"path": kw_confirm_btn, "text": "Refresh", "interactable": True},
                    ],
                },
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": ok_leave_btn, "text": "Confirm", "interactable": True}],
                },
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {"path": kw_burn_btn, "text": "Burn", "interactable": True},
                        {"path": kw_confirm_btn, "text": "Refresh", "interactable": True},
                    ],
                },
                {"scene": "MirrorDungeonScene", "buttons": list(base_shop_buttons)},
                {"scene": "MirrorDungeonScene", "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = PerNodeShopClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
        stall_limit=2,
    ).run()
    assert code == 0
    assert not any("State stalled" in line for line in logs)
    assert client.clicks == [
        # Node (2, 5): 1 paid keyword refresh (open + confirm = count 1), then 1 normal refresh, then leave
        ("MirrorDungeonShopUI_Season5/Item_RefreshKeyword", "Burn"),
        (kw_burn_btn, "Burn"),
        (kw_confirm_btn, "Refresh"),
        ("MirrorDungeonShopUI_Season5/Item_Refresh", "Refresh"),
        (leave_btn, "Leave"),
        (ok_leave_btn, "Confirm"),
        # Node (2, 9): fresh per-node counter allows 1 paid keyword refresh, then buys gift 101
        ("MirrorDungeonShopUI_Season5/Item_RefreshKeyword", "Burn"),
        (kw_burn_btn, "Burn"),
        (kw_confirm_btn, "Refresh"),
        ("MirrorDungeonShopUIController/Slot_101", "101"),
        # Final isCleared=True poll
        ("MirrorDungeonClearUI/_btnClaim", "Claim"),
        ("MirrorDungeonClearUI/_btnConfirm", "Confirm"),
    ]


def test_runner_respects_is_networking_and_in_transition_without_double_click_or_stall() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
        )
    )
    start_battle_path = "DungeonFormationUIPanel (Ver 2.0)/[Script]EnterManager/[Button]StartBattle"
    formation_buttons = [
        {"path": start_battle_path, "name": "[Button]StartBattle", "text": "To Battle!", "interactable": True},
    ]

    class NetworkingWaitClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "currentNodeId": 2},
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                # Poll 1: idle -> clicks StartBattle once
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": False, "inTransition": False}, "buttons": formation_buttons},
                # Polls 2-4: isNetworking=True (exceeds stall_limit=2) -> must NOT click or stall
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": True, "inTransition": False}, "buttons": formation_buttons},
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": True, "inTransition": False}, "buttons": formation_buttons},
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": True, "inTransition": False}, "buttons": formation_buttons},
                # Polls 5-7: inTransition=True (exceeds stall_limit=2) -> must NOT click or stall
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": False, "inTransition": True}, "buttons": formation_buttons},
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": False, "inTransition": True}, "buttons": formation_buttons},
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": False, "inTransition": True}, "buttons": formation_buttons},
                # Poll 8: cleared
                {"scene": "MirrorDungeonScene", "nav": {"isNetworking": False, "inTransition": False}, "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = NetworkingWaitClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
        stall_limit=2,
    ).run()
    assert code == 0
    assert not any("State stalled" in line for line in logs)
    start_clicks = [c for c in client.clicks if "StartBattle" in c[0]]
    assert start_clicks == [(start_battle_path, "To Battle!")]


def test_map_reenters_uncleared_current_node_when_next_node_locked() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
        )
    )
    node_20101_path = "MirrorDungeonManager/Node_20101/[Button]Node"
    node_20200_path = "MirrorDungeonManager/Node_20200/[Button]Node"
    node_20202_path = "MirrorDungeonManager/Node_20202/[Button]Node"

    class ResumeMapClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Case 1: explicit isInteractable flags (20101 open, 20200/20202 locked)
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "currentNodeId": 20101,
                    "map": {
                        "nodes": [
                            {
                                "nodeId": 20101,
                                "floor": 2,
                                "sector": 1,
                                "encounter": 2,
                                "nextNodes": [20200, 20202],
                                "buttonPath": node_20101_path,
                                "centerX": 400,
                                "centerY": 500,
                                "isInteractable": True,
                            },
                            {
                                "nodeId": 20200,
                                "floor": 2,
                                "sector": 2,
                                "encounter": 3,
                                "nextNodes": [],
                                "buttonPath": node_20200_path,
                                "centerX": 700,
                                "centerY": 400,
                                "isInteractable": False,
                            },
                            {
                                "nodeId": 20202,
                                "floor": 2,
                                "sector": 2,
                                "encounter": 2,
                                "nextNodes": [],
                                "buttonPath": node_20202_path,
                                "centerX": 700,
                                "centerY": 600,
                                "isInteractable": False,
                            },
                        ]
                    },
                },
                # Case 2: isInteractable omitted, but live UI only exposes 20101 [Button]Node as interactable
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 2,
                    "currentNodeId": 20101,
                    "map": {
                        "nodes": [
                            {
                                "nodeId": 20101,
                                "floor": 2,
                                "sector": 1,
                                "encounter": 2,
                                "nextNodes": [20200],
                                "buttonPath": node_20101_path,
                                "centerX": 400,
                                "centerY": 500,
                            },
                            {
                                "nodeId": 20200,
                                "floor": 2,
                                "sector": 2,
                                "encounter": 3,
                                "nextNodes": [],
                                "buttonPath": node_20200_path,
                                "centerX": 700,
                                "centerY": 400,
                            },
                        ]
                    },
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                {"scene": "MirrorDungeonScene", "buttons": []},
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {
                            "path": node_20101_path,
                            "name": "[Button]Node",
                            "text": "",
                            "interactable": True,
                            "centerX": 400,
                            "centerY": 500,
                        },
                        {
                            "path": node_20200_path,
                            "name": "[Button]Node",
                            "text": "",
                            "interactable": False,
                            "centerX": 700,
                            "centerY": 400,
                        },
                    ],
                },
                {"scene": "MirrorDungeonScene", "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = ResumeMapClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    assert (node_20101_path, "Node_20101") == client.clicks[0]
    assert (node_20101_path, "Node_20101") == client.clicks[1]
    assert not any("20200" in p or "20202" in p for p, _ in client.clicks)
    assert any("Current node #20101 is still uncleared/interactable; re-entering." in line for line in logs)


def test_coinlocker_ego_gift_panel_selects_and_confirms() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
        )
    )
    coin_item_1 = "SelectEgoGiftPanel_CoinLocker/ScrollView/Content/SelectEgoItem_CoinLocker (1)"
    coin_item_2 = "SelectEgoGiftPanel_CoinLocker/ScrollView/Content/SelectEgoItem_CoinLocker (2)"
    coin_confirm = "SelectEgoGiftPanel_CoinLocker/[Button]Confirm"

    class CoinLockerClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Case A: bridge emits empty items[], live UI exposes SelectEgoGiftScrollViewItem buttons
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 4,
                    "currentNodeId": 40101,
                    "remainRewardEvents": [4],
                    "egoGiftSelect": {"active": True, "isMountingTrial": False, "items": []},
                },
                # Case B: bridge emits extracted CoinLocker items[] with egoGiftIds
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 4,
                    "currentNodeId": 40102,
                    "remainRewardEvents": [4],
                    "egoGiftSelect": {
                        "active": True,
                        "isMountingTrial": False,
                        "items": [
                            {"index": 0, "egoGiftId": 102, "buttonPath": coin_item_1},
                            {"index": 1, "egoGiftId": 101, "buttonPath": coin_item_2},
                        ],
                    },
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui = {
                "scene": "MirrorDungeonScene",
                "buttons": [
                    {
                        "path": coin_item_1,
                        "name": "SelectEgoItem_CoinLocker (1)",
                        "slotType": "SelectEgoGiftScrollViewItem",
                        "text": "Phlebotomy Pack",
                        "interactable": True,
                    },
                    {
                        "path": coin_item_2,
                        "name": "SelectEgoItem_CoinLocker (2)",
                        "slotType": "SelectEgoGiftScrollViewItem",
                        "text": "Hellterfly's Dream",
                        "interactable": True,
                    },
                    {
                        "path": coin_confirm,
                        "name": "[Button]Confirm",
                        "text": "Select",
                        "interactable": True,
                    },
                ],
            }

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            return dict(self._ui)

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = CoinLockerClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    assert not any("Waited" in line for line in logs)
    assert client.clicks[:4] == [
        (coin_item_1, "Phlebotomy Pack"),
        (coin_confirm, ""),
        (coin_item_2, "101"),
        (coin_confirm, ""),
    ]


def test_post_confirm_cooldown_prevents_duplicate_proc_clicks(monkeypatch: Any) -> None:
    import limbud_assist.mirror.runner as runner_mod

    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
        )
    )
    fake_now = [100.0]
    monkeypatch.setattr(runner_mod.time, "monotonic", lambda: fake_now[0])
    monkeypatch.setattr(runner_mod.time, "sleep", lambda _s: None)

    card_path = "MirrorDungeonBattleRewardCardPopup/Card_0"
    br_confirm = "MirrorDungeonBattleRewardCardPopup/PanelGroup/PopupBase/Button_Confirm"
    pair_path = "SelectEgoGiftWithEnemyBuffPanel/Pair_0"
    mt_confirm = "SelectEgoGiftWithEnemyBuffPanel/[Button]Confirm"

    br_state = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "currentFloor": 4,
        "currentNodeId": 40101,
        "remainRewardEvents": [6],
        "battleRewardPopup": {
            "active": True,
            "cards": [{"index": 0, "rewardType": "EGO_GIFT", "buttonPath": card_path}],
        },
    }
    mt_state = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "currentFloor": 4,
        "currentNodeId": 40101,
        "remainRewardEvents": [5],
        "egoGiftSelect": {
            "active": True,
            "isMountingTrial": True,
            "items": [{"index": 0, "egoGiftId": 101, "enemyBuffDesc": "+5% HP", "buttonPath": pair_path}],
        },
    }

    class CooldownClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._idx = 0
            self._timeline: list[tuple[float, dict[str, Any], dict[str, Any]]] = [
                # t=100.0: proc 6 fires once
                (100.0, br_state, {"scene": "MirrorDungeonScene", "buttons": [{"path": br_confirm, "text": "Confirm", "interactable": True}]}),
                # t=100.5 & 101.0: same proc 6 within 2.5s -> must NOT re-click or trip stall_limit=2
                (100.5, br_state, {"scene": "MirrorDungeonScene", "buttons": [{"path": br_confirm, "text": "Confirm", "interactable": True}]}),
                (101.0, br_state, {"scene": "MirrorDungeonScene", "buttons": [{"path": br_confirm, "text": "Confirm", "interactable": True}]}),
                # t=102.6: cooldown expired -> proc 6 allowed to retry
                (102.6, br_state, {"scene": "MirrorDungeonScene", "buttons": [{"path": br_confirm, "text": "Confirm", "interactable": True}]}),
                # t=102.7: proc changes immediately to 5 -> fires without waiting
                (102.7, mt_state, {"scene": "MirrorDungeonScene", "buttons": [{"path": mt_confirm, "text": "Confirm", "interactable": True}]}),
                # t=103.2: same proc 5 within 2.5s -> suppressed
                (103.2, mt_state, {"scene": "MirrorDungeonScene", "buttons": [{"path": mt_confirm, "text": "Confirm", "interactable": True}]}),
                # cleared
                (104.0, {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur_idx = min(self._idx, len(self._timeline) - 1)
            ts, state, _ = self._timeline[self._cur_idx]
            self._idx += 1
            fake_now[0] = ts
            return dict(state)

        def get_ui(self) -> dict[str, Any]:
            _, _, ui = self._timeline[self._cur_idx]
            return dict(ui)

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = CooldownClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.001,
        stall_limit=2,
    ).run()
    assert code == 0
    assert not any("Waited" in line for line in logs)
    assert client.clicks[:6] == [
        (card_path, "Card_0"),
        (br_confirm, ""),
        (card_path, "Card_0"),
        (br_confirm, ""),
        (pair_path, "Pair_0"),
        (mt_confirm, ""),
    ]


def test_season5_shop_fuse_roll_leaves_cleanly_and_closes_combine_modal() -> None:
    db = MasterDB(
        gifts={
            301: EgoGiftMeta(gift_id=301, name="Off A", tier=1, keyword="Sinking"),
            302: EgoGiftMeta(gift_id=302, name="Off B", tier=1, keyword="Rupture"),
            303: EgoGiftMeta(gift_id=303, name="Off C", tier=1, keyword="Charge"),
        },
        themes={},
    )
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=0,
                max_normal_refresh=0,
                max_keyword_refresh=0,
                do_not_enhance=True,
                fuse_mode="system_only",
                skill_replacement=False,
            ),
        )
    )
    combine_btn = "MirrorDungeonShopUI_Season5/Item_EgoGiftComposite"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    combine_close = "EgoGiftCombinePanelUIForMirror4(Clone)/Button_close"

    class Season5CombineClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Poll 1: combine modal already open -> close it via Button_close
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 3,
                    "currentNodeId": 30201,
                    "cost": 200,
                    "ownedGiftIds": [301, 302, 303],
                    "shop": {"active": True, "slots": [], "enhanceable_gift_ids": []},
                },
                # Poll 2: Season 5 shop with fuse_roll planned -> must NOT click Item_EgoGiftComposite; must Leave
                {
                    "available": True,
                    "isRunning": True,
                    "dungeonId": 1,
                    "currentFloor": 3,
                    "currentNodeId": 30201,
                    "cost": 200,
                    "ownedGiftIds": [301, 302, 303],
                    "shop": {"active": True, "slots": [], "enhanceable_gift_ids": []},
                },
                {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {"path": combine_close, "name": "Button_close", "text": "", "interactable": True},
                        {"path": combine_btn, "name": "Item_EgoGiftComposite", "text": "Fuse", "interactable": True},
                        {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True},
                    ],
                },
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {"path": combine_btn, "name": "Item_EgoGiftComposite", "text": "Fuse", "interactable": True},
                        {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True},
                    ],
                },
                {"scene": "MirrorDungeonScene", "buttons": []},
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = Season5CombineClient()
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    assert client.clicks[:2] == [
        (combine_close, "Close"),
        (leave_btn, "Leave"),
    ]
    assert not any("Item_EgoGiftComposite" in p for p, _ in client.clicks)
    assert any("Season 5 live sub-modal for 'fuse_roll' not wired yet; leaving shop cleanly." in line for line in logs)


def test_fresh_start_entry_chain_and_ego_gift_info_dismiss() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            difficulty="normal",
            run_count=1,
            auto_claim_achievements=False,
            use_starlight_buffs=True,
            start_buff_priority=[],
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
        )
    )

    entry_ok = "[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]EntryPanel/[Button]Ok"
    anim_skip = "MirrorDungeonEnterUI/[Button]EnterAnimationSkip"
    team_toggle_1 = "PersonalityFormationUIPanel(Clone)/[Rect]Team/[Toggle]TeamToggle (1)"
    team_toggle_2 = "PersonalityFormationUIPanel(Clone)/[Rect]Team/[Toggle]TeamToggle (2)"
    form_start = "PersonalityFormationUIPanel(Clone)/[Script]EnterManager/[Button]StartBattle"
    form_confirm = "TextOkPopup_Canvas Variant(Clone)/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok"
    buff_card_path = "Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)/Scroll/Content/StartBuffCardUIWithLevel_MD7(Clone)/[CanvasGroup]Front/[Button]Panel"
    buff_level_path = "Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)/Scroll/Content/StartBuffCardUIWithLevel_MD7(Clone)/[CanvasGroup]Front/[Button]LevelButton"
    buff_confirm = "Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)/[Button]Confirm"
    rest_confirm = "[Script]RestBuffPurchaseModalUI/MainPanel/[Button]Confirm"
    gift_cat_path = "Prefab_SelectEgoGiftCategorySetUIPanel(Clone)/Categories/EgoGiftCategorySetUIToggleButton"
    gift_toggle_path = "Prefab_SelectEgoGiftCategorySetUIPanel(Clone)/Gifts/EgoGiftDescription_SelectCategoryPanel(Clone)/[Toggle]Gift"
    gift_desc_path = "Prefab_SelectEgoGiftCategorySetUIPanel(Clone)/Gifts/EgoGiftDescription_SelectCategoryPanel(Clone)/[Text]Description"
    gift_select = "Prefab_SelectEgoGiftCategorySetUIPanel(Clone)/[Rect]Description/[Button]Confirm"
    gift_info_dismiss = "EgoGiftInfoPopup/MainPanel/[Button]ThickBlackBase"

    class FreshEntryClient:
        def __init__(self) -> None:
            self.clicks: list[dict[str, Any]] = []
            self._timeline: list[tuple[dict[str, Any], dict[str, Any]]] = [
                # Poll 1: Entrance
                (
                    {"available": True, "isRunning": False, "dungeonId": -1},
                    {
                        "scene": "MainUIScene",
                        "nav": {"openPanels": ["MIRRORDUNGEONENTRANCESCROLLUIPANEL"]},
                        "buttons": [{"path": "MirrorDungeonEntranceScrollUIPanel/button_enter", "interactable": True}],
                    },
                ),
                # Poll 2: MD_EntryPopup (isRunning still False, remain_events=[])
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [{"path": entry_ok, "text": "Enter", "interactable": True}],
                    },
                ),
                # Poll 3: EnterAnimationSkip
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [{"path": anim_skip, "text": "Skip", "interactable": True}],
                    },
                ),
                # Poll 4: MD_Formation with formation_id=0 -> maps to slot 1 (isOn=False -> click toggle)
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": team_toggle_1, "text": "Team 1", "isToggle": True, "isOn": False, "centerX": 120, "centerY": 800, "interactable": True},
                            {"path": team_toggle_2, "text": "Team 2", "isToggle": True, "isOn": True, "centerX": 120, "centerY": 700, "interactable": True},
                            {"path": form_start, "text": "Confirm", "interactable": True},
                        ],
                    },
                ),
                # Poll 5: MD_Formation with TeamToggle (1) already isOn=True -> click StartBattle
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": team_toggle_1, "text": "Team 1", "isToggle": True, "isOn": True, "interactable": True},
                            {"path": form_start, "text": "Confirm", "interactable": True},
                        ],
                    },
                ),
                # Poll 6: MD_Formation + TextOkPopup_Canvas Variant -> click Confirm
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "activePanels": [
                            {"kind": "UIPopup", "typeName": "TextOkPopup_Canvas Variant", "popupType": "TEXT_OK", "isOpened": True}
                        ],
                        "buttons": [
                            {"path": form_start, "text": "Confirm", "interactable": True},
                            {"path": form_confirm, "text": "Confirm", "interactable": True},
                        ],
                    },
                ),
                # Poll 7: MD_StartBuff (3 cards + 1 LevelButton; picks top-left 2 sorted by (centerX, -centerY))
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": buff_card_path, "text": "Bottom-Left", "centerX": 200, "centerY": 300, "interactable": True},
                            {"path": buff_card_path, "text": "Moon Star-shop", "centerX": 200, "centerY": 600, "interactable": True},
                            {"path": buff_card_path, "text": "Star of the Beginning", "centerX": 100, "centerY": 700, "interactable": True},
                            {"path": buff_level_path, "text": "Lv+", "centerX": 100, "centerY": 650, "interactable": True},
                            {"path": buff_confirm, "text": "Enter", "interactable": True},
                        ],
                    },
                ),
                # Poll 8: MD_StartBuff repeated poll before modal appears -> must NOT re-select buffs!
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": buff_card_path, "text": "Star of the Beginning", "centerX": 100, "centerY": 700, "interactable": True},
                            {"path": buff_confirm, "text": "Enter", "interactable": True},
                        ],
                    },
                ),
                # Poll 9: RestBuffPurchaseModalUI over underlying StartBuff panel -> click modal Confirm
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": buff_confirm, "text": "Enter", "interactable": True},
                            {"path": rest_confirm, "text": "Confirm", "interactable": True},
                        ],
                    },
                ),
                # Poll 10: MD_StartGift category selection (Burn)
                (
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": gift_cat_path, "text": "Bleed", "centerX": 100, "centerY": 600, "interactable": True},
                            {"path": gift_cat_path, "text": "Burn", "centerX": 100, "centerY": 700, "interactable": True},
                        ],
                    },
                ),
                # Poll 11: MD_StartGift toggle first unselected gift (skip /[Text]Description)
                (
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": gift_desc_path, "text": "Desc", "isToggle": True, "isOn": False, "centerX": 500, "centerY": 500, "interactable": True},
                            {"path": gift_toggle_path, "text": "Already On", "isToggle": True, "isOn": True, "centerX": 300, "centerY": 600, "interactable": True},
                            {"path": gift_toggle_path, "text": "Hellterfly", "isToggle": True, "isOn": False, "centerX": 400, "centerY": 600, "interactable": True},
                        ],
                    },
                ),
                # Poll 12: MD_StartGift [Rect]Description/[Button]Confirm interactable -> click Select
                (
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [
                            {"path": gift_toggle_path, "text": "Hellterfly", "isToggle": True, "isOn": False, "centerX": 400, "centerY": 600, "interactable": True},
                            {"path": gift_select, "text": "Select", "interactable": True},
                        ],
                    },
                ),
                # Poll 13: EgoGiftInfoPopup on MainUIScene -> dismiss
                (
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "remainRewardEvents": []},
                    {
                        "scene": "MainUIScene",
                        "buttons": [{"path": gift_info_dismiss, "text": "", "interactable": True}],
                    },
                ),
                # Poll 14: LoadingScene -> wait
                (
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "LoadingScene", "buttons": []},
                ),
                # Poll 15: Entered MirrorDungeonScene and finished
                (
                    {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
                    {"scene": "MirrorDungeonScene", "buttons": []},
                ),
            ]
            self._idx = 0
            self._cur = self._timeline[0]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur = self._timeline[min(self._idx, len(self._timeline) - 1)]
            self._idx += 1
            return dict(self._cur[0])

        def get_ui(self) -> dict[str, Any]:
            return dict(self._cur[1])

        def click_button(
            self,
            path: str = "",
            text: str = "",
            target_x: int | None = None,
            target_y: int | None = None,
            **_: Any,
        ) -> dict[str, Any]:
            self.clicks.append({"path": path, "text": text, "target_x": target_x, "target_y": target_y})
            return {"ok": True}

    client = FreshEntryClient()
    runner = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0)

    # Regular Sinners screen (openPanels=['FORMATION'], no MD formation buttons) must NOT trigger fresh entry UI.
    sinners_ui = {"scene": "MainUIScene", "nav": {"openPanels": ["FORMATION"]}, "buttons": [{"path": "FormationUI/Filter", "interactable": True}]}
    assert runner._has_fresh_entry_ui(sinners_ui, {"isRunning": False, "dungeonId": -1}) is False

    code = runner.run()
    assert code == 0

    assert client.clicks == [
        {"path": "MirrorDungeonEntranceScrollUIPanel/btn_normal", "text": "Normal", "target_x": None, "target_y": None},
        {"path": "MirrorDungeonEntranceScrollUIPanel/WeeklyBonus_auto", "text": "auto", "target_x": None, "target_y": None},
        {"path": "MirrorDungeonEntranceScrollUIPanel/button_enter", "text": "Enter", "target_x": None, "target_y": None},
        {"path": entry_ok, "text": "Enter", "target_x": None, "target_y": None},
        {"path": anim_skip, "text": "Skip", "target_x": None, "target_y": None},
        {"path": team_toggle_1, "text": "Burn Squad", "target_x": 120, "target_y": 800},
        {"path": form_start, "text": "Confirm", "target_x": None, "target_y": None},
        {"path": form_confirm, "text": "Confirm", "target_x": None, "target_y": None},
        {"path": buff_card_path, "text": "Star of the Beginning", "target_x": 100, "target_y": 700},
        {"path": buff_card_path, "text": "Moon Star-shop", "target_x": 200, "target_y": 600},
        {"path": buff_confirm, "text": "Enter", "target_x": None, "target_y": None},
        {"path": buff_confirm, "text": "Enter", "target_x": None, "target_y": None},
        {"path": rest_confirm, "text": "Confirm", "target_x": None, "target_y": None},
        {"path": gift_cat_path, "text": "Burn", "target_x": 100, "target_y": 700},
        {"path": gift_toggle_path, "text": "Hellterfly", "target_x": 400, "target_y": 600},
        {"path": gift_select, "text": "Select", "target_x": None, "target_y": None},
        {"path": gift_info_dismiss, "text": "", "target_x": None, "target_y": None},
        {"path": "MirrorDungeonClearUI/_btnClaim", "text": "Claim", "target_x": None, "target_y": None},
        {"path": "MirrorDungeonClearUI/_btnConfirm", "text": "Confirm", "target_x": None, "target_y": None},
    ]


def test_fresh_start_buff_priority_selection() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            use_starlight_buffs=True,
            start_buff_priority=["cost bonus", "99"],
        )
    )
    buff_card_path = "Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)/Scroll/Content/StartBuffCardUIWithLevel_MD7(Clone)/[CanvasGroup]Front/[Button]Panel"
    buff_confirm = "Prefab_MirrorDungeonStartBuffCardUIPanel(Clone)/[Button]Confirm"

    class BuffPriorityClient:
        def __init__(self) -> None:
            self.clicks: list[dict[str, Any]] = []

        def click_button(
            self,
            path: str = "",
            text: str = "",
            target_x: int | None = None,
            target_y: int | None = None,
            **_: Any,
        ) -> dict[str, Any]:
            self.clicks.append({"path": path, "text": text, "target_x": target_x, "target_y": target_y})
            return {"ok": True}

    client = BuffPriorityClient()
    runner = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0)
    ui = {
        "scene": "MainUIScene",
        "buttons": [
            {"path": buff_card_path, "id": "1", "text": "Star of the Beginning", "centerX": 100, "centerY": 700, "interactable": True},
            {"path": buff_card_path, "id": "99", "text": "Extra Gift Slot", "centerX": 500, "centerY": 400, "interactable": True},
            {"path": buff_card_path, "id": "42", "text": "Starting Cost Bonus", "centerX": 600, "centerY": 300, "interactable": True},
            {"path": buff_confirm, "text": "Enter", "interactable": True},
        ],
    }
    assert runner._handle_fresh_entry_panels(TeamProfile(name="Burn"), ui_payload=ui) is True
    assert client.clicks == [
        {"path": buff_card_path, "text": "Starting Cost Bonus", "target_x": 600, "target_y": 300},
        {"path": buff_card_path, "text": "Extra Gift Slot", "target_x": 500, "target_y": 400},
        {"path": buff_confirm, "text": "Enter", "target_x": None, "target_y": None},
    ]


def test_floor5_victory_and_claim_chain_on_mirrordungeon_scene() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            claim_rewards_after_run=True,
            save_without_claiming=False,
            auto_claim_achievements=False,
            teams=[TeamProfile(name="Burn", formation_id=1, primary_archetype="Burn")],
        )
    )

    battle_result_ok = "BattleResultPanel_renewal/[Rect]Right/Button_OK"
    finished_confirm = "MirrorDungeonFinishedPanel/[Button]Confirm"
    reward_claim = "MirrorDungeonRewardPopup_Season7_MD7/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Confirm"
    reward_to_list = "MirrorDungeonRewardPopup_Season7_MD7/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Cancel (1)"
    spend_modules_ok = "TextOkPopup Variant/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok"
    elem_list_ok = "ElementListPopup/MainPanel/Button_TypeA_Ok"
    bp_exp_ok = "BattlePassLevelExpPopup Variant/MainPanel/[Rect]LayoutGroup/Button_TypeA_Ok"

    class Floor5VictoryClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._mirror_seq: list[dict[str, Any]] = [
                # Poll 1: active run entered on MirrorDungeonScene
                {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 5, "phase": "BATTLE"},
                # Poll 2: isRunning flips False on MirrorDungeonScene with BattleResultPanel_renewal
                {"available": True, "isRunning": False, "isEndDungeon": True, "dungeonId": 1, "currentFloor": 5},
                # Poll 3: MirrorDungeonFinishedPanel
                {"available": True, "isRunning": False, "isEndDungeon": True, "dungeonId": 1, "currentFloor": 5},
                # Poll 4: MirrorDungeonRewardPopup_Season7_MD7 open above MirrorDungeonFinishedPanel
                {"available": True, "isRunning": False, "isEndDungeon": True, "dungeonId": 1, "currentFloor": 5},
            ]
            self._ui_seq: list[dict[str, Any]] = [
                # Poll 1: battle playback
                {"scene": "MirrorDungeonScene", "buttons": []},
                # Poll 2: BattleResultPanel_renewal
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": battle_result_ok, "text": "Confirm", "interactable": True}],
                },
                # Poll 3: MirrorDungeonFinishedPanel
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": finished_confirm, "text": "Claim Rewards", "interactable": True}],
                },
                # Poll 4: MirrorDungeonRewardPopup_Season7_MD7 over MirrorDungeonFinishedPanel
                {
                    "scene": "MirrorDungeonScene",
                    "activePanels": [
                        {"kind": "UIPopup", "typeName": "MirrorDungeonRewardPopup_Season7_MD7", "isOpened": True}
                    ],
                    "buttons": [
                        {"path": finished_confirm, "text": "Claim Rewards", "interactable": True},
                        {"path": reward_claim, "name": "[Button]Confirm", "text": "Claim", "interactable": True},
                        {"path": reward_to_list, "name": "[Button]Cancel (1)", "text": "To List", "interactable": True},
                    ],
                },
                # Follow-up 1 inside _handle_reward_popup: TextOkPopup Variant (spend modules)
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [
                        {"path": finished_confirm, "text": "Claim Rewards", "interactable": True},
                        {"path": spend_modules_ok, "name": "[Button]Ok", "text": "Confirm", "interactable": True},
                    ],
                },
                # Follow-up 2 inside _handle_reward_popup: ElementListPopup
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": elem_list_ok, "name": "Button_TypeA_Ok", "text": "Confirm", "interactable": True}],
                },
                # Follow-up 3 inside _handle_reward_popup: BattlePassLevelExpPopup Variant
                {
                    "scene": "MirrorDungeonScene",
                    "buttons": [{"path": bp_exp_ok, "name": "Button_TypeA_Ok", "text": "Confirm", "interactable": True}],
                },
                # Follow-up 4: done (MainLobbyUIPanel)
                {
                    "scene": "MainUIScene",
                    "activePanels": [{"kind": "UIPanel", "typeName": "MainLobbyUIPanel", "isOpened": True}],
                    "buttons": [],
                },
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self) -> dict[str, Any]:
            return {"ok": True}

        def get_account(self) -> dict[str, Any]:
            return {"currencies": {"enkephalinModules": 20}}

        def get_battle_state(self) -> dict[str, Any]:
            return {"phase": "RUN_BATTLE", "round": 3}

        def get_mirror_state(self) -> dict[str, Any]:
            if len(self._mirror_seq) > 1:
                return dict(self._mirror_seq.pop(0))
            return dict(self._mirror_seq[0])

        def get_ui(self) -> dict[str, Any]:
            if len(self._ui_seq) > 1:
                return dict(self._ui_seq.pop(0))
            return dict(self._ui_seq[0])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    client = Floor5VictoryClient()
    runner = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0)

    # Guard check: _handle_ui_overlays must NOT click MirrorDungeonFinishedPanel when reward modal is open above it.
    modal_over_finished_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": finished_confirm, "text": "Claim Rewards", "interactable": True},
            {"path": reward_claim, "text": "Claim", "interactable": True},
        ],
    }
    assert runner._handle_ui_overlays(modal_over_finished_ui) is False
    assert client.clicks == []

    code = runner.run()
    assert code == 0
    assert client.clicks == [
        (battle_result_ok, "Confirm"),
        (finished_confirm, "Claim Rewards"),
        (reward_claim, "Claim"),
        (spend_modules_ok, "Confirm"),
        (elem_list_ok, "Confirm"),
        (bp_exp_ok, "Confirm"),
    ]


def test_p2_ego_policy_battle_dispatch_and_clash_guard_interaction() -> None:
    db = _build_test_db()
    # 1. both + defend_hopeless: sinner 1 rescued by EGO, sinner 3 (no ready awaken) defended, battle starts with auto='none'
    cfg = AppConfig(
        mirror=MirrorConfig(
            ego_policy="both",
            clash_guard="defend_hopeless",
            combat_auto_mode="win_rate",
            teams=[TeamProfile(formation_id=1, name="Burn Squad", combat_auto_mode="win_rate")],
        )
    )
    battle_state = {
        "phase": "WAIT_COMMAND",
        "round": 1,
        "stageType": "MIRROR_BOSS",
        "allies": [
            {
                "sinnerId": 1,
                "mp": 15,
                "isDead": False,
                "egos": [
                    {"egoId": 20101, "isDefault": True, "canEquipAwaken": True},
                    {"egoId": 20109, "isDefault": False, "canEquipAwaken": True},
                ],
            },
            {
                "sinnerId": 3,
                "mp": 20,
                "isDead": False,
                "egos": [
                    {"egoId": 20301, "isDefault": True, "canEquipAwaken": False, "canEquipOverclock": True},
                ],
            },
            {
                "sinnerId": 5,
                "mp": 30,
                "isDead": False,
                "egos": [
                    {"egoId": 20501, "isDefault": True, "canEquipAwaken": True},
                ],
            },
        ],
        "clashes": [
            {"sinnerId": 1, "winrate": "IMPOSSIBLE"},
            {"sinnerId": 3, "winrate": "HOPELESS"},
        ],
    }
    client = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 5, "phase": "BATTLE", "currentEncounter": "BOSS"}],
        battle_sequence=[battle_state],
    )
    runner = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner._handle_battle(cfg.mirror.teams[0], floor=5, is_boss=False) is None
    assert client.battle_actions == [
        {"action": "ego", "sinner_id": 1, "slot_index": 0, "ego_id": 20109},
        {"action": "ego", "sinner_id": 5, "slot_index": 0, "ego_id": 20501},
        {"action": "defense", "sinner_id": 3, "slot_index": 0},
    ]
    assert client.battle_autos == [("win_rate", False), ("none", True)]

    # 2. pause_on_fatal does NOT pause when all threatened sinners are rescued by EGO
    cfg_pause = AppConfig(
        mirror=MirrorConfig(
            ego_policy="clash_rescue",
            clash_guard="pause_on_fatal",
            combat_auto_mode="damage",
            teams=[TeamProfile(formation_id=1, name="Burn Squad", combat_auto_mode="damage")],
        )
    )
    client_rescued = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 5, "phase": "BATTLE"}],
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 2,
                "allies": [
                    {
                        "sinnerId": 1,
                        "mp": 10,
                        "isDead": False,
                        "egos": [{"egoId": 20109, "isDefault": False, "canEquipAwaken": True}],
                    }
                ],
                "clashes": [{"sinnerId": 1, "winrate": "IMPOSSIBLE", "isFatal": True}],
            }
        ],
    )
    runner_rescued = MirrorDungeonRunner(cfg_pause, client_rescued, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner_rescued._handle_battle(cfg_pause.mirror.teams[0], floor=5) is None
    assert client_rescued.battle_actions == [{"action": "ego", "sinner_id": 1, "slot_index": 0, "ego_id": 20109}]
    assert client_rescued.battle_autos == [("damage", False), ("none", True)]

    # 3. pause_on_fatal STILL pauses when a threatened sinner has no ready Awakening EGO
    client_unrescued = ScriptedMirrorClient(
        mirror_sequence=[{"floor": 5, "phase": "BATTLE"}],
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 2,
                "allies": [
                    {
                        "sinnerId": 3,
                        "mp": 10,
                        "isDead": False,
                        "egos": [{"egoId": 20301, "isDefault": True, "canEquipAwaken": False}],
                    }
                ],
                "clashes": [{"sinnerId": 3, "winrate": "IMPOSSIBLE", "isFatal": True}],
            }
        ],
    )
    runner_unrescued = MirrorDungeonRunner(cfg_pause, client_unrescued, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner_unrescued._handle_battle(cfg_pause.mirror.teams[0], floor=5) == "stopped"


def test_p2_season5_shop_fusion_submodal_full_flow_and_fallback() -> None:
    db = MasterDB(
        gifts={
            301: EgoGiftMeta(gift_id=301, name="Off A", tier=1, keyword="Sinking"),
            302: EgoGiftMeta(gift_id=302, name="Off B", tier=1, keyword="Rupture"),
            303: EgoGiftMeta(gift_id=303, name="Off C", tier=1, keyword="Charge"),
        },
        themes={},
    )
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=0,
                max_normal_refresh=0,
                max_keyword_refresh=0,
                do_not_enhance=True,
                do_not_fuse=False,
                fuse_mode="system_only",
                skill_replacement=False,
            ),
        )
    )

    opener = "MirrorDungeonShopUI_Season5/Item_EgoGiftComposite"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    combine_btn = "/Combine/btn_combine"
    close_btn = "/Combine/Button_close"
    kw_select_btn = "/Combine/btn_keywordSelect"
    kw_burn_btn = "/Combine/KeywordSelect/[Button]MirrorDungeonKeywordButton (0)"
    kw_ok_btn = "/Combine/KeywordSelect/btn_ok"
    confirm_ok = "/Combine/Confirm/btn_ok"

    base_buttons = [
        {"path": opener, "name": "Item_EgoGiftComposite", "text": "Fuse", "interactable": True},
        {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True},
    ]

    def _fusion_state(
        *,
        active: bool = True,
        selected: set[int] = frozenset(),  # type: ignore[assignment]
        keyword_active: bool = False,
        selected_kw: str = "NONE",
        confirm_active: bool = False,
        allow_301: bool = True,
    ) -> dict[str, Any]:
        return {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 3,
            "currentNodeId": 30201,
            "cost": 200,
            "ownedGiftIds": [301, 302, 303],
            "shop": {
                "active": True,
                "slots": [],
                "subModals": {
                    "fusion": {
                        "active": active,
                        "confirmActive": confirm_active,
                        "confirmOkButtonPath": confirm_ok if confirm_active else "",
                        "confirmCloseButtonPath": "/Combine/Confirm/btn_close" if confirm_active else "",
                        "keywordSelectActive": keyword_active,
                        "keywordOkButtonPath": kw_ok_btn if keyword_active else "",
                        "keywordSelectButtonPath": kw_select_btn,
                        "selectedKeyword": selected_kw,
                        "combineButtonPath": combine_btn,
                        "closeButtonPath": close_btn,
                        "ownedSlots": [
                            {"giftId": 301, "isSelected": 301 in selected, "allowCombine": allow_301, "buttonPath": "/Combine/Slot_301"},
                            {"giftId": 302, "isSelected": 302 in selected, "allowCombine": True, "buttonPath": "/Combine/Slot_302"},
                            {"giftId": 303, "isSelected": 303 in selected, "allowCombine": True, "buttonPath": "/Combine/Slot_303"},
                        ],
                    },
                    "enhance": {"active": False, "slots": []},
                    "heal": {"active": False},
                },
            },
        }

    class FusionClient:
        def __init__(self, timeline: list[tuple[dict[str, Any], dict[str, Any]]]) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._timeline = list(timeline)
            self._idx = 0
            self._cur = self._timeline[0]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur = self._timeline[min(self._idx, len(self._timeline) - 1)]
            self._idx += 1
            return dict(self._cur[0])

        def get_ui(self) -> dict[str, Any]:
            return dict(self._cur[1])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    kw_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": "/Combine/KeywordSelect/[Button]MirrorDungeonKeywordButton (1)", "text": "Bleed", "interactable": True},
            {"path": kw_burn_btn, "text": "Burn", "interactable": True},
            {"path": kw_ok_btn, "text": "OK", "interactable": True},
        ],
    }
    base_ui = {"scene": "MirrorDungeonScene", "buttons": list(base_buttons)}
    timeline = [
        (_fusion_state(active=False), base_ui),
        (_fusion_state(active=True, selected=set()), base_ui),
        (_fusion_state(active=True, selected={301}), base_ui),
        (_fusion_state(active=True, selected={301, 302}), base_ui),
        (_fusion_state(active=True, selected={301, 302, 303}, selected_kw="NONE"), base_ui),
        (_fusion_state(active=True, selected={301, 302, 303}, keyword_active=True, selected_kw="NONE"), kw_ui),
        (_fusion_state(active=True, selected={301, 302, 303}, selected_kw="BURN"), base_ui),
        (_fusion_state(active=True, selected={301, 302, 303}, selected_kw="BURN", confirm_active=True), base_ui),
        ({"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
    ]
    client = FusionClient(timeline)
    logs: list[str] = []
    assert MirrorDungeonRunner(cfg, client, db, AssistLogger(on_line=logs.append), poll_interval_sec=0.0, stall_limit=2).run() == 0
    assert not any("State stalled" in line for line in logs)
    assert client.clicks[:9] == [
        (opener, "fuse_roll"),
        ("/Combine/Slot_301", "301"),
        ("/Combine/Slot_302", "302"),
        ("/Combine/Slot_303", "303"),
        (kw_select_btn, "Burn"),
        (kw_burn_btn, "Burn"),
        (kw_ok_btn, "Confirm"),
        (combine_btn, "Combine"),
        (confirm_ok, "Confirm"),
    ]

    # Disallowed ingredient closes modal cleanly; hitting opener attempt cap leaves shop
    fallback_timeline = [
        (_fusion_state(active=True, allow_301=False), base_ui),
        (_fusion_state(active=False), base_ui),
        (_fusion_state(active=False), base_ui),
        (_fusion_state(active=False), base_ui),
        ({"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
    ]
    fb_client = FusionClient(fallback_timeline)
    assert MirrorDungeonRunner(cfg, fb_client, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert fb_client.clicks[:4] == [
        (close_btn, "Close"),
        (opener, "fuse_roll"),
        (opener, "fuse_roll"),
        (leave_btn, "Leave"),
    ]


def test_p2_season5_shop_opener_waits_for_modal_animation_when_polling(monkeypatch) -> None:
    db = MasterDB(
        gifts={
            101: EgoGiftMeta(gift_id=101, name="Gift A", tier=1, keyword="Poise"),
            102: EgoGiftMeta(gift_id=102, name="Gift B", tier=1, keyword="Poise"),
            103: EgoGiftMeta(gift_id=103, name="Gift C", tier=1, keyword="Bleed"),
        },
        themes={},
    )
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=0,
                max_normal_refresh=0,
                max_keyword_refresh=0,
                do_not_buy=True,
                do_not_enhance=True,
                skill_replacement=False,
                do_not_fuse=False,
                fuse_mode="system_only",
            ),
        )
    )
    opener = "MirrorDungeonShopUI_Season5/Item_EgoGiftComposite"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    base_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": opener, "name": "Item_EgoGiftComposite", "text": "Fuse", "interactable": True, "onScreen": True},
            {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True, "onScreen": True},
        ],
    }
    state_closed = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "currentFloor": 1,
        "currentNodeId": 501,
        "processType": "Shop",
        "cost": 200,
        "ownedGiftIds": [101, 102, 103],
        "shop": {
            "active": True,
            "isShopMode": True,
            "slots": [],
            "subModals": {
                "fusion": {"active": False},
                "enhance": {"active": False},
                "heal": {"active": False},
            },
        },
    }
    state_done = {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}

    class OpenerClient:
        def __init__(self) -> None:
            self._states = [state_closed, state_closed, state_closed, state_done]
            self._idx = 0
            self.clicks: list[tuple[str, str]] = []

        def get_health(self) -> dict[str, Any]:
            return {"status": "ok"}

        def assert_actk_safe(self) -> None:
            return None

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            st = self._states[min(self._idx, len(self._states) - 1)]
            self._idx += 1
            return dict(st)

        def get_ui(self) -> dict[str, Any]:
            return dict(base_ui)

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    slept: list[float] = []
    monkeypatch.setattr("limbud_assist.mirror.runner.time.sleep", lambda sec: slept.append(sec))

    client = OpenerClient()
    assert MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.35).run() == 0
    assert client.clicks[:3] == [
        (opener, "fuse_roll"),
        (opener, "fuse_roll"),
        (leave_btn, "Leave"),
    ]
    assert sum(1 for d in slept if d >= 1.2) == 2


def test_p2_season5_shop_enhance_and_heal_submodals() -> None:
    db = MasterDB(
        gifts={
            201: EgoGiftMeta(gift_id=201, name="Glimpse of Flames", tier=4, keyword="Burn"),
        },
        themes={},
    )
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=0,
                max_normal_refresh=0,
                max_keyword_refresh=0,
                do_not_enhance=False,
                do_not_fuse=True,
                do_not_heal=False,
                heal_hp_threshold=0.7,
                skill_replacement=False,
            ),
        )
    )

    enhance_opener = "MirrorDungeonShopUI_Season5/Item_EgoGiftUpgrade"
    heal_opener = "MirrorDungeonShopUI_Season5/Item_Heal"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    up_slot = "/Upgrade/Slot_201"
    up_btn = "/Upgrade/btn_upgrade"
    up_confirm = "/Upgrade/Confirm/btn_ok"
    up_close = "/Upgrade/Button_close"
    heal_confirm = "/Shop/btn_main_confirm"
    heal_all_btn = "/Shop/ActionChoice_0"
    portrait_sinner2 = "/Shop/PersonalityChoiceButton_2"
    portrait_sinner4 = "/Shop/PersonalityChoiceButton_4"

    class SubModalClient:
        def __init__(self, timeline: list[tuple[dict[str, Any], dict[str, Any]]]) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._timeline = list(timeline)
            self._idx = 0
            self._cur = self._timeline[0]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur = self._timeline[min(self._idx, len(self._timeline) - 1)]
            self._idx += 1
            return dict(self._cur[0])

        def get_ui(self) -> dict[str, Any]:
            return dict(self._cur[1])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    def _enhance_state(*, active: bool, selected_gid: int = 0, confirm_active: bool = False, level: int = 0) -> dict[str, Any]:
        return {
            "available": True,
            "isRunning": True,
            "dungeonId": 1,
            "currentFloor": 3,
            "currentNodeId": 30301,
            "cost": 300,
            "ownedGiftIds": [201],
            "partyUnits": [{"sinnerId": 1, "hp": 100, "maxHp": 100, "isDead": False}],
            "shop": {
                "active": True,
                "slots": [],
                "subModals": {
                    "fusion": {"active": False, "ownedSlots": []},
                    "enhance": {
                        "active": active,
                        "confirmActive": confirm_active,
                        "confirmOkButtonPath": up_confirm if confirm_active else "",
                        "confirmCloseButtonPath": "/Upgrade/Confirm/btn_close" if confirm_active else "",
                        "upgradeButtonPath": up_btn,
                        "closeButtonPath": up_close,
                        "selectedGiftId": selected_gid,
                        "slots": [{"giftId": 201, "upgradeLevel": level, "buttonPath": up_slot}],
                    },
                    "heal": {"active": False},
                },
            },
        }

    enh_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": enhance_opener, "name": "Item_EgoGiftUpgrade", "text": "Enhance", "interactable": True},
            {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True},
        ],
    }
    enh_timeline = [
        (_enhance_state(active=False), enh_ui),
        (_enhance_state(active=True, selected_gid=0), enh_ui),
        (_enhance_state(active=True, selected_gid=201), enh_ui),
        (_enhance_state(active=True, selected_gid=201, confirm_active=True), enh_ui),
        (_enhance_state(active=True, selected_gid=201, level=2), enh_ui),
        ({"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
    ]
    enh_client = SubModalClient(enh_timeline)
    assert MirrorDungeonRunner(cfg, enh_client, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert enh_client.clicks[:5] == [
        (enhance_opener, "enhance"),
        (up_slot, "201"),
        (up_btn, "Upgrade"),
        (up_confirm, "Confirm"),
        (up_close, "Close"),
    ]

    # Heal sub-modal: open Item_Heal -> Heal All + Confirm, and Revive personality select (picks dead sinner 4)
    heal_shop_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": heal_opener, "name": "Item_Heal", "text": "Heal", "interactable": True},
            {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True},
        ],
    }
    heal_choice_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": heal_all_btn, "text": "Heal All Sinners", "interactable": True},
            {"path": heal_confirm, "text": "Confirm", "interactable": True},
        ],
    }
    revive_personality_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": portrait_sinner2, "text": "2", "interactable": True},
            {"path": portrait_sinner4, "text": "4", "interactable": True},
            {"path": heal_confirm, "text": "Confirm", "interactable": True},
        ],
    }
    heal_timeline = [
        (
            {
                "available": True,
                "isRunning": True,
                "dungeonId": 1,
                "currentFloor": 3,
                "currentNodeId": 30401,
                "cost": 200,
                "ownedGiftIds": [],
                "partyUnits": [{"sinnerId": 2, "hp": 30, "maxHp": 100, "isDead": False}],
                "shop": {
                    "active": True,
                    "canHeal": True,
                    "slots": [],
                    "subModals": {"fusion": {"active": False}, "enhance": {"active": False}, "heal": {"active": False}},
                },
            },
            heal_shop_ui,
        ),
        (
            {
                "available": True,
                "isRunning": True,
                "dungeonId": 1,
                "currentFloor": 3,
                "currentNodeId": 30401,
                "cost": 200,
                "ownedGiftIds": [],
                "partyUnits": [{"sinnerId": 2, "hp": 30, "maxHp": 100, "isDead": False}],
                "shop": {
                    "active": True,
                    "canHeal": True,
                    "slots": [],
                    "subModals": {
                        "fusion": {"active": False},
                        "enhance": {"active": False},
                        "heal": {"active": True, "personalitySelectActive": False, "confirmButtonPath": heal_confirm},
                    },
                },
            },
            heal_choice_ui,
        ),
        (
            {
                "available": True,
                "isRunning": True,
                "dungeonId": 1,
                "currentFloor": 3,
                "currentNodeId": 30402,
                "cost": 200,
                "ownedGiftIds": [],
                "partyUnits": [
                    {"sinnerId": 2, "hp": 80, "maxHp": 100, "isDead": False},
                    {"sinnerId": 4, "hp": 0, "maxHp": 100, "isDead": True},
                ],
                "shop": {
                    "active": True,
                    "canHeal": True,
                    "slots": [],
                    "subModals": {
                        "fusion": {"active": False},
                        "enhance": {"active": False},
                        "heal": {"active": True, "personalitySelectActive": True, "confirmButtonPath": heal_confirm},
                    },
                },
            },
            revive_personality_ui,
        ),
        ({"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
    ]
    heal_client = SubModalClient(heal_timeline)
    assert MirrorDungeonRunner(cfg, heal_client, db, AssistLogger(), poll_interval_sec=0.0).run() == 0
    assert heal_client.clicks[:5] == [
        (heal_opener, "heal"),
        (heal_all_btn, "Heal All Sinners"),
        (heal_confirm, "Confirm"),
        (portrait_sinner4, "4"),
        (heal_confirm, "Confirm"),
    ]


def test_proc2_live_personality_formation_textok_no_loop_and_proc_stall_watchdog() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Team #1", primary_archetype="Burn")],
        )
    )
    team_toggle_1 = "PersonalityFormationUIPanel(Clone)/[Rect]Team/[Toggle]TeamToggle (1)"
    form_start = "PersonalityFormationUIPanel(Clone)/[Script]EnterManager/[Button]StartBattle"
    form_ok = "TextOkPopup_Canvas Variant(Clone)/PanelGroup/PopupBase/Container/[Rect]Buttons/[Button]Ok"

    class Proc2FormationClient:
        def __init__(self, timeline: list[tuple[dict[str, Any], dict[str, Any]]]) -> None:
            self._timeline = list(timeline)
            self._idx = 0
            self._cur = self._timeline[0]
            self.clicks: list[tuple[str, str]] = []

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur = self._timeline[min(self._idx, len(self._timeline) - 1)]
            self._idx += 1
            return dict(self._cur[0])

        def get_ui(self) -> dict[str, Any]:
            return dict(self._cur[1])

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    proc2_mirror = {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "remainRewardEvents": [2]}
    ui_team_selected = {
        "scene": "MainUIScene",
        "buttons": [
            {"path": team_toggle_1, "text": "Team #1", "isToggle": True, "isOn": True, "interactable": True},
            {"path": form_start, "text": "Start", "interactable": True},
        ],
    }
    ui_textok = {
        "scene": "MainUIScene",
        "activePanels": [{"kind": "UIPopup", "typeName": "TextOkPopup_Canvas Variant", "popupType": "TEXT_OK", "isOpened": True}],
        "buttons": [
            {"path": team_toggle_1, "text": "Team #1", "isToggle": True, "isOn": True, "interactable": True},
            {"path": form_start, "text": "Start", "interactable": True},
            {"path": form_ok, "text": "OK", "interactable": True},
        ],
    }

    # 1. With remainEvents=[2], live PersonalityFormationUIPanel + TextOkPopup handles StartBattle -> TextOkPopup cleanly
    c_ok = Proc2FormationClient(
        [
            (proc2_mirror, ui_team_selected),
            (proc2_mirror, ui_textok),
            ({"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
        ]
    )
    assert MirrorDungeonRunner(cfg, c_ok, db, AssistLogger(), poll_interval_sec=0.0, stall_limit=4).run() == 0
    assert c_ok.clicks[:2] == [
        (form_start, "Confirm"),
        (form_ok, "Confirm"),
    ]
    assert not any("TeamToggle" in p for p, _ in c_ok.clicks)

    # 2. If TextOkPopup stays stuck forever with remainEvents=[2], proc_stall watchdog exits cleanly at stall_limit
    c_stuck = Proc2FormationClient([(proc2_mirror, ui_textok)])
    logs: list[str] = []
    assert (
        MirrorDungeonRunner(
            cfg, c_stuck, db, AssistLogger(on_line=logs.append), poll_interval_sec=0.0, max_steps=50, stall_limit=3
        ).run()
        == 0
    )
    assert len(c_stuck.clicks) <= 4
    assert any("stalled" in line.lower() for line in logs)


def test_proc3_empty_theme_packs_waits_without_theme_none_spam() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    client = ScriptedMirrorClient(
        mirror_sequence=[
            {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1, "_RemainRewardEvents": [3], "themePacks": []},
        ]
    )
    logs: list[str] = []
    code = MirrorDungeonRunner(
        cfg, client, db, AssistLogger(on_line=logs.append), poll_interval_sec=0.0, max_steps=50, stall_limit=3
    ).run()
    assert code == 0
    assert client.clicks == []
    assert any("Waiting for theme pack candidates to load" in line for line in logs)
    assert not any("Theme_None" in p for p, _ in client.clicks)


def test_shop_fusion_coords_and_submodal_attempt_cap_exhausts_cleanly() -> None:
    db = MasterDB(
        gifts={
            9007: EgoGiftMeta(gift_id=9007, name="Ing A", tier=1, keyword="Sinking"),
            9008: EgoGiftMeta(gift_id=9008, name="Ing B", tier=1, keyword="Rupture"),
            9009: EgoGiftMeta(gift_id=9009, name="Ing C", tier=1, keyword="Charge"),
        },
        themes={},
    )
    cfg = AppConfig(
        mirror=MirrorConfig(
            run_count=1,
            auto_claim_achievements=False,
            teams=[TeamProfile(formation_id=0, name="Burn Squad", primary_archetype="Burn")],
            shop=ShopStrategyConfig(
                cost_reserve=0,
                max_normal_refresh=0,
                max_keyword_refresh=0,
                do_not_enhance=True,
                do_not_fuse=False,
                fuse_mode="system_only",
                skill_replacement=False,
            ),
        )
    )
    opener = "MirrorDungeonShopUI_Season5/Item_EgoGiftComposite"
    leave_btn = "MirrorDungeonShopUI_Season5/[Script]JudgeButton/[Button]ButtonPanel"
    close_btn = "/Combine/Button_close"
    slot_9007 = "/Combine/Slot_9007"

    fusion_stuck_state = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "currentFloor": 2,
        "currentNodeId": 20301,
        "cost": 200,
        "ownedGiftIds": [9007, 9008, 9009],
        "shop": {
            "active": True,
            "slots": [],
            "subModals": {
                "fusion": {
                    "active": True,
                    "closeButtonPath": close_btn,
                    "combineButtonPath": "/Combine/btn_combine",
                    "ownedSlots": [
                        {"giftId": 9007, "isSelected": False, "allowCombine": True, "buttonPath": slot_9007, "centerX": 310, "centerY": 420},
                        {"giftId": 9008, "isSelected": False, "allowCombine": True, "buttonPath": "/Combine/Slot_9008", "centerX": 410, "centerY": 420},
                        {"giftId": 9009, "isSelected": False, "allowCombine": True, "buttonPath": "/Combine/Slot_9009", "centerX": 510, "centerY": 420},
                    ],
                },
                "enhance": {"active": False, "slots": []},
                "heal": {"active": False},
            },
        },
    }
    fusion_closed_state = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "currentFloor": 2,
        "currentNodeId": 20301,
        "cost": 200,
        "ownedGiftIds": [9007, 9008, 9009],
        "shop": {
            "active": True,
            "slots": [],
            "subModals": {"fusion": {"active": False, "ownedSlots": []}, "enhance": {"active": False}, "heal": {"active": False}},
        },
    }
    shop_ui = {
        "scene": "MirrorDungeonScene",
        "buttons": [
            {"path": opener, "name": "Item_EgoGiftComposite", "text": "Fuse", "interactable": True},
            {"path": leave_btn, "name": "[Button]ButtonPanel", "text": "Leave", "interactable": True},
        ],
    }

    class StuckFusionClient:
        def __init__(self) -> None:
            self._timeline = [
                (fusion_stuck_state, shop_ui),
                (fusion_stuck_state, shop_ui),
                (fusion_stuck_state, shop_ui),
                (fusion_stuck_state, shop_ui),
                (fusion_closed_state, shop_ui),
                ({"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True}, {"scene": "MirrorDungeonScene", "buttons": []}),
            ]
            self._idx = 0
            self._cur = self._timeline[0]
            self.clicks: list[dict[str, Any]] = []

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur = self._timeline[min(self._idx, len(self._timeline) - 1)]
            self._idx += 1
            return dict(self._cur[0])

        def get_ui(self) -> dict[str, Any]:
            return dict(self._cur[1])

        def click_button(
            self,
            path: str = "",
            text: str = "",
            target_x: int | None = None,
            target_y: int | None = None,
            **_: Any,
        ) -> dict[str, Any]:
            self.clicks.append({"path": path, "text": text, "target_x": target_x, "target_y": target_y})
            return {"ok": True}

    client = StuckFusionClient()
    logs: list[str] = []
    assert MirrorDungeonRunner(cfg, client, db, AssistLogger(on_line=logs.append), poll_interval_sec=0.0, max_steps=20).run() == 0
    slot_clicks = [c for c in client.clicks if c["path"] == slot_9007]
    assert len(slot_clicks) == 3
    assert all(c["target_x"] == 310 and c["target_y"] == 420 for c in slot_clicks)
    assert client.clicks[3]["path"] == close_btn
    assert client.clicks[4]["path"] == leave_btn
    assert not any(c["path"] == opener for c in client.clicks)
    assert any("attempt cap (3)" in line for line in logs)


def test_transition_status_emission_and_stage_info_formation_cooldown(monkeypatch: Any) -> None:
    import limbud_assist.mirror.runner as runner_mod

    fake_now = [10.0]
    monkeypatch.setattr(runner_mod.time, "monotonic", lambda: fake_now[0])
    monkeypatch.setattr(runner_mod.time, "sleep", lambda _s: None)

    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))
    stage_info_btn = "StageInfoUI/[Button]EnterButton"
    formation_btn = "DungeonFormationUIPanel (Ver 2.0)/[Script]EnterManager/[Button]StartBattle"

    class TransitionAndOverlayClient:
        def __init__(self) -> None:
            self.clicks: list[tuple[str, str]] = []
            self._idx = 0
            self._timeline: list[tuple[float, dict[str, Any], dict[str, Any]]] = [
                # Progress bar transition (2 polls -> logs once, emits TRANSITION · PROGRESS_BAR)
                (
                    10.0,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"activePanels": [{"kind": "UIPanel", "typeName": "DataDownloadPopupUI", "isOpened": True}]},
                ),
                (
                    10.2,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"activePanels": [{"kind": "UIPanel", "typeName": "DataDownloadPopupUI", "isOpened": True}]},
                ),
                # Connecting transition
                (
                    10.4,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "MirrorDungeonScene", "nav": {"isNetworking": True}},
                ),
                # MD_StageInfo twice within 1.0s -> clicks only once due to _in_async_transition_cooldown
                (
                    11.0,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "MirrorDungeonScene", "buttons": [{"path": stage_info_btn, "text": "To Battle!", "interactable": True}]},
                ),
                (
                    11.5,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "MirrorDungeonScene", "buttons": [{"path": stage_info_btn, "text": "To Battle!", "interactable": True}]},
                ),
                # MD_DungeonFormation at t=14.0 (clicks #1), t=16.2 (suppressed by 2.5s backoff), t=16.6 (clicks #2)
                (
                    14.0,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "MirrorDungeonScene", "buttons": [{"path": formation_btn, "text": "To Battle!", "interactable": True}]},
                ),
                (
                    16.2,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "MirrorDungeonScene", "buttons": [{"path": formation_btn, "text": "To Battle!", "interactable": True}]},
                ),
                (
                    16.6,
                    {"available": True, "isRunning": True, "dungeonId": 1, "currentFloor": 1},
                    {"scene": "MirrorDungeonScene", "buttons": [{"path": formation_btn, "text": "To Battle!", "interactable": True}]},
                ),
                # Cleared
                (
                    18.0,
                    {"available": True, "isRunning": False, "dungeonId": -1, "isCleared": True},
                    {"scene": "MirrorDungeonScene", "buttons": []},
                ),
            ]

        def assert_actk_safe(self) -> dict[str, Any]:
            return {"status": "ok"}

        def set_speed(self, scale: float) -> dict[str, Any]:
            return {"ok": True}

        def reset_speed(self, *_: Any) -> dict[str, Any]:
            return {"ok": True}

        def get_mirror_state(self) -> dict[str, Any]:
            self._cur_idx = min(self._idx, len(self._timeline) - 1)
            ts, m, _ = self._timeline[self._cur_idx]
            self._idx += 1
            fake_now[0] = ts
            return dict(m)

        def get_ui(self) -> dict[str, Any]:
            _, _, u = self._timeline[self._cur_idx]
            return dict(u)

        def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
            self.clicks.append((path, text))
            return {"ok": True}

    statuses: list[str] = []
    logs: list[str] = []
    client = TransitionAndOverlayClient()
    code = MirrorDungeonRunner(
        cfg,
        client,
        db,
        AssistLogger(on_line=logs.append),
        on_status=statuses.append,
        poll_interval_sec=0.2,
    ).run()
    assert code == 0
    assert "TRANSITION · PROGRESS_BAR" in statuses
    assert "TRANSITION · CONNECTING" in statuses
    assert sum(1 for line in logs if "Transition in progress (progress_bar" in line) == 1
    assert [c for c in client.clicks if "EnterButton" in c[0]] == [(stage_info_btn, "To Battle!")]
    assert [c for c in client.clicks if "StartBattle" in c[0]] == [
        (formation_btn, "To Battle!"),
        (formation_btn, "To Battle!"),
    ]


def test_configure_dungeon_formation_caps_orders_filters_and_retry_cap() -> None:
    db = _build_test_db()
    cfg = AppConfig(mirror=MirrorConfig(run_count=1, auto_claim_achievements=False))

    class FormationClient:
        def __init__(self) -> None:
            self.clicks: list[dict[str, Any]] = []

        def click_button(
            self,
            path: str = "",
            text: str = "",
            target_x: int | None = None,
            target_y: int | None = None,
            **_: Any,
        ) -> dict[str, Any]:
            self.clicks.append({"path": path, "text": text, "target_x": target_x, "target_y": target_y})
            return {"ok": True}

    def _make_units(
        total: int = 12,
        *,
        participated: list[int] | None = None,
        dead: set[int] = frozenset(),
        banned: set[int] = frozenset(),
        non_clickable: set[int] = frozenset(),
    ) -> list[dict[str, Any]]:
        part_map = {cid: idx + 1 for idx, cid in enumerate(participated or [])}
        units = []
        for cid in range(1, total + 1):
            units.append(
                {
                    "characterId": cid,
                    "index": cid - 1,
                    "isParticipated": cid in part_map,
                    "participateOrder": part_map.get(cid, 0),
                    "isDead": cid in dead,
                    "isBanned": cid in banned,
                    "isNonClickable": cid in non_clickable,
                    "buttonPath": f"DungeonFormation/Unit_{cid}",
                    "centerX": 100 + cid * 10,
                    "centerY": 200,
                }
            )
        return units

    # 1. Dynamic caps (5/5, 6/6, 12/12) + already-matching fast path
    for cap in (5, 6, 12):
        c = FormationClient()
        runner = MirrorDungeonRunner(cfg, c, db, AssistLogger(), poll_interval_sec=0.0)
        team = TeamProfile(deploy_mode="auto", deploy_count=6, sinner_order=list(range(1, 13)))
        mirror = {
            "currentFloor": 1,
            "currentNodeId": cap,
            "formation": {
                "active": True,
                "minParticipants": 1,
                "maxParticipants": cap,
                "selectedCount": cap,
                "isConfirmClickable": True,
                "startButtonPath": "DungeonFormation/[Button]StartBattle",
                "clearButtonPath": "DungeonFormation/btn_clearParticipants",
                "units": _make_units(participated=list(range(1, cap + 1))),
            },
        }
        assert runner._configure_dungeon_formation(mirror, team, {"scene": "MirrorDungeonScene", "buttons": []}) is True
        assert c.clicks == [{"path": "DungeonFormation/[Button]StartBattle", "text": "To Battle!", "target_x": None, "target_y": None}]

    # 2. Clear wrong selection, respect mustIncludeIds + skip dead/banned/nonClickable + ordered portrait clicks
    c_edit = FormationClient()
    runner_edit = MirrorDungeonRunner(cfg, c_edit, db, AssistLogger(), poll_interval_sec=0.0)
    team_pref = TeamProfile(deploy_mode="auto", deploy_count=6, sinner_order=[3, 2, 1, 4, 5, 6, 7])
    mirror_wrong = {
        "currentFloor": 2,
        "currentNodeId": 10,
        "formation": {
            "active": True,
            "minParticipants": 1,
            "maxParticipants": 5,
            "selectedCount": 2,
            "mustIncludeIds": [7],
            "isConfirmClickable": True,
            "startButtonPath": "DungeonFormation/[Button]StartBattle",
            "clearButtonPath": "DungeonFormation/btn_clearParticipants",
            "units": _make_units(
                participated=[8, 9],
                dead={3},
                banned={2},
                non_clickable={4},
            ),
        },
    }
    # Step A: mismatches desired [7, 1, 5, 6, 8] -> clears first
    assert runner_edit._configure_dungeon_formation(mirror_wrong, team_pref, {}) is True
    assert c_edit.clicks[-1]["path"] == "DungeonFormation/btn_clearParticipants"

    # Step B: now empty -> clicks Sinner #7 (mustIncludeId) first with coords, then #1, #5, #6, #8, then StartBattle
    selected: list[int] = []
    for _ in range(6):
        mirror_step = {
            "currentFloor": 2,
            "currentNodeId": 10,
            "formation": {
                "active": True,
                "minParticipants": 1,
                "maxParticipants": 5,
                "selectedCount": len(selected),
                "mustIncludeIds": [7],
                "isConfirmClickable": len(selected) > 0,
                "startButtonPath": "DungeonFormation/[Button]StartBattle",
                "clearButtonPath": "DungeonFormation/btn_clearParticipants",
                "units": _make_units(
                    participated=selected,
                    dead={3},
                    banned={2},
                    non_clickable={4},
                ),
            },
        }
        assert runner_edit._configure_dungeon_formation(mirror_step, team_pref, {}) is True
        last = c_edit.clicks[-1]
        if last["path"].startswith("DungeonFormation/Unit_"):
            selected.append(int(last["path"].split("_")[1]))

    assert selected == [7, 1, 5, 6, 8]
    assert c_edit.clicks[1]["target_x"] == 170
    assert c_edit.clicks[1]["target_y"] == 200
    assert c_edit.clicks[-1]["path"] == "DungeonFormation/[Button]StartBattle"

    # 3. Fixed deploy_mode caps at min(deploy_count, maxParticipants)
    c_fixed = FormationClient()
    runner_fixed = MirrorDungeonRunner(cfg, c_fixed, db, AssistLogger(), poll_interval_sec=0.0)
    team_fixed = TeamProfile(deploy_mode="fixed", deploy_count=3, sinner_order=[5, 4, 3, 2, 1])
    mirror_fixed = {
        "currentFloor": 1,
        "currentNodeId": 99,
        "formation": {
            "active": True,
            "minParticipants": 1,
            "maxParticipants": 6,
            "selectedCount": 3,
            "isConfirmClickable": True,
            "startButtonPath": "DungeonFormation/[Button]StartBattle",
            "units": _make_units(participated=[5, 4, 3]),
        },
    }
    assert runner_fixed._configure_dungeon_formation(mirror_fixed, team_fixed, {}) is True
    assert c_fixed.clicks[-1]["path"] == "DungeonFormation/[Button]StartBattle"

    # 4. Retry cap (up to 3 adjustment attempts on unchanged formation -> falls back cleanly)
    c_stuck = FormationClient()
    runner_stuck = MirrorDungeonRunner(cfg, c_stuck, db, AssistLogger(), poll_interval_sec=0.0)
    mirror_stuck = {
        "currentFloor": 3,
        "currentNodeId": 5,
        "formation": {
            "active": True,
            "minParticipants": 1,
            "maxParticipants": 5,
            "selectedCount": 2,
            "isConfirmClickable": True,
            "startButtonPath": "DungeonFormation/[Button]StartBattle",
            "clearButtonPath": "DungeonFormation/btn_clearParticipants",
            "units": _make_units(participated=[10, 11]),
        },
    }
    for _ in range(3):
        assert runner_stuck._configure_dungeon_formation(mirror_stuck, team_pref, {}) is True
    assert all(click["path"] == "DungeonFormation/btn_clearParticipants" for click in c_stuck.clicks)
    # 4th call hits retry cap -> falls back to StartBattle instead of looping infinitely
    assert runner_stuck._configure_dungeon_formation(mirror_stuck, team_pref, {}) is True
    assert c_stuck.clicks[-1]["path"] == "DungeonFormation/[Button]StartBattle"


def test_start_gift_skips_white_gossypium_and_shop_receives_owned_gift_levels() -> None:
    db = _build_test_db()
    cfg = AppConfig(
        mirror=MirrorConfig(
            avoid_white_gossypium=True,
            use_shared_battle_config=True,
            teams=[TeamProfile(formation_id=1, name="Burn Squad", primary_archetype="Burn")],
        )
    )
    cfg.battle.strategy = "static"
    cfg.battle.combat_auto_mode = "damage"

    client = ScriptedMirrorClient(mirror_sequence=[{"floor": 1, "phase": "SHOP"}])
    runner = MirrorDungeonRunner(cfg, client, db, AssistLogger(), poll_interval_sec=0.0)

    # 1. MD_StartGift skips White Gossypium toggle when avoid_white_gossypium=True
    start_gift_ui = {
        "scene": "MainUIScene",
        "buttons": [
            {
                "path": "SelectEgoGiftCategorySetUIPanel/EgoGiftDescription_SelectCategoryPanel (0)",
                "text": "White Gossypium",
                "isToggle": True,
                "isOn": False,
                "interactable": True,
                "centerX": 100,
                "centerY": 100,
            },
            {
                "path": "SelectEgoGiftCategorySetUIPanel/EgoGiftDescription_SelectCategoryPanel (1)",
                "text": "Hellterfly's Dream",
                "isToggle": True,
                "isOn": False,
                "interactable": True,
                "centerX": 200,
                "centerY": 100,
            },
        ],
    }
    assert runner._handle_fresh_entry_panels(cfg.mirror.teams[0], ui_payload=start_gift_ui) is True
    assert client.clicks == [
        ("SelectEgoGiftCategorySetUIPanel/EgoGiftDescription_SelectCategoryPanel (1)", "Hellterfly's Dream")
    ]

    # 2. use_shared_battle_config=True routes Mirror Dungeon combat through cfg.battle
    client_battle = ScriptedBattleClientDouble(
        battle_state={"phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 1}]}
    )
    runner_shared = MirrorDungeonRunner(cfg, client_battle, db, AssistLogger(), poll_interval_sec=0.0)
    assert runner_shared._handle_battle(cfg.mirror.teams[0], floor=1) is None
    assert client_battle.battle_autos == [("damage", True)]

    # 3. ownedGiftLevels from mirror_state prevents re-enhancing max-level (+2) gift in shop
    db_enh = MasterDB(gifts={103: EgoGiftMeta(gift_id=103, name="Burn Keeper", tier=3, keyword="Burn")})
    cfg_shop = AppConfig(
        mirror=MirrorConfig(
            avoid_white_gossypium=True,
            shop=ShopStrategyConfig(
                cost_reserve=0,
                max_normal_refresh=0,
                max_keyword_refresh=0,
                do_not_enhance=False,
                do_not_fuse=True,
                skill_replacement=False,
            ),
        )
    )
    c_shop = ScriptedMirrorClient(mirror_sequence=[{"floor": 3, "phase": "SHOP"}])
    r_shop = MirrorDungeonRunner(cfg_shop, c_shop, db_enh, AssistLogger(), poll_interval_sec=0.0)
    r_shop._handle_shop(
        {
            "ownedGifts": [103],
            "ownedGiftLevels": {"103": 2},
            "shop": {"active": True, "slots": [], "enhanceCost": 50},
        },
        cfg_shop.mirror.teams[0],
        floor=3,
        cost=200,
    )
    # Since #103 is already level 2, runner should leave instead of enhancing #103
    assert c_shop.clicks == [("MirrorDungeonShopUIController/btn_leave", "Leave")]


class ScriptedBattleClientDouble:
    """Minimal battle client double for shared-config Mirror Dungeon combat test."""

    def __init__(self, battle_state: dict[str, Any]) -> None:
        self._battle = dict(battle_state)
        self.battle_autos: list[tuple[str, bool]] = []

    def get_battle_state(self) -> dict[str, Any]:
        return dict(self._battle)

    def battle_auto(self, mode: str, start_battle: bool = False) -> dict[str, Any]:
        self.battle_autos.append((mode, start_battle))
        return {"ok": True}


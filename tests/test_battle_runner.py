"""Unit tests for shared CombatPolicy engine and standalone BattleRunner."""

from __future__ import annotations

from typing import Any

from limbud_assist.battle.combat import CombatPolicy, execute_battle_tick
from limbud_assist.battle.runner import BattleRunner
from limbud_assist.bridge.client import BridgeBusyError, BridgeError, SpeedHackTrippedError
from limbud_assist.cli import _build_parser
from limbud_assist.config import AppConfig, BattleConfig, BridgeConfig
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import EgoGiftMeta, MasterDB


class ScriptedBattleClient:
    """In-memory Direct Bridge double for standalone Auto Battle tests."""

    def __init__(
        self,
        *,
        battle_sequence: list[Any],
        ui_sequence: list[Any] | None = None,
        mirror_state: dict[str, Any] | None = None,
        cheat_on_poll: int | None = None,
        error_on_poll: int | None = None,
    ) -> None:
        self._battle_seq = list(battle_sequence)
        self._ui_seq = list(ui_sequence or [{"scene": "BattleScene", "buttons": []}])
        self._mirror_state = dict(mirror_state or {})
        self.cheat_on_poll = cheat_on_poll
        self.error_on_poll = error_on_poll
        self.poll_count = 0
        self.speed_calls: list[float] = []
        self.reset_speed_calls = 0
        self.battle_autos: list[tuple[str, bool]] = []
        self.battle_actions: list[dict[str, Any]] = []
        self.clicks: list[tuple[str, str]] = []
        self.advance_event_calls = 0

    def assert_actk_safe(self) -> dict[str, Any]:
        self.poll_count += 1
        if self.cheat_on_poll is not None and self.poll_count >= self.cheat_on_poll:
            self.reset_speed()
            raise SpeedHackTrippedError("ACTk SpeedHackDetector tripped")
        if self.error_on_poll is not None and self.poll_count >= self.error_on_poll:
            raise BridgeError("Bridge connection lost")
        return {"status": "ok"}

    def get_ui(self) -> dict[str, Any]:
        item = self._ui_seq.pop(0) if len(self._ui_seq) > 1 else self._ui_seq[0]
        if isinstance(item, Exception):
            raise item
        return dict(item)

    def get_battle_state(self) -> dict[str, Any]:
        item = self._battle_seq.pop(0) if len(self._battle_seq) > 1 else self._battle_seq[0]
        if isinstance(item, Exception):
            raise item
        return dict(item)

    def get_mirror_state(self) -> dict[str, Any]:
        return dict(self._mirror_state)

    def set_speed(self, scale: float) -> dict[str, Any]:
        self.speed_calls.append(float(scale))
        return {"ok": True}

    def reset_speed(self) -> dict[str, Any]:
        self.reset_speed_calls += 1
        return {"ok": True}

    def battle_auto(self, mode: str, start_battle: bool = False) -> dict[str, Any]:
        self.battle_autos.append((mode, start_battle))
        return {"ok": True}

    def battle_action(
        self,
        action: str,
        sinner_id: int | None = None,
        slot_index: int = 0,
        target_unit_id: int | None = None,
        target_part_id: int | None = None,
        ego_id: int | None = None,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {"action": action, "sinner_id": sinner_id, "slot_index": slot_index}
        if ego_id is not None:
            entry["ego_id"] = ego_id
        self.battle_actions.append(entry)
        return {"ok": True}

    def click_button(self, path: str = "", text: str = "", **_: Any) -> dict[str, Any]:
        self.clicks.append((path, text))
        return {"ok": True}

    def advance_choice_event(self) -> dict[str, Any]:
        self.advance_event_calls += 1
        return {"ok": True}


def _db() -> MasterDB:
    return MasterDB(
        gifts={
            101: EgoGiftMeta(gift_id=101, name="Hellterfly's Dream", tier=2, keyword="Burn"),
            401: EgoGiftMeta(gift_id=401, name="White Gossypium", tier=3, keyword="Bleed", tags=("blacklisted",)),
        }
    )


def test_static_vs_smart_battle_and_solo_only_round1_defense() -> None:
    db = _db()
    logger = AssistLogger()

    # 1. Static strategy: win_rate and damage start immediately without smart inspection
    for mode in ("win_rate", "damage"):
        c_static = ScriptedBattleClient(
            battle_sequence=[
                {
                    "phase": "WAIT_COMMAND",
                    "round": 1,
                    "allies": [{"sinnerId": 1}],
                    "clashes": [{"sinnerId": 1, "winrate": "IMPOSSIBLE", "isFatal": True}],
                }
            ]
        )
        res = execute_battle_tick(
            c_static,
            db,
            logger,
            CombatPolicy(
                strategy="static",
                combat_auto_mode=mode,
                clash_guard="defend_hopeless",
                round1_defense_for_solo=True,
            ),
        )
        assert res is None
        assert c_static.battle_autos == [(mode, True)]
        assert c_static.battle_actions == []

    # 2. Smart strategy: solo-only Round-1 defense triggers for 1 ally, NOT for 6 allies
    c_solo = ScriptedBattleClient(
        battle_sequence=[{"phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 5}]}]
    )
    execute_battle_tick(
        c_solo,
        db,
        logger,
        CombatPolicy(strategy="smart", combat_auto_mode="win_rate", round1_defense_for_solo=True),
    )
    assert c_solo.battle_actions == [{"action": "defense", "sinner_id": 5, "slot_index": 0}]
    assert c_solo.battle_autos == [("win_rate", False), ("none", True)]

    c_full = ScriptedBattleClient(
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 1,
                "allies": [{"sinnerId": i} for i in range(1, 7)],
                "clashes": [],
            }
        ]
    )
    execute_battle_tick(
        c_full,
        db,
        logger,
        CombatPolicy(strategy="smart", combat_auto_mode="win_rate", round1_defense_for_solo=True),
    )
    assert c_full.battle_actions == []
    assert c_full.battle_autos == [("win_rate", False), ("win_rate", True)]

    # 3. Smart strategy: boss_turn1 + clash_rescue + defend_hopeless + pause_on_fatal
    c_combo = ScriptedBattleClient(
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 1,
                "isBoss": True,
                "allies": [
                    {
                        "sinnerId": 1,
                        "mp": 20,
                        "isDead": False,
                        "egos": [{"egoId": 20109, "isDefault": False, "canEquipAwaken": True}],
                    },
                    {
                        "sinnerId": 2,
                        "mp": 10,
                        "isDead": False,
                        "egos": [{"egoId": 20201, "isDefault": True, "canEquipAwaken": False}],
                    },
                ],
                "clashes": [{"sinnerId": 2, "winrate": "HOPELESS", "isFatal": True}],
            }
        ]
    )
    execute_battle_tick(
        c_combo,
        db,
        logger,
        CombatPolicy(
            strategy="smart",
            combat_auto_mode="damage",
            ego_policy="both",
            clash_guard="defend_hopeless",
        ),
    )
    assert c_combo.battle_actions == [
        {"action": "ego", "sinner_id": 1, "slot_index": 0, "ego_id": 20109},
        {"action": "defense", "sinner_id": 2, "slot_index": 0},
    ]
    assert c_combo.battle_autos == [("damage", False), ("none", True)]

    c_pause = ScriptedBattleClient(
        battle_sequence=[
            {
                "phase": "WAIT_COMMAND",
                "round": 2,
                "allies": [{"sinnerId": 2, "egos": []}],
                "clashes": [{"sinnerId": 2, "winrate": "IMPOSSIBLE", "isFatal": True}],
            }
        ]
    )
    paused_statuses: list[str] = []
    assert (
        execute_battle_tick(
            c_pause,
            db,
            logger,
            CombatPolicy(strategy="smart", clash_guard="pause_on_fatal"),
            on_status=paused_statuses.append,
        )
        == "stopped"
    )
    assert "PAUSED · CLASH GUARD" in paused_statuses


def test_abnormality_choice_fallback_from_mirror_state_and_narration() -> None:
    db = _db()
    logger = AssistLogger()

    # Fallback reads options + eventId from client.get_mirror_state()["choiceEvent"] and avoids White Gossypium
    client = ScriptedBattleClient(
        battle_sequence=[{"phase": "ABNORMALITY_CHOICE", "round": 2}],
        mirror_state={
            "choiceEvent": {
                "active": True,
                "eventId": 9999,
                "options": [
                    {"buttonPath": "Choice/Opt0", "rewardGiftId": 401, "predictedRate": "VERY HIGH"},
                    {"buttonPath": "Choice/Opt1", "rewardGiftId": 101, "predictedRate": "NORMAL"},
                ],
                "confirmButtonPath": "Choice/Proceed",
                "confirmButtonInteractable": True,
            }
        },
    )
    res = execute_battle_tick(
        client,
        db,
        logger,
        CombatPolicy(handle_abnormality_events=True, avoid_white_gossypium=True),
    )
    assert res is None
    assert client.clicks == [("Choice/Opt1", "Option_1"), ("Choice/Proceed", "Proceed")]

    # Narration fallback when options are empty calls advance_choice_event()
    c_narr = ScriptedBattleClient(
        battle_sequence=[{"phase": "ABNORMALITY_CHOICE", "round": 2}],
        mirror_state={"choiceEvent": {"active": True, "eventId": 9999, "options": []}},
    )
    execute_battle_tick(c_narr, db, logger, CombatPolicy(handle_abnormality_events=True))
    assert c_narr.advance_event_calls == 1

    # Disabled abnormality event handling leaves event untouched
    c_skip = ScriptedBattleClient(
        battle_sequence=[
            {
                "phase": "ABNORMALITY_CHOICE",
                "options": [{"buttonPath": "Choice/Opt0", "predictedRate": "HIGH"}],
            }
        ]
    )
    execute_battle_tick(c_skip, db, logger, CombatPolicy(handle_abnormality_events=False))
    assert c_skip.clicks == []


def test_battle_runner_continuous_standby_battle_standby_loop_and_busy_resilience() -> None:
    db = _db()
    statuses: list[str] = []
    poll_ticks = 0

    cfg = AppConfig(
        bridge=BridgeConfig(time_scale=3.0),
        battle=BattleConfig(
            strategy="smart",
            combat_auto_mode="win_rate",
            watch_mode="continuous",
            apply_time_scale=True,
            auto_confirm_result=True,
        ),
    )

    battle_seq: list[Any] = [
        {"inBattle": False},
        BridgeBusyError("503 during load"),
        {"inBattle": False},
        {"inBattle": True, "phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 1}, {"sinnerId": 2}], "clashes": []},
        {"inBattle": True, "phase": "END_STAGE", "round": 1, "result": "victory"},
        {"inBattle": False},
        {"inBattle": True, "phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 1}], "clashes": []},
        {"inBattle": True, "phase": "END_STAGE", "round": 1, "result": "victory"},
        {"inBattle": False},
    ]
    end_ui = {
        "scene": "BattleScene",
        "buttons": [{"path": "BattleResultPanel_renewal/MainPanel/button_ok", "text": "Confirm", "interactable": True}],
    }
    ui_seq: list[Any] = [
        {"scene": "MainUIScene", "buttons": []},
        {"scene": "MainUIScene", "nav": {"inTransition": True}, "buttons": []},
        {"scene": "MainUIScene", "buttons": []},
        {"scene": "MainUIScene", "buttons": []},
        {"scene": "BattleScene", "buttons": []},
        end_ui,
        end_ui,
        {"scene": "MainUIScene", "buttons": []},
        {"scene": "BattleScene", "buttons": []},
        end_ui,
        end_ui,
        {"scene": "MainUIScene", "buttons": []},
    ]

    client = ScriptedBattleClient(battle_sequence=battle_seq, ui_sequence=ui_seq)

    def _stop_after_second_standby() -> bool:
        nonlocal poll_ticks
        poll_ticks += 1
        return poll_ticks > 10

    code = BattleRunner(
        cfg,
        client,
        db,
        AssistLogger(),
        on_status=statuses.append,
        stop_check=_stop_after_second_standby,
        poll_interval_sec=0.0,
    ).run()

    assert code == 0
    assert "BATTLE · STANDBY" in statuses
    assert "TRANSITION · CONNECTING" in statuses
    assert "TRANSITION · SCENE_TRANSITION" in statuses
    assert "BATTLE · R1" in statuses
    assert "STOPPED" in statuses
    # Applied 3.0x twice (once per battle) and reset between battles + in finally
    assert client.speed_calls == [3.0, 3.0]
    assert client.reset_speed_calls >= 2
    assert ("BattleResultPanel_renewal/MainPanel/button_ok", "Confirm") in client.clicks


def test_battle_runner_single_mode_and_error_handling() -> None:
    db = _db()
    statuses: list[str] = []

    cfg_single = AppConfig(
        bridge=BridgeConfig(time_scale=2.5),
        battle=BattleConfig(watch_mode="single", apply_time_scale=True, auto_confirm_result=True),
    )
    client_single = ScriptedBattleClient(
        battle_sequence=[
            {"inBattle": False},
            {"inBattle": False},
            {"inBattle": True, "phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 1}], "clashes": []},
            {"inBattle": True, "phase": "END_STAGE", "round": 1, "result": "victory"},
            # Even if more battles follow, single mode exits cleanly after 1st battle!
            {"inBattle": True, "phase": "WAIT_COMMAND", "round": 1, "allies": [{"sinnerId": 1}]},
        ],
        ui_sequence=[
            {"scene": "MainUIScene", "buttons": []},
            {"scene": "MainUIScene", "buttons": []},
            {"scene": "BattleScene", "buttons": []},
            {"scene": "BattleScene", "buttons": [{"path": "BattleResultPanel/[Button]Confirm", "interactable": True}]},
        ],
    )
    code = BattleRunner(
        cfg_single,
        client_single,
        db,
        AssistLogger(),
        on_status=statuses.append,
        poll_interval_sec=0.0,
    ).run()
    assert code == 0
    assert statuses[-1] == "BATTLE · COMPLETE"
    assert client_single.speed_calls == [2.5]
    assert client_single.reset_speed_calls >= 1
    assert len(client_single.battle_autos) == 2

    # SpeedHackTrippedError aborts with exit code 1 and still resets speed in finally
    c_cheat = ScriptedBattleClient(battle_sequence=[{"inBattle": True}], cheat_on_poll=1)
    assert BattleRunner(cfg_single, c_cheat, db, AssistLogger(), poll_interval_sec=0.0).run() == 1
    assert c_cheat.reset_speed_calls >= 1

    # BridgeError aborts with exit code 1 and resets speed in finally
    c_err = ScriptedBattleClient(battle_sequence=[{"inBattle": True}], error_on_poll=1)
    assert BattleRunner(cfg_single, c_err, db, AssistLogger(), poll_interval_sec=0.0).run() == 1
    assert c_err.reset_speed_calls >= 1


def test_cli_accepts_battle_mode() -> None:
    args = _build_parser().parse_args(["--mode", "battle"])
    assert args.mode == "battle"

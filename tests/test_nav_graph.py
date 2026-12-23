from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from limbud_assist.bridge import BridgeBusyError
from limbud_assist.nav import (
    ACTIVE_RUN_BARRIER_NODES,
    NavEdge,
    NavigationGraph,
    NavNode,
    NavStatus,
    ScreenNavigator,
    resolve_ui_graph,
)


def test_load_default_graph_has_canonical_nodes_and_barriers() -> None:
    graph = NavigationGraph.load_default()
    expected_screens = {
        "Lobby",
        "Drive",
        "MirrorDungeonEntrance",
        "LuxcavationExp",
        "LuxcavationThread",
        "RefractionRailway",
        "MailboxPopup",
        "BattlePassPopup",
        "EnkephalinModulePopup",
        "MirrorAchievementPopup",
        "NoticePopup",
        "AttendancePopup",
        "ConfirmPopup",
    }
    assert expected_screens.issubset(graph.nodes.keys())
    assert ACTIVE_RUN_BARRIER_NODES.issubset(graph.nodes.keys())
    for barrier in ACTIVE_RUN_BARRIER_NODES:
        assert graph.is_active_run_barrier(barrier) is True
    assert graph.is_active_run_barrier("Lobby") is False


def test_ego_graph_radii_mermaid_and_errors() -> None:
    graph = NavigationGraph.load_default()

    ego0 = graph.ego_graph("Lobby", radius=0)
    assert ego0.node_names == frozenset({"Lobby"})
    assert ego0.edges == ()

    ego1 = graph.ego_graph("Lobby", radius=1)
    assert "Lobby" in ego1.node_names
    assert "Drive" in ego1.node_names
    assert "MailboxPopup" in ego1.node_names
    assert "MirrorDungeonEntrance" not in ego1.node_names

    ego2 = graph.ego_graph("Lobby", radius=2)
    assert "MirrorDungeonEntrance" in ego2.node_names

    mermaid = ego1.to_mermaid()
    assert mermaid.startswith("flowchart LR")
    assert 'Lobby(["Lobby"])' in mermaid
    assert "Drive" in mermaid
    assert "-->" in mermaid

    with pytest.raises(KeyError):
        graph.ego_graph("DoesNotExist", radius=1)
    with pytest.raises(ValueError):
        graph.ego_graph("Lobby", radius=-1)


def test_shortest_path_dijkstra_barriers_and_allowed_kinds() -> None:
    graph = NavigationGraph.load_default()

    assert graph.shortest_path("Lobby", "Lobby") == []

    path = graph.shortest_path("Lobby", "MirrorDungeonEntrance")
    assert path is not None
    assert [(e.src, e.dst) for e in path] == [
        ("Lobby", "Drive"),
        ("Drive", "MirrorDungeonEntrance"),
    ]

    # Active-run barrier cannot initiate navigation out
    assert graph.shortest_path("MD_Map", "Lobby") is None
    assert graph.shortest_path("Combat", "MirrorDungeonEntrance") is None

    # Allowed kinds filter
    assert graph.shortest_path("Lobby", "MirrorDungeonEntrance", allowed_kinds=["open", "close"]) is None
    assert graph.shortest_path("Lobby", "MailboxPopup", allowed_kinds=["open"]) is not None

    # Never traverse *through* an active-run barrier even if an outgoing edge existed
    custom = NavigationGraph(
        nodes=[
            NavNode("Start"),
            NavNode("MD_Map", kind="barrier"),
            NavNode("Goal"),
        ],
        edges=[
            NavEdge("Start", "MD_Map", kind="navigate"),
            NavEdge("MD_Map", "Goal", kind="navigate"),
        ],
    )
    assert custom.shortest_path("Start", "Goal") is None
    direct_to_barrier = custom.shortest_path("Start", "MD_Map")
    assert direct_to_barrier is not None and len(direct_to_barrier) == 1


def test_match_by_signature_paths_canvas_order_and_popup_bias() -> None:
    graph = NavigationGraph.load_default()
    ui_payload = {
        "activePanels": [
            {"kind": "UIPanel", "typeName": "MainUIScene", "isOpened": True, "path": "MainUIScene"},
            {"kind": "UIPopup", "typeName": "NoticeUIPopup", "isOpened": True, "path": "NoticeUIPopup"},
        ],
        "buttons": [
            {"path": "MainUIScene/LowerButtonGroup/_driveBtn", "interactable": True},
            {"path": "NoticeUIPopup/_closeBtn", "interactable": True},
        ],
        "canvasOrder": ["MainUIScene", "NoticeUIPopup"],
    }
    matches = graph.match_by_signature_paths(ui_payload)
    assert matches
    assert matches[0][0] == "NoticePopup"


def test_resolve_ui_graph_precedence_transition_and_ego_button_binding() -> None:
    graph = NavigationGraph.load_default()

    # 1. Transition wait overrides everything
    trans = resolve_ui_graph(
        {
            "MAINUI_PANEL_TYPE": "MirrorDungeonEntrance",
            "FadeEffect": {"active": True},
        },
        graph=graph,
    )
    assert trans.in_transition is True
    assert trans.node == "Transition"

    # 2. Popup beats active-run barrier, panel, and phase
    popup_match = resolve_ui_graph(
        {
            "MAINUI_PHASE_TYPE": "Lobby",
            "MAINUI_PANEL_TYPE": "MirrorDungeonEntrance",
            "MAINUI_POPUP_TYPE": "NOTICE",
        },
        mirror_payload={"available": True, "isRunning": True},
        graph=graph,
    )
    assert popup_match.node == "NoticePopup"
    assert popup_match.source == "popup"

    # 3. Active-run barrier beats panel and phase
    md_shop = resolve_ui_graph(
        {
            "MAINUI_PHASE_TYPE": "Stage",
            "MAINUI_PANEL_TYPE": "MirrorDungeonEntrance",
        },
        mirror_payload={"available": True, "isRunning": True, "shop": {"active": True}},
        graph=graph,
    )
    assert md_shop.node == "MD_Shop"
    assert md_shop.is_active_run_barrier is True

    md_trial = resolve_ui_graph(
        {},
        mirror_payload={
            "available": True,
            "isRunning": True,
            "egoGiftSelect": {"active": True, "isMountingTrial": True},
        },
        graph=graph,
    )
    assert md_trial.node == "MD_MountingTrial"
    assert md_trial.is_active_run_barrier is True

    # 4. Panel beats Lobby phase + ego-graph-scoped button binding
    lobby_with_buttons = resolve_ui_graph(
        {
            "MAINUI_PHASE_TYPE": "Lobby",
            "MAINUI_PANEL_TYPE": "StageChapterSelectionScreen",
            "buttons": [
                {
                    "path": "StageChapterSelectionScreen/_mirrorDungeonBtn",
                    "name": "_mirrorDungeonBtn",
                    "text": "Mirror Dungeon",
                    "centerX": 420,
                    "centerY": 310,
                    "interactable": True,
                },
                {
                    "path": "UnrelatedScreen/_rogueBtn",
                    "name": "_rogueBtn",
                    "text": "Rogue",
                    "centerX": 999,
                    "centerY": 999,
                    "interactable": True,
                },
            ],
        },
        graph=graph,
    )
    assert lobby_with_buttons.node == "Drive"
    assert lobby_with_buttons.source == "panel"
    assert "MirrorDungeonEntrance" in lobby_with_buttons.bound_buttons
    assert lobby_with_buttons.bound_buttons["MirrorDungeonEntrance"]["centerX"] == 420
    assert "Unrelated" not in lobby_with_buttons.bound_buttons

    # 5. Phase fallback
    lobby_phase = resolve_ui_graph({"MAINUI_PHASE_TYPE": "Lobby"}, graph=graph)
    assert lobby_phase.node == "Lobby"
    assert lobby_phase.source == "phase"


def test_screen_navigator_lifecycle_barriers_unwind_retries_and_unreachable() -> None:
    graph = NavigationGraph.load_default()
    client = MagicMock()
    client.click_button.return_value = {"ok": True}
    client.click.return_value = {"ok": True}

    nav = ScreenNavigator(graph, client, max_same_edge_retries=2)

    # Arrival
    client.get_ui.return_value = {"MAINUI_PANEL_TYPE": "MirrorDungeonEntrance"}
    client.get_mirror_state.return_value = {"available": False, "isRunning": False}
    res_arrived = nav.step_toward("MirrorDungeonEntrance")
    assert res_arrived.status == NavStatus.ARRIVED

    # Transition WAIT
    client.get_ui.return_value = {"nav": {"inTransition": True}}
    res_wait = nav.step_toward("MirrorDungeonEntrance")
    assert res_wait.status == NavStatus.WAIT

    # Active-run barrier block
    client.get_ui.return_value = {"MAINUI_PHASE_TYPE": "Stage"}
    client.get_mirror_state.return_value = {"available": True, "isRunning": True}
    res_barrier = nav.step_toward("Lobby")
    assert res_barrier.status == NavStatus.BLOCKED_IN_ACTIVE_RUN
    assert res_barrier.current_node == "MD_Map"

    # Unexpected blocking popup unwind
    client.get_mirror_state.return_value = {"available": False, "isRunning": False}
    client.get_ui.return_value = {"MAINUI_POPUP_TYPE": "NOTICE"}
    res_unwind = nav.step_toward("MirrorDungeonEntrance")
    assert res_unwind.status == NavStatus.STEPPED
    assert res_unwind.edge is not None
    assert res_unwind.edge.src == "NoticePopup"
    assert res_unwind.edge.dst == "Lobby"
    client.click_button.assert_called()

    # Multi-hop step from Lobby -> Drive + retry cap -> STUCK
    client.click_button.reset_mock()
    client.get_ui.return_value = {"MAINUI_PHASE_TYPE": "Lobby"}
    s1 = nav.step_toward("MirrorDungeonEntrance")
    s2 = nav.step_toward("MirrorDungeonEntrance")
    s3 = nav.step_toward("MirrorDungeonEntrance")
    assert s1.status == NavStatus.STEPPED
    assert s2.status == NavStatus.STEPPED
    assert s3.status == NavStatus.STUCK
    assert client.click_button.call_count == 2

    # Unreachable when disconnected
    coord_graph = NavigationGraph(
        nodes=[NavNode("IsolatedA"), NavNode("CoordB"), NavNode("CoordTarget")],
        edges=[NavEdge("CoordB", "CoordTarget", kind="navigate", fallback_x=123, fallback_y=456)],
    )
    coord_client = MagicMock()
    coord_client.get_mirror_state.return_value = {"available": False}
    coord_client.click.return_value = {"ok": True}
    coord_nav = ScreenNavigator(coord_graph, coord_client)
    coord_client.get_ui.return_value = {
        "activePanels": [{"kind": "UIPanel", "typeName": "IsolatedA", "isOpened": True}]
    }
    # IsolatedA won't resolve unless signature_paths matches; check Unknown -> UNREACHABLE
    res_unreach = coord_nav.step_toward("CoordTarget")
    assert res_unreach.status == NavStatus.UNREACHABLE

    # Fallback coordinate click edge
    coord_graph2 = NavigationGraph(
        nodes=[
            NavNode("CoordB", signature_paths=("CoordPanelB",)),
            NavNode("CoordTarget", signature_paths=("CoordTargetPanel",)),
        ],
        edges=[NavEdge("CoordB", "CoordTarget", kind="navigate", fallback_x=123, fallback_y=456)],
    )
    coord_nav2 = ScreenNavigator(coord_graph2, coord_client)
    coord_client.get_ui.return_value = {
        "activePanels": [{"kind": "UIPanel", "typeName": "CoordPanelB", "isOpened": True}]
    }
    res_coord = coord_nav2.step_toward("CoordTarget")
    assert res_coord.status == NavStatus.STEPPED
    coord_client.click.assert_called_once_with(123, 456)


def test_live_failure_classes_unitask_fade_side_notice_formation_and_dungeon_id() -> None:
    graph = NavigationGraph.load_default()

    # 1. UniTaskFadeEffectUIPanel stays isOpened=True permanently -> must NOT trigger Transition
    unitask_payload = {
        "scene": "MainUIScene",
        "nav": {
            "available": True,
            "currentPhase": "LOBBY",
            "currentOpenPhase": "LOBBY",
            "inTransition": False,
            "openPanels": ["MAINLOBBYUIPANEL"],
            "openPopups": [],
        },
        "activePanels": [
            {"kind": "UIPanel", "typeName": "UniTaskFadeEffectUIPanel", "panelType": "NONE", "isOpened": True},
            {"kind": "UIPopup", "typeName": "SideNoticePopup", "popupType": "SIDE_NOTICE", "isOpened": True},
        ],
    }
    res = resolve_ui_graph(unitask_payload, graph=graph)
    assert res.in_transition is False
    assert res.node == "Lobby"

    # 2. Exact FadeEffectUIPanel with isOpened=True DOES trigger Transition
    fade_res = resolve_ui_graph(
        {"activePanels": [{"kind": "UIPanel", "typeName": "FadeEffectUIPanel", "isOpened": True}]},
        graph=graph,
    )
    assert fade_res.in_transition is True
    assert fade_res.node == "Transition"

    # 3. Non-MD FORMATION resolves to Sinners (non-barrier), and dungeonId=-1 never triggers MD barrier
    sinners_res = resolve_ui_graph(
        {
            "nav": {
                "currentPhase": "PERSONALITY",
                "currentOpenPhase": "PERSONALITY",
                "inTransition": False,
                "openPanels": ["FORMATION", "MAINLOBBYUIPANEL"],
                "openPopups": [],
            }
        },
        mirror_payload={
            "available": True,
            "isRunning": True,  # simulate legacy stale flag with dungeonId=-1
            "dungeonId": -1,
            "themeSelection": {"active": True, "panelActive": False},
        },
        graph=graph,
    )
    assert sinners_res.node == "Sinners"
    assert sinners_res.is_active_run_barrier is False

    # 4. Panel precedence: MirrorDungeonEntrance beats Drive and Lobby regardless of order
    entrance_res = resolve_ui_graph(
        {
            "nav": {
                "openPanels": [
                    "MIRRORDUNGEONENTRANCESCROLLUIPANEL",
                    "CHAPTERSELECTIONUIPANEL",
                    "MAINLOBBYUIPANEL",
                ],
                "openPopups": [],
            }
        },
        mirror_payload={"available": True, "isRunning": False, "dungeonId": -1},
        graph=graph,
    )
    assert entrance_res.node == "MirrorDungeonEntrance"

    drive_res = resolve_ui_graph(
        {"nav": {"openPanels": ["CHAPTERSELECTIONUIPANEL", "MAINLOBBYUIPANEL"]}},
        graph=graph,
    )
    assert drive_res.node == "Drive"

    # 5. LoginScene resolves to Login, and AskSettingsPopup beats LoginScene
    assert resolve_ui_graph({"scene": "LoginScene"}, graph=graph).node == "Login"
    assert (
        resolve_ui_graph(
            {"scene": "LoginScene", "nav": {"openPopups": ["ASK_SETTINGS"]}},
            graph=graph,
        ).node
        == "AskSettingsPopup"
    )

    # 6. EventHub dynamic EVENT_*_MAIN and Luxcavation REWARD_DUNGEON
    assert (
        resolve_ui_graph({"nav": {"openPanels": ["EVENT_CULTIVATION_MAIN"]}}, graph=graph).node
        == "EventHub"
    )
    assert (
        resolve_ui_graph({"nav": {"openPanels": ["EVENT_WINTER_MAIN"]}}, graph=graph).node
        == "EventHub"
    )
    assert (
        resolve_ui_graph({"nav": {"openPanels": ["REWARD_DUNGEON"]}}, graph=graph).node
        == "Luxcavation"
    )

    # 7. _bind_ego_buttons prefers onScreen=True and higher canvasOrder
    bound_res = resolve_ui_graph(
        {
            "nav": {"openPanels": ["MAINLOBBYUIPANEL"]},
            "buttons": [
                {
                    "path": "Offscreen/[Script]LowerMenuButtonSlot (2)",
                    "name": "[Script]LowerMenuButtonSlot (2)",
                    "text": "Drive",
                    "centerX": 9999,
                    "centerY": 9999,
                    "canvasOrder": 100,
                    "onScreen": False,
                    "interactable": True,
                },
                {
                    "path": "MainUI/[Script]LowerMenuButtonSlot (2)",
                    "name": "[Script]LowerMenuButtonSlot (2)",
                    "text": "Drive",
                    "centerX": 700,
                    "centerY": 90,
                    "canvasOrder": 10,
                    "onScreen": True,
                    "interactable": True,
                },
            ],
        },
        graph=graph,
    )
    assert bound_res.node == "Lobby"
    assert bound_res.bound_buttons["Drive"]["centerX"] == 700
    assert bound_res.bound_buttons["Drive"]["onScreen"] is True
    assert bound_res.bound_buttons["Drive"]["canvasOrder"] == 10


def test_navigator_handles_503_busy_and_passes_target_coords() -> None:
    graph = NavigationGraph.load_default()
    client = MagicMock()
    client.get_ui.side_effect = BridgeBusyError("HTTP 503 timeout")
    nav = ScreenNavigator(graph, client)

    busy_res = nav.step_toward("Lobby")
    assert busy_res.status == NavStatus.WAIT
    assert busy_res.current_node == "Transition"

    client.get_ui.side_effect = None
    client.get_ui.return_value = {
        "nav": {"openPanels": ["MAINLOBBYUIPANEL"]},
        "buttons": [
            {
                "path": "MainUI/[Script]LowerMenuButtonSlot (2)",
                "name": "[Script]LowerMenuButtonSlot (2)",
                "text": "Drive",
                "centerX": 640,
                "centerY": 88,
                "canvasOrder": 5,
                "onScreen": True,
                "interactable": True,
            }
        ],
    }
    client.get_mirror_state.return_value = {"available": False, "isRunning": False}
    client.click_button.return_value = {"ok": True}

    step_res = nav.step_toward("Drive")
    assert step_res.status == NavStatus.STEPPED
    client.click_button.assert_called_once_with(
        path="[Script]LowerMenuButtonSlot (2)",
        text="Drive",
        fallback_x=640,
        fallback_y=88,
        target_x=640,
        target_y=88,
    )


def test_suspended_md_run_on_main_ui_does_not_block_and_network_error_unwinds() -> None:
    graph = NavigationGraph.load_default()

    # Bug 1: Suspended MD run (isRunning=True, themeSelection.active=True) on MainUIScene must NOT block
    suspended_mirror = {
        "available": True,
        "isRunning": True,
        "dungeonId": 1,
        "processType": "SelectThemeOfFloor",
        "themeSelection": {"active": True, "panelActive": False},
        "shop": {"active": False},
    }
    lobby_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "nav": {"currentPhase": "LOBBY", "openPanels": ["MAINLOBBYUIPANEL"], "openPopups": []},
        },
        mirror_payload=suspended_mirror,
        graph=graph,
    )
    assert lobby_match.node == "Lobby"
    assert lobby_match.is_active_run_barrier is False

    entrance_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "nav": {
                "currentPhase": "STAGE",
                "openPanels": ["MIRRORDUNGEONENTRANCESCROLLUIPANEL", "CHAPTERSELECTIONUIPANEL"],
                "openPopups": [],
            },
        },
        mirror_payload=suspended_mirror,
        graph=graph,
    )
    assert entrance_match.node == "MirrorDungeonEntrance"
    assert entrance_match.is_active_run_barrier is False

    # Opening Sinners (FORMATION) while a suspended MD run exists at another step must stay Sinners
    sinners_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "nav": {"currentPhase": "PERSONALITY", "openPanels": ["FORMATION"], "openPopups": []},
        },
        mirror_payload=suspended_mirror,
        graph=graph,
    )
    assert sinners_match.node == "Sinners"
    assert sinners_match.is_active_run_barrier is False

    # Actual MD setup panels on MainUIScene DO resolve to their MD barrier nodes
    assert (
        resolve_ui_graph(
            {
                "scene": "MainUIScene",
                "nav": {"openPanels": ["MIRROR_DUNGEON_START_BUFF"]},
            },
            mirror_payload={"available": True, "isRunning": True, "dungeonId": 1},
            graph=graph,
        ).node
        == "MD_StartBuff"
    )
    assert (
        resolve_ui_graph(
            {
                "scene": "MainUIScene",
                "nav": {"openPanels": ["SELECT_EGO_GIFT_AS_CATEGORY"]},
            },
            mirror_payload={"available": True, "isRunning": True, "dungeonId": 1},
            graph=graph,
        ).node
        == "MD_StartGift"
    )
    assert (
        resolve_ui_graph(
            {
                "scene": "MainUIScene",
                "nav": {"openPanels": ["OBSERVATION_EGOGIFT"]},
            },
            mirror_payload={"available": True, "isRunning": True, "dungeonId": 1},
            graph=graph,
        ).node
        == "MD_Observation"
    )
    assert (
        resolve_ui_graph(
            {
                "scene": "MainUIScene",
                "nav": {"openPanels": ["FORMATION"]},
            },
            mirror_payload={
                "available": True,
                "isRunning": True,
                "dungeonId": 1,
                "processType": "SelectStartCharacter",
            },
            graph=graph,
        ).node
        == "MD_Formation"
    )

    # MirrorDungeonScene preserves barrier resolution
    assert (
        resolve_ui_graph(
            {"scene": "MirrorDungeonScene"},
            mirror_payload=suspended_mirror,
            graph=graph,
        ).node
        == "MD_ThemeSelect"
    )

    # Live BattleScene name resolves to Combat
    assert resolve_ui_graph({"scene": "BattleScene"}, graph=graph).node == "Combat"

    # NetworkErrorPopup overrides active panels and unwinds via Retry
    client = MagicMock()
    client.get_ui.return_value = {
        "scene": "MainUIScene",
        "nav": {"openPanels": ["MAINLOBBYUIPANEL"], "openPopups": []},
        "buttons": [
            {
                "path": "/Canvas/NetworkingUI/[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Retry",
                "name": "[Button]Retry",
                "text": "Retry",
                "centerX": 960,
                "centerY": 400,
                "canvasOrder": 500,
                "onScreen": True,
                "interactable": True,
            }
        ],
    }
    client.get_mirror_state.return_value = suspended_mirror
    client.click_button.return_value = {"ok": True}
    nav2 = ScreenNavigator(graph, client)
    err_step = nav2.step_toward("MirrorDungeonEntrance")
    assert err_step.status == NavStatus.STEPPED
    assert err_step.current_node == "NetworkErrorPopup"
    client.click_button.assert_called_once_with(
        path="[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Retry",
        text="Retry",
        fallback_x=960,
        fallback_y=400,
        target_x=960,
        target_y=400,
    )


def test_live_v3_loading_scene_and_md_popups() -> None:
    graph = NavigationGraph.load_default()

    # 1. LoadingScene resolves to Loading with in_transition=True -> ScreenNavigator returns WAIT
    loading_match = resolve_ui_graph(
        {
            "scene": "LoadingScene",
            "activePanels": [{"kind": "UIPanel", "typeName": "MainLobbyUIPanel", "isOpened": True}],
        },
        graph=graph,
    )
    assert loading_match.node == "Loading"
    assert loading_match.in_transition is True
    assert loading_match.source == "transition:loading"
    assert loading_match.transition_status == "loading"

    client = MagicMock()
    client.get_ui.return_value = {"scene": "LoadingScene"}
    client.get_mirror_state.return_value = {"available": False}
    nav = ScreenNavigator(graph, client)
    step = nav.step_toward("MirrorDungeonEntrance")
    assert step.status == NavStatus.WAIT
    assert step.current_node == "Loading"

    # 2. MD_RewardPopup (MirrorDungeonRewardPopup_Season4 with popupType: "NONE") beats MirrorDungeonEntrance
    reward_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "activePanels": [
                {
                    "kind": "UIPanel",
                    "typeName": "MirrorDungeonEntranceScrollUIPanel",
                    "panelType": "MIRROR_DUNGEON",
                    "isOpened": True,
                },
                {
                    "kind": "UIPopup",
                    "typeName": "MirrorDungeonRewardPopup_Season4",
                    "popupType": "NONE",
                    "isOpened": True,
                },
            ],
            "buttons": [
                {"path": "/Canvas/Reward/[Button]Cancel", "name": "[Button]Cancel", "text": "Give Up Rewards"},
                {"path": "/Canvas/Reward/[Button]Cancel (1)", "name": "[Button]Cancel (1)", "text": "To List"},
            ],
        },
        graph=graph,
    )
    assert reward_match.node == "MD_RewardPopup"
    assert reward_match.source == "popup"
    assert "ConfirmPopup" in reward_match.bound_buttons
    assert reward_match.bound_buttons["ConfirmPopup"]["path"] == "/Canvas/Reward/[Button]Cancel"
    assert "MirrorDungeonEntrance" in reward_match.bound_buttons
    assert reward_match.bound_buttons["MirrorDungeonEntrance"]["path"] == "/Canvas/Reward/[Button]Cancel (1)"

    # Also matches via mirror_payload rewardPopup.active even if activePanels missed it
    rp_mirror_match = resolve_ui_graph(
        {"scene": "MainUIScene", "nav": {"openPanels": ["MIRROR_DUNGEON"]}},
        mirror_payload={"available": True, "isRunning": False, "rewardPopup": {"active": True}},
        graph=graph,
    )
    assert rp_mirror_match.node == "MD_RewardPopup"

    # 3. MD_EntryPopup ([Script]EntryPanel) vs MD_ReEntryPopup ([Script]ReEntryPanel)
    entry_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "activePanels": [
                {"kind": "UIPopup", "typeName": "MirrorDungeonAskPopup", "popupType": "NONE", "isOpened": True},
            ],
            "buttons": [
                {
                    "path": "/Canvas/[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]EntryPanel/[Button]Ok",
                    "name": "[Button]Ok",
                    "text": "Enter",
                    "interactable": True,
                },
                {
                    "path": "/Canvas/[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]EntryPanel/[Button]Cancel",
                    "name": "[Button]Cancel",
                    "text": "Cancel",
                    "interactable": True,
                },
            ],
        },
        graph=graph,
    )
    assert entry_match.node == "MD_EntryPopup"
    assert "MirrorDungeonEntrance" in entry_match.bound_buttons
    assert "MD_Formation" in entry_match.bound_buttons

    reentry_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "activePanels": [
                {"kind": "UIPopup", "typeName": "MirrorDungeonAskPopup", "popupType": "NONE", "isOpened": True},
            ],
            "buttons": [
                {
                    "path": "/Canvas/[Rect]CheckPopup/PanelGroup/PopupBase/Container/[Script]ReEntryPanel/[Button]ConfirmReEnter",
                    "name": "[Button]ConfirmReEnter",
                    "text": "Resume",
                    "interactable": True,
                },
            ],
        },
        graph=graph,
    )
    assert reentry_match.node == "MD_ReEntryPopup"

    # 4. MD_RestBuffPurchasePopup & MD_ExitPopup & follow-up reward popups
    rest_buff_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "activePanels": [
                {"kind": "UIPopup", "typeName": "RestBuffPurchaseModalUI", "popupType": "NONE", "isOpened": True},
            ],
        },
        graph=graph,
    )
    assert rest_buff_match.node == "MD_RestBuffPurchasePopup"

    exit_match = resolve_ui_graph(
        {
            "scene": "MirrorDungeonScene",
            "activePanels": [
                {"kind": "UIPopup", "typeName": "MirrorDungeonExitPopup", "popupType": "NONE", "isOpened": True},
            ],
        },
        graph=graph,
    )
    assert exit_match.node == "MD_ExitPopup"

    item_list_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "activePanels": [
                {"kind": "UIPopup", "typeName": "ElementListUIPopup", "popupType": "NONE", "isOpened": True},
            ],
        },
        graph=graph,
    )
    assert item_list_match.node == "MD_RewardItemListPopup"

    bp_popup_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "activePanels": [
                {"kind": "UIPopup", "typeName": "BattlePassLevelExpPopup", "popupType": "NONE", "isOpened": True},
            ],
        },
        graph=graph,
    )
    assert bp_popup_match.node == "MD_BattlePassExpPopup"

    # 5. Path-segment boundary matching prevents prefix collision
    cat_match = resolve_ui_graph(
        {
            "scene": "MainUIScene",
            "buttons": [
                {
                    "path": "/Root/EgoGiftDescription_SelectCategoryPanel (1)/[Button]Confirm",
                    "name": "[Button]Confirm",
                    "text": "Confirm",
                    "interactable": True,
                },
                {
                    "path": "/Root/EgoGiftDescription_SelectCategoryPanel/[Button]Confirm",
                    "name": "[Button]Confirm",
                    "text": "Confirm",
                    "interactable": True,
                },
            ],
        },
        graph=graph,
    )
    from limbud_assist.nav.ui_graph import _score_button_for_edge

    edge = NavEdge("A", "B", button_path="EgoGiftDescription_SelectCategoryPanel")
    exact_seg = {"path": "/Root/EgoGiftDescription_SelectCategoryPanel/[Button]Confirm", "name": "[Button]Confirm"}
    colliding = {"path": "/Root/EgoGiftDescription_SelectCategoryPanel (1)/[Button]Confirm", "name": "[Button]Confirm"}
    assert _score_button_for_edge(exact_seg, edge) == 850
    assert _score_button_for_edge(colliding, edge) == 500
    assert cat_match is not None


def test_v4_network_error_vs_fatal_error_popup() -> None:
    graph = NavigationGraph.load_default()
    assert "FatalErrorPopup" in graph.nodes
    assert graph.outgoing("FatalErrorPopup") == ()

    # With interactable Retry -> NetworkErrorPopup
    retry_ui = {
        "scene": "MirrorDungeonScene",
        "activePanels": [{"kind": "UIPopup", "typeName": "ErrorUI", "path": "/APIRequester/Canvas/NetworkingUI/[Rect]ErrorUI", "isOpened": True}],
        "buttons": [
            {
                "path": "/APIRequester/Canvas/NetworkingUI/[Rect]ErrorUI/[Image]Frame/[Layout]ButtonsLayout/[Button]Retry",
                "name": "[Button]Retry",
                "text": "Retry",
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
    retry_match = resolve_ui_graph(retry_ui, graph=graph)
    assert retry_match.node == "NetworkErrorPopup"
    assert "Lobby" in retry_match.bound_buttons

    # Without interactable Retry (Report/Quit only) -> FatalErrorPopup with no bound buttons / no Quit edge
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
    fatal_match = resolve_ui_graph(fatal_ui, graph=graph)
    assert fatal_match.node == "FatalErrorPopup"
    assert fatal_match.source == "popup"
    assert fatal_match.bound_buttons == {}

    client = MagicMock()
    client.get_ui.return_value = fatal_ui
    client.get_mirror_state.return_value = {"available": True, "isRunning": True}
    nav = ScreenNavigator(graph, client)
    step = nav.step_toward("MirrorDungeonEntrance")
    assert step.current_node == "FatalErrorPopup"
    assert step.status == NavStatus.UNREACHABLE
    client.click_button.assert_not_called()


def test_login_scene_binds_touch_area_and_never_cache_clear() -> None:
    graph = NavigationGraph.load_default()
    login_ui = {
        "scene": "LoginScene",
        "nav": {"available": False, "inTransition": False, "openPanels": [], "openPopups": []},
        "buttons": [
            {
                "path": "/[Script]LoginSceneManager/[Canvas]/Button_AllCacheClear",
                "name": "Button_AllCacheClear",
                "text": "Clear All Caches",
                "interactable": True,
                "onScreen": True,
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
    }
    match = resolve_ui_graph(login_ui, graph=graph)
    assert match.node == "Login"
    assert match.confidence == 0.98
    assert match.source == "scene"
    assert "Lobby" in match.bound_buttons
    assert "[Trigger]TouchArea" in match.bound_buttons["Lobby"]["path"]
    assert "Button_AllCacheClear" not in match.bound_buttons["Lobby"]["path"]

    path = graph.shortest_path("Login", "MirrorDungeonEntrance")
    assert [(e.src, e.dst) for e in path] == [
        ("Login", "Lobby"),
        ("Lobby", "Drive"),
        ("Drive", "MirrorDungeonEntrance"),
    ]


def test_login_to_lobby_allows_extended_retries_while_normal_edges_cap() -> None:
    graph = NavigationGraph.load_default()
    client = MagicMock()
    client.click_button.return_value = {"ok": True}
    client.get_mirror_state.return_value = {"available": False, "isRunning": False}
    nav = ScreenNavigator(graph, client, max_same_edge_retries=6)

    # Slow auth edge Login -> Lobby allows 20 attempts before tripping STUCK
    client.get_ui.return_value = {
        "scene": "LoginScene",
        "nav": {"available": False, "inTransition": False, "openPanels": [], "openPopups": []},
        "buttons": [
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
    }
    for attempt in range(1, 21):
        res = nav.step_toward("MirrorDungeonEntrance")
        assert res.status == NavStatus.STEPPED, f"expected STEPPED on attempt {attempt}, got {res.status}"
        assert res.edge is not None and res.edge.src == "Login" and res.edge.dst == "Lobby"

    res_stuck_login = nav.step_toward("MirrorDungeonEntrance")
    assert res_stuck_login.status == NavStatus.STUCK
    assert client.click_button.call_count == 20

    # Normal edge Lobby -> Drive still caps at max_same_edge_retries (6)
    nav.reset()
    client.click_button.reset_mock()
    client.get_ui.return_value = {"MAINUI_PHASE_TYPE": "Lobby"}
    for attempt in range(1, 7):
        res = nav.step_toward("MirrorDungeonEntrance")
        assert res.status == NavStatus.STEPPED, f"expected STEPPED on attempt {attempt}, got {res.status}"
        assert res.edge is not None and res.edge.src == "Lobby" and res.edge.dst == "Drive"

    res_stuck_normal = nav.step_toward("MirrorDungeonEntrance")
    assert res_stuck_normal.status == NavStatus.STUCK
    assert client.click_button.call_count == 6


def test_classify_transition_statuses_priorities_and_error_safety() -> None:
    from limbud_assist.nav import TransitionInfo, classify_transition

    graph = NavigationGraph.load_default()
    assert "Transition" in graph.nodes
    assert "Loading" in graph.nodes
    assert graph.nodes["Transition"].kind == "transition"
    assert graph.nodes["Loading"].kind == "transition"
    assert graph.is_active_run_barrier("Transition") is False
    assert graph.is_active_run_barrier("Loading") is False

    # 1. Structured nav.transition payloads & legacy fallbacks
    pb = classify_transition(
        {
            "activePanels": [
                {"kind": "UIPanel", "typeName": "DataDownloadPopupUI", "isOpened": True, "progress": 0.42}
            ],
            "nav": {"isNetworking": True, "inTransition": True},
        }
    )
    assert pb.active is True
    assert pb.status == "progress_bar"
    assert pb.progress == 0.42
    pb_match = resolve_ui_graph(
        {"activePanels": [{"kind": "UIPanel", "typeName": "DataDownloadPopupUI", "isOpened": True}]},
        graph=graph,
    )
    assert pb_match.node == "Loading"
    assert pb_match.source == "transition:progress_bar"
    assert pb_match.transition_status == "progress_bar"

    # Loading scene (case-insensitive substring)
    ld_match = resolve_ui_graph({"scene": "BattleLoadingScene"}, graph=graph)
    assert ld_match.node == "Loading"
    assert ld_match.source == "transition:loading"
    assert ld_match.transition_status == "loading"
    assert "loading_scene" in ld_match.transition_reasons

    # Connecting
    conn_match = resolve_ui_graph({"scene": "MainUIScene", "nav": {"isNetworking": True}}, graph=graph)
    assert conn_match.node == "Transition"
    assert conn_match.source == "transition:connecting"
    assert conn_match.transition_status == "connecting"

    # Fade (BlackFadePanelUI & active UniTaskFadeEffectUIPanel)
    fade_match = resolve_ui_graph(
        {"activePanels": [{"kind": "UIPanel", "typeName": "BlackFadePanelUI", "isOpened": True}]},
        graph=graph,
    )
    assert fade_match.node == "Transition"
    assert fade_match.transition_status == "fade"

    active_unitask = classify_transition(
        {"activePanels": [{"kind": "UIPanel", "typeName": "UniTaskFadeEffectUIPanel", "isOpened": True, "isFading": True}]}
    )
    assert active_unitask.active is True
    assert active_unitask.status == "fade"

    # Idle UniTaskFadeEffectUIPanel (isOpened=True without isFading) must STILL NOT trigger Transition
    idle_unitask = classify_transition(
        {
            "scene": "MainUIScene",
            "nav": {"inTransition": False, "openPanels": ["MAINLOBBYUIPANEL"]},
            "activePanels": [{"kind": "UIPanel", "typeName": "UniTaskFadeEffectUIPanel", "isOpened": True}],
        }
    )
    assert idle_unitask == TransitionInfo()

    # input_blocked via nav.transition and top-level/nav flag
    ib_match = resolve_ui_graph(
        {
            "nav": {
                "transition": {
                    "active": True,
                    "status": "input_blocked",
                    "reasons": ["img_blockInput"],
                    "label": "Signing in",
                }
            }
        },
        graph=graph,
    )
    assert ib_match.node == "Transition"
    assert ib_match.transition_status == "input_blocked"
    assert ib_match.transition_reasons == ("img_blockInput",)

    # 2. Safety invariant: NetworkErrorPopup and FatalErrorPopup are NEVER masked as transitions
    net_err_payload = {
        "scene": "LoadingScene",
        "nav": {"isNetworking": True, "inTransition": True, "transition": {"active": True, "status": "connecting"}},
        "FadeEffect": {"active": True},
        "buttons": [
            {"path": "/Canvas/[Rect]ErrorUI/[Image]Frame/[Button]Retry", "name": "[Button]Retry", "interactable": True}
        ],
    }
    assert classify_transition(net_err_payload).active is False
    assert resolve_ui_graph(net_err_payload, graph=graph).node == "NetworkErrorPopup"

    fatal_err_payload = {
        "scene": "LoadingScene",
        "nav": {"isNetworking": True, "inTransition": True, "transition": {"active": True, "status": "progress_bar"}},
        "activePanels": [{"kind": "UIPopup", "typeName": "ErrorUI", "isOpened": True}],
        "buttons": [
            {"path": "/Canvas/[Rect]ErrorUI/[Image]Frame/[Button]Report", "name": "[Button]Report", "interactable": True}
        ],
    }
    assert classify_transition(fatal_err_payload).active is False
    assert resolve_ui_graph(fatal_err_payload, graph=graph).node == "FatalErrorPopup"

    # 3. ScreenNavigator includes transition_status in wait message & connecting on BridgeBusyError
    nav_client = MagicMock()
    nav_client.get_mirror_state.return_value = {"available": False}
    nav_client.get_ui.return_value = {"scene": "MainUIScene", "nav": {"isNetworking": True}}
    nav = ScreenNavigator(graph, nav_client)
    wait_step = nav.step_toward("Lobby")
    assert wait_step.status == NavStatus.WAIT
    assert "connecting" in wait_step.message
    assert wait_step.location is not None and wait_step.location.transition_status == "connecting"

    nav_client.get_ui.side_effect = BridgeBusyError("Read timed out")
    busy_step = nav.step_toward("Lobby")
    assert busy_step.status == NavStatus.WAIT
    assert busy_step.location is not None and busy_step.location.transition_status == "connecting"

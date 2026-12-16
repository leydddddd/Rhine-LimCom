from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from limbud_assist.nav import NavigationGraph

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "discover_ui_graph.py"
_SPEC = importlib.util.spec_from_file_location("discover_ui_graph", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules["discover_ui_graph"] = _MOD
_SPEC.loader.exec_module(_MOD)

is_safe_button = _MOD.is_safe_button
merge_snapshot_into_graph = _MOD.merge_snapshot_into_graph


def test_is_safe_button_blocks_dangerous_and_paid_keywords() -> None:
    unsafe_cases = [
        ("MirrordungeonAchievementUIPopup/btn_purchaseLevel", "btn_purchaseLevel", "Purchase Level"),
        ("Shop/btn_buy", "btn_buy", "Buy"),
        ("MainUIScene/btn_lunacyShop", "btn_lunacyShop", "Lunacy"),
        ("Store/btn_paidPack", "btn_paidPack", "$9.99"),
        ("Store/btn_cash", "btn_cash", "Cash"),
        ("Extract/btn_gacha", "btn_gacha", "Extract"),
        ("Vending/btn_dispense", "btn_dispense", "Dispense"),
        ("Sinner/btn_uptie", "btn_uptie", "Uptie"),
        ("Ego/btn_threadspin", "btn_threadspin", "Threadspin"),
        ("Battle/btn_forfeit", "btn_forfeit", "Forfeit"),
        ("Mirror/btn_retire", "btn_retire", "Retire"),
        ("Account/btn_delete", "btn_delete", "Delete"),
        ("Menu/btn_secede", "btn_secede", "Secede"),
        ("Menu/btn_logout", "btn_logout", "Log Out"),
        ("Notice/btn_webview", "btn_webview", "Details"),
        ("MirrorDungeonEntrance/btn_enter", "btn_enter", "Enter"),
        ("Formation/btn_deploy", "btn_deploy", "Deploy"),
        ("Mailbox/btn_claimAll", "btn_claimAll", "Claim"),
        ("Shop/btn_sellGift", "btn_sellGift", "Sell"),
        ("Shop/btn_fuse", "btn_fuse", "Fuse"),
        ("Shop/btn_enhance", "btn_enhance", "Enhance"),
        ("SettingsPopup/[Button]Quit", "[Button]Quit", "Quit"),
        ("", "", ""),
    ]
    for path, name, text in unsafe_cases:
        assert is_safe_button(path, name, text) is False, f"Expected unsafe: {path!r}, {name!r}, {text!r}"

    safe_cases = [
        ("MainUIScene/_driveBtn", "btn_drive", "Drive"),
        ("StageChapterSelectionScreen/_backBtn", "btn_back", "Back"),
        ("MailboxPopup/_closeBtn", "btn_close", "Close"),
        ("StageChapterSelectionScreen/_mirrorDungeonBtn", "btn_mirror_dungeon", "Mirror Dungeon"),
        ("MainUIScene/btn_centerMenu", "btn_centerMenu", "Center"),
    ]
    for path, name, text in safe_cases:
        assert is_safe_button(path, name, text) is True, f"Expected safe: {path!r}, {name!r}, {text!r}"


def test_merge_snapshot_into_graph_preserves_edges_and_filters_unsafe_buttons() -> None:
    base_data = NavigationGraph.load_default().to_dict()
    original_edge_count = len(base_data["edges"])

    ui_payload = {
        "MAINUI_PANEL_TYPE": "StageChapterSelectionScreen",
        "activePanels": [
            {
                "kind": "UIPanel",
                "typeName": "StageChapterSelectionScreen",
                "panelType": "StageChapterSelectionScreen",
                "isOpened": True,
                "path": "Canvas/StageChapterSelectionScreen",
            }
        ],
        "buttons": [
            {
                "path": "Canvas/StageChapterSelectionScreen/_mirrorDungeonBtn",
                "name": "_mirrorDungeonBtn",
                "text": "Mirror Dungeon",
                "centerX": 500,
                "centerY": 300,
                "interactable": True,
            },
            {
                "path": "Canvas/StageChapterSelectionScreen/btn_purchaseLevel",
                "name": "btn_purchaseLevel",
                "text": "Purchase",
                "centerX": 600,
                "centerY": 400,
                "interactable": True,
            },
        ],
    }

    merged = merge_snapshot_into_graph(
        base_data,
        ui_payload,
        {"available": False, "isRunning": False},
        source_node="Lobby",
        clicked_button={
            "path": "MainUIScene/_driveBtn2",
            "name": "_driveBtn2",
            "text": "Drive",
            "centerX": 210,
            "centerY": 620,
        },
    )

    # All original edges preserved + 1 newly discovered safe edge
    assert len(merged["edges"]) == original_edge_count + 1
    assert "Canvas/StageChapterSelectionScreen" in merged["nodes"]["Drive"]["signature_paths"]

    discovered_paths = {b["path"] for b in merged["nodes"]["Drive"].get("discovered_buttons", [])}
    assert "Canvas/StageChapterSelectionScreen/_mirrorDungeonBtn" in discovered_paths
    assert "Canvas/StageChapterSelectionScreen/btn_purchaseLevel" not in discovered_paths

    # Existing Drive -> MirrorDungeonEntrance edge keeps its identity while gaining fallback coords if empty
    md_edges = [
        e for e in merged["edges"] if e["src"] == "Drive" and e["dst"] == "MirrorDungeonEntrance"
    ]
    assert len(md_edges) == 1
    assert md_edges[0]["fallback_x"] == 500
    assert md_edges[0]["fallback_y"] == 300

    # Resulting graph remains valid
    reloaded = NavigationGraph.from_dict(merged)
    assert reloaded.shortest_path("Lobby", "MirrorDungeonEntrance") is not None

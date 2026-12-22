from __future__ import annotations

from collections.abc import Iterator
import json
import os
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent
from PySide6.QtWidgets import QApplication, QLabel
import pytest

from limbud_assist import cli
from limbud_assist.config import AppConfig, TeamProfile
from limbud_assist.masterdb.loader import MasterDB, ThemePackMeta
from limbud_assist.ui.app import NAV_TABS, MainWindow, load_app_qss
from limbud_assist.ui.pages_mirror import MD_HELP_TEXTS, PATH_PRESETS
from limbud_assist.ui.theme import apply_app_theme, build_app_qss
from limbud_assist.ui.widgets import CollapsibleSection, HelpBadge, make_help_badge, wrap_with_help


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    apply_app_theme(app, load_app_qss())
    return app


@pytest.fixture()
def main_window(qapp: QApplication, tmp_path: Path) -> Iterator[MainWindow]:
    db = MasterDB(
        themes={
            101: ThemePackMeta(theme_id=101, name="Hell's Chicken", is_event=True, normal_weight=15.0, hard_weight=5.0),
            202: ThemePackMeta(theme_id=202, name="Unloved", is_event=False, normal_weight=25.0, hard_weight=30.0),
        },
        start_buffs={
            "buff_1": {"id": "buff_1", "name": "Starter Cost+", "description": "Extra Cost"},
            "buff_2": {"id": "buff_2", "name": "EGO Gift+", "description": "Extra Gift"},
        },
    )
    cfg = AppConfig()
    win = MainWindow(cfg=cfg, config_path=tmp_path / "config.yaml", db=db)
    yield win
    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_qss_uses_limbus_palette_and_no_cyan() -> None:
    qss = build_app_qss("check.svg", "down.svg", "up.svg")
    assert "#F2B705" in qss
    assert "#C81D25" in qss
    assert ("#0E0E11" in qss) or ("rgba(14, 14, 17" in qss)
    assert "#06b6d4" not in qss.lower()

    resolved_qss = load_app_qss()
    assert "#F2B705" in resolved_qss
    assert "#06b6d4" not in resolved_qss.lower()


def test_mainwindow_nav_tabs_exact_order(main_window: MainWindow) -> None:
    expected = (
        "Main",
        "Mirror Dungeon",
        "Luxcavation",
        "Refraction Railway",
        "Reflectorial",
        "Schemacraft",
        "Settings",
    )
    assert NAV_TABS == expected
    rendered = tuple(btn.text() for btn in main_window.nav_buttons)
    assert rendered == expected
    assert len(main_window.pages) == 7
    assert main_window.page_stack.count() == 7


def test_main_and_mirror_subtab_switching(main_window: MainWindow, qapp: QApplication) -> None:
    main_titles = tuple(btn.text() for btn in main_window.main_page.sub_tab_bar.buttons)
    assert main_titles == ("Daily Routine", "Enkephalin Exchange", "Auto Claim Reward")
    assert main_window.main_page.stack.count() == 3

    for idx in range(3):
        main_window.main_page.sub_tab_bar.set_active(idx)
        qapp.processEvents()
        assert main_window.main_page.stack.currentIndex() == idx
        assert main_window.main_page.sub_tab_bar.current_index() == idx

    main_window.select_nav_tab(1)
    mirror_titles = tuple(btn.text() for btn in main_window.mirror_page.sub_tab_bar.buttons)
    assert mirror_titles == (
        "Run & Path",
        "Team Selection",
        "Theme, Start & Shop",
        "Achievement Reward Claim",
    )
    assert main_window.mirror_page.stack.count() == 4

    for idx in range(4):
        main_window.mirror_page.sub_tab_bar.set_active(idx)
        qapp.processEvents()
        assert main_window.mirror_page.stack.currentIndex() == idx
        assert main_window.mirror_page.sub_tab_bar.current_index() == idx


def test_config_roundtrip_via_ui_widgets(main_window: MainWindow) -> None:
    initial = AppConfig()
    initial.enkephalin.reserve_enkephalin = 20
    initial.enkephalin.lunacy_refill_limit = 1
    initial.auto_claim.mail = False
    initial.mirror.difficulty = "normal"
    initial.mirror.floor_3_exit = False
    initial.mirror.clash_guard = "off"
    initial.mirror.shop.fuse_mode = "system_only"
    initial.mirror.teams = [
        TeamProfile(formation_id=2, name="Burn Team", primary_archetype="Burn", deploy_count=6)
    ]
    initial.bridge.time_scale = 2.0
    initial.bridge.loader_dir = ""
    initial.bridge.delivery_mode = "manual_map"
    initial.bridge.auto_attach = True

    main_window.load_from_config(initial)

    # Mutate UI widgets directly across Main, Mirror, and Settings pages
    main_window.main_page.spin_reserve_enkephalin.setValue(65)
    main_window.main_page.spin_lunacy_refill_limit.setValue(3)
    main_window.main_page.chk_allow_enkephalin_box.setChecked(True)
    main_window.main_page.chk_claim_bp_missions.setChecked(False)
    main_window.main_page.chk_claim_mail.setChecked(True)
    main_window.main_page.chk_claim_attendance.setChecked(False)

    diff_idx = main_window.mirror_page.combo_difficulty.findData("hard")
    assert diff_idx >= 0
    main_window.mirror_page.combo_difficulty.setCurrentIndex(diff_idx)
    main_window.mirror_page.chk_floor_3_exit.setChecked(True)

    guard_idx = main_window.mirror_page.combo_clash_guard.findData("defend_hopeless")
    assert guard_idx >= 0
    main_window.mirror_page.combo_clash_guard.setCurrentIndex(guard_idx)

    ego_idx = main_window.mirror_page.combo_ego_policy.findData("clash_rescue")
    assert ego_idx >= 0
    main_window.mirror_page.combo_ego_policy.setCurrentIndex(ego_idx)

    fuse_idx = main_window.mirror_page.combo_fuse_mode.findData("aggressive")
    assert fuse_idx >= 0
    main_window.mirror_page.combo_fuse_mode.setCurrentIndex(fuse_idx)

    main_window.settings_page.spin_time_scale.setValue(7.5)
    std_idx = main_window.settings_page.combo_delivery_mode.findData("standard")
    assert std_idx >= 0
    main_window.settings_page.combo_delivery_mode.setCurrentIndex(std_idx)
    main_window.settings_page.chk_auto_attach.setChecked(False)
    main_window.settings_page.edit_loader_dir.setText("C:/CustomLoader")

    round_tripped = main_window.to_config()
    assert round_tripped.enkephalin.reserve_enkephalin == 65
    assert round_tripped.enkephalin.lunacy_refill_limit == 3
    assert round_tripped.enkephalin.allow_enkephalin_box is True
    assert round_tripped.auto_claim.bp_missions is False
    assert round_tripped.auto_claim.mail is True
    assert round_tripped.auto_claim.attendance is False
    assert round_tripped.mirror.difficulty == "hard"
    assert round_tripped.mirror.floor_3_exit is True
    assert round_tripped.mirror.clash_guard == "defend_hopeless"
    assert round_tripped.mirror.ego_policy == "clash_rescue"
    assert round_tripped.mirror.shop.fuse_mode == "aggressive"
    assert round_tripped.mirror.teams[0].formation_id == 2
    assert round_tripped.mirror.teams[0].name == "Burn Team"
    assert round_tripped.bridge.time_scale == pytest.approx(7.5)
    assert round_tripped.bridge.delivery_mode == "standard"
    assert round_tripped.bridge.auto_attach is False
    assert round_tripped.bridge.loader_dir == "C:/CustomLoader"

    # Verify clamped spinbox range for Lunacy refill cap (0..3) and Bridge speed (1.0..10.0)
    assert main_window.main_page.spin_lunacy_refill_limit.minimum() == 0
    assert main_window.main_page.spin_lunacy_refill_limit.maximum() == 3
    assert main_window.settings_page.spin_time_scale.minimum() == pytest.approx(1.0)
    assert main_window.settings_page.spin_time_scale.maximum() == pytest.approx(10.0)


def test_coming_soon_tabs_and_start_cta_state(main_window: MainWindow, qapp: QApplication) -> None:
    # Initial Main tab
    main_window.select_nav_tab(0)
    qapp.processEvents()
    assert main_window.start_btn.isEnabled() is True
    assert main_window.start_btn.text() == "Start Daily Routine"

    # Mirror Dungeon tab
    main_window.select_nav_tab(1)
    qapp.processEvents()
    assert main_window.start_btn.isEnabled() is True
    assert main_window.start_btn.text() == "Start Mirror Dungeon"

    # Coming Soon tabs (indices 2..5)
    for idx, tab_name in enumerate(("Luxcavation", "Refraction Railway", "Reflectorial", "Schemacraft"), start=2):
        main_window.select_nav_tab(idx)
        qapp.processEvents()
        assert main_window.page_stack.currentIndex() == idx
        assert main_window.start_btn.isEnabled() is False
        labels = [lbl.text() for lbl in main_window.page_stack.currentWidget().findChildren(QLabel)]
        assert "COMING SOON" in labels
        assert any(tab_name.upper() in text for text in labels)

    # Settings tab (index 6) also disables Start CTA
    main_window.select_nav_tab(6)
    qapp.processEvents()
    assert main_window.start_btn.isEnabled() is False

    # Return to Main -> re-enabled with context-aware label
    main_window.select_nav_tab(0)
    qapp.processEvents()
    assert main_window.start_btn.isEnabled() is True
    assert main_window.start_btn.text() == "Start Daily Routine"


def test_cli_help_and_health_mocked(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--help"])
    assert exc_info.value.code == 0
    help_out = capsys.readouterr().out
    assert "--health" in help_out
    assert "--sync-masterdb" in help_out
    assert "--dry-run" in help_out
    assert "--mode" in help_out
    assert "--ui" in help_out

    mock_client = MagicMock()
    mock_client.get_health.return_value = {
        "status": "ok",
        "components": {"speedHackDetector": {"isCheatDetected": False}},
    }

    with patch("limbud_assist.cli.DirectBridgeClient", return_value=mock_client):
        rc = cli.main(["--config", str(tmp_path / "missing.yaml"), "--health"])
    assert rc == 0
    health_out = capsys.readouterr().out
    assert "ACTk SpeedHackDetector: SAFE" in health_out
    parsed_json = json.loads(health_out.split("\nACTk")[0])
    assert parsed_json["status"] == "ok"
    mock_client.close.assert_called_once()

    # ACTk tripped returns non-zero exit code
    mock_client.reset_mock()
    mock_client.get_health.return_value = {
        "status": "ok",
        "components": {"speedHackDetector": {"isCheatDetected": True}},
    }
    with patch("limbud_assist.cli.DirectBridgeClient", return_value=mock_client):
        rc_tripped = cli.main(["--config", str(tmp_path / "missing.yaml"), "--health"])
    assert rc_tripped == 1
    tripped_out = capsys.readouterr().out
    assert "ACTk SpeedHackDetector: TRIPPED" in tripped_out


def test_help_badge_and_collapsible_section_widgets(qapp: QApplication) -> None:
    badge = make_help_badge("Initial help text")
    assert badge.objectName() == "HelpBadge"
    assert badge.width() == 16 and badge.height() == 16
    assert badge.cursor().shape() == Qt.CursorShape.WhatsThisCursor
    assert badge.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert badge.toolTip() == "Initial help text"

    badge.set_help_text("Updated hover tip")
    assert badge.toolTip() == "Updated hover tip"
    assert badge.help_text() == "Updated hover tip"

    enter_ev = QEnterEvent(QPointF(4, 4), QPointF(4, 4), QPointF(4, 4))
    badge.enterEvent(enter_ev)
    badge.leaveEvent(QEvent(QEvent.Type.Leave))

    lbl = QLabel("Setting")
    wrapped = wrap_with_help(lbl, "Explains setting")
    badges = wrapped.findChildren(HelpBadge)
    assert len(badges) == 1
    assert badges[0].toolTip() == "Explains setting"

    section = CollapsibleSection("Advanced Settings", expanded=False)
    child = QLabel("Hidden Child", section.content_widget)
    section.content_layout.addWidget(child)
    assert section.is_expanded() is False
    assert section.toggle_btn.text() == "▸ Advanced Settings"
    assert section.content_widget.isVisible() is False

    seen: list[bool] = []
    section.toggled.connect(seen.append)
    section.set_expanded(True)
    assert section.is_expanded() is True
    assert section.toggle_btn.text() == "▾ Advanced Settings"
    assert seen == [True]
    assert child.text() == "Hidden Child"

    section.toggle_btn.click()
    assert section.is_expanded() is False
    assert section.toggle_btn.text() == "▸ Advanced Settings"
    assert seen == [True, False]


def test_mirror_presets_help_badges_and_collapsed_advanced_roundtrip(
    main_window: MainWindow,
) -> None:
    mirror_page = main_window.mirror_page
    assert len(MD_HELP_TEXTS) >= 25

    # All 4 advanced sections start collapsed
    for section in (
        mirror_page.advanced_run_section,
        mirror_page.advanced_team_section,
        mirror_page.advanced_theme_section,
        mirror_page.advanced_shop_section,
    ):
        assert section.is_expanded() is False

    # Every Mirror sub-page has HelpBadge (?) controls attached
    assert len(mirror_page.findChildren(HelpBadge)) >= 25

    # Selecting a Path Preset updates DAG encounter weights & round-trips
    combat_idx = mirror_page.combo_path_preset.findData("combat_heavy")
    assert combat_idx >= 0
    mirror_page.combo_path_preset.setCurrentIndex(combat_idx)
    items = mirror_page.encounter_weights_editor.get_items()
    assert items[0][0] == "HARD_BATTLE"

    events_idx = mirror_page.combo_path_preset.findData("events_shops")
    assert events_idx >= 0
    mirror_page.combo_path_preset.setCurrentIndex(events_idx)
    items_ev = mirror_page.encounter_weights_editor.get_items()
    assert items_ev[0][0] == "EVENT"

    # Round-trip all advanced widgets while their CollapsibleSections stay collapsed
    cfg = AppConfig()
    cfg.mirror.save_without_claiming = True
    cfg.mirror.clash_guard = "pause_on_fatal"
    cfg.mirror.ego_policy = "both"
    cfg.mirror.theme_preferred_threshold = 42.5
    cfg.mirror.floor5_event_pack_mode = "prefer"
    cfg.mirror.start_buff_priority = ["buff_2"]
    cfg.mirror.shop.heal_hp_threshold = 0.72
    cfg.mirror.shop.cost_reserve = 250
    cfg.mirror.shop.max_normal_refresh = 3
    cfg.mirror.shop.max_keyword_refresh = 2
    cfg.mirror.shop.fuse_mode = "off"
    cfg.mirror.shop.enable_fixed_recipes = False
    cfg.mirror.shop.skill_replacement = False
    cfg.mirror.shop.do_not_sell = False
    cfg.mirror.teams = [
        TeamProfile(
            formation_id=1,
            name="Hybrid Team",
            primary_archetype="Bleed",
            secondary_archetype="Poise",
            round1_defense_for_solo=True,
            re_formation_each_floor=True,
        )
    ]

    main_window.load_from_config(cfg)
    assert mirror_page.advanced_run_section.is_expanded() is False
    assert mirror_page.advanced_team_section.is_expanded() is False
    assert mirror_page.advanced_theme_section.is_expanded() is False
    assert mirror_page.advanced_shop_section.is_expanded() is False

    # Mutate collapsed widgets directly and apply back to config
    mirror_page.chk_save_without_claiming.setChecked(False)
    mirror_page.spin_theme_threshold.setValue(18.0)
    mirror_page.spin_cost_reserve.setValue(333)
    mirror_page.chk_do_not_sell.setChecked(True)
    mirror_page.chk_team_round1_def.setChecked(False)
    mirror_page.combo_path_preset.setCurrentIndex(mirror_page.combo_path_preset.findData("combat_heavy"))

    out = main_window.to_config()
    assert out.mirror.save_without_claiming is False
    assert out.mirror.clash_guard == "pause_on_fatal"
    assert out.mirror.ego_policy == "both"
    assert out.mirror.theme_preferred_threshold == pytest.approx(18.0)
    assert out.mirror.floor5_event_pack_mode == "prefer"
    assert out.mirror.start_buff_priority == ["buff_2"]
    assert out.mirror.shop.heal_hp_threshold == pytest.approx(0.72)
    assert out.mirror.shop.cost_reserve == 333
    assert out.mirror.shop.max_normal_refresh == 3
    assert out.mirror.shop.max_keyword_refresh == 2
    assert out.mirror.shop.fuse_mode == "off"
    assert out.mirror.shop.enable_fixed_recipes is False
    assert out.mirror.shop.skill_replacement is False
    assert out.mirror.shop.do_not_sell is True
    assert out.mirror.teams[0].secondary_archetype == "Poise"
    assert out.mirror.teams[0].round1_defense_for_solo is False
    assert out.mirror.teams[0].re_formation_each_floor is True
    assert out.mirror.encounter_weights["HARD_BATTLE"] == pytest.approx(
        PATH_PRESETS["combat_heavy"][1]["HARD_BATTLE"]
    )


def test_update_account_status_live_nested_and_legacy_flat(main_window: MainWindow) -> None:
    page = main_window.main_page

    # Live AccountService.cs nested payload
    page.update_account_status(
        {
            "userInfo": {
                "stamina": 85,
                "enkephalin": 85,
                "maxStamina": 140,
                "maxEnkephalin": 140,
            },
            "currencies": {
                "enkephalinModules": 17,
                "enkephalinBoxes": 4,
                "totalLunacy": 1200,
                "paidLunacy": 200,
                "freeLunacy": 1000,
            },
            "battlePass": {
                "level": 60,
                "exp": 5,
                "dailyRedDot": False,
                "weeklyRedDot": False,
                "seasonRedDot": False,
                "hasMissionRedDot": False,
                "hasRewardRedDot": True,
                "isExRewardExist": False,
                "isOverLevelRewardRemain": False,
                "claimableDailyCount": 0,
                "claimableWeeklyCount": 0,
                "claimableSeasonCount": 0,
                "claimableMissionTotal": 0,
            },
            "mailbox": {"collectableCount": 0, "totalCount": 9},
            "attendance": {"hasClaimableReward": False},
            "mirrorDungeon": {
                "isRunning": True,
                "isEndDungeon": False,
                "difficulty": "NORMAL",
                "currentFloor": 2,
                "currentNodeId": 10,
                "cost": 300,
                "weeklyBonusRemaining": 2,
                "weeklyBonusTotal": 3,
                "achievementRedDot": False,
            },
        }
    )
    assert page.enkephalin_label.text() == "85 / 140"
    assert page.modules_label.text() == "17"
    assert page.bp_label.text() == "Lv.60 (Claimable)"
    assert page.mail_label.text() == "0"
    assert page.md_bonus_label.text() == "2 / 3"
    assert page.active_md_label.text() == "In Progress (NORMAL F2)"

    # Nested Clear + floor-only running + not running cases
    page.update_account_status(
        {
            "battlePass": {
                "level": 61,
                "hasMissionRedDot": False,
                "hasRewardRedDot": False,
                "isExRewardExist": False,
                "isOverLevelRewardRemain": False,
                "dailyRedDot": False,
                "weeklyRedDot": False,
                "seasonRedDot": False,
                "claimableMissionTotal": 0,
            },
            "currencies": {"enkephalinModules": True},
            "mirrorDungeon": {
                "isRunning": True,
                "difficulty": "",
                "currentFloor": 2,
                "weeklyBonusRemaining": 1,
            },
        }
    )
    assert page.bp_label.text() == "Lv.61 (Clear)"
    assert page.modules_label.text() == "--"
    assert page.md_bonus_label.text() == "1"
    assert page.active_md_label.text() == "In Progress (F2)"

    page.update_account_status(
        {
            "mirrorDungeon": {"isRunning": False, "weeklyBonusRemaining": 0, "weeklyBonusTotal": 3},
        }
    )
    assert page.md_bonus_label.text() == "0 / 3"
    assert page.active_md_label.text() == "None"

    # Legacy flat payload fallback
    page.update_account_status(
        {
            "enkephalin": 40,
            "maxEnkephalin": 120,
            "modules": 8,
            "bpLevel": 30,
            "bpRedDot": False,
            "claimableMail": 3,
            "mdWeeklyBonuses": 2,
            "activeMd": True,
        }
    )
    assert page.enkephalin_label.text() == "40 / 120"
    assert page.modules_label.text() == "8"
    assert page.bp_label.text() == "Lv.30 (Clear)"
    assert page.mail_label.text() == "3"
    assert page.md_bonus_label.text() == "2"
    assert page.active_md_label.text() == "In Progress"


def test_settings_native_loader_signals_wired(main_window: MainWindow) -> None:
    from limbud_assist.bridge.native_bridge import NativeAttachResult

    ok_res = NativeAttachResult(ok=True, port=8767, pid=999, already_attached=False, message="Attached OK")
    with patch("limbud_assist.ui.app.ensure_native_bridge_attached", return_value=ok_res) as mock_attach, \
         patch.object(main_window, "_on_check_health") as mock_health:
        main_window.settings_page.attach_bridge_btn.click()
    mock_attach.assert_called_once()
    mock_health.assert_called_once()

    with patch("limbud_assist.ui.app.detach_native_bridge", return_value=ok_res) as mock_detach, \
         patch.object(main_window, "_on_check_health") as mock_health:
        main_window.settings_page.detach_bridge_btn.click()
    mock_detach.assert_called_once()
    mock_health.assert_called_once()


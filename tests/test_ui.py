from __future__ import annotations

from collections.abc import Iterator
import json
import os
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel
import pytest

from limbud_assist import cli
from limbud_assist.config import AppConfig, TeamProfile
from limbud_assist.masterdb.loader import MasterDB, ThemePackMeta
from limbud_assist.ui.app import NAV_TABS, MainWindow, load_app_qss
from limbud_assist.ui.theme import apply_app_theme, build_app_qss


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

    fuse_idx = main_window.mirror_page.combo_fuse_mode.findData("aggressive")
    assert fuse_idx >= 0
    main_window.mirror_page.combo_fuse_mode.setCurrentIndex(fuse_idx)

    main_window.settings_page.spin_time_scale.setValue(7.5)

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
    assert round_tripped.mirror.shop.fuse_mode == "aggressive"
    assert round_tripped.mirror.teams[0].formation_id == 2
    assert round_tripped.mirror.teams[0].name == "Burn Team"
    assert round_tripped.bridge.time_scale == pytest.approx(7.5)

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

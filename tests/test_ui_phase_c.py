"""Phase C (C0-C4) UI tests: branding, WARN markers, disclosure, metadata, and offline preview."""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
import pytest

from limbud_assist.battle_log.registry import TRANSFORM_REGISTRY
from limbud_assist.battle_log.validator import validate_battle_log
from limbud_assist.bridge.native_bridge import (
    BattleLogConfigPushResult,
    BattleLogDiagnosticsResult,
)
from limbud_assist.config import AppConfig, BattleLogConfig
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.ui.app import MainWindow, load_app_qss
from limbud_assist.ui.feature_metadata import (
    FEATURE_DISPLAY_METADATA,
    feature_help_text,
    friendly_feature_name,
)
from limbud_assist.ui.preview import (
    PreviewOutcome,
    build_sample_battle_log,
    build_sample_envelope,
    preview_battle_log_config,
)
from limbud_assist.ui.theme import apply_app_theme
from limbud_assist.ui.widgets import BattleLogFlowWidget, CollapsibleSection, HelpBadge


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    apply_app_theme(app, load_app_qss())
    return app


@pytest.fixture()
def main_window(qapp: QApplication, tmp_path: Path) -> Iterator[MainWindow]:
    cfg = AppConfig()
    win = MainWindow(cfg=cfg, config_path=tmp_path / "config.yaml", db=MasterDB())
    yield win
    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_c0_branding_title_and_header(main_window: MainWindow) -> None:
    assert main_window.windowTitle() == "RhineLimCom"
    assert "RHINELIMCOM" in main_window.header_bar.title_label.text()


def test_c1_slider_range_warn_markers_and_inline_hints(
    main_window: MainWindow,
    qapp: QApplication,
) -> None:
    bp = main_window.battle_page
    main_window.select_nav_tab(1)
    bp.set_sub_tab(1)
    main_window.show()
    qapp.processEvents()

    assert (bp.slider_damage_factor.minimum(), bp.slider_damage_factor.maximum()) == (50, 400)
    assert tuple(bp.slider_damage_factor.warn_markers()) == (75, 200)

    # Default 1.50x is within [0.75x, 2.00x] -> quiet
    assert bp.slider_damage_factor.value() == 150
    assert bp.damage_factor_warn_label.isVisible() is False
    assert bp.damage_factor_warn_label.text() == ""

    # Below 0.75x -> WARN visible
    bp.slider_damage_factor.setValue(60)
    qapp.processEvents()
    assert bp.damage_factor_value_label.text() == "0.60x"
    assert bp.damage_factor_warn_label.isVisible() is True
    assert "WARN" in bp.damage_factor_warn_label.text()

    # Above 2.00x -> WARN visible
    bp.slider_damage_factor.setValue(250)
    qapp.processEvents()
    assert bp.damage_factor_value_label.text() == "2.50x"
    assert bp.damage_factor_warn_label.isVisible() is True
    assert "WARN" in bp.damage_factor_warn_label.text()

    # Back to 1.50x -> quiet
    bp.slider_damage_factor.setValue(150)
    qapp.processEvents()
    assert bp.damage_factor_warn_label.isVisible() is False

    # HP / MP WARN hints inside Advanced tuning
    bp.advanced_battle_log_section.set_expanded(True)
    qapp.processEvents()

    bp.spin_defense_hp_delta.setValue(2500)
    assert bp.defense_hp_warn_label.isVisible() is False
    bp.spin_defense_hp_delta.setValue(2501)
    assert bp.defense_hp_warn_label.isVisible() is True
    bp.spin_defense_hp_delta.setValue(-2501)
    assert bp.defense_hp_warn_label.isVisible() is True
    bp.spin_defense_hp_delta.setValue(0)
    assert bp.defense_hp_warn_label.isVisible() is False

    bp.spin_defense_mp_delta.setValue(20)
    assert bp.defense_mp_warn_label.isVisible() is False
    bp.spin_defense_mp_delta.setValue(21)
    assert bp.defense_mp_warn_label.isVisible() is True
    bp.spin_defense_mp_delta.setValue(-21)
    assert bp.defense_mp_warn_label.isVisible() is True
    bp.spin_defense_mp_delta.setValue(0)
    assert bp.defense_mp_warn_label.isVisible() is False


def test_c2_collapsible_disclosure_focus_policy_and_min_size_render(
    main_window: MainWindow,
    qapp: QApplication,
) -> None:
    sp = main_window.settings_page
    bp = main_window.battle_page

    settings_sections = sp.findChildren(CollapsibleSection)
    assert len(settings_sections) == 2
    battle_sections = bp.findChildren(CollapsibleSection)
    assert len(battle_sections) == 2
    for section in (*settings_sections, *battle_sections):
        assert section.is_expanded() is False

    # Primary controls use accessible TabFocus
    for ctrl in (
        sp.save_config_btn,
        sp.reload_config_btn,
        sp.reset_defaults_btn,
        sp.check_health_btn,
        sp.sync_masterdb_btn,
        sp.attach_bridge_btn,
        sp.detach_bridge_btn,
        bp.push_battle_log_config_btn,
        bp.chk_sanitize_enabled,
        bp.slider_damage_factor,
        bp.push_runtime_features_btn,
        bp.refresh_runtime_status_btn,
        bp.refresh_diagnostics_btn,
    ):
        assert ctrl.focusPolicy() == Qt.FocusPolicy.TabFocus

    # Offscreen render smoke at minimum window dimensions (860, 520) across Battle & Settings
    main_window.resize(860, 520)
    for nav_idx in (1, 7):
        main_window.select_nav_tab(nav_idx)
        main_window.show()
        qapp.processEvents()
        pixmap = main_window.grab()
        assert not pixmap.isNull()
        assert main_window.size().width() == 860
        assert main_window.size().height() == 520


def test_c3_friendly_feature_names_and_help_badges(main_window: MainWindow) -> None:
    bp = main_window.battle_page
    expected_log_keys = {
        "damage_amplifier",
        "defense_modifier",
        "victory_normalizer",
        "mp_economy_tuning",
        "buff_duration_scaling",
        "ego_stock_refill",
        "effect_injector",
        "damage_type_mastery",
        "immortal",
        "heal_regeneration",
        "revive_fallen",
        "infinite_ego",
        "mp_unlimited",
        "loadout_optimizer",
    }
    expected_runtime_keys = {"battle_skip", "instant_kill", "clash_dominance"}
    assert set(FEATURE_DISPLAY_METADATA.keys()) == expected_log_keys | expected_runtime_keys
    assert set(TRANSFORM_REGISTRY.keys()) == expected_log_keys

    # Verbatim internal keys preserved on transform_checkboxes
    assert set(bp.transform_checkboxes.keys()) == expected_log_keys
    for key, chk in bp.transform_checkboxes.items():
        assert chk.text() == friendly_feature_name(key)
        assert chk.text() != key
        assert chk.toolTip() == feature_help_text(key)
        assert len(chk.toolTip().strip()) > 10

    # All 17 features have a 16x16 HelpBadge with plain-language tooltip
    for key in expected_log_keys | expected_runtime_keys:
        badge = bp.feature_help_badges.get(key)
        assert isinstance(badge, HelpBadge)
        assert (badge.width(), badge.height()) == (16, 16)
        assert badge.toolTip() == feature_help_text(key)
        assert len(badge.toolTip().strip()) > 10

    # Runtime card rows show friendly names
    label_texts = {lbl.text() for lbl in bp.findChildren(type(bp.damage_factor_value_label))}
    assert "Battle Speed" in label_texts
    assert "One-Shot Enemies" in label_texts
    assert "Clash Dominance" in label_texts

    # Key domain clarifications present in plain language
    assert "separately" in feature_help_text("victory_normalizer").lower()
    assert "wire values" in feature_help_text("buff_duration_scaling").lower()
    assert "2.0x" in feature_help_text("battle_skip")
    assert "enemies" in feature_help_text("instant_kill").lower()
    assert "margin" in feature_help_text("clash_dominance").lower()


def test_c4_offline_preview_flow_bar_and_feedback_voice(
    main_window: MainWindow,
    qapp: QApplication,
) -> None:
    sample = build_sample_battle_log()
    envelope = build_sample_envelope(len(sample.logs))
    report = validate_battle_log(sample, envelope=envelope)
    assert report.status == "PASS"
    assert all(item.status == "PASS" for item in report.results)
    assert validate_battle_log(sample).passed is True

    default_outcome = preview_battle_log_config(BattleLogConfig())
    assert isinstance(default_outcome, PreviewOutcome)
    assert default_outcome.status == "PASS"
    assert default_outcome.invariant_status == "PASS"
    assert default_outcome.config_warnings == ()

    warn_factor_outcome = preview_battle_log_config(BattleLogConfig(damage_factor=2.5))
    assert warn_factor_outcome.status == "WARN"
    assert len(warn_factor_outcome.config_warnings) == 1

    warn_hp_outcome = preview_battle_log_config(BattleLogConfig(defense_hp_delta=3000))
    assert warn_hp_outcome.status == "WARN"
    assert len(warn_hp_outcome.config_warnings) == 1

    # Unexpected error in preview never raises
    bad_cfg = BattleLogConfig()
    object.__setattr__(bad_cfg, "enabled_transforms", ["nonexistent_transform"])
    fail_outcome = preview_battle_log_config(bad_cfg)
    assert fail_outcome.status == "FAIL"
    assert "Dry-run FAIL" in fail_outcome.summary

    # Live UI preview & BattleLogFlowWidget updates
    bp = main_window.battle_page
    assert isinstance(bp.battle_log_flow, BattleLogFlowWidget)
    assert bp.preview_status_badge.text() == "PREVIEW: PASS"
    assert bp.battle_log_flow.stages()["Invariants"] == "ok"

    bp.chk_sanitize_enabled.setChecked(True)
    bp.slider_damage_factor.setValue(250)
    qapp.processEvents()
    assert bp.preview_status_badge.text() == "PREVIEW: WARN"
    assert bp.preview_status_badge.property("status") == "warn"
    assert bp.battle_log_flow.stages()["Upload"] == "warn"
    assert "Dry-run WARN" in bp.battle_log_flow.summary_text()

    bp.slider_damage_factor.setValue(150)
    qapp.processEvents()
    assert bp.preview_status_badge.text() == "PREVIEW: PASS"
    assert bp.battle_log_flow.stages()["Transform"] == "ok"
    assert bp.battle_log_flow.stages()["Upload"] == "ok"

    # Feedback voice on config push
    bp.update_battle_log_push_status(
        BattleLogConfigPushResult(
            ok=True,
            status="ok",
            config={"sanitize_enabled": True, "enabled_transforms": ["damage_amplifier"]},
            monitor_only=False,
            mutation_active=True,
            message="Applied.",
        )
    )
    assert bp.battle_log_push_status_label.text().startswith("Configured — Damage Boost active")
    assert bp.battle_log_push_status_label.property("tone") == "ok"

    bp.update_battle_log_push_status(
        BattleLogConfigPushResult(
            ok=True,
            status="ok",
            config={"sanitize_enabled": False},
            monitor_only=True,
            mutation_active=False,
            message="Applied.",
        )
    )
    assert bp.battle_log_push_status_label.text().startswith("Configured — monitor-only")
    assert bp.battle_log_push_status_label.property("tone") == "idle"

    bp.update_battle_log_push_status(
        BattleLogConfigPushResult(
            ok=False,
            status="rejected",
            config=None,
            monitor_only=True,
            mutation_active=False,
            message="Invalid damage_factor",
        )
    )
    assert bp.battle_log_push_status_label.text().startswith("Rejected —")
    assert bp.battle_log_push_status_label.property("tone") == "error"

    # Diagnostics refresh updates BattleLogFlowWidget
    bp.update_battle_log_diagnostics(
        BattleLogDiagnosticsResult(
            ok=True,
            status="ok",
            diagnostics={
                "battlesObserved": 1,
                "passCount": 0,
                "warnCount": 0,
                "failCount": 1,
                "failClosedCount": 1,
                "driftDetected": False,
                "mutationActive": True,
            },
            config={"sanitize_enabled": True},
            records=[],
            message="Fetched.",
        )
    )
    assert bp.battle_log_flow.stages()["Invariants"] == "error"
    assert "Fail-Closed 1" in bp.battle_log_flow.summary_text()

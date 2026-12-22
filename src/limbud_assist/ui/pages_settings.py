"""Settings tab page and Coming Soon placeholder page builder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.battle_log.registry import TRANSFORM_REGISTRY
from limbud_assist.battle_log.transforms import CANONICAL_INVARIANTS
from limbud_assist.battle_log.validator import ValidationConfig
from limbud_assist.bridge.installer import detect_game_dir, inspect_bepinex_status
from limbud_assist.bridge.native_bridge import (
    BattleLogConfigPushResult,
    BattleLogDiagnosticsResult,
    inspect_native_loader_status,
)
from limbud_assist.config import AppConfig, BattleLogConfig
from limbud_assist.ui.theme import apply_no_focus, make_section_card
from limbud_assist.ui.widgets import NoWheelComboBox, NoWheelSlider


def _set_badge(badge: QLabel, text: str, status: str) -> None:
    badge.setText(text)
    badge.setProperty("status", status)
    style = badge.style()
    if style is not None:
        style.unpolish(badge)
        style.polish(badge)


def _safe_count(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        return default
    return val


def _wrap_scroll(content: QWidget, parent: QWidget | None = None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setObjectName("ScrollContent")
    scroll.setWidget(content)
    return scroll


def build_coming_soon_page(
    title: str,
    description: str,
    parent: QWidget | None = None,
) -> QWidget:
    """Build a scrollable SectionCard placeholder page for upcoming modules."""
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 4, 4)
    outer.setSpacing(8)

    card, body = make_section_card(title, page)
    header_row = QHBoxLayout()
    header_row.setContentsMargins(0, 2, 0, 2)
    header_row.setSpacing(8)

    pill = QLabel("COMING SOON", card)
    pill.setObjectName("HeaderStatusBadge")
    pill.setProperty("status", "idle")
    header_row.addWidget(pill)

    feature_lbl = QLabel(f"{title} Automation Module", card)
    feature_lbl.setObjectName("MonoStat")
    header_row.addWidget(feature_lbl)
    header_row.addStretch(1)
    body.addLayout(header_row)

    desc_lbl = QLabel(description, card)
    desc_lbl.setObjectName("MutedHint")
    desc_lbl.setWordWrap(True)
    body.addWidget(desc_lbl)

    outer.addWidget(card)
    outer.addStretch(1)
    return _wrap_scroll(page, parent)


class SettingsTabPage(QWidget):
    """Settings tab covering Config YAML, Direct Bridge execution, and BepInEx Installer."""

    save_requested = Signal()
    reload_requested = Signal()
    reset_requested = Signal()
    check_health_requested = Signal()
    sync_masterdb_requested = Signal()
    install_bridge_requested = Signal()
    uninstall_bridge_requested = Signal()
    attach_bridge_requested = Signal()
    detach_bridge_requested = Signal()
    push_battle_log_config_requested = Signal()
    refresh_battle_log_diagnostics_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        layout.addWidget(self._build_config_card(content))
        layout.addWidget(self._build_bridge_card(content))
        layout.addWidget(self._build_native_loader_card(content))
        layout.addWidget(self._build_battle_log_card(content))
        layout.addWidget(self._build_battle_log_diagnostics_card(content))
        layout.addWidget(self._build_installer_card(content))
        layout.addStretch(1)

        root.addWidget(_wrap_scroll(content, self), 1)

    def _build_config_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card("Configuration", parent)
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 2, 0, 2)
        btn_row.setSpacing(6)

        self.save_config_btn = QPushButton("Save Config", card)
        self.save_config_btn.setObjectName("ActionPrimary")
        self.reload_config_btn = QPushButton("Reload Config", card)
        self.reload_config_btn.setObjectName("ActionSecondary")
        self.reset_defaults_btn = QPushButton("Reset Defaults", card)
        self.reset_defaults_btn.setObjectName("ActionDanger")

        for btn in (self.save_config_btn, self.reload_config_btn, self.reset_defaults_btn):
            apply_no_focus(btn)
            btn_row.addWidget(btn)
        btn_row.addStretch(1)

        self.save_config_btn.clicked.connect(self.save_requested.emit)
        self.reload_config_btn.clicked.connect(self.reload_requested.emit)
        self.reset_defaults_btn.clicked.connect(self.reset_requested.emit)
        body.addLayout(btn_row)
        return card

    def _build_bridge_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card("Execution & Direct Bridge", parent)
        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(6)

        self.combo_execution_mode = NoWheelComboBox(card)
        self.combo_execution_mode.addItem("Direct Bridge (Live)", "direct_bridge")
        self.combo_execution_mode.addItem("Dry Run (Read-Only)", "dry_run")

        self.spin_port = QSpinBox(card)
        self.spin_port.setRange(1024, 65535)

        self.spin_time_scale = QDoubleSpinBox(card)
        self.spin_time_scale.setRange(1.0, 10.0)
        self.spin_time_scale.setDecimals(1)
        self.spin_time_scale.setSingleStep(0.5)

        self.spin_dispatch_timeout = QDoubleSpinBox(card)
        self.spin_dispatch_timeout.setRange(0.5, 30.0)
        self.spin_dispatch_timeout.setDecimals(1)
        self.spin_dispatch_timeout.setSingleStep(0.5)

        self.edit_pause_hotkey = QLineEdit(card)
        self.edit_stop_hotkey = QLineEdit(card)

        form.addRow("Execution Mode:", self.combo_execution_mode)
        form.addRow("Bridge Port (1024..65535):", self.spin_port)
        form.addRow("Time Scale (1.0..10.0x):", self.spin_time_scale)
        form.addRow("Dispatch Timeout (sec):", self.spin_dispatch_timeout)
        form.addRow("Pause Hotkey:", self.edit_pause_hotkey)
        form.addRow("Stop Hotkey:", self.edit_stop_hotkey)
        body.addLayout(form)

        health_row = QHBoxLayout()
        health_row.setContentsMargins(0, 4, 0, 0)
        health_row.setSpacing(6)

        self.actk_health_badge = QLabel("ACTK: UNKNOWN", card)
        self.actk_health_badge.setObjectName("HeaderStatusBadge")
        self.actk_health_badge.setProperty("status", "idle")
        health_row.addWidget(self.actk_health_badge)

        self.check_health_btn = QPushButton("Check Bridge Health", card)
        self.check_health_btn.setObjectName("ActionSecondary")
        self.sync_masterdb_btn = QPushButton("Sync MasterDB", card)
        self.sync_masterdb_btn.setObjectName("ActionSecondary")

        for btn in (self.check_health_btn, self.sync_masterdb_btn):
            apply_no_focus(btn)
            health_row.addWidget(btn)
        health_row.addStretch(1)

        self.check_health_btn.clicked.connect(self.check_health_requested.emit)
        self.sync_masterdb_btn.clicked.connect(self.sync_masterdb_requested.emit)
        body.addLayout(health_row)
        return card

    def _build_native_loader_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card("Native Loader (RhinesseLoader)", parent)
        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(6)

        self.combo_delivery_mode = NoWheelComboBox(card)
        self.combo_delivery_mode.addItem("Manual Map (Stealth)", "manual_map")
        self.combo_delivery_mode.addItem("Standard LoadLibrary", "standard")

        self.chk_auto_attach = QCheckBox("Auto-Attach Native Bridge on Run", card)

        loader_dir_row = QHBoxLayout()
        loader_dir_row.setContentsMargins(0, 0, 0, 0)
        loader_dir_row.setSpacing(6)
        self.edit_loader_dir = QLineEdit(card)
        self.edit_loader_dir.setPlaceholderText("Optional path to RhinesseLoader (auto-detected if blank)...")
        self.edit_loader_dir.textChanged.connect(self.refresh_native_status)
        loader_dir_row.addWidget(self.edit_loader_dir, 1)

        self.browse_loader_dir_btn = QPushButton("Browse...", card)
        self.browse_loader_dir_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.browse_loader_dir_btn)
        self.browse_loader_dir_btn.clicked.connect(self._on_browse_loader_dir)
        loader_dir_row.addWidget(self.browse_loader_dir_btn)

        form.addRow("Delivery Mode:", self.combo_delivery_mode)
        form.addRow("", self.chk_auto_attach)
        form.addRow("RhinesseLoader Dir:", loader_dir_row)
        body.addLayout(form)

        self.native_status_label = QLabel("Checking native loader artifacts...", card)
        self.native_status_label.setObjectName("MonoStat")
        self.native_status_label.setWordWrap(True)
        body.addWidget(self.native_status_label)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 4, 0, 0)
        action_row.setSpacing(6)

        self.attach_bridge_btn = QPushButton("Attach Native Bridge", card)
        self.attach_bridge_btn.setObjectName("ActionPrimary")
        self.detach_bridge_btn = QPushButton("Detach Native Bridge", card)
        self.detach_bridge_btn.setObjectName("ActionDanger")

        for btn in (self.attach_bridge_btn, self.detach_bridge_btn):
            apply_no_focus(btn)
            action_row.addWidget(btn)
        action_row.addStretch(1)

        self.attach_bridge_btn.clicked.connect(self.attach_bridge_requested.emit)
        self.detach_bridge_btn.clicked.connect(self.detach_bridge_requested.emit)
        body.addLayout(action_row)
        return card

    def _build_battle_log_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card("Battle Log", parent)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 2, 0, 2)
        top_row.setSpacing(6)

        self.battle_log_mode_badge = QLabel("MODE: MONITOR-ONLY", card)
        self.battle_log_mode_badge.setObjectName("HeaderStatusBadge")
        self.battle_log_mode_badge.setProperty("status", "idle")
        top_row.addWidget(self.battle_log_mode_badge)

        self.push_battle_log_config_btn = QPushButton("Apply to Bridge", card)
        self.push_battle_log_config_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.push_battle_log_config_btn)
        self.push_battle_log_config_btn.clicked.connect(self.push_battle_log_config_requested.emit)
        top_row.addWidget(self.push_battle_log_config_btn)
        top_row.addStretch(1)
        body.addLayout(top_row)

        hint_lbl = QLabel(
            "Default is monitor-only (zero memory mutation). Enabling sanitization is an explicit user action.",
            card,
        )
        hint_lbl.setObjectName("MutedHint")
        hint_lbl.setWordWrap(True)
        body.addWidget(hint_lbl)

        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(6)

        self.chk_sanitize_enabled = QCheckBox(
            "Enable Battle Log Sanitization (Explicit Opt-In)", card
        )
        self.chk_sanitize_enabled.setChecked(False)
        self.chk_sanitize_enabled.toggled.connect(self._on_sanitize_toggled)
        form.addRow("", self.chk_sanitize_enabled)

        factor_row = QHBoxLayout()
        factor_row.setContentsMargins(0, 0, 0, 0)
        factor_row.setSpacing(8)
        self.slider_damage_factor = NoWheelSlider(Qt.Orientation.Horizontal, card)
        self.slider_damage_factor.setRange(100, 200)
        self.slider_damage_factor.setSingleStep(1)
        self.slider_damage_factor.setPageStep(5)
        self.slider_damage_factor.setValue(150)
        self.damage_factor_value_label = QLabel("1.50x", card)
        self.damage_factor_value_label.setObjectName("MonoStat")
        self.damage_factor_value_label.setMinimumWidth(44)
        self.slider_damage_factor.valueChanged.connect(self._on_damage_factor_changed)
        factor_row.addWidget(self.slider_damage_factor, 1)
        factor_row.addWidget(self.damage_factor_value_label)
        form.addRow("Damage Factor (1.00x..2.00x):", factor_row)

        vcfg = ValidationConfig()
        self.spin_defense_hp_delta = QSpinBox(card)
        self.spin_defense_hp_delta.setRange(-vcfg.max_single_hit_damage, vcfg.max_single_hit_damage)
        self.spin_defense_hp_delta.setValue(0)
        form.addRow("Defense HP Delta:", self.spin_defense_hp_delta)

        self.spin_defense_mp_delta = QSpinBox(card)
        self.spin_defense_mp_delta.setRange(-vcfg.max_mp_delta_per_round, vcfg.max_mp_delta_per_round)
        self.spin_defense_mp_delta.setValue(0)
        form.addRow("Defense MP Delta:", self.spin_defense_mp_delta)

        self.spin_sanitize_max_timescale = QDoubleSpinBox(card)
        self.spin_sanitize_max_timescale.setRange(0.0, 100.0)
        self.spin_sanitize_max_timescale.setDecimals(1)
        self.spin_sanitize_max_timescale.setSingleStep(0.5)
        self.spin_sanitize_max_timescale.setValue(2.0)
        form.addRow("Sanitize Max Timescale:", self.spin_sanitize_max_timescale)

        default_transforms = set(BattleLogConfig().enabled_transforms)
        self.transform_checkboxes: dict[str, QCheckBox] = {}
        transforms_col = QVBoxLayout()
        transforms_col.setContentsMargins(0, 0, 0, 0)
        transforms_col.setSpacing(4)
        for name, spec in TRANSFORM_REGISTRY.items():
            chk = QCheckBox(name, card)
            chk.setToolTip(spec.description)
            chk.setChecked(name in default_transforms)
            self.transform_checkboxes[name] = chk
            transforms_col.addWidget(chk)
        form.addRow("Enabled Transforms:", transforms_col)

        body.addLayout(form)

        self.battle_log_push_status_label = QLabel("", card)
        self.battle_log_push_status_label.setObjectName("MutedHint")
        self.battle_log_push_status_label.setWordWrap(True)
        body.addWidget(self.battle_log_push_status_label)
        return card

    def _build_battle_log_diagnostics_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card("Battle Log Diagnostics", parent)
        self._diag_records: list[dict[str, Any]] = []

        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 2, 0, 2)
        summary_row.setSpacing(6)

        self.diag_status_badge = QLabel("DIAG: NO DATA", card)
        self.diag_status_badge.setObjectName("HeaderStatusBadge")
        self.diag_status_badge.setProperty("status", "idle")
        summary_row.addWidget(self.diag_status_badge)

        self.diag_counts_label = QLabel(
            "Observed: 0 | PASS: 0 | WARN: 0 | FAIL: 0 | Fail-Closed: 0", card
        )
        self.diag_counts_label.setObjectName("MonoStat")
        self.diag_counts_label.setWordWrap(True)
        summary_row.addWidget(self.diag_counts_label, 1)

        self.refresh_diagnostics_btn = QPushButton("Refresh Diagnostics", card)
        self.refresh_diagnostics_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.refresh_diagnostics_btn)
        self.refresh_diagnostics_btn.clicked.connect(self.refresh_battle_log_diagnostics_requested.emit)
        summary_row.addWidget(self.refresh_diagnostics_btn)
        body.addLayout(summary_row)

        battle_row = QHBoxLayout()
        battle_row.setContentsMargins(0, 0, 0, 0)
        battle_row.setSpacing(6)
        battle_lbl = QLabel("Battle Record:", card)
        battle_lbl.setObjectName("MutedHint")
        self.combo_diag_battle = NoWheelComboBox(card)
        self.combo_diag_battle.currentIndexChanged.connect(self._on_diag_battle_selected)
        battle_row.addWidget(battle_lbl)
        battle_row.addWidget(self.combo_diag_battle, 1)
        body.addLayout(battle_row)

        self.diag_message_label = QLabel(
            "Pull-based diagnostics: click Refresh Diagnostics after a battle or attach.",
            card,
        )
        self.diag_message_label.setObjectName("MutedHint")
        self.diag_message_label.setWordWrap(True)
        body.addWidget(self.diag_message_label)

        self.diag_applied_transforms_label = QLabel("Applied Transforms: none", card)
        self.diag_applied_transforms_label.setObjectName("MonoStat")
        self.diag_applied_transforms_label.setWordWrap(True)
        body.addWidget(self.diag_applied_transforms_label)

        self.diag_fail_closed_label = QLabel("Fail-Closed: No", card)
        self.diag_fail_closed_label.setObjectName("MonoStat")
        self.diag_fail_closed_label.setWordWrap(True)
        body.addWidget(self.diag_fail_closed_label)

        self.diag_fail_closed_banner = QLabel("", card)
        self.diag_fail_closed_banner.setObjectName("DangerBanner")
        self.diag_fail_closed_banner.setWordWrap(True)
        self.diag_fail_closed_banner.setVisible(False)
        body.addWidget(self.diag_fail_closed_banner)

        grid = QGridLayout()
        grid.setContentsMargins(0, 4, 0, 2)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.diag_invariant_rows: dict[str, tuple[QLabel, QLabel]] = {}
        for idx, inv_name in enumerate(CANONICAL_INVARIANTS, start=1):
            num_lbl = QLabel(f"#{idx}", card)
            num_lbl.setObjectName("MutedHint")
            name_lbl = QLabel(inv_name, card)
            name_lbl.setObjectName("MonoStat")
            status_badge = QLabel("--", card)
            status_badge.setObjectName("HeaderStatusBadge")
            status_badge.setProperty("status", "idle")
            status_badge.setMinimumWidth(56)
            status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            detail_lbl = QLabel("", card)
            detail_lbl.setObjectName("MutedHint")
            detail_lbl.setWordWrap(True)
            row_idx = idx - 1
            grid.addWidget(num_lbl, row_idx, 0)
            grid.addWidget(name_lbl, row_idx, 1)
            grid.addWidget(status_badge, row_idx, 2)
            grid.addWidget(detail_lbl, row_idx, 3)
            self.diag_invariant_rows[inv_name] = (status_badge, detail_lbl)
        grid.setColumnStretch(3, 1)
        body.addLayout(grid)
        return card

    def _on_sanitize_toggled(self, checked: bool) -> None:
        if checked:
            _set_badge(self.battle_log_mode_badge, "MODE: SANITIZE ENABLED", "warn")
        else:
            _set_badge(self.battle_log_mode_badge, "MODE: MONITOR-ONLY", "idle")

    def _on_damage_factor_changed(self, value: int) -> None:
        self.damage_factor_value_label.setText(f"{value / 100.0:.2f}x")

    def _on_diag_battle_selected(self, index: int) -> None:
        if index < 0:
            self._render_diagnostic_record(None)
            return
        rec_idx = self.combo_diag_battle.itemData(index)
        if isinstance(rec_idx, bool) or not isinstance(rec_idx, int):
            rec_idx = index
        if 0 <= rec_idx < len(self._diag_records):
            self._render_diagnostic_record(self._diag_records[rec_idx])
        else:
            self._render_diagnostic_record(None)

    def _render_diagnostic_record(self, rec: dict[str, Any] | None) -> None:
        for status_badge, detail_lbl in self.diag_invariant_rows.values():
            _set_badge(status_badge, "--", "idle")
            detail_lbl.setText("")

        if rec is None:
            self.diag_applied_transforms_label.setText("Applied Transforms: none")
            self.diag_fail_closed_label.setText("Fail-Closed: No")
            self.diag_fail_closed_banner.setText("")
            self.diag_fail_closed_banner.setVisible(False)
            return

        raw_invariants = rec.get("invariants")
        if isinstance(raw_invariants, list):
            for entry in raw_invariants:
                if not isinstance(entry, dict):
                    continue
                raw_name = entry.get("name")
                inv_name: str | None = None
                if isinstance(raw_name, str) and raw_name in self.diag_invariant_rows:
                    inv_name = raw_name
                else:
                    entry_id = entry.get("id")
                    if (
                        not isinstance(entry_id, bool)
                        and isinstance(entry_id, int)
                        and 1 <= entry_id <= len(CANONICAL_INVARIANTS)
                    ):
                        inv_name = CANONICAL_INVARIANTS[entry_id - 1]
                if inv_name is None:
                    continue

                raw_status = str(entry.get("status") or "").upper()
                if raw_status == "PASS":
                    badge_state = "ok"
                elif raw_status == "WARN":
                    badge_state = "warn"
                elif raw_status == "FAIL":
                    badge_state = "error"
                else:
                    badge_state = "idle"
                badge_text = raw_status or "--"

                raw_details = entry.get("details")
                detail_text = ""
                if isinstance(raw_details, (list, tuple)):
                    detail_text = "; ".join(
                        item.strip()
                        for item in raw_details
                        if isinstance(item, str) and item.strip()
                    )
                elif isinstance(raw_details, str):
                    detail_text = raw_details.strip()

                status_badge, detail_lbl = self.diag_invariant_rows[inv_name]
                _set_badge(status_badge, badge_text, badge_state)
                detail_lbl.setText(detail_text)

        applied_raw = rec.get("appliedTransforms")
        applied_names = (
            [item for item in applied_raw if isinstance(item, str) and item.strip()]
            if isinstance(applied_raw, list)
            else []
        )
        self.diag_applied_transforms_label.setText(
            f"Applied Transforms: {', '.join(applied_names)}"
            if applied_names
            else "Applied Transforms: none"
        )

        fail_closed = bool(rec.get("failClosed", False))
        reason = str(rec.get("failClosedReason") or "").strip()
        if fail_closed:
            self.diag_fail_closed_label.setText("Fail-Closed: YES")
            self.diag_fail_closed_banner.setText(
                f"FAIL-CLOSED: {reason}"
                if reason
                else "FAIL-CLOSED: rollback triggered; original battle log preserved."
            )
            self.diag_fail_closed_banner.setVisible(True)
        else:
            self.diag_fail_closed_label.setText("Fail-Closed: No")
            self.diag_fail_closed_banner.setText("")
            self.diag_fail_closed_banner.setVisible(False)

    def update_battle_log_push_status(self, result: BattleLogConfigPushResult) -> None:
        """Update the Battle Log push status label from a bridge config push result."""
        if result.ok:
            mode_text = "SANITIZING" if result.mutation_active else "MONITOR-ONLY"
            self.battle_log_push_status_label.setText(f"Bridge: {mode_text} — {result.message}")
        else:
            self.battle_log_push_status_label.setText(f"Bridge ({result.status}): {result.message}")

    def update_battle_log_diagnostics(self, result: BattleLogDiagnosticsResult) -> None:
        """Populate the Battle Log Diagnostics panel from a bridge diagnostics pull result."""
        if not result.ok:
            self._diag_records = []
            self.combo_diag_battle.blockSignals(True)
            try:
                self.combo_diag_battle.clear()
            finally:
                self.combo_diag_battle.blockSignals(False)
            badge_status = "idle" if result.status in ("unsupported", "unreachable") else "error"
            _set_badge(self.diag_status_badge, f"DIAG: {result.status.upper()}", badge_status)
            self.diag_counts_label.setText(
                "Observed: 0 | PASS: 0 | WARN: 0 | FAIL: 0 | Fail-Closed: 0"
            )
            self.diag_message_label.setText(result.message)
            self._render_diagnostic_record(None)
            self.diag_fail_closed_label.setText("Fail-Closed: --")
            return

        records = list(result.records)
        self._diag_records = records
        diag = result.diagnostics if isinstance(result.diagnostics, dict) else {}
        observed = _safe_count(diag.get("battlesObserved"), len(records))
        pass_count = _safe_count(diag.get("passCount"), 0)
        warn_count = _safe_count(diag.get("warnCount"), 0)
        fail_count = _safe_count(diag.get("failCount"), 0)
        fail_closed_count = _safe_count(
            diag.get("failClosedCount"),
            sum(1 for r in records if r.get("failClosed")),
        )
        drift = bool(diag.get("driftDetected", False))
        if "mutationActive" in diag:
            mutation_active = bool(diag.get("mutationActive", False))
        else:
            cfg_dict = result.config if isinstance(result.config, dict) else diag.get("config")
            sanitize_on = bool(cfg_dict.get("sanitize_enabled", False)) if isinstance(cfg_dict, dict) else False
            monitor_only = bool(diag.get("monitorOnly", True))
            mutation_active = sanitize_on and monitor_only and not drift

        if drift:
            _set_badge(self.diag_status_badge, "DIAG: DRIFT", "error")
        elif mutation_active:
            _set_badge(self.diag_status_badge, "DIAG: SANITIZING", "warn")
        else:
            _set_badge(
                self.diag_status_badge,
                "DIAG: MONITOR-ONLY",
                "ok" if observed > 0 else "idle",
            )

        self.diag_counts_label.setText(
            f"Observed: {observed} | PASS: {pass_count} | WARN: {warn_count} | "
            f"FAIL: {fail_count} | Fail-Closed: {fail_closed_count}"
        )
        self.diag_message_label.setText(
            f"Loaded {len(records)} battle record(s)."
            if records
            else "No battle records captured yet."
        )

        self.combo_diag_battle.blockSignals(True)
        try:
            self.combo_diag_battle.clear()
            for idx, rec in enumerate(records):
                bnum = rec.get("battleNumber", idx + 1)
                ts = str(rec.get("timestamp") or "--")
                rec_status = str(rec.get("status") or "UNKNOWN")
                suffix = " [FAIL-CLOSED]" if rec.get("failClosed") else ""
                self.combo_diag_battle.addItem(f"#{bnum} — {ts} [{rec_status}]{suffix}", idx)
            if records:
                self.combo_diag_battle.setCurrentIndex(len(records) - 1)
        finally:
            self.combo_diag_battle.blockSignals(False)

        self._render_diagnostic_record(records[-1] if records else None)

    def _build_installer_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card("Bridge Plugin Installer", parent)

        dir_row = QHBoxLayout()
        dir_row.setContentsMargins(0, 2, 0, 2)
        dir_row.setSpacing(6)

        self.edit_game_dir = QLineEdit(card)
        self.edit_game_dir.setPlaceholderText("Path to Limbus Company folder...")
        self.edit_game_dir.textChanged.connect(self.refresh_installer_status)
        dir_row.addWidget(self.edit_game_dir, 1)

        self.auto_detect_btn = QPushButton("Auto-Detect", card)
        self.auto_detect_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.auto_detect_btn)
        self.auto_detect_btn.clicked.connect(self._on_auto_detect)
        dir_row.addWidget(self.auto_detect_btn)

        self.browse_dir_btn = QPushButton("Browse...", card)
        self.browse_dir_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.browse_dir_btn)
        self.browse_dir_btn.clicked.connect(self._on_browse_dir)
        dir_row.addWidget(self.browse_dir_btn)
        body.addLayout(dir_row)

        self.installer_status_label = QLabel("Game directory not set.", card)
        self.installer_status_label.setObjectName("MonoStat")
        self.installer_status_label.setWordWrap(True)
        body.addWidget(self.installer_status_label)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 4, 0, 0)
        action_row.setSpacing(6)

        self.install_bridge_btn = QPushButton("Install / Update Bridge Plugin", card)
        self.install_bridge_btn.setObjectName("ActionPrimary")
        self.uninstall_bridge_btn = QPushButton("Uninstall Bridge Plugin", card)
        self.uninstall_bridge_btn.setObjectName("ActionDanger")

        for btn in (self.install_bridge_btn, self.uninstall_bridge_btn):
            apply_no_focus(btn)
            action_row.addWidget(btn)
        action_row.addStretch(1)

        self.install_bridge_btn.clicked.connect(self.install_bridge_requested.emit)
        self.uninstall_bridge_btn.clicked.connect(self.uninstall_bridge_requested.emit)
        body.addLayout(action_row)
        return card

    def _on_auto_detect(self) -> None:
        detected = detect_game_dir()
        if detected is not None:
            self.edit_game_dir.setText(str(detected))
        self.refresh_installer_status()

    def _on_browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select Limbus Company Directory",
            self.edit_game_dir.text().strip() or "",
        )
        if chosen:
            self.edit_game_dir.setText(chosen)

    def _on_browse_loader_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select RhinesseLoader Directory",
            self.edit_loader_dir.text().strip() or "",
        )
        if chosen:
            self.edit_loader_dir.setText(chosen)

    def refresh_native_status(self) -> None:
        """Inspect availability of RhinesseLoader DLLs, LimbudNative.dll, and Python package."""
        status = inspect_native_loader_status(self.edit_loader_dir.text().strip())
        inj = "Found" if status.injector_dll is not None else "Missing"
        core = "Found" if status.core_dll is not None else "Missing"
        plug = "Found" if status.plugin_dll is not None else "Missing"
        py_pkg = "Found" if status.python_package_available else "Missing"
        state = "Ready" if status.ready else f"Missing: {', '.join(status.missing)}"
        self.native_status_label.setText(
            f"Status: {state} | Injector: {inj} | Core: {core} | "
            f"LimbudNative: {plug} | rhinesse_loader: {py_pkg}"
        )

    def refresh_installer_status(self) -> None:
        """Inspect selected game directory for BepInEx 6, LimbudBridge, and LimbusTimeProbe."""
        raw_dir = self.edit_game_dir.text().strip()
        if not raw_dir:
            self.installer_status_label.setText("Game directory not set. Click Auto-Detect or Browse.")
            return
        status = inspect_bepinex_status(Path(raw_dir))
        if not status.game_dir_exists:
            self.installer_status_label.setText(f"Directory does not exist: {raw_dir}")
            return
        exe_text = "Found" if status.game_exe_found else "Missing"
        bep_text = "Installed" if status.bepinex_installed else "Not Installed"
        bridge_text = "Installed" if status.bridge_installed else "Not Installed"
        conflict_text = (
            f"CONFLICT: {', '.join(p.name for p in status.conflicting_paths)}"
            if status.conflicting_timeprobe_found
            else "None"
        )
        self.installer_status_label.setText(
            f"Exe: {exe_text} | BepInEx 6: {bep_text} | LimbudBridge: {bridge_text} | "
            f"LimbusTimeProbe Conflict: {conflict_text}"
        )

    def update_health_status(self, health: dict[str, Any] | None, error: str | None = None) -> None:
        """Update the ACTk Health Badge from a `/health` payload or error message."""
        if error:
            self.actk_health_badge.setText(f"ACTK: ERROR ({error})")
            self.actk_health_badge.setProperty("status", "error")
        elif isinstance(health, dict):
            components = health.get("components")
            detector = components.get("speedHackDetector") if isinstance(components, dict) else None
            tripped = bool(detector.get("isCheatDetected", False)) if isinstance(detector, dict) else False
            if tripped:
                self.actk_health_badge.setText("ACTK: CHEAT DETECTED")
                self.actk_health_badge.setProperty("status", "error")
            else:
                self.actk_health_badge.setText("ACTK: SAFE")
                self.actk_health_badge.setProperty("status", "ok")
        else:
            self.actk_health_badge.setText("ACTK: UNKNOWN")
            self.actk_health_badge.setProperty("status", "idle")
        self.actk_health_badge.style().unpolish(self.actk_health_badge)
        self.actk_health_badge.style().polish(self.actk_health_badge)

    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate Settings tab widgets from AppConfig."""
        bridge = cfg.bridge
        idx = self.combo_execution_mode.findData(bridge.execution_mode)
        if idx >= 0:
            self.combo_execution_mode.setCurrentIndex(idx)
        self.spin_port.setValue(max(1024, min(65535, int(bridge.port))))
        self.spin_time_scale.setValue(max(1.0, min(10.0, float(bridge.time_scale))))
        self.spin_dispatch_timeout.setValue(max(0.5, min(30.0, float(bridge.dispatch_timeout_sec))))
        self.edit_pause_hotkey.setText(bridge.pause_hotkey or "F8")
        self.edit_stop_hotkey.setText(bridge.stop_hotkey or "F9")
        self.edit_game_dir.setText(bridge.game_dir or "")
        mode_idx = self.combo_delivery_mode.findData(bridge.delivery_mode)
        self.combo_delivery_mode.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self.chk_auto_attach.setChecked(bool(bridge.auto_attach))
        self.edit_loader_dir.setText(bridge.loader_dir or "")

        blog = cfg.battle_log
        sanitize_enabled = bool(blog.sanitize_enabled)
        self.chk_sanitize_enabled.setChecked(sanitize_enabled)
        self._on_sanitize_toggled(sanitize_enabled)

        slider_val = max(100, min(200, round(float(blog.damage_factor) * 100)))
        self.slider_damage_factor.setValue(slider_val)
        self._on_damage_factor_changed(slider_val)

        vcfg = ValidationConfig()
        self.spin_defense_hp_delta.setValue(
            max(-vcfg.max_single_hit_damage, min(vcfg.max_single_hit_damage, int(blog.defense_hp_delta)))
        )
        self.spin_defense_mp_delta.setValue(
            max(-vcfg.max_mp_delta_per_round, min(vcfg.max_mp_delta_per_round, int(blog.defense_mp_delta)))
        )
        self.spin_sanitize_max_timescale.setValue(
            max(0.0, min(100.0, float(blog.sanitize_max_timescale)))
        )

        enabled_set = set(blog.enabled_transforms)
        for name, chk in self.transform_checkboxes.items():
            chk.setChecked(name in enabled_set)

        self.refresh_native_status()
        self.refresh_installer_status()

    def apply_to_config(self, cfg: AppConfig) -> None:
        """Write Settings tab widget values back into AppConfig."""
        bridge = cfg.bridge
        bridge.execution_mode = str(self.combo_execution_mode.currentData() or "direct_bridge")
        bridge.port = self.spin_port.value()
        bridge.time_scale = self.spin_time_scale.value()
        bridge.dispatch_timeout_sec = self.spin_dispatch_timeout.value()
        pause_key = self.edit_pause_hotkey.text().strip()
        stop_key = self.edit_stop_hotkey.text().strip()
        bridge.pause_hotkey = pause_key or "F8"
        bridge.stop_hotkey = stop_key or "F9"
        bridge.game_dir = self.edit_game_dir.text().strip()
        bridge.delivery_mode = str(self.combo_delivery_mode.currentData() or "manual_map")
        bridge.auto_attach = bool(self.chk_auto_attach.isChecked())
        bridge.loader_dir = self.edit_loader_dir.text().strip()

        blog = cfg.battle_log
        blog.sanitize_enabled = bool(self.chk_sanitize_enabled.isChecked())
        blog.enabled_transforms = [
            name for name, chk in self.transform_checkboxes.items() if chk.isChecked()
        ]
        blog.damage_factor = round(self.slider_damage_factor.value() / 100.0, 2)
        blog.defense_hp_delta = int(self.spin_defense_hp_delta.value())
        blog.defense_mp_delta = int(self.spin_defense_mp_delta.value())
        blog.sanitize_max_timescale = float(self.spin_sanitize_max_timescale.value())

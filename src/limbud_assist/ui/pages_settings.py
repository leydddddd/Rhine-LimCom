"""Settings tab page and Coming Soon placeholder page builder."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.bridge.installer import detect_game_dir, inspect_bepinex_status
from limbud_assist.bridge.native_bridge import inspect_native_loader_status
from limbud_assist.config import AppConfig
from limbud_assist.ui.theme import (
    apply_focus_policy_accessible,
    make_section_card,
    make_section_card_with_eyebrow,
)
from limbud_assist.ui.widgets import CollapsibleSection, NoWheelComboBox, _FlowLayout


def _set_dynamic_prop(widget: QWidget, prop_name: str, value: str) -> None:
    if widget.property(prop_name) == value:
        return
    widget.setProperty(prop_name, value)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)


def _set_badge(badge: QLabel, text: str, status: str) -> None:
    badge.setText(text)
    _set_dynamic_prop(badge, "status", status)


def _wrap_scroll(content: QWidget, parent: QWidget | None = None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setObjectName("ScrollContent")
    content.setMinimumWidth(0)
    scroll.setWidget(content)
    return scroll


def _make_form_layout(parent: QWidget | None = None) -> QFormLayout:
    form = QFormLayout(parent)
    form.setContentsMargins(0, 2, 0, 2)
    form.setSpacing(6)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    return form


def _make_combo(parent: QWidget | None = None) -> NoWheelComboBox:
    combo = NoWheelComboBox(parent)
    combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(10)
    return combo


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
    """Settings tab covering Config YAML, Direct Bridge connection, Native Loader, and Installer."""

    save_requested = Signal()
    reload_requested = Signal()
    reset_requested = Signal()
    check_health_requested = Signal()
    sync_masterdb_requested = Signal()
    install_bridge_requested = Signal()
    uninstall_bridge_requested = Signal()
    attach_bridge_requested = Signal()
    detach_bridge_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 6, 4)
        layout.setSpacing(8)

        layout.addWidget(self._build_config_card(content))
        layout.addWidget(self._build_bridge_card(content))
        layout.addWidget(self._build_native_loader_card(content))
        layout.addWidget(self._build_installer_card(content))
        layout.addStretch(1)

        root.addWidget(_wrap_scroll(content, self), 1)

    def _build_config_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Configuration", eyebrow="CONFIGURATION", parent=parent
        )
        btn_container = QWidget(card)
        btn_row = _FlowLayout(btn_container, spacing=6)
        btn_row.setContentsMargins(0, 2, 0, 2)

        self.save_config_btn = QPushButton("Save Config", btn_container)
        self.save_config_btn.setObjectName("ActionPrimary")
        self.reload_config_btn = QPushButton("Reload Config", btn_container)
        self.reload_config_btn.setObjectName("ActionSecondary")
        self.reset_defaults_btn = QPushButton("Reset Defaults", btn_container)
        self.reset_defaults_btn.setObjectName("ActionDanger")

        for btn in (self.save_config_btn, self.reload_config_btn, self.reset_defaults_btn):
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            apply_focus_policy_accessible(btn)
            btn_row.addWidget(btn)

        self.save_config_btn.clicked.connect(self.save_requested.emit)
        self.reload_config_btn.clicked.connect(self.reload_requested.emit)
        self.reset_defaults_btn.clicked.connect(self.reset_requested.emit)
        body.addWidget(btn_container)
        return card

    def _build_bridge_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Execution & Direct Bridge", eyebrow="CONNECTION", parent=parent
        )
        primary_form = _make_form_layout()

        self.combo_execution_mode = _make_combo(card)
        self.combo_execution_mode.addItem("Direct Bridge (Live)", "direct_bridge")
        self.combo_execution_mode.addItem("Dry Run (Read-Only)", "dry_run")
        primary_form.addRow("Execution Mode:", self.combo_execution_mode)
        body.addLayout(primary_form)

        health_container = QWidget(card)
        health_row = _FlowLayout(health_container, spacing=6)
        health_row.setContentsMargins(0, 2, 0, 2)

        self.actk_health_badge = QLabel("Safety Guard: Unknown", health_container)
        self.actk_health_badge.setObjectName("HeaderStatusBadge")
        self.actk_health_badge.setProperty("status", "idle")
        health_row.addWidget(self.actk_health_badge)

        self.check_health_btn = QPushButton("Check Bridge Health", health_container)
        self.check_health_btn.setObjectName("ActionSecondary")
        self.sync_masterdb_btn = QPushButton("Sync Game Data", health_container)
        self.sync_masterdb_btn.setObjectName("ActionSecondary")

        for btn in (self.check_health_btn, self.sync_masterdb_btn):
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            apply_focus_policy_accessible(btn)
            health_row.addWidget(btn)

        self.check_health_btn.clicked.connect(self.check_health_requested.emit)
        self.sync_masterdb_btn.clicked.connect(self.sync_masterdb_requested.emit)
        body.addWidget(health_container)

        self.connection_section = CollapsibleSection(
            "Connection & Hotkeys", card, expanded=False
        )
        adv_parent = self.connection_section.content_widget
        adv_form = _make_form_layout()

        self.spin_port = QSpinBox(adv_parent)
        self.spin_port.setRange(1024, 65535)

        self.spin_time_scale = QDoubleSpinBox(adv_parent)
        self.spin_time_scale.setRange(1.0, 10.0)
        self.spin_time_scale.setDecimals(1)
        self.spin_time_scale.setSingleStep(0.5)

        self.spin_dispatch_timeout = QDoubleSpinBox(adv_parent)
        self.spin_dispatch_timeout.setRange(0.5, 30.0)
        self.spin_dispatch_timeout.setDecimals(1)
        self.spin_dispatch_timeout.setSingleStep(0.5)

        self.edit_pause_hotkey = QLineEdit(adv_parent)
        self.edit_pause_hotkey.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.edit_pause_hotkey.setMinimumWidth(0)
        self.edit_stop_hotkey = QLineEdit(adv_parent)
        self.edit_stop_hotkey.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.edit_stop_hotkey.setMinimumWidth(0)

        adv_form.addRow("Bridge Port (1024–65535):", self.spin_port)
        adv_form.addRow("Time Scale (1.0–10.0x):", self.spin_time_scale)
        adv_form.addRow("Dispatch Timeout (sec):", self.spin_dispatch_timeout)
        adv_form.addRow("Pause Hotkey:", self.edit_pause_hotkey)
        adv_form.addRow("Stop Hotkey:", self.edit_stop_hotkey)
        self.connection_section.content_layout.addLayout(adv_form)
        body.addWidget(self.connection_section)
        return card

    def _build_native_loader_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Native Bridge Loader", eyebrow="CONNECTION", parent=parent
        )
        form = _make_form_layout()

        self.combo_delivery_mode = _make_combo(card)
        self.combo_delivery_mode.addItem("Manual Map (Stealth)", "manual_map")
        self.combo_delivery_mode.addItem("Standard DLL Injection", "standard")

        self.chk_auto_attach = QCheckBox("Auto-Attach Native Bridge on Run", card)
        apply_focus_policy_accessible(self.chk_auto_attach)

        loader_dir_row = QHBoxLayout()
        loader_dir_row.setContentsMargins(0, 0, 0, 0)
        loader_dir_row.setSpacing(6)
        self.edit_loader_dir = QLineEdit(card)
        self.edit_loader_dir.setPlaceholderText(
            "Optional path to loader directory (auto-detected if blank)..."
        )
        self.edit_loader_dir.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.edit_loader_dir.setMinimumWidth(0)
        self.edit_loader_dir.textChanged.connect(self.refresh_native_status)
        loader_dir_row.addWidget(self.edit_loader_dir, 1)

        self.browse_loader_dir_btn = QPushButton("Browse...", card)
        self.browse_loader_dir_btn.setObjectName("ActionSecondary")
        apply_focus_policy_accessible(self.browse_loader_dir_btn)
        self.browse_loader_dir_btn.clicked.connect(self._on_browse_loader_dir)
        loader_dir_row.addWidget(self.browse_loader_dir_btn)

        form.addRow("Delivery Mode:", self.combo_delivery_mode)
        form.addRow(self.chk_auto_attach)
        form.addRow("Loader Directory:", loader_dir_row)
        body.addLayout(form)

        self.native_status_label = QLabel("Checking native loader artifacts...", card)
        self.native_status_label.setObjectName("MonoStat")
        self.native_status_label.setWordWrap(True)
        body.addWidget(self.native_status_label)

        action_container = QWidget(card)
        action_row = _FlowLayout(action_container, spacing=6)
        action_row.setContentsMargins(0, 4, 0, 0)

        self.attach_bridge_btn = QPushButton("Attach Native Bridge", action_container)
        self.attach_bridge_btn.setObjectName("ActionPrimary")
        self.detach_bridge_btn = QPushButton("Detach Native Bridge", action_container)
        self.detach_bridge_btn.setObjectName("ActionDanger")

        for btn in (self.attach_bridge_btn, self.detach_bridge_btn):
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            apply_focus_policy_accessible(btn)
            action_row.addWidget(btn)

        self.attach_bridge_btn.clicked.connect(self.attach_bridge_requested.emit)
        self.detach_bridge_btn.clicked.connect(self.detach_bridge_requested.emit)
        body.addWidget(action_container)
        return card

    def _build_installer_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Bridge Plugin Installer", eyebrow="LEGACY", parent=parent
        )

        self.installer_section = CollapsibleSection(
            "Legacy BepInEx Installer", card, expanded=False
        )
        sec_parent = self.installer_section.content_widget
        sec_layout = self.installer_section.content_layout

        dir_row = QHBoxLayout()
        dir_row.setContentsMargins(0, 2, 0, 2)
        dir_row.setSpacing(6)

        self.edit_game_dir = QLineEdit(sec_parent)
        self.edit_game_dir.setPlaceholderText("Path to Limbus Company folder...")
        self.edit_game_dir.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.edit_game_dir.setMinimumWidth(0)
        self.edit_game_dir.textChanged.connect(self.refresh_installer_status)
        dir_row.addWidget(self.edit_game_dir, 1)

        self.auto_detect_btn = QPushButton("Auto-Detect", sec_parent)
        self.auto_detect_btn.setObjectName("ActionSecondary")
        apply_focus_policy_accessible(self.auto_detect_btn)
        self.auto_detect_btn.clicked.connect(self._on_auto_detect)
        dir_row.addWidget(self.auto_detect_btn)

        self.browse_dir_btn = QPushButton("Browse...", sec_parent)
        self.browse_dir_btn.setObjectName("ActionSecondary")
        apply_focus_policy_accessible(self.browse_dir_btn)
        self.browse_dir_btn.clicked.connect(self._on_browse_dir)
        dir_row.addWidget(self.browse_dir_btn)
        sec_layout.addLayout(dir_row)

        self.installer_status_label = QLabel("Game directory not set.", sec_parent)
        self.installer_status_label.setObjectName("MonoStat")
        self.installer_status_label.setWordWrap(True)
        sec_layout.addWidget(self.installer_status_label)

        action_container = QWidget(sec_parent)
        action_row = _FlowLayout(action_container, spacing=6)
        action_row.setContentsMargins(0, 4, 0, 0)

        self.install_bridge_btn = QPushButton(
            "Install / Update Bridge Plugin", action_container
        )
        self.install_bridge_btn.setObjectName("ActionPrimary")
        self.uninstall_bridge_btn = QPushButton(
            "Uninstall Bridge Plugin", action_container
        )
        self.uninstall_bridge_btn.setObjectName("ActionDanger")

        for btn in (self.install_bridge_btn, self.uninstall_bridge_btn):
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            apply_focus_policy_accessible(btn)
            action_row.addWidget(btn)

        self.install_bridge_btn.clicked.connect(self.install_bridge_requested.emit)
        self.uninstall_bridge_btn.clicked.connect(self.uninstall_bridge_requested.emit)
        sec_layout.addWidget(action_container)

        body.addWidget(self.installer_section)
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
            "Select Loader Directory",
            self.edit_loader_dir.text().strip() or "",
        )
        if chosen:
            self.edit_loader_dir.setText(chosen)

    def refresh_native_status(self) -> None:
        """Inspect availability of native loader DLLs, native plugin, and Python bridge."""
        status = inspect_native_loader_status(self.edit_loader_dir.text().strip())
        inj = "Found" if status.injector_dll is not None else "Missing"
        core = "Found" if status.core_dll is not None else "Missing"
        plug = "Found" if status.plugin_dll is not None else "Missing"
        py_pkg = "Found" if status.python_package_available else "Missing"
        state = "Ready" if status.ready else f"Missing: {', '.join(status.missing)}"
        self.native_status_label.setText(
            f"Status: {state} | Injector: {inj} | Core: {core} | "
            f"Native Plugin: {plug} | Python Bridge: {py_pkg}"
        )

    def refresh_installer_status(self) -> None:
        """Inspect selected game directory for BepInEx 6, legacy bridge, and TimeProbe."""
        raw_dir = self.edit_game_dir.text().strip()
        if not raw_dir:
            self.installer_status_label.setText(
                "Game directory not set. Click Auto-Detect or Browse."
            )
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
            f"Game Exe: {exe_text} | BepInEx 6: {bep_text} | Legacy Bridge: {bridge_text} | "
            f"TimeProbe Conflict: {conflict_text}"
        )

    def update_health_status(
        self, health: dict[str, Any] | None, error: str | None = None
    ) -> None:
        """Update the Safety Guard Badge from a `/health` payload or error message."""
        if error:
            _set_badge(self.actk_health_badge, f"Safety Guard: Error ({error})", "error")
        elif isinstance(health, dict):
            components = health.get("components")
            detector = (
                components.get("speedHackDetector")
                if isinstance(components, dict)
                else None
            )
            tripped = (
                bool(detector.get("isCheatDetected", False))
                if isinstance(detector, dict)
                else False
            )
            if tripped:
                _set_badge(self.actk_health_badge, "Safety Guard: Alert Triggered", "error")
            else:
                _set_badge(self.actk_health_badge, "Safety Guard: Safe", "ok")
        else:
            _set_badge(self.actk_health_badge, "Safety Guard: Unknown", "idle")

    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate Settings tab widgets from AppConfig."""
        bridge = cfg.bridge
        idx = self.combo_execution_mode.findData(bridge.execution_mode)
        if idx >= 0:
            self.combo_execution_mode.setCurrentIndex(idx)
        self.spin_port.setValue(max(1024, min(65535, int(bridge.port))))
        self.spin_time_scale.setValue(max(1.0, min(10.0, float(bridge.time_scale))))
        self.spin_dispatch_timeout.setValue(
            max(0.5, min(30.0, float(bridge.dispatch_timeout_sec)))
        )
        self.edit_pause_hotkey.setText(bridge.pause_hotkey or "F8")
        self.edit_stop_hotkey.setText(bridge.stop_hotkey or "F9")
        self.edit_game_dir.setText(bridge.game_dir or "")
        mode_idx = self.combo_delivery_mode.findData(bridge.delivery_mode)
        self.combo_delivery_mode.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self.chk_auto_attach.setChecked(bool(bridge.auto_attach))
        self.edit_loader_dir.setText(bridge.loader_dir or "")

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

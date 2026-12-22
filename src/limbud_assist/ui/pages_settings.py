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
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.bridge.installer import detect_game_dir, inspect_bepinex_status
from limbud_assist.bridge.native_bridge import inspect_native_loader_status
from limbud_assist.config import AppConfig
from limbud_assist.ui.theme import apply_no_focus, make_section_card
from limbud_assist.ui.widgets import NoWheelComboBox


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

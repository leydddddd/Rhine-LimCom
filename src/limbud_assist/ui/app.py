"""Main PySide6 window, background runner thread, and desktop entrypoints."""

from __future__ import annotations

from dataclasses import asdict, replace
from pathlib import Path
import sys
import threading
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSizeGrip,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.bridge.client import BridgeError, DirectBridgeClient, DryRunBridgeClient
from limbud_assist.bridge.installer import (
    detect_game_dir,
    install_bridge_plugin,
    uninstall_bridge_plugin,
)
from limbud_assist.bridge.native_bridge import (
    BattleSkipConfig,
    ClashDominanceConfig,
    InstantKillConfig,
    detach_native_bridge,
    ensure_native_bridge_attached,
    get_battle_log_diagnostics,
    get_battle_skip_status,
    get_clash_dominance_status,
    get_instant_kill_status,
    set_battle_log_config,
    set_battle_skip_config,
    set_clash_dominance_config,
    set_instant_kill_config,
)
from limbud_assist.config import AppConfig, load_config, save_config
from limbud_assist.logging_setup import AssistLogger
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.paths import default_cache_dir, default_config_path, default_log_dir
from limbud_assist.ui.pages_battle import BattleTabPage
from limbud_assist.ui.pages_main import MainTabPage
from limbud_assist.ui.pages_mirror import MirrorTabPage
from limbud_assist.ui.pages_settings import SettingsTabPage, build_coming_soon_page
from limbud_assist.ui.theme import (
    DEFAULT_WINDOW_SIZE,
    LOG_WIDTH,
    MIN_WINDOW_SIZE,
    NAV_WIDTH,
    apply_app_theme,
    apply_no_focus,
    build_app_qss,
    make_hairline,
)
from limbud_assist.ui.widgets import DraggableHeaderBar, escape_qt_mnemonic

NAV_TABS: tuple[str, ...] = (
    "Main",
    "Battle",
    "Mirror Dungeon",
    "Luxcavation",
    "Refraction Railway",
    "Story & Events",
    "Workflows",
    "Settings",
)

_COMING_SOON_INFO: dict[str, str] = {
    "Luxcavation": (
        "Thread & EXP Luxcavation farming automation with skip/manual clear support "
        "and Enkephalin Module budgeting is planned for an upcoming release."
    ),
    "Refraction Railway": (
        "Automated Refraction Railway turn-count optimization, EGO resource tracking, "
        "and checkpoint restart logic are planned for an upcoming release."
    ),
    "Story & Events": (
        "Story and Event stage farming with automatic stage selection and stamina caps "
        "is planned for an upcoming release."
    ),
    "Workflows": (
        "Custom automation workflow builder for composing reusable Direct Bridge task "
        "sequences is planned for an upcoming release."
    ),
}


def load_app_qss() -> str:
    """Resolve SVG icon paths and build the Yellow/Red/Black tactical glass stylesheet."""
    ui_dir = Path(__file__).resolve().parent
    check_svg = (ui_dir / "check.svg").as_posix()
    chevron_down_svg = (ui_dir / "chevron_down.svg").as_posix()
    chevron_up_svg = (ui_dir / "chevron_up.svg").as_posix()
    return build_app_qss(check_svg, chevron_down_svg, chevron_up_svg)


class RunnerWorker(QThread):
    """Background worker executing Direct Bridge automation tasks off the UI thread."""

    status_changed = Signal(str)
    log_line = Signal(str)
    finished_code = Signal(int)

    def __init__(
        self,
        mode: str,
        cfg: AppConfig,
        db: MasterDB | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self.cfg = cfg
        self.db = db if db is not None else MasterDB.load()
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()

    def request_stop(self) -> None:
        """Signal the runner to stop cleanly at its next checkpoint."""
        self._stop_event.set()
        self._pause_event.clear()

    def toggle_pause(self) -> bool:
        """Toggle pause state and return True if now paused."""
        if self._pause_event.is_set():
            self._pause_event.clear()
            self.status_changed.emit("RUNNING")
            return False
        self._pause_event.set()
        self.status_changed.emit("PAUSED")
        return True

    def is_paused(self) -> bool:
        return self._pause_event.is_set()

    def _pause_check(self) -> bool:
        return self._pause_event.is_set()

    def _stop_check(self) -> bool:
        return self._stop_event.is_set()

    def run(self) -> None:
        """Execute the configured runner task (`daily`, `battle`, `mirror`, `claim`, or `achievements`)."""
        logger = AssistLogger(log_dir=default_log_dir(), on_line=self.log_line.emit)
        base_url = f"http://127.0.0.1:{self.cfg.bridge.port}"
        raw_client = DirectBridgeClient(
            base_url=base_url,
            timeout=self.cfg.bridge.dispatch_timeout_sec,
            logger=logger,
        )
        client: DirectBridgeClient | DryRunBridgeClient = (
            DryRunBridgeClient(raw_client, logger=logger)
            if self.cfg.bridge.execution_mode == "dry_run"
            else raw_client
        )

        self.status_changed.emit(f"RUNNING: {self.mode.upper()}")
        exit_code = 0
        try:
            if self.mode == "daily":
                from limbud_assist.main_tasks.daily import DailyRoutineRunner

                exit_code = int(
                    DailyRoutineRunner(
                        self.cfg,
                        client,
                        self.db,
                        logger,
                        on_status=self.status_changed.emit,
                        pause_check=self._pause_check,
                        stop_check=self._stop_check,
                    ).run()
                )
            elif self.mode == "battle":
                from limbud_assist.battle.runner import BattleRunner

                exit_code = int(
                    BattleRunner(
                        self.cfg,
                        client,
                        self.db,
                        logger,
                        on_status=self.status_changed.emit,
                        pause_check=self._pause_check,
                        stop_check=self._stop_check,
                    ).run()
                )
            elif self.mode == "claim":
                from limbud_assist.main_tasks.claims import AutoClaimRunner

                res = AutoClaimRunner(self.cfg.auto_claim, client, logger).run(
                    stop_check=self._stop_check
                )
                exit_code = 0 if res.get("ok", True) else 1
            elif self.mode == "mirror":
                from limbud_assist.mirror.runner import MirrorDungeonRunner

                exit_code = int(
                    MirrorDungeonRunner(
                        self.cfg,
                        client,
                        self.db,
                        logger,
                        on_status=self.status_changed.emit,
                        pause_check=self._pause_check,
                        stop_check=self._stop_check,
                    ).run()
                )
            elif self.mode == "achievements":
                from limbud_assist.mirror.achievements import MirrorAchievementClaimer

                res = MirrorAchievementClaimer(client, logger).run(stop_check=self._stop_check)
                exit_code = 0 if res.get("ok", True) else 1
            else:
                logger.error("Runner", f"Unsupported runner mode: {self.mode!r}")
                exit_code = 1
        except Exception as exc:
            logger.error("Runner", f"Runner {self.mode!r} failed: {exc}")
            exit_code = 1
        finally:
            client.close()
            self.status_changed.emit("IDLE" if exit_code == 0 else "ERROR")
            self.finished_code.emit(exit_code)


class MainWindow(QMainWindow):
    """Frameless Limbus Company tactical glass desktop window."""

    def __init__(
        self,
        cfg: AppConfig | None = None,
        config_path: Path | None = None,
        db: MasterDB | None = None,
    ) -> None:
        super().__init__()
        self.config_path = Path(config_path) if config_path is not None else default_config_path()
        self._cfg = cfg if cfg is not None else load_config(self.config_path)
        self._db = db if db is not None else MasterDB.load()
        self._logger = AssistLogger(log_dir=default_log_dir(), on_line=self._append_log_line)
        self._worker: RunnerWorker | None = None
        self._active_nav_index = 0

        self.setWindowTitle("RhineLimCom")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(*DEFAULT_WINDOW_SIZE)
        self.setMinimumSize(*MIN_WINDOW_SIZE)

        self._build_shell()
        self._connect_signals()
        self.load_from_config(self._cfg)
        self.select_nav_tab(0)

    def _build_shell(self) -> None:
        root = QWidget(self)
        root.setObjectName("RootWidget")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(0)

        self.glass_container = QFrame(root)
        self.glass_container.setObjectName("GlassContainer")
        shell_layout = QVBoxLayout(self.glass_container)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        self.header_bar = DraggableHeaderBar("RHINELIMCOM v0.1.0", self.glass_container)
        shell_layout.addWidget(self.header_bar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left Navigation Rail
        self.nav_panel = QFrame(self.glass_container)
        self.nav_panel.setObjectName("NavPanel")
        self.nav_panel.setFixedWidth(NAV_WIDTH)
        nav_layout = QVBoxLayout(self.nav_panel)
        nav_layout.setContentsMargins(8, 10, 8, 10)
        nav_layout.setSpacing(4)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: list[QPushButton] = []

        for idx, title in enumerate(NAV_TABS):
            btn = QPushButton(escape_qt_mnemonic(title), self.nav_panel)
            is_placeholder = idx in (3, 4, 5, 6)
            btn.setObjectName("NavPlaceholderBtn" if is_placeholder else "NavButton")
            btn.setCheckable(True)
            apply_no_focus(btn)
            self.nav_group.addButton(btn, idx)
            self.nav_buttons.append(btn)
            if idx == 7:
                nav_layout.addStretch(1)
                nav_layout.addWidget(make_hairline("horizontal", self.nav_panel))
                nav_layout.addSpacing(4)
            nav_layout.addWidget(btn)

        body.addWidget(self.nav_panel)

        # Center Page Stack
        self.center_panel = QFrame(self.glass_container)
        self.center_panel.setObjectName("CenterPanel")
        center_layout = QVBoxLayout(self.center_panel)
        center_layout.setContentsMargins(10, 10, 10, 10)
        center_layout.setSpacing(0)

        self.page_stack = QStackedWidget(self.center_panel)
        self.main_page = MainTabPage(self.page_stack)
        self.battle_page = BattleTabPage(self.page_stack)
        self.mirror_page = MirrorTabPage(db=self._db, parent=self.page_stack)
        self.luxcavation_page = build_coming_soon_page(
            "Luxcavation", _COMING_SOON_INFO["Luxcavation"], self.page_stack
        )
        self.railway_page = build_coming_soon_page(
            "Refraction Railway", _COMING_SOON_INFO["Refraction Railway"], self.page_stack
        )
        self.reflectorial_page = build_coming_soon_page(
            "Story & Events", _COMING_SOON_INFO["Story & Events"], self.page_stack
        )
        self.schemacraft_page = build_coming_soon_page(
            "Workflows", _COMING_SOON_INFO["Workflows"], self.page_stack
        )
        self.settings_page = SettingsTabPage(self.page_stack)

        self.pages: list[QWidget] = [
            self.main_page,
            self.battle_page,
            self.mirror_page,
            self.luxcavation_page,
            self.railway_page,
            self.reflectorial_page,
            self.schemacraft_page,
            self.settings_page,
        ]
        for page in self.pages:
            self.page_stack.addWidget(page)

        center_layout.addWidget(self.page_stack, 1)
        body.addWidget(self.center_panel, 1)

        # Right Log & Execution Rail
        self.log_panel = QFrame(self.glass_container)
        self.log_panel.setObjectName("LogPanel")
        self.log_panel.setFixedWidth(LOG_WIDTH)
        log_layout = QVBoxLayout(self.log_panel)
        log_layout.setContentsMargins(10, 10, 10, 6)
        log_layout.setSpacing(6)

        log_header_row = QHBoxLayout()
        log_header_row.setContentsMargins(0, 0, 0, 0)
        log_header_row.setSpacing(6)
        self.log_header_label = QLabel("EXECUTION LOG", self.log_panel)
        self.log_header_label.setObjectName("LogHeader")
        log_header_row.addWidget(self.log_header_label)
        log_header_row.addStretch(1)

        self.panel_status_label = QLabel("IDLE", self.log_panel)
        self.panel_status_label.setObjectName("PanelStatus")
        log_header_row.addWidget(self.panel_status_label)
        log_layout.addLayout(log_header_row)

        self.log_text = QPlainTextEdit(self.log_panel)
        self.log_text.setObjectName("LogText")
        self.log_text.setReadOnly(True)
        log_layout.addWidget(self.log_text, 1)

        self.start_btn = QPushButton("Start Daily Routine", self.log_panel)
        self.start_btn.setObjectName("ActionPrimary")
        apply_no_focus(self.start_btn)
        log_layout.addWidget(self.start_btn)

        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(6)

        self.pause_btn = QPushButton("Pause (F8)", self.log_panel)
        self.pause_btn.setObjectName("ActionSecondary")
        self.pause_btn.setEnabled(False)
        apply_no_focus(self.pause_btn)

        self.stop_btn = QPushButton("Stop (F9)", self.log_panel)
        self.stop_btn.setObjectName("ActionDanger")
        self.stop_btn.setEnabled(False)
        apply_no_focus(self.stop_btn)

        ctrl_row.addWidget(self.pause_btn, 1)
        ctrl_row.addWidget(self.stop_btn, 1)
        log_layout.addLayout(ctrl_row)

        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 2, 0, 0)
        grip_row.addStretch(1)
        self.size_grip = QSizeGrip(self.log_panel)
        grip_row.addWidget(self.size_grip)
        log_layout.addLayout(grip_row)

        body.addWidget(self.log_panel)
        shell_layout.addLayout(body, 1)

        root_layout.addWidget(self.glass_container)
        self.setCentralWidget(root)

        self.pause_shortcut = QShortcut(QKeySequence("F8"), self)
        self.stop_shortcut = QShortcut(QKeySequence("F9"), self)

    def _connect_signals(self) -> None:
        self.nav_group.idClicked.connect(self.select_nav_tab)
        self.start_btn.clicked.connect(self._on_start_clicked)
        self.pause_btn.clicked.connect(self._on_pause_clicked)
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        self.pause_shortcut.activated.connect(self._on_pause_clicked)
        self.stop_shortcut.activated.connect(self._on_stop_clicked)

        self.main_page.refresh_requested.connect(self._on_refresh_account_status)
        self.main_page.claim_now_requested.connect(lambda: self._start_runner("claim"))

        self.battle_page.push_battle_log_config_requested.connect(self._on_push_battle_log_config)
        self.battle_page.refresh_battle_log_diagnostics_requested.connect(
            self._on_refresh_battle_log_diagnostics
        )
        self.battle_page.push_runtime_features_requested.connect(self._on_push_runtime_features)
        self.battle_page.refresh_runtime_status_requested.connect(self._on_refresh_runtime_status)

        self.mirror_page.sync_formations_requested.connect(self._on_sync_formations)
        self.mirror_page.claim_achievements_requested.connect(lambda: self._start_runner("achievements"))

        self.settings_page.save_requested.connect(self._on_save_config)
        self.settings_page.reload_requested.connect(self._on_reload_config)
        self.settings_page.reset_requested.connect(self._on_reset_defaults)
        self.settings_page.check_health_requested.connect(self._on_check_health)
        self.settings_page.sync_masterdb_requested.connect(self._on_sync_masterdb)
        self.settings_page.install_bridge_requested.connect(self._on_install_bridge)
        self.settings_page.uninstall_bridge_requested.connect(self._on_uninstall_bridge)
        self.settings_page.attach_bridge_requested.connect(self._on_attach_bridge)
        self.settings_page.detach_bridge_requested.connect(self._on_detach_bridge)

    def select_nav_tab(self, index: int) -> None:
        """Switch center stacked page, nav button highlight, and context-aware Start CTA."""
        if not (0 <= index < len(self.pages)):
            return
        self._active_nav_index = index
        self.page_stack.setCurrentIndex(index)
        if 0 <= index < len(self.nav_buttons):
            self.nav_buttons[index].setChecked(True)
        self._update_start_button_state()

    def _update_start_button_state(self) -> None:
        running = self._worker is not None and self._worker.isRunning()
        if self._active_nav_index == 0:
            self.start_btn.setText("Start Daily Routine")
            self.start_btn.setEnabled(not running)
        elif self._active_nav_index == 1:
            self.start_btn.setText("Start Auto Battle")
            self.start_btn.setEnabled(not running)
        elif self._active_nav_index == 2:
            self.start_btn.setText("Start Mirror Dungeon")
            self.start_btn.setEnabled(not running)
        else:
            self.start_btn.setText("Start")
            self.start_btn.setEnabled(False)

    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate every UI page from `cfg`."""
        self._cfg = cfg
        self.main_page.load_from_config(cfg)
        self.battle_page.load_from_config(cfg)
        self.mirror_page.load_from_config(cfg)
        self.settings_page.load_from_config(cfg)

    def to_config(self) -> AppConfig:
        """Collect current UI widget values into a fresh AppConfig snapshot."""
        snapshot = AppConfig()
        snapshot.mirror.reward_card_priority = list(self._cfg.mirror.reward_card_priority)
        snapshot.mirror.observe_gift_ids = list(self._cfg.mirror.observe_gift_ids)
        snapshot.mirror.encounter_weights = dict(self._cfg.mirror.encounter_weights)
        snapshot.battle = replace(self._cfg.battle)
        snapshot.battle_runtime = replace(self._cfg.battle_runtime)
        snapshot.battle_log = replace(
            self._cfg.battle_log,
            enabled_transforms=list(self._cfg.battle_log.enabled_transforms),
        )

        self.main_page.apply_to_config(snapshot)
        self.battle_page.apply_to_config(snapshot)
        self.mirror_page.apply_to_config(snapshot)
        self.settings_page.apply_to_config(snapshot)
        self._cfg = snapshot
        return snapshot

    def _append_log_line(self, line: str) -> None:
        self.log_text.appendPlainText(line)

    def _set_panel_status(self, text: str) -> None:
        self.panel_status_label.setText(text)

    def _make_client(self, cfg: AppConfig) -> DirectBridgeClient:
        return DirectBridgeClient(
            base_url=f"http://127.0.0.1:{cfg.bridge.port}",
            timeout=cfg.bridge.dispatch_timeout_sec,
            logger=self._logger,
        )

    def _on_start_clicked(self) -> None:
        if self._active_nav_index == 0:
            self._start_runner("daily")
        elif self._active_nav_index == 1:
            self._start_runner("battle")
        elif self._active_nav_index == 2:
            self._start_runner("mirror")

    def _start_runner(self, mode: str) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._logger.warning("UI", "A runner task is already active.")
            return
        cfg = self.to_config()
        worker = RunnerWorker(mode=mode, cfg=cfg, db=self._db, parent=self)
        worker.status_changed.connect(self._set_panel_status)
        worker.log_line.connect(self._append_log_line)
        worker.finished_code.connect(self._on_worker_finished)
        self._worker = worker
        self.pause_btn.setEnabled(True)
        self.pause_btn.setText("Pause (F8)")
        self.stop_btn.setEnabled(True)
        self._update_start_button_state()
        worker.start()

    def _on_pause_clicked(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            paused = self._worker.toggle_pause()
            self.pause_btn.setText("Resume (F8)" if paused else "Pause (F8)")

    def _on_stop_clicked(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._logger.info("UI", "Stop requested; waiting for runner checkpoint...")
            self._worker.request_stop()

    def _on_worker_finished(self, code: int) -> None:
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText("Pause (F8)")
        self.stop_btn.setEnabled(False)
        self._update_start_button_state()
        self._logger.info("UI", f"Runner finished (exit code {code}).")

    def _on_refresh_account_status(self) -> None:
        cfg = self.to_config()
        client = self._make_client(cfg)
        try:
            account = client.get_account()
            self.main_page.update_account_status(account)
            if isinstance(account.get("achievements"), dict):
                self.mirror_page.update_achievement_status(account["achievements"])
            elif isinstance(account.get("mirrorDungeon"), dict):
                self.mirror_page.update_achievement_status(account["mirrorDungeon"])
            try:
                mirror_state = client.get_mirror_state()
            except BridgeError:
                mirror_state = None
            if isinstance(mirror_state, dict) and isinstance(mirror_state.get("achievement"), dict):
                self.mirror_page.update_achievement_status(mirror_state["achievement"])
            self.header_bar.set_status("BRIDGE: ONLINE", ok=True)
            self._logger.info("Bridge", "Refreshed live account status.")
        except BridgeError as exc:
            self.header_bar.set_status("BRIDGE: OFFLINE", ok=False)
            self._logger.error("Bridge", f"Account refresh failed: {exc}")
        finally:
            client.close()

    def _on_sync_formations(self) -> None:
        cfg = self.to_config()
        client = self._make_client(cfg)
        try:
            roster = client.get_roster()
            if isinstance(roster, dict):
                self.mirror_page.update_formations_from_roster(roster)
                formations = roster.get("formations", [])
                count = len(formations) if isinstance(formations, list) else 0
                self._logger.info("Bridge", f"Synced {count} formation(s) from game.")
            elif isinstance(roster, list):
                self.mirror_page.update_formations_from_roster(roster)
                self._logger.info("Bridge", f"Synced {len(roster)} formation(s) from game.")
            self.header_bar.set_status("BRIDGE: ONLINE", ok=True)
        except BridgeError as exc:
            self.header_bar.set_status("BRIDGE: OFFLINE", ok=False)
            self._logger.error("Bridge", f"Formation sync failed: {exc}")
        finally:
            client.close()

    def _on_save_config(self) -> None:
        cfg = self.to_config()
        save_config(cfg, self.config_path)
        self._logger.info("Config", f"Saved config to {self.config_path}")

    def _on_reload_config(self) -> None:
        loaded = load_config(self.config_path)
        self.load_from_config(loaded)
        self._logger.info("Config", f"Reloaded config from {self.config_path}")

    def _on_reset_defaults(self) -> None:
        defaults = AppConfig()
        self.load_from_config(defaults)
        self._logger.info("Config", "Reset UI controls to default values (not yet saved).")

    def _on_check_health(self) -> None:
        cfg = self.to_config()
        client = self._make_client(cfg)
        try:
            health = client.get_health()
            self.settings_page.update_health_status(health)
            components = health.get("components")
            detector = components.get("speedHackDetector") if isinstance(components, dict) else None
            tripped = bool(detector.get("isCheatDetected", False)) if isinstance(detector, dict) else False
            self.header_bar.set_status("BRIDGE: SAFETY ALERT" if tripped else "BRIDGE: ONLINE", ok=not tripped)
            self._logger.info("Bridge", f"Health OK (scene={health.get('engine', {}).get('activeScene', {}).get('name', '?')}).")
        except BridgeError as exc:
            self.settings_page.update_health_status(None, error="OFFLINE")
            self.header_bar.set_status("BRIDGE: OFFLINE", ok=False)
            self._logger.error("Bridge", f"Health check failed: {exc}")
        finally:
            client.close()

    def _on_sync_masterdb(self) -> None:
        cfg = self.to_config()
        client = self._make_client(cfg)
        snapshot_path = default_cache_dir() / "masterdb_snapshot.json"
        try:
            saved = MasterDB.sync_from_bridge(client, snapshot_path)
            self._db = MasterDB.load(snapshot_path=saved)
            self.mirror_page.set_master_db(self._db)
            self.mirror_page.load_from_config(self.to_config())
            self._logger.info("MasterDB", f"Synced static metadata snapshot to {saved}")
        except BridgeError as exc:
            self._logger.error("MasterDB", f"MasterDB sync failed: {exc}")
        finally:
            client.close()

    def _on_install_bridge(self) -> None:
        raw_dir = self.settings_page.edit_game_dir.text().strip()
        target_dir = Path(raw_dir) if raw_dir else detect_game_dir()
        if target_dir is None:
            self._logger.error("Installer", "Could not detect Limbus Company directory.")
            return
        self.settings_page.edit_game_dir.setText(str(target_dir))
        res = install_bridge_plugin(target_dir)
        if res.ok:
            self._logger.info("Installer", res.message.replace("\n", " "))
        else:
            self._logger.error("Installer", res.message.replace("\n", " "))
        self.settings_page.refresh_installer_status()

    def _on_uninstall_bridge(self) -> None:
        raw_dir = self.settings_page.edit_game_dir.text().strip()
        if not raw_dir:
            self._logger.error("Installer", "Select the Limbus Company directory first.")
            return
        res = uninstall_bridge_plugin(Path(raw_dir))
        if res.ok:
            self._logger.info("Installer", res.message)
        else:
            self._logger.error("Installer", res.message)
        self.settings_page.refresh_installer_status()

    def _on_attach_bridge(self) -> None:
        cfg = self.to_config()
        res = ensure_native_bridge_attached(
            bridge_url=f"http://127.0.0.1:{cfg.bridge.port}",
            delivery_mode=cfg.bridge.delivery_mode,
            loader_dir=cfg.bridge.loader_dir,
            battle_log_config=cfg.battle_log,
        )
        if res.ok:
            self._logger.info("NativeBridge", res.message)
        else:
            self._logger.error("NativeBridge", res.message)
        self.settings_page.refresh_native_status()
        self._on_check_health()

    def _on_detach_bridge(self) -> None:
        cfg = self.to_config()
        res = detach_native_bridge(bridge_url=f"http://127.0.0.1:{cfg.bridge.port}")
        if res.ok:
            self._logger.info("NativeBridge", res.message)
        else:
            self._logger.error("NativeBridge", res.message)
        self.settings_page.refresh_native_status()
        self._on_check_health()

    def _on_push_battle_log_config(self) -> None:
        cfg = self.to_config()
        res = set_battle_log_config(
            cfg.battle_log,
            bridge_url=f"http://127.0.0.1:{cfg.bridge.port}",
            timeout_sec=cfg.bridge.dispatch_timeout_sec,
        )
        self.battle_page.update_battle_log_push_status(res)
        if res.ok:
            self._logger.info("BattleLog", res.message)
        else:
            self._logger.error("BattleLog", res.message)

    def _on_refresh_battle_log_diagnostics(self) -> None:
        cfg = self.to_config()
        res = get_battle_log_diagnostics(
            bridge_url=f"http://127.0.0.1:{cfg.bridge.port}",
            timeout_sec=cfg.bridge.dispatch_timeout_sec,
        )
        self.battle_page.update_battle_log_diagnostics(res)
        if res.ok:
            self._logger.info("BattleLog", res.message)
        else:
            self._logger.error("BattleLog", res.message)

    def _on_push_runtime_features(self) -> None:
        cfg = self.to_config()
        br = cfg.battle_runtime
        bridge_url = f"http://127.0.0.1:{cfg.bridge.port}"
        timeout = cfg.bridge.dispatch_timeout_sec

        skip_res = set_battle_skip_config(
            BattleSkipConfig(
                enabled=br.battle_skip_enabled,
                target_timescale=br.battle_skip_time_scale,
            ),
            bridge_url=bridge_url,
            timeout_sec=timeout,
        )
        ik_res = set_instant_kill_config(
            InstantKillConfig(
                enabled=br.instant_kill_enabled,
                enemies_only=br.instant_kill_enemies_only,
                respect_immortal=br.instant_kill_respect_immortal,
            ),
            bridge_url=bridge_url,
            timeout_sec=timeout,
        )
        cd_res = set_clash_dominance_config(
            ClashDominanceConfig(
                enabled=br.clash_dominance_enabled,
                min_margin=br.clash_dominance_min_margin,
                max_power_cap=br.clash_dominance_max_power,
            ),
            bridge_url=bridge_url,
            timeout_sec=timeout,
        )

        skip_txt = (
            f"{'ON' if br.battle_skip_enabled else 'OFF'} ({br.battle_skip_time_scale:.2f}x)"
            if skip_res.ok
            else skip_res.status
        )
        ik_txt = (
            f"{'ON' if br.instant_kill_enabled else 'OFF'}"
            f"{' DRIFT' if ik_res.drift_detected else ''}"
            if ik_res.ok
            else ik_res.status
        )
        cd_txt = (
            f"{'ON' if br.clash_dominance_enabled else 'OFF'}"
            f"{' DRIFT' if cd_res.drift_detected else ''}"
            if cd_res.ok
            else cd_res.status
        )
        guard_summary = (
            f"Battle Speed: {skip_txt} | One-Shot Enemies: {ik_txt} | Clash Dominance: {cd_txt}"
        )

        all_ok = skip_res.ok and ik_res.ok and cd_res.ok
        any_drift = ik_res.drift_detected or cd_res.drift_detected
        if all_ok and not any_drift:
            any_enabled = (
                br.battle_skip_enabled or br.instant_kill_enabled or br.clash_dominance_enabled
            )
            tone = "ok" if any_enabled else "idle"
            toast = f"Applied runtime features — {guard_summary}"
            self._logger.info("Runtime", toast)
        elif any_drift:
            tone = "error"
            toast = f"Runtime features drift detected — {guard_summary}"
            self._logger.error("Runtime", toast)
        else:
            errors = [
                f"{name}: {res.message}"
                for name, res in (
                    ("Battle Speed", skip_res),
                    ("One-Shot Enemies", ik_res),
                    ("Clash Dominance", cd_res),
                )
                if not res.ok
            ]
            all_soft = all(
                res.ok or res.status in ("unsupported", "unreachable")
                for res in (skip_res, ik_res, cd_res)
            )
            tone = "warn" if all_soft else "error"
            toast = f"Runtime push partial/offline — {'; '.join(errors)}"
            self._logger.error("Runtime", toast)

        self.battle_page.update_runtime_features_status(toast, tone)
        self.battle_page.update_runtime_guard_summary(guard_summary)

    def _on_refresh_runtime_status(self) -> None:
        cfg = self.to_config()
        bridge_url = f"http://127.0.0.1:{cfg.bridge.port}"
        timeout = cfg.bridge.dispatch_timeout_sec

        skip_res = get_battle_skip_status(bridge_url=bridge_url, timeout_sec=timeout)
        ik_res = get_instant_kill_status(bridge_url=bridge_url, timeout_sec=timeout)
        cd_res = get_clash_dominance_status(bridge_url=bridge_url, timeout_sec=timeout)

        if skip_res.ok:
            skip_cfg = skip_res.config if isinstance(skip_res.config, dict) else {}
            skip_on = bool(skip_cfg.get("enabled", False))
            scale_txt = (
                f" {skip_res.active_timescale:.2f}x"
                if skip_res.active_timescale is not None
                else ""
            )
            skip_txt = f"{'ON' if skip_on else 'OFF'}{scale_txt}"
        else:
            skip_txt = skip_res.status

        if ik_res.ok:
            ik_cfg = ik_res.config if isinstance(ik_res.config, dict) else {}
            ik_on = bool(ik_cfg.get("enabled", False))
            ik_hook = "hooked" if ik_res.hook_installed else "unhooked"
            ik_drift = " DRIFT" if ik_res.drift_detected else ""
            ik_txt = (
                f"{'ON' if ik_on else 'OFF'} ({ik_hook}, "
                f"boosted={ik_res.hits_boosted}, fc={ik_res.hits_fail_closed}{ik_drift})"
            )
        else:
            ik_txt = ik_res.status

        if cd_res.ok:
            cd_cfg = cd_res.config if isinstance(cd_res.config, dict) else {}
            cd_on = bool(cd_cfg.get("enabled", False))
            cd_hook = "hooked" if cd_res.hook_installed else "unhooked"
            cd_drift = " DRIFT" if cd_res.drift_detected else ""
            cd_txt = (
                f"{'ON' if cd_on else 'OFF'} ({cd_hook}, "
                f"overridden={cd_res.clashes_overridden}, fc={cd_res.clashes_fail_closed}{cd_drift})"
            )
        else:
            cd_txt = cd_res.status

        guard_summary = (
            f"Battle Speed: {skip_txt} | One-Shot Enemies: {ik_txt} | Clash Dominance: {cd_txt}"
        )
        any_drift = ik_res.drift_detected or cd_res.drift_detected
        all_ok = skip_res.ok and ik_res.ok and cd_res.ok
        all_soft = all(
            res.ok or res.status in ("unsupported", "unreachable")
            for res in (skip_res, ik_res, cd_res)
        )
        if any_drift:
            tone = "error"
            self._logger.error("Runtime", guard_summary)
        elif all_ok:
            tone = "ok"
            self._logger.info("Runtime", guard_summary)
        elif all_soft:
            tone = "warn"
            self._logger.warning("Runtime", f"Runtime guard status partial/offline: {guard_summary}")
        else:
            tone = "error"
            self._logger.error("Runtime", f"Runtime guard status failed: {guard_summary}")

        self.battle_page.update_runtime_features_status(guard_summary, tone)
        self.battle_page.update_runtime_guard_summary(guard_summary)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._worker is not None and self._worker.isRunning():
            self._worker.request_stop()
            self._worker.quit()
            self._worker.wait(3000)
        super().closeEvent(event)


def launch_ui(config_path: Path | None = None) -> int:
    """Launch the PySide6 RhineLimCom desktop application."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    apply_app_theme(app, load_app_qss())

    resolved_cfg_path = Path(config_path) if config_path is not None else default_config_path()
    cfg = load_config(resolved_cfg_path)
    window = MainWindow(cfg=cfg, config_path=resolved_cfg_path)
    window.show()
    return app.exec()


def main() -> int:
    """Console script entrypoint for `limbud-assist-ui`."""
    return launch_ui()


if __name__ == "__main__":
    raise SystemExit(main())

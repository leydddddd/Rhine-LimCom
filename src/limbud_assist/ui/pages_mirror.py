"""Mirror Dungeon tab page with Run Path, Team Selection, Shop Strategy, and Special Configuration."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.config import (
    VALID_ARCHETYPES,
    AppConfig,
    TeamProfile,
)
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.ui.theme import apply_no_focus, make_section_card_with_eyebrow
from limbud_assist.ui.widgets import (
    CollapsibleSection,
    NoWheelComboBox,
    PriorityListEditor,
    SubTabBar,
    escape_qt_mnemonic,
    wrap_with_help,
)

DAG_ENCOUNTER_KEYS: tuple[str, ...] = (
    "EVENT",
    "MIRROR_SELECT_EVENT",
    "MIRROR_SHOP",
    "SAVE",
    "BATTLE",
    "HARD_BATTLE",
    "AB_BATTLE",
    "HARD_AB_BATTLE",
    "HIDDEN_BATTLE",
)

PATH_PRESETS: dict[str, tuple[str, dict[str, float]]] = {
    "events_shops": (
        "Events & Shops (Fast)",
        {
            "EVENT": 100.0,
            "MIRROR_SELECT_EVENT": 100.0,
            "MIRROR_SHOP": 85.0,
            "SAVE": 70.0,
            "BATTLE": 30.0,
            "EVENT_BATTLE": 25.0,
            "HARD_BATTLE": -10.0,
            "EVENT_HARD_BATTLE": -15.0,
            "AB_BATTLE": -5.0,
            "EVENT_AB_BATTLE": -10.0,
            "HARD_AB_BATTLE": -30.0,
            "HIDDEN_BATTLE": -60.0,
            "BOSS": 100.0,
            "START": 0.0,
            "NONE": 0.0,
        },
    ),
    "balanced": (
        "Balanced",
        {
            "EVENT": 90.0,
            "MIRROR_SELECT_EVENT": 90.0,
            "MIRROR_SHOP": 75.0,
            "SAVE": 65.0,
            "BATTLE": 60.0,
            "EVENT_BATTLE": 55.0,
            "HARD_BATTLE": 40.0,
            "EVENT_HARD_BATTLE": 35.0,
            "AB_BATTLE": 30.0,
            "EVENT_AB_BATTLE": 25.0,
            "HARD_AB_BATTLE": 10.0,
            "HIDDEN_BATTLE": -20.0,
            "BOSS": 100.0,
            "START": 0.0,
            "NONE": 0.0,
        },
    ),
    "combat_heavy": (
        "Combat Heavy",
        {
            "HARD_BATTLE": 100.0,
            "HARD_AB_BATTLE": 95.0,
            "AB_BATTLE": 90.0,
            "BATTLE": 85.0,
            "HIDDEN_BATTLE": 80.0,
            "EVENT_HARD_BATTLE": 75.0,
            "EVENT_AB_BATTLE": 70.0,
            "EVENT_BATTLE": 65.0,
            "MIRROR_SHOP": 60.0,
            "MIRROR_SELECT_EVENT": 45.0,
            "EVENT": 40.0,
            "SAVE": 30.0,
            "BOSS": 100.0,
            "START": 0.0,
            "NONE": 0.0,
        },
    ),
}

SINNER_NAMES: dict[int, str] = {
    1: "Yi Sang",
    2: "Faust",
    3: "Don Quixote",
    4: "Ryoshu",
    5: "Meursault",
    6: "Hong Lu",
    7: "Heathcliff",
    8: "Ishmael",
    9: "Rodion",
    10: "Sinclair",
    11: "Outis",
    12: "Gregor",
}

MD_HELP_TEXTS: dict[str, str] = {
    "difficulty": "Choose Normal for quick clears or Hard for tougher enemies and higher weekly bonus rewards.",
    "run_count": "Number of Mirror Dungeon runs to complete before the runner stops automatically.",
    "infinite_runs": "Keep starting consecutive Mirror Dungeon runs indefinitely until manually stopped.",
    "combat_auto_mode": "Default auto-combat skill selection mode used unless overridden by a team profile.",
    "claim_after_run": "Automatically spend modules and claim clear rewards at the end of each run.",
    "save_without_claiming": "Save and exit the dungeon without spending modules or claiming final rewards.",
    "path_preset": "Apply a preset priority profile to the automatic floor solver.",
    "encounter_weights": "Order preferred encounter node types from top (highest priority) to bottom; uncheck to deprioritize.",
    "sync_formations": "Fetch your saved team formations and Sinner deploy orders directly from the running game client.",
    "team_queue": "Ordered list of enabled teams that rotate across consecutive Mirror Dungeon runs.",
    "team_primary": "Main status or damage keyword used to score E.G.O Gifts and floor themes for this team.",
    "team_combat_auto": "Use the Run Path combat mode or override auto-combat specifically for this team.",
    "deploy_mode": "Automatically fill the live stage participant cap or enforce a fixed cap (clamped to the stage maximum).",
    "team_deploy": "Fixed maximum number of Sinners to deploy when Fixed Cap mode is selected (clamped to stage max).",
    "sinner_order": "Order Sinners from 1st to 12th priority; pre-battle formation deploys available units in this exact order.",
    "do_not_heal": "Skip all HP healing and Sinner revival purchases inside Rest Stop Shops.",
    "heal_hp_threshold": "Party HP ratio below which the runner heals at Rest Shops and prioritizes Heal/Shop map nodes automatically.",
    "do_not_buy": "Skip purchasing new E.G.O Gifts from the Rest Stop Shop inventory.",
    "cost_reserve": "Minimum Cost currency to keep unspent during shop purchases and refreshes.",
    "max_normal_refresh": "Maximum number of standard Cost shop refreshes allowed per shop visit.",
    "max_keyword_refresh": "Maximum number of keyword-targeted shop refreshes allowed per shop visit.",
    "do_not_enhance": "Skip upgrading owned E.G.O Gifts at the Rest Stop enhancement station.",
    "do_not_fuse": "Skip fusing E.G.O Gifts together at the Rest Stop fusion station.",
    "fuse_mode": "Controls whether rolling fusion only uses off-archetype gifts, includes low-tier gifts, or is disabled.",
    "enable_fixed_recipes": "Prioritize crafting fixed combination E.G.O Gifts when required ingredients are owned.",
    "use_shared_battle_config": "Reuse the Battle tab Clash Guard and E.G.O Policy settings instead of local Mirror overrides.",
    "clash_guard": "Safety policy triggered when a Sinner faces a hopeless or fatal clash during combat.",
    "ego_policy": "Optional Awakening E.G.O policy for boss Turn 1 or rescuing threatened clashes (never auto-overclocks).",
    "avoid_white_gossypium": "Never pick or buy White Gossypium so enemy stagger thresholds remain intact.",
    "team_round1_def": "Use defensive skills on Turn 1 for the selected team; only triggers when 1 ally is in battle.",
    "use_starlight_buffs": "Automatically activate Starlight starting buffs before entering Floor 1.",
    "auto_claim_achievements": "Automatically check and claim completed Mirror Dungeon achievements after each run.",
}

_ENCOUNTER_LABELS: dict[str, str] = {
    "EVENT": "Choice Event",
    "MIRROR_SELECT_EVENT": "Gift Event",
    "MIRROR_SHOP": "Rest / Shop",
    "SAVE": "Rest Point",
    "BATTLE": "Normal Combat",
    "HARD_BATTLE": "Risky Combat",
    "AB_BATTLE": "Abnormality",
    "HARD_AB_BATTLE": "Hard Abnormality",
    "HIDDEN_BATTLE": "Secret Node",
}


def _wrap_scroll(content: QWidget, parent: QWidget | None = None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setObjectName("ScrollContent")
    content.setMinimumWidth(0)
    scroll.setWidget(content)
    return scroll


def _set_combo_by_data(combo: NoWheelComboBox, value: str) -> None:
    idx = combo.findData(value)
    if idx >= 0:
        combo.setCurrentIndex(idx)
    else:
        idx_text = combo.findText(value)
        if idx_text >= 0:
            combo.setCurrentIndex(idx_text)


def _normalize_sinner_order(order: list[int] | None) -> list[int]:
    seen: set[int] = set()
    normalized: list[int] = []
    for raw in order or ():
        if isinstance(raw, bool):
            continue
        try:
            sid = int(raw)
        except (TypeError, ValueError):
            continue
        if 1 <= sid <= 12 and sid not in seen:
            seen.add(sid)
            normalized.append(sid)
    for sid in range(1, 13):
        if sid not in seen:
            seen.add(sid)
            normalized.append(sid)
    return normalized


def _extract_sinner_id(unit: dict[str, Any]) -> int:
    for key in ("characterId", "character_id", "sinnerId", "sinner_id", "id"):
        raw = unit.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        try:
            val = int(raw)
        except (TypeError, ValueError):
            continue
        if 1 <= val <= 12:
            return val
    return 0


def _extract_sinner_order_from_units(units: Any) -> list[int]:
    if not isinstance(units, list) or not units:
        return []

    participating: list[tuple[int, int, int]] = []
    for idx, unit in enumerate(units):
        if not isinstance(unit, dict):
            continue
        cid = _extract_sinner_id(unit)
        if cid <= 0:
            continue
        if "isParticipated" in unit or "is_participated" in unit:
            is_part = bool(unit.get("isParticipated", unit.get("is_participated", False)))
        else:
            raw_order = unit.get("participateOrder", unit.get("participate_order", 0))
            is_part = not isinstance(raw_order, bool) and int(raw_order or 0) > 0
        if not is_part:
            continue
        raw_order = unit.get("participateOrder", unit.get("participate_order", 0))
        try:
            order_val = int(raw_order) if raw_order is not None and not isinstance(raw_order, bool) else 0
        except (TypeError, ValueError):
            order_val = 0
        participating.append((order_val if order_val > 0 else 999, idx, cid))

    participating.sort(key=lambda item: (item[0], item[1], item[2]))
    ordered_ids: list[int] = []
    seen: set[int] = set()
    for _, _, cid in participating:
        if cid not in seen:
            seen.add(cid)
            ordered_ids.append(cid)
    for sid in range(1, 13):
        if sid not in seen:
            seen.add(sid)
            ordered_ids.append(sid)
    return ordered_ids


class MirrorTabPage(QWidget):
    """Mirror Dungeon tab with Run Path, Team Selection, Shop Strategy, and Special Configuration."""

    sync_formations_requested = Signal()
    claim_achievements_requested = Signal()

    def __init__(self, db: MasterDB | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._db: MasterDB | None = db
        self._base_encounter_weights: dict[str, float] = {}
        self._encounter_weights_dirty = False
        self._updating_path_preset = False
        self._team_by_key: dict[str, TeamProfile] = {}
        self._next_team_key = 0
        self._updating_team_ui = False
        self._loaded_sinner_display_order: list[int] = list(range(1, 13))

        # Preserve unexposed YAML fields safely across load_from_config -> apply_to_config
        self._has_loaded_config = False
        self._preserved_weekly_bonus_mode = "auto"
        self._preserved_floor_3_exit = False
        self._preserved_start_buff_priority: list[str] = []
        self._preserved_theme_preferred_threshold = 0.0
        self._preserved_floor5_event_pack_mode = "neutral"
        self._preserved_shop_skill_replacement = True
        self._preserved_shop_do_not_sell = True

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.sub_tabs = SubTabBar(
            ["Run Path", "Team Selection", "Shop Strategy", "Special Configuration"],
            self,
        )
        self.sub_tab_bar = self.sub_tabs
        root.addWidget(self.sub_tabs)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        self.sub_pages: list[QWidget] = [
            self._build_run_path_page(),
            self._build_team_page(),
            self._build_shop_strategy_page(),
            self._build_special_config_page(),
        ]
        for page in self.sub_pages:
            self.stack.addWidget(_wrap_scroll(page, self.stack))

        self.sub_tabs.tab_changed.connect(self.set_sub_tab)
        self._on_shared_battle_config_toggled(self.chk_use_shared_battle_config.isChecked())

    def _help(self, key: str) -> str:
        return MD_HELP_TEXTS.get(key, "")

    def _make_muted_hint(self, text: str, parent: QWidget) -> QLabel:
        label = QLabel(text, parent)
        label.setObjectName("MutedHint")
        label.setWordWrap(True)
        return label

    def _build_run_path_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        run_card, run_body = make_section_card_with_eyebrow(
            "MIRROR DUNGEON RUN", eyebrow="RUN CONFIGURATION", parent=page
        )
        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(6)

        self.combo_difficulty = NoWheelComboBox(run_card)
        self.combo_difficulty.addItem("Normal", "normal")
        self.combo_difficulty.addItem("Hard", "hard")

        self.spin_run_count = QSpinBox(run_card)
        self.spin_run_count.setRange(1, 99)

        self.chk_infinite_runs = QCheckBox(escape_qt_mnemonic("Infinite Runs"), run_card)
        apply_no_focus(self.chk_infinite_runs)
        self.chk_infinite_runs.toggled.connect(
            lambda checked: self.spin_run_count.setEnabled(not checked)
        )

        self.combo_combat_auto = NoWheelComboBox(run_card)
        self.combo_combat_auto.addItem("Win Rate", "win_rate")
        self.combo_combat_auto.addItem("Damage", "damage")

        self.chk_claim_after_run = QCheckBox(escape_qt_mnemonic("Claim Rewards After Run"), run_card)
        self.chk_save_without_claiming = QCheckBox(escape_qt_mnemonic("Save Without Claiming"), run_card)
        for chk in (self.chk_claim_after_run, self.chk_save_without_claiming):
            apply_no_focus(chk)

        form.addRow("Difficulty:", wrap_with_help(self.combo_difficulty, self._help("difficulty"), run_card))
        form.addRow("Run Count (1–99):", wrap_with_help(self.spin_run_count, self._help("run_count"), run_card))
        form.addRow("", wrap_with_help(self.chk_infinite_runs, self._help("infinite_runs"), run_card))
        form.addRow("Combat Auto Mode:", wrap_with_help(self.combo_combat_auto, self._help("combat_auto_mode"), run_card))
        form.addRow("", wrap_with_help(self.chk_claim_after_run, self._help("claim_after_run"), run_card))
        form.addRow("", wrap_with_help(self.chk_save_without_claiming, self._help("save_without_claiming"), run_card))
        run_body.addLayout(form)
        layout.addWidget(run_card)

        routing_card, routing_body = make_section_card_with_eyebrow(
            "AUTOMATED FLOOR ROUTING", eyebrow="PATHING", parent=page
        )
        routing_hint = self._make_muted_hint(
            "Floor routing is fully automated. Path Preset sets priority weights for the automatic "
            "floor solver, which also prioritizes Heal/Shop nodes automatically when party HP is low.",
            routing_card,
        )
        routing_body.addWidget(routing_hint)

        routing_form = QFormLayout()
        routing_form.setContentsMargins(0, 2, 0, 2)
        routing_form.setSpacing(6)

        self.combo_path_preset = NoWheelComboBox(routing_card)
        for preset_key, (preset_label, _weights) in PATH_PRESETS.items():
            self.combo_path_preset.addItem(preset_label, preset_key)
        self.combo_path_preset.addItem("Custom", "custom")
        _set_combo_by_data(self.combo_path_preset, "custom")
        self.combo_path_preset.currentIndexChanged.connect(self._on_path_preset_changed)

        routing_form.addRow(
            "Path Preset:",
            wrap_with_help(self.combo_path_preset, self._help("path_preset"), routing_card),
        )
        routing_body.addLayout(routing_form)

        self.advanced_run_section = CollapsibleSection(
            "Encounter Priority Weights", routing_card, expanded=False
        )
        adv_parent = self.advanced_run_section.content_widget
        weights_hint = self._make_muted_hint(
            "Order preferred node types from top (highest priority) to bottom; uncheck to deprioritize.",
            adv_parent,
        )
        self.advanced_run_section.content_layout.addWidget(
            wrap_with_help(weights_hint, self._help("encounter_weights"), adv_parent)
        )

        self.encounter_weights_editor = PriorityListEditor(
            [(k, _ENCOUNTER_LABELS.get(k, k), True) for k in DAG_ENCOUNTER_KEYS],
            adv_parent,
        )
        self.encounter_weights_editor.list_widget.setMinimumHeight(148)
        self.encounter_weights_editor.changed.connect(self._on_encounter_weights_changed)
        self.advanced_run_section.content_layout.addWidget(self.encounter_weights_editor)
        routing_body.addWidget(self.advanced_run_section)

        layout.addWidget(routing_card)
        layout.addStretch(1)
        return page

    def _build_team_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        queue_card, queue_body = make_section_card_with_eyebrow(
            "TEAM ROTATION & PRESETS", eyebrow="DECK SELECTION", parent=page
        )
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        self.sync_formations_btn = QPushButton(escape_qt_mnemonic("Sync Teams from Game"), queue_card)
        self.sync_formations_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.sync_formations_btn)
        self.sync_formations_btn.clicked.connect(self.sync_formations_requested.emit)
        top_row.addWidget(wrap_with_help(self.sync_formations_btn, self._help("sync_formations"), queue_card))

        self.sync_status_label = self._make_muted_hint("Using saved config teams (not synced yet).", queue_card)
        top_row.addWidget(self.sync_status_label, 1)
        queue_body.addLayout(top_row)

        self.team_list_editor = PriorityListEditor(parent=queue_card)
        self.team_list_editor.list_widget.setMinimumHeight(104)
        self.team_list_editor.list_widget.currentRowChanged.connect(self._on_team_row_selected)
        self.team_list_editor.changed.connect(self._on_team_list_changed)
        queue_body.addWidget(wrap_with_help(self.team_list_editor, self._help("team_queue"), queue_card))

        self.selected_team_label = QLabel("No team selected", queue_card)
        self.selected_team_label.setObjectName("MonoStat")
        queue_body.addWidget(self.selected_team_label)

        team_form = QFormLayout()
        team_form.setContentsMargins(0, 2, 0, 0)
        team_form.setSpacing(6)
        team_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.combo_team_primary = NoWheelComboBox(queue_card)
        self.combo_team_primary.setSizeAdjustPolicy(
            NoWheelComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_team_primary.setMinimumContentsLength(14)
        for arch in VALID_ARCHETYPES:
            self.combo_team_primary.addItem(arch, arch)

        self.combo_team_combat_auto = NoWheelComboBox(queue_card)
        self.combo_team_combat_auto.setSizeAdjustPolicy(
            NoWheelComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_team_combat_auto.setMinimumContentsLength(14)
        self.combo_team_combat_auto.addItem("Inherit Run Path", "")
        self.combo_team_combat_auto.addItem("Win Rate", "win_rate")
        self.combo_team_combat_auto.addItem("Damage", "damage")

        team_form.addRow(
            "Primary Archetype:",
            wrap_with_help(self.combo_team_primary, self._help("team_primary"), queue_card),
        )
        team_form.addRow(
            "Combat Auto Mode:",
            wrap_with_help(self.combo_team_combat_auto, self._help("team_combat_auto"), queue_card),
        )
        queue_body.addLayout(team_form)
        layout.addWidget(queue_card)

        formation_card, formation_body = make_section_card_with_eyebrow(
            "PRE-BATTLE TEAM FORMATION (1ST–12TH)", eyebrow="DYNAMIC STAGE CAP", parent=page
        )
        formation_hint = self._make_muted_hint(
            "Before each battle, formation reads the stage's live Total Participant cap "
            "(e.g. 5/5, 6/6, or 12/12) and deploys available Sinners in your exact 1st–12th "
            "priority order while skipping dead/banned units.",
            formation_card,
        )
        formation_body.addWidget(formation_hint)

        deploy_form = QFormLayout()
        deploy_form.setContentsMargins(0, 2, 0, 2)
        deploy_form.setSpacing(6)
        deploy_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.combo_deploy_mode = NoWheelComboBox(formation_card)
        self.combo_deploy_mode.setSizeAdjustPolicy(
            NoWheelComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_deploy_mode.setMinimumContentsLength(18)
        self.combo_deploy_mode.addItem("Auto: Fill Stage Cap", "auto")
        self.combo_deploy_mode.addItem("Fixed Cap (Clamped)", "fixed")

        self.spin_team_deploy = QSpinBox(formation_card)
        self.spin_team_deploy.setRange(1, 12)

        deploy_form.addRow(
            "Deploy Mode:",
            wrap_with_help(self.combo_deploy_mode, self._help("deploy_mode"), formation_card),
        )
        deploy_form.addRow(
            "Fixed Deploy Cap (1–12):",
            wrap_with_help(self.spin_team_deploy, self._help("team_deploy"), formation_card),
        )
        formation_body.addLayout(deploy_form)

        order_lbl = QLabel("1st–12th Sinner Priority Order:", formation_card)
        order_lbl.setObjectName("MonoStat")
        formation_body.addWidget(wrap_with_help(order_lbl, self._help("sinner_order"), formation_card))

        self.sinner_order_editor = PriorityListEditor(
            [(str(sid), f"#{sid} {SINNER_NAMES[sid]}", True) for sid in range(1, 13)],
            formation_card,
        )
        self.sinner_order_editor.list_widget.setMinimumHeight(180)
        self.sinner_order_editor.changed.connect(self._on_sinner_order_changed)
        formation_body.addWidget(self.sinner_order_editor)

        self.combo_team_primary.currentIndexChanged.connect(self._on_team_detail_edited)
        self.combo_team_combat_auto.currentIndexChanged.connect(self._on_team_detail_edited)
        self.combo_deploy_mode.currentIndexChanged.connect(self._on_team_detail_edited)
        self.spin_team_deploy.valueChanged.connect(self._on_team_detail_edited)

        layout.addWidget(formation_card)
        layout.addStretch(1)
        return page

    def _build_shop_strategy_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        heal_buy_card, heal_buy_body = make_section_card_with_eyebrow(
            "HEALING & PURCHASING", eyebrow="REST STOP SHOP", parent=page
        )
        self.chk_do_not_heal = QCheckBox(escape_qt_mnemonic("Do Not Heal"), heal_buy_card)
        self.chk_do_not_buy = QCheckBox(escape_qt_mnemonic("Do Not Buy E.G.O Gifts"), heal_buy_card)
        for chk in (self.chk_do_not_heal, self.chk_do_not_buy):
            apply_no_focus(chk)

        heal_buy_body.addWidget(wrap_with_help(self.chk_do_not_heal, self._help("do_not_heal"), heal_buy_card))

        heal_form = QFormLayout()
        heal_form.setContentsMargins(0, 2, 0, 2)
        heal_form.setSpacing(6)

        self.spin_heal_hp_threshold = QDoubleSpinBox(heal_buy_card)
        self.spin_heal_hp_threshold.setRange(0.0, 1.0)
        self.spin_heal_hp_threshold.setDecimals(2)
        self.spin_heal_hp_threshold.setSingleStep(0.05)

        heal_form.addRow(
            "Heal HP Threshold:",
            wrap_with_help(self.spin_heal_hp_threshold, self._help("heal_hp_threshold"), heal_buy_card),
        )
        heal_buy_body.addLayout(heal_form)

        heal_hint = self._make_muted_hint(
            "Party HP below this threshold also triggers automatic map Heal/Shop node priority.",
            heal_buy_card,
        )
        heal_buy_body.addWidget(heal_hint)

        heal_buy_body.addWidget(wrap_with_help(self.chk_do_not_buy, self._help("do_not_buy"), heal_buy_card))

        buy_form = QFormLayout()
        buy_form.setContentsMargins(0, 2, 0, 2)
        buy_form.setSpacing(6)

        self.spin_cost_reserve = QSpinBox(heal_buy_card)
        self.spin_cost_reserve.setRange(0, 9999)

        self.spin_max_normal_refresh = QSpinBox(heal_buy_card)
        self.spin_max_normal_refresh.setRange(0, 20)

        self.spin_max_keyword_refresh = QSpinBox(heal_buy_card)
        self.spin_max_keyword_refresh.setRange(0, 20)

        buy_form.addRow(
            "Cost Reserve:",
            wrap_with_help(self.spin_cost_reserve, self._help("cost_reserve"), heal_buy_card),
        )
        buy_form.addRow(
            "Max Normal Refresh:",
            wrap_with_help(self.spin_max_normal_refresh, self._help("max_normal_refresh"), heal_buy_card),
        )
        buy_form.addRow(
            "Max Keyword Refresh:",
            wrap_with_help(self.spin_max_keyword_refresh, self._help("max_keyword_refresh"), heal_buy_card),
        )
        heal_buy_body.addLayout(buy_form)
        layout.addWidget(heal_buy_card)

        upgrade_card, upgrade_body = make_section_card_with_eyebrow(
            "ENHANCE & FUSION", eyebrow="GIFT UPGRADES", parent=page
        )
        self.chk_do_not_enhance = QCheckBox(escape_qt_mnemonic("Do Not Enhance Gifts"), upgrade_card)
        self.chk_do_not_fuse = QCheckBox(escape_qt_mnemonic("Do Not Fuse Gifts"), upgrade_card)
        self.chk_enable_fixed_recipes = QCheckBox(
            escape_qt_mnemonic("Enable Fixed-Recipe Fusion"), upgrade_card
        )
        for chk in (self.chk_do_not_enhance, self.chk_do_not_fuse, self.chk_enable_fixed_recipes):
            apply_no_focus(chk)

        upgrade_body.addWidget(wrap_with_help(self.chk_do_not_enhance, self._help("do_not_enhance"), upgrade_card))
        upgrade_body.addWidget(wrap_with_help(self.chk_do_not_fuse, self._help("do_not_fuse"), upgrade_card))

        fuse_form = QFormLayout()
        fuse_form.setContentsMargins(0, 2, 0, 2)
        fuse_form.setSpacing(6)

        self.combo_fuse_mode = NoWheelComboBox(upgrade_card)
        self.combo_fuse_mode.addItem("System / Keyword Only", "system_only")
        self.combo_fuse_mode.addItem("Aggressive (Random Tier)", "aggressive")
        self.combo_fuse_mode.addItem("Off (Fixed Recipes Only)", "off")

        fuse_form.addRow(
            "Fuse Mode:",
            wrap_with_help(self.combo_fuse_mode, self._help("fuse_mode"), upgrade_card),
        )
        upgrade_body.addLayout(fuse_form)
        upgrade_body.addWidget(
            wrap_with_help(self.chk_enable_fixed_recipes, self._help("enable_fixed_recipes"), upgrade_card)
        )

        layout.addWidget(upgrade_card)
        layout.addStretch(1)
        return page

    def _build_special_config_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        policy_card, policy_body = make_section_card_with_eyebrow(
            "COMBAT & GIFT OVERRIDES", eyebrow="SPECIAL POLICIES", parent=page
        )

        self.chk_use_shared_battle_config = QCheckBox(
            escape_qt_mnemonic("Use Battle Tab Combat Settings"), policy_card
        )
        apply_no_focus(self.chk_use_shared_battle_config)
        self.chk_use_shared_battle_config.toggled.connect(self._on_shared_battle_config_toggled)
        policy_body.addWidget(
            wrap_with_help(
                self.chk_use_shared_battle_config,
                self._help("use_shared_battle_config"),
                policy_card,
            )
        )

        policy_form = QFormLayout()
        policy_form.setContentsMargins(0, 2, 0, 2)
        policy_form.setSpacing(6)

        self.combo_clash_guard = NoWheelComboBox(policy_card)
        self.combo_clash_guard.addItem("Off", "off")
        self.combo_clash_guard.addItem("Pause on Fatal", "pause_on_fatal")
        self.combo_clash_guard.addItem("Defend Hopeless", "defend_hopeless")

        self.combo_ego_policy = NoWheelComboBox(policy_card)
        self.combo_ego_policy.addItem("Off", "off")
        self.combo_ego_policy.addItem("Boss Turn-1", "boss_turn1")
        self.combo_ego_policy.addItem("Clash Rescue", "clash_rescue")
        self.combo_ego_policy.addItem("Both", "both")

        policy_form.addRow(
            "Clash Guard:",
            wrap_with_help(self.combo_clash_guard, self._help("clash_guard"), policy_card),
        )
        policy_form.addRow(
            "E.G.O Policy:",
            wrap_with_help(self.combo_ego_policy, self._help("ego_policy"), policy_card),
        )
        policy_body.addLayout(policy_form)

        self.chk_avoid_white_gossypium = QCheckBox(
            escape_qt_mnemonic("Avoid White Gossypium"), policy_card
        )
        self.chk_team_round1_def = QCheckBox(
            escape_qt_mnemonic("Round-1 Defense for Selected Team (Solo Only)"), policy_card
        )
        self.chk_use_starlight_buffs = QCheckBox(
            escape_qt_mnemonic("Use Starlight Start Buffs"), policy_card
        )
        for chk in (
            self.chk_avoid_white_gossypium,
            self.chk_team_round1_def,
            self.chk_use_starlight_buffs,
        ):
            apply_no_focus(chk)

        self.chk_team_round1_def.toggled.connect(self._on_team_detail_edited)

        policy_body.addWidget(
            wrap_with_help(self.chk_avoid_white_gossypium, self._help("avoid_white_gossypium"), policy_card)
        )
        policy_body.addWidget(
            wrap_with_help(self.chk_team_round1_def, self._help("team_round1_def"), policy_card)
        )
        policy_body.addWidget(
            wrap_with_help(self.chk_use_starlight_buffs, self._help("use_starlight_buffs"), policy_card)
        )
        layout.addWidget(policy_card)

        ach_card, ach_body = make_section_card_with_eyebrow(
            "ACHIEVEMENT REWARDS", eyebrow="MIRROR ACHIEVEMENTS", parent=page
        )
        ach_form = QFormLayout()
        ach_form.setContentsMargins(0, 2, 0, 2)
        ach_form.setSpacing(6)

        self.ach_level_label = QLabel("--", ach_card)
        self.ach_level_label.setObjectName("MonoStat")
        self.ach_red_dot_label = QLabel("--", ach_card)
        self.ach_red_dot_label.setObjectName("MonoStat")

        ach_form.addRow("Achievement Level / Progress:", self.ach_level_label)
        ach_form.addRow("Claimable Rewards:", self.ach_red_dot_label)
        ach_body.addLayout(ach_form)

        self.chk_auto_claim_achievements = QCheckBox(
            escape_qt_mnemonic("Auto-Claim Achievements After Run"),
            ach_card,
        )
        apply_no_focus(self.chk_auto_claim_achievements)
        ach_body.addWidget(
            wrap_with_help(
                self.chk_auto_claim_achievements,
                self._help("auto_claim_achievements"),
                ach_card,
            )
        )

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 4, 0, 4)
        self.claim_achievements_btn = QPushButton(
            escape_qt_mnemonic("Claim Achievement Rewards Now"), ach_card
        )
        self.claim_achievements_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.claim_achievements_btn)
        self.claim_achievements_btn.clicked.connect(self.claim_achievements_requested.emit)
        btn_row.addWidget(self.claim_achievements_btn)
        btn_row.addStretch(1)
        ach_body.addLayout(btn_row)

        self.purchase_disabled_note = QLabel(
            "SAFETY LOCK: Lunacy level-purchase is strictly disabled. "
            "RhineLimCom never purchases Mirror Dungeon Achievement levels with Lunacy.",
            ach_card,
        )
        self.purchase_disabled_note.setObjectName("DangerBanner")
        self.purchase_disabled_note.setWordWrap(True)
        ach_body.addWidget(self.purchase_disabled_note)

        layout.addWidget(ach_card)
        layout.addStretch(1)
        return page

    def set_sub_tab(self, index: int) -> None:
        """Switch active sub-tab page cleanly and sync SubTabBar checked state."""
        if not (0 <= index < self.stack.count()):
            return
        self.stack.setCurrentIndex(index)
        if self.sub_tabs.current_index() != index and 0 <= index < len(self.sub_tabs.buttons):
            self.sub_tabs.buttons[index].setChecked(True)

    def set_masterdb(self, db: MasterDB | None) -> None:
        """Attach a MasterDB instance reference."""
        self._db = db

    def set_master_db(self, db: MasterDB | None) -> None:
        """Compatibility alias for attaching a MasterDB instance reference."""
        self.set_masterdb(db)

    def _on_shared_battle_config_toggled(self, checked: bool) -> None:
        self.combo_clash_guard.setEnabled(not checked)
        self.combo_ego_policy.setEnabled(not checked)

    def _format_encounter_weight_items(self, weights: dict[str, float]) -> list[tuple[str, str, bool]]:
        ordered_keys = sorted(
            DAG_ENCOUNTER_KEYS,
            key=lambda k: (-float(weights.get(k, 0.0)), DAG_ENCOUNTER_KEYS.index(k)),
        )
        return [
            (
                key,
                f"{_ENCOUNTER_LABELS.get(key, key)} [{weights.get(key, 0.0):g}]",
                float(weights.get(key, 0.0)) >= 0.0,
            )
            for key in ordered_keys
        ]

    def _detect_path_preset(self, weights: dict[str, float]) -> str:
        for preset_key, (_label, preset_weights) in PATH_PRESETS.items():
            if all(
                abs(float(weights.get(k, 0.0)) - float(preset_weights.get(k, 0.0))) < 1e-6
                for k in DAG_ENCOUNTER_KEYS
            ):
                return preset_key
        return "custom"

    def _on_path_preset_changed(self) -> None:
        if self._updating_path_preset:
            return
        preset_key = str(self.combo_path_preset.currentData() or "custom")
        if preset_key not in PATH_PRESETS:
            return
        _, preset_weights = PATH_PRESETS[preset_key]
        merged = dict(self._base_encounter_weights)
        merged.update(preset_weights)
        self._base_encounter_weights = merged
        self.encounter_weights_editor.set_items(self._format_encounter_weight_items(self._base_encounter_weights))
        self._encounter_weights_dirty = False

    def _on_encounter_weights_changed(self) -> None:
        self._encounter_weights_dirty = True
        self._updating_path_preset = True
        try:
            _set_combo_by_data(self.combo_path_preset, "custom")
        finally:
            self._updating_path_preset = False

    def _team_item_label(self, team: TeamProfile) -> str:
        deploy_desc = "Auto Cap" if team.deploy_mode != "fixed" else f"Fixed x{team.deploy_count}"
        default_title = f"Team #{team.formation_id}"
        title = default_title if team.name == default_title else f"{default_title} ({team.name})"
        return f"{title} · {team.primary_archetype} · {deploy_desc}"

    def _rebuild_team_editor_list(self, teams: list[TeamProfile]) -> None:
        self._team_by_key.clear()
        self._next_team_key = 0
        items: list[tuple[str, str, bool]] = []
        for team in teams:
            key = str(self._next_team_key)
            self._next_team_key += 1
            copied = replace(team, sinner_order=list(team.sinner_order))
            self._team_by_key[key] = copied
            items.append((key, self._team_item_label(copied), copied.enabled))
        self.team_list_editor.set_items(items)
        if items:
            self.team_list_editor.list_widget.setCurrentRow(0)
            self._on_team_row_selected(0)
        else:
            self._on_team_row_selected(-1)

    def _current_team(self) -> tuple[int, str, TeamProfile] | None:
        row = self.team_list_editor.list_widget.currentRow()
        if row < 0:
            return None
        item = self.team_list_editor.list_widget.item(row)
        if item is None:
            return None
        key = str(item.data(Qt.ItemDataRole.UserRole))
        team = self._team_by_key.get(key)
        if team is None:
            return None
        return row, key, team

    def _on_team_row_selected(self, row: int) -> None:
        self._updating_team_ui = True
        try:
            current = self._current_team() if row >= 0 else None
            enabled = current is not None
            for widget in (
                self.combo_team_primary,
                self.combo_team_combat_auto,
                self.combo_deploy_mode,
                self.sinner_order_editor,
                self.chk_team_round1_def,
            ):
                widget.setEnabled(enabled)
            if current is None:
                self.spin_team_deploy.setEnabled(False)
                self.selected_team_label.setText("No team selected")
                self._loaded_sinner_display_order = list(range(1, 13))
                self.sinner_order_editor.set_items(
                    [(str(sid), f"#{sid} {SINNER_NAMES[sid]}", True) for sid in self._loaded_sinner_display_order]
                )
                return

            _, _, team = current
            self.selected_team_label.setText(f"Editing Team #{team.formation_id}: {team.name}")
            _set_combo_by_data(self.combo_team_primary, team.primary_archetype)
            auto_val = team.combat_auto_mode if team.combat_auto_mode in ("", "win_rate", "damage") else ""
            _set_combo_by_data(self.combo_team_combat_auto, auto_val)

            deploy_mode = team.deploy_mode if team.deploy_mode in ("auto", "fixed") else "auto"
            _set_combo_by_data(self.combo_deploy_mode, deploy_mode)
            self.spin_team_deploy.setValue(max(1, min(12, int(team.deploy_count))))
            self.spin_team_deploy.setEnabled(deploy_mode == "fixed")
            self.chk_team_round1_def.setChecked(bool(team.round1_defense_for_solo))

            normalized_order = _normalize_sinner_order(team.sinner_order)
            self._loaded_sinner_display_order = list(normalized_order)
            self.sinner_order_editor.set_items(
                [(str(sid), f"#{sid} {SINNER_NAMES[sid]}", True) for sid in normalized_order]
            )
        finally:
            self._updating_team_ui = False

    def _on_team_list_changed(self) -> None:
        for key, _label, checked in self.team_list_editor.get_items():
            if key in self._team_by_key:
                self._team_by_key[key].enabled = checked

    def _on_team_detail_edited(self) -> None:
        if self._updating_team_ui:
            return
        current = self._current_team()
        if current is None:
            return
        row, _key, team = current
        team.primary_archetype = str(self.combo_team_primary.currentData() or "Burn")
        auto_data = self.combo_team_combat_auto.currentData()
        team.combat_auto_mode = str(auto_data) if auto_data in ("", "win_rate", "damage") else ""
        deploy_mode = str(self.combo_deploy_mode.currentData() or "auto")
        team.deploy_mode = deploy_mode if deploy_mode in ("auto", "fixed") else "auto"
        self.spin_team_deploy.setEnabled(team.deploy_mode == "fixed")
        team.deploy_count = self.spin_team_deploy.value()
        team.round1_defense_for_solo = self.chk_team_round1_def.isChecked()

        item = self.team_list_editor.list_widget.item(row)
        if item is not None:
            self.team_list_editor._updating = True
            try:
                item.setText(self._team_item_label(team))
            finally:
                self.team_list_editor._updating = False

    def _read_sinner_order_editor(self) -> list[int]:
        ids: list[int] = []
        seen: set[int] = set()
        for key, _label, _checked in self.sinner_order_editor.get_items():
            try:
                sid = int(key)
            except (TypeError, ValueError):
                continue
            if 1 <= sid <= 12 and sid not in seen:
                seen.add(sid)
                ids.append(sid)
        for sid in range(1, 13):
            if sid not in seen:
                seen.add(sid)
                ids.append(sid)
        return ids

    def _on_sinner_order_changed(self) -> None:
        if self._updating_team_ui:
            return
        # Keep all 12 Sinners checked so priority ordering stays unambiguous.
        self.sinner_order_editor._updating = True
        try:
            lw = self.sinner_order_editor.list_widget
            for idx in range(lw.count()):
                item = lw.item(idx)
                if item is not None and item.checkState() != Qt.CheckState.Checked:
                    item.setCheckState(Qt.CheckState.Checked)
        finally:
            self.sinner_order_editor._updating = False

        current = self._current_team()
        if current is None:
            return
        _, _, team = current
        team.sinner_order = self._read_sinner_order_editor()

    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate all Mirror Dungeon sub-tab widgets from AppConfig."""
        mirror = cfg.mirror
        self._has_loaded_config = True
        self._preserved_weekly_bonus_mode = mirror.weekly_bonus_mode
        self._preserved_floor_3_exit = bool(mirror.floor_3_exit)
        self._preserved_start_buff_priority = list(mirror.start_buff_priority)
        self._preserved_theme_preferred_threshold = float(mirror.theme_preferred_threshold)
        self._preserved_floor5_event_pack_mode = mirror.floor5_event_pack_mode
        self._preserved_shop_skill_replacement = bool(mirror.shop.skill_replacement)
        self._preserved_shop_do_not_sell = bool(mirror.shop.do_not_sell)

        _set_combo_by_data(self.combo_difficulty, mirror.difficulty)
        self.spin_run_count.setValue(max(1, min(99, int(mirror.run_count))))
        self.chk_infinite_runs.setChecked(bool(mirror.infinite_runs))
        self.spin_run_count.setEnabled(not bool(mirror.infinite_runs))
        _set_combo_by_data(self.combo_combat_auto, mirror.combat_auto_mode)
        self.chk_claim_after_run.setChecked(bool(mirror.claim_rewards_after_run))
        self.chk_save_without_claiming.setChecked(bool(mirror.save_without_claiming))

        self._base_encounter_weights = dict(mirror.encounter_weights)
        self.encounter_weights_editor.set_items(self._format_encounter_weight_items(self._base_encounter_weights))
        self._encounter_weights_dirty = False
        self._updating_path_preset = True
        try:
            _set_combo_by_data(self.combo_path_preset, self._detect_path_preset(self._base_encounter_weights))
        finally:
            self._updating_path_preset = False

        self._rebuild_team_editor_list(mirror.teams)
        self.sync_status_label.setText(f"Loaded {len(mirror.teams)} team(s) from saved config.")

        shop = mirror.shop
        self.chk_do_not_heal.setChecked(bool(shop.do_not_heal))
        self.spin_heal_hp_threshold.setValue(float(shop.heal_hp_threshold))
        self.chk_do_not_buy.setChecked(bool(shop.do_not_buy))
        self.spin_cost_reserve.setValue(max(0, int(shop.cost_reserve)))
        self.spin_max_normal_refresh.setValue(max(0, int(shop.max_normal_refresh)))
        self.spin_max_keyword_refresh.setValue(max(0, int(shop.max_keyword_refresh)))
        self.chk_do_not_enhance.setChecked(bool(shop.do_not_enhance))
        self.chk_do_not_fuse.setChecked(bool(shop.do_not_fuse))
        _set_combo_by_data(self.combo_fuse_mode, shop.fuse_mode)
        self.chk_enable_fixed_recipes.setChecked(bool(shop.enable_fixed_recipes))

        self.chk_use_shared_battle_config.setChecked(bool(mirror.use_shared_battle_config))
        _set_combo_by_data(self.combo_clash_guard, mirror.clash_guard)
        _set_combo_by_data(self.combo_ego_policy, mirror.ego_policy)
        self._on_shared_battle_config_toggled(bool(mirror.use_shared_battle_config))
        self.chk_avoid_white_gossypium.setChecked(bool(mirror.avoid_white_gossypium))
        self.chk_use_starlight_buffs.setChecked(bool(mirror.use_starlight_buffs))
        self.chk_auto_claim_achievements.setChecked(bool(mirror.auto_claim_achievements))

    def apply_to_config(self, cfg: AppConfig) -> None:
        """Write Mirror Dungeon widget state back into AppConfig."""
        mirror = cfg.mirror
        mirror.difficulty = str(self.combo_difficulty.currentData() or "normal")
        mirror.run_count = self.spin_run_count.value()
        mirror.infinite_runs = self.chk_infinite_runs.isChecked()
        mirror.combat_auto_mode = str(self.combo_combat_auto.currentData() or "win_rate")
        mirror.claim_rewards_after_run = self.chk_claim_after_run.isChecked()
        mirror.save_without_claiming = self.chk_save_without_claiming.isChecked()

        if self._encounter_weights_dirty:
            weights = dict(self._base_encounter_weights)
            checked_rank = 0
            unchecked_rank = 0
            for key, _label, checked in self.encounter_weights_editor.get_items():
                if checked:
                    weights[key] = max(5.0, 100.0 - checked_rank * 10.0)
                    checked_rank += 1
                else:
                    weights[key] = -25.0 - unchecked_rank * 10.0
                    unchecked_rank += 1
            mirror.encounter_weights = weights
        elif self._base_encounter_weights:
            mirror.encounter_weights = dict(self._base_encounter_weights)

        current = self._current_team()
        if current is not None:
            _, _, selected_team = current
            editor_order = self._read_sinner_order_editor()
            if editor_order != self._loaded_sinner_display_order:
                selected_team.sinner_order = editor_order

        ordered_teams: list[TeamProfile] = []
        for key, _label, checked in self.team_list_editor.get_items():
            team = self._team_by_key.get(key)
            if team is not None:
                ordered_teams.append(
                    replace(team, enabled=checked, sinner_order=list(team.sinner_order))
                )
        if ordered_teams:
            mirror.teams = ordered_teams

        shop = mirror.shop
        shop.do_not_heal = self.chk_do_not_heal.isChecked()
        shop.heal_hp_threshold = self.spin_heal_hp_threshold.value()
        shop.do_not_buy = self.chk_do_not_buy.isChecked()
        shop.cost_reserve = self.spin_cost_reserve.value()
        shop.max_normal_refresh = self.spin_max_normal_refresh.value()
        shop.max_keyword_refresh = self.spin_max_keyword_refresh.value()
        shop.do_not_enhance = self.chk_do_not_enhance.isChecked()
        shop.do_not_fuse = self.chk_do_not_fuse.isChecked()
        shop.fuse_mode = str(self.combo_fuse_mode.currentData() or "system_only")
        shop.enable_fixed_recipes = self.chk_enable_fixed_recipes.isChecked()

        mirror.use_shared_battle_config = self.chk_use_shared_battle_config.isChecked()
        mirror.clash_guard = str(self.combo_clash_guard.currentData() or "off")
        mirror.ego_policy = str(self.combo_ego_policy.currentData() or "off")
        mirror.avoid_white_gossypium = self.chk_avoid_white_gossypium.isChecked()
        mirror.use_starlight_buffs = self.chk_use_starlight_buffs.isChecked()
        mirror.auto_claim_achievements = self.chk_auto_claim_achievements.isChecked()

        if self._has_loaded_config:
            mirror.weekly_bonus_mode = self._preserved_weekly_bonus_mode
            mirror.floor_3_exit = self._preserved_floor_3_exit
            mirror.start_buff_priority = list(self._preserved_start_buff_priority)
            mirror.theme_preferred_threshold = self._preserved_theme_preferred_threshold
            mirror.floor5_event_pack_mode = self._preserved_floor5_event_pack_mode
            shop.skill_replacement = self._preserved_shop_skill_replacement
            shop.do_not_sell = self._preserved_shop_do_not_sell

    def update_formations(self, formations: list[dict[str, Any]]) -> None:
        """Merge formations fetched from `/roster` (including `units[]` deploy order) into teams."""
        if not isinstance(formations, list):
            return
        existing_by_id: dict[int, TeamProfile] = {
            t.formation_id: t for t in self._team_by_key.values()
        }
        merged: list[TeamProfile] = []
        seen_ids: set[int] = set()
        synced_count = 0

        for idx, raw in enumerate(formations):
            if not isinstance(raw, dict):
                continue
            fid_raw = raw.get("formationId", raw.get("formation_id", raw.get("id", idx + 1)))
            try:
                fid = max(1, int(fid_raw))
            except (TypeError, ValueError):
                fid = idx + 1
            if fid in seen_ids:
                continue
            seen_ids.add(fid)
            synced_count += 1

            name = str(raw.get("name", raw.get("teamName", f"Team #{fid}")) or f"Team #{fid}").strip()
            synced_order = _extract_sinner_order_from_units(raw.get("units"))
            existing = existing_by_id.get(fid)
            if existing is not None:
                next_order = synced_order if synced_order else list(existing.sinner_order)
                merged.append(replace(existing, name=name, sinner_order=next_order))
            else:
                merged.append(TeamProfile(formation_id=fid, name=name, sinner_order=synced_order))

        for fid, existing in existing_by_id.items():
            if fid not in seen_ids:
                merged.append(replace(existing, sinner_order=list(existing.sinner_order)))

        if merged:
            self._rebuild_team_editor_list(merged)
            self.sync_status_label.setText(f"Synced {synced_count} team(s) from game.")
        else:
            self.sync_status_label.setText("No formations found in roster response.")

    def update_formations_from_roster(self, roster: dict[str, Any] | list[dict[str, Any]]) -> None:
        """Merge a `GET /roster` payload (or formations list) into the Team Selection tab."""
        if isinstance(roster, list):
            self.update_formations(roster)
            return
        if not isinstance(roster, dict):
            return
        formations = roster.get("formations", [])
        if isinstance(formations, list):
            self.update_formations(formations)

    def update_achievement_status(self, payload: dict[str, Any]) -> None:
        """Refresh Mirror Dungeon Achievement level, progress, and claimable status labels."""
        if not isinstance(payload, dict):
            return

        info = payload
        if isinstance(payload.get("achievement"), dict):
            info = payload["achievement"]
        elif isinstance(payload.get("mirrorDungeon"), dict):
            info = payload["mirrorDungeon"]
        elif isinstance(payload.get("achievements"), dict):
            info = payload["achievements"]

        cur_lvl = info.get("currentLevelText")
        max_lvl = info.get("maxLevelText")
        prog_txt = info.get("progressText")
        if cur_lvl is not None or max_lvl is not None or prog_txt is not None:
            lvl_str = str(cur_lvl).strip() if cur_lvl is not None else ""
            max_str = str(max_lvl).strip() if max_lvl is not None else ""
            prog_str = str(prog_txt).strip() if prog_txt is not None else ""
            if lvl_str and not lvl_str.lower().startswith("lv"):
                lvl_str = f"Lv.{lvl_str}"
            lvl_part = f"{lvl_str} / {max_str}" if (lvl_str and max_str) else (lvl_str or max_str)
            if lvl_part and prog_str:
                self.ach_level_label.setText(f"{lvl_part} ({prog_str})")
            elif lvl_part or prog_str:
                self.ach_level_label.setText(lvl_part or prog_str)
            else:
                self.ach_level_label.setText("--")
        else:
            level = info.get("level", info.get("achievementLevel"))
            exp = info.get("exp", info.get("progress", info.get("currentExp")))
            max_exp = info.get("maxExp", info.get("nextExp", info.get("targetExp")))
            if level is not None and exp is not None and max_exp is not None:
                self.ach_level_label.setText(f"Lv.{level} ({exp} / {max_exp})")
            elif level is not None:
                self.ach_level_label.setText(f"Lv.{level}")
            elif exp is not None:
                self.ach_level_label.setText(str(exp))
            else:
                self.ach_level_label.setText("--")

        claimable_count = info.get("claimableCount", info.get("unclaimedCount"))
        receivable = info.get("receivable")
        red_dot = info.get(
            "achievementRedDot",
            info.get("achievement_red_dot", info.get("redDot", info.get("hasRedDot", info.get("claimable")))),
        )
        if claimable_count is not None and not isinstance(claimable_count, bool):
            self.ach_red_dot_label.setText(f"{claimable_count} Claimable" if claimable_count else "Clear")
        elif isinstance(receivable, bool) or isinstance(red_dot, bool):
            has_claimable = bool(receivable) or bool(red_dot)
            self.ach_red_dot_label.setText("Claimable Rewards Available" if has_claimable else "Clear")
        elif receivable is not None and not isinstance(receivable, bool):
            try:
                cnt = int(receivable)
                self.ach_red_dot_label.setText(f"{cnt} Claimable" if cnt > 0 else "Clear")
            except (TypeError, ValueError):
                self.ach_red_dot_label.setText(str(receivable))
        elif red_dot is not None:
            self.ach_red_dot_label.setText(str(red_dot))
        else:
            self.ach_red_dot_label.setText("--")

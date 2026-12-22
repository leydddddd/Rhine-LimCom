"""Mirror Dungeon tab page with Run & Path, Team Selection, Theme/Start/Shop, and Achievements."""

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
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.config import (
    VALID_ARCHETYPES,
    VALID_CLASH_GUARDS,
    VALID_COMBAT_AUTO_MODES,
    VALID_FUSE_MODES,
    AppConfig,
    TeamProfile,
)
from limbud_assist.masterdb.loader import MasterDB
from limbud_assist.ui.theme import apply_no_focus, make_section_card
from limbud_assist.ui.widgets import (
    CollapsibleSection,
    NoWheelComboBox,
    PriorityListEditor,
    SubTabBar,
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

MD_HELP_TEXTS: dict[str, str] = {
    "difficulty": "Choose Normal for quick clears or Hard for tougher enemies and higher weekly bonus rewards.",
    "run_count": "Number of Mirror Dungeon runs to complete before the runner stops automatically.",
    "infinite_runs": "Keep starting consecutive Mirror Dungeon runs indefinitely until manually stopped.",
    "weekly_bonus_mode": "Controls how weekly Mirror Dungeon bonus claims are spent when clearing a run.",
    "floor_3_exit": "Exit after clearing Floor 3 for faster Battle Pass and Starlight farming.",
    "claim_after_run": "Automatically spend modules and claim clear rewards at the end of each run.",
    "combat_auto_mode": "Default auto-combat skill selection mode when a team profile does not override it.",
    "path_preset": "Quickly apply a preset DAG node priority profile for fast events, balanced runs, or heavy combat.",
    "save_without_claiming": "Save and exit the dungeon without spending modules or claiming final rewards.",
    "clash_guard": "Safety policy triggered when a Sinner faces a hopeless or fatal clash during combat.",
    "ego_policy": "Optional Awakening EGO policy for boss Turn 1 or rescuing threatened clashes (never auto-overclocks).",
    "encounter_weights": "Order preferred encounter node types from top to bottom and uncheck any to deprioritize.",
    "sync_formations": "Fetch your saved team formations directly from the running Limbus Company client.",
    "team_queue": "Ordered list of enabled formations that rotate across consecutive Mirror Dungeon runs.",
    "team_primary": "Main status or damage keyword used to score EGO Gifts and theme packs for this team.",
    "team_deploy": "Maximum number of Sinners deployed into battle when using this team formation.",
    "team_combat_auto": "Preferred auto-combat mode (Win Rate or Damage) for this specific team.",
    "team_secondary": "Optional backup keyword for hybrid teams when primary archetype gifts are scarce.",
    "team_round1_def": "Use defensive skills on Turn 1 when running a solo Sinner formation.",
    "team_reform_floor": "Re-open formation adjustment at the start of every floor to tweak Sinners or order.",
    "use_starlight_buffs": "Automatically activate selected Starlight starting buffs before entering Floor 1.",
    "start_buff_priority": "Priority order of Starlight starting buffs to pick when Starlight budget allows.",
    "avoid_white_gossypium": "Never pick or buy White Gossypium so enemy stagger thresholds remain intact.",
    "theme_search": "Filter loaded MasterDB floor theme packs by name or numeric theme ID.",
    "theme_threshold": "Minimum pack score needed to accept a floor theme before spending a free refresh.",
    "floor5_event_mode": "Controls whether Floor 5 prefers, ignores, or avoids event-tagged theme packs.",
    "do_not_heal": "Skip all HP healing and Sinner revival purchases inside Rest Shops.",
    "do_not_buy": "Skip purchasing new EGO Gifts from the Rest Shop inventory.",
    "do_not_enhance": "Skip upgrading owned EGO Gifts at the Rest Shop enhancement station.",
    "do_not_fuse": "Skip fusing EGO Gifts together at the Rest Shop fusion station.",
    "heal_hp_threshold": "Average party HP ratio below which the runner heals or revives Sinners at a shop.",
    "cost_reserve": "Minimum Cost currency to keep unspent during shop purchases and refreshes.",
    "max_normal_refresh": "Maximum number of standard Cost shop refreshes allowed per shop visit.",
    "max_keyword_refresh": "Maximum number of keyword-targeted shop refreshes allowed per shop visit.",
    "fuse_mode": "Sets whether EGO Gift fusion uses fixed recipes only or fuses aggressively.",
    "enable_fixed_recipes": "Prioritize crafting fixed combination EGO Gifts when required ingredients are owned.",
    "skill_replacement": "Allow replacing a Sinner's Skill 1 with Skill 3 when offered at a Rest Shop.",
    "do_not_sell": "Prevent selling owned EGO Gifts for extra Cost at Rest Shops.",
    "auto_claim_achievements": "Automatically check and claim completed Mirror Dungeon achievements after each run.",
}

_ENCOUNTER_LABELS: dict[str, str] = {
    "EVENT": "EVENT (Choice Event)",
    "MIRROR_SELECT_EVENT": "MIRROR_SELECT_EVENT (Gift Event)",
    "MIRROR_SHOP": "MIRROR_SHOP (Rest / Shop)",
    "SAVE": "SAVE (Rest Point)",
    "BATTLE": "BATTLE (Normal Combat)",
    "HARD_BATTLE": "HARD_BATTLE (Risky Combat)",
    "AB_BATTLE": "AB_BATTLE (Abnormality)",
    "HARD_AB_BATTLE": "HARD_AB_BATTLE (Hard Abnormality)",
    "HIDDEN_BATTLE": "HIDDEN_BATTLE (Secret Node)",
}


def _wrap_scroll(content: QWidget, parent: QWidget | None = None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setObjectName("ScrollContent")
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


class MirrorTabPage(QWidget):
    """Mirror Dungeon tab with 4 sub-tabs covering pathing, teams, theme/shop, and achievements."""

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

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.sub_tab_bar = SubTabBar(
            ["Run & Path", "Team Selection", "Theme, Start & Shop", "Achievement Reward Claim"],
            self,
        )
        root.addWidget(self.sub_tab_bar)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        self.sub_pages: list[QWidget] = [
            self._build_run_path_page(),
            self._build_team_page(),
            self._build_theme_start_shop_page(),
            self._build_achievement_page(),
        ]
        for page in self.sub_pages:
            self.stack.addWidget(_wrap_scroll(page, self.stack))

        self.sub_tab_bar.tab_changed.connect(self.set_sub_tab)
        self.refresh_theme_packs()

    def _help(self, key: str) -> str:
        return MD_HELP_TEXTS.get(key, "")

    def _build_run_path_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        run_card, run_body = make_section_card("Run Configuration", page)
        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(6)

        self.combo_difficulty = NoWheelComboBox(run_card)
        self.combo_difficulty.addItem("Normal", "normal")
        self.combo_difficulty.addItem("Hard", "hard")

        self.spin_run_count = QSpinBox(run_card)
        self.spin_run_count.setRange(1, 99)

        self.chk_infinite_runs = QCheckBox("Infinite Runs (until stopped)", run_card)
        apply_no_focus(self.chk_infinite_runs)

        self.combo_weekly_bonus = NoWheelComboBox(run_card)
        self.combo_weekly_bonus.addItem("Auto", "auto")
        self.combo_weekly_bonus.addItem("Single", "single")
        self.combo_weekly_bonus.addItem("None", "none")

        self.chk_floor_3_exit = QCheckBox("Floor-3 Early Exit (speed farm)", run_card)
        self.chk_claim_after_run = QCheckBox("Claim Rewards After Run", run_card)
        for chk in (self.chk_floor_3_exit, self.chk_claim_after_run):
            apply_no_focus(chk)

        self.combo_combat_auto = NoWheelComboBox(run_card)
        self.combo_combat_auto.addItem("Win Rate", "win_rate")
        self.combo_combat_auto.addItem("Damage", "damage")

        self.combo_path_preset = NoWheelComboBox(run_card)
        for preset_key, (preset_label, _weights) in PATH_PRESETS.items():
            self.combo_path_preset.addItem(preset_label, preset_key)
        self.combo_path_preset.addItem("Custom", "custom")
        _set_combo_by_data(self.combo_path_preset, "custom")
        self.combo_path_preset.currentIndexChanged.connect(self._on_path_preset_changed)

        form.addRow("Difficulty:", wrap_with_help(self.combo_difficulty, self._help("difficulty"), run_card))
        form.addRow("Run Count (1..99):", wrap_with_help(self.spin_run_count, self._help("run_count"), run_card))
        form.addRow("", wrap_with_help(self.chk_infinite_runs, self._help("infinite_runs"), run_card))
        form.addRow("Weekly Bonus Mode:", wrap_with_help(self.combo_weekly_bonus, self._help("weekly_bonus_mode"), run_card))
        form.addRow("", wrap_with_help(self.chk_floor_3_exit, self._help("floor_3_exit"), run_card))
        form.addRow("", wrap_with_help(self.chk_claim_after_run, self._help("claim_after_run"), run_card))
        form.addRow("Combat Auto Mode:", wrap_with_help(self.combo_combat_auto, self._help("combat_auto_mode"), run_card))
        form.addRow("Path Preset:", wrap_with_help(self.combo_path_preset, self._help("path_preset"), run_card))
        run_body.addLayout(form)
        layout.addWidget(run_card)

        self.advanced_run_section = CollapsibleSection("Advanced Run & Path Tuning", page, expanded=False)
        adv_parent = self.advanced_run_section.content_widget

        adv_card, adv_body = make_section_card("Safety & Pathing Overrides", adv_parent)
        adv_form = QFormLayout()
        adv_form.setContentsMargins(0, 2, 0, 2)
        adv_form.setSpacing(6)

        self.chk_save_without_claiming = QCheckBox("Save Without Claiming", adv_card)
        apply_no_focus(self.chk_save_without_claiming)

        self.combo_clash_guard = NoWheelComboBox(adv_card)
        self.combo_clash_guard.addItem("Off", "off")
        self.combo_clash_guard.addItem("Pause on Fatal", "pause_on_fatal")
        self.combo_clash_guard.addItem("Defend Hopeless", "defend_hopeless")

        self.combo_ego_policy = NoWheelComboBox(adv_card)
        self.combo_ego_policy.addItem("Off", "off")
        self.combo_ego_policy.addItem("Boss Turn-1 Awakening", "boss_turn1")
        self.combo_ego_policy.addItem("Clash Rescue Awakening", "clash_rescue")
        self.combo_ego_policy.addItem("Boss Turn-1 + Clash Rescue", "both")

        adv_form.addRow(
            "",
            wrap_with_help(self.chk_save_without_claiming, self._help("save_without_claiming"), adv_card),
        )
        adv_form.addRow(
            "Clash Safety Guard:",
            wrap_with_help(self.combo_clash_guard, self._help("clash_guard"), adv_card),
        )
        adv_form.addRow(
            "EGO Combat Policy:",
            wrap_with_help(self.combo_ego_policy, self._help("ego_policy"), adv_card),
        )
        adv_body.addLayout(adv_form)
        self.advanced_run_section.content_layout.addWidget(adv_card)

        dag_card, dag_body = make_section_card("DAG Encounter Weights", adv_parent)
        dag_hint = QLabel(
            "Order preferred node types from top (highest priority) to bottom; uncheck to deprioritize.",
            dag_card,
        )
        dag_hint.setObjectName("MutedHint")
        dag_hint.setWordWrap(True)
        dag_body.addWidget(wrap_with_help(dag_hint, self._help("encounter_weights"), dag_card))

        self.encounter_weights_editor = PriorityListEditor(
            [(k, _ENCOUNTER_LABELS.get(k, k), True) for k in DAG_ENCOUNTER_KEYS],
            dag_card,
        )
        self.encounter_weights_editor.list_widget.setMinimumHeight(148)
        self.encounter_weights_editor.changed.connect(self._on_encounter_weights_changed)
        dag_body.addWidget(self.encounter_weights_editor)
        self.advanced_run_section.content_layout.addWidget(dag_card)

        layout.addWidget(self.advanced_run_section)
        layout.addStretch(1)
        return page

    def _build_team_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        queue_card, queue_body = make_section_card("Team Rotation Queue", page)
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        self.sync_formations_btn = QPushButton("Sync Formations from Game", queue_card)
        self.sync_formations_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.sync_formations_btn)
        self.sync_formations_btn.clicked.connect(self.sync_formations_requested.emit)
        top_row.addWidget(wrap_with_help(self.sync_formations_btn, self._help("sync_formations"), queue_card))
        top_row.addStretch(1)
        queue_body.addLayout(top_row)

        self.team_list_editor = PriorityListEditor(parent=queue_card)
        self.team_list_editor.list_widget.setMinimumHeight(110)
        self.team_list_editor.list_widget.currentRowChanged.connect(self._on_team_row_selected)
        self.team_list_editor.changed.connect(self._on_team_list_changed)
        queue_body.addWidget(wrap_with_help(self.team_list_editor, self._help("team_queue"), queue_card))
        layout.addWidget(queue_card)

        detail_card, detail_body = make_section_card("Selected Team Profile", page)
        self.selected_team_label = QLabel("No team selected", detail_card)
        self.selected_team_label.setObjectName("MonoStat")
        detail_body.addWidget(self.selected_team_label)

        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 0)
        form.setSpacing(6)

        self.combo_team_primary = NoWheelComboBox(detail_card)
        for arch in VALID_ARCHETYPES:
            self.combo_team_primary.addItem(arch, arch)

        self.spin_team_deploy = QSpinBox(detail_card)
        self.spin_team_deploy.setRange(1, 12)

        self.combo_team_combat_auto = NoWheelComboBox(detail_card)
        for mode in VALID_COMBAT_AUTO_MODES:
            label = "Win Rate" if mode == "win_rate" else "Damage"
            self.combo_team_combat_auto.addItem(label, mode)

        form.addRow(
            "Primary Archetype:",
            wrap_with_help(self.combo_team_primary, self._help("team_primary"), detail_card),
        )
        form.addRow(
            "Deploy Count (1..12):",
            wrap_with_help(self.spin_team_deploy, self._help("team_deploy"), detail_card),
        )
        form.addRow(
            "Combat Auto Mode:",
            wrap_with_help(self.combo_team_combat_auto, self._help("team_combat_auto"), detail_card),
        )
        detail_body.addLayout(form)

        self.advanced_team_section = CollapsibleSection("Advanced Team Options", detail_card, expanded=False)
        adv_team_parent = self.advanced_team_section.content_widget
        adv_team_form = QFormLayout()
        adv_team_form.setContentsMargins(0, 2, 0, 0)
        adv_team_form.setSpacing(6)

        self.combo_team_secondary = NoWheelComboBox(adv_team_parent)
        self.combo_team_secondary.addItem("(None)", "")
        for arch in VALID_ARCHETYPES:
            self.combo_team_secondary.addItem(arch, arch)

        self.chk_team_round1_def = QCheckBox("Round-1 Defense for Solo", adv_team_parent)
        self.chk_team_reform_floor = QCheckBox("Re-Formation Each Floor", adv_team_parent)
        apply_no_focus(self.chk_team_round1_def)
        apply_no_focus(self.chk_team_reform_floor)

        adv_team_form.addRow(
            "Secondary Archetype:",
            wrap_with_help(self.combo_team_secondary, self._help("team_secondary"), adv_team_parent),
        )
        adv_team_form.addRow(
            "",
            wrap_with_help(self.chk_team_round1_def, self._help("team_round1_def"), adv_team_parent),
        )
        adv_team_form.addRow(
            "",
            wrap_with_help(self.chk_team_reform_floor, self._help("team_reform_floor"), adv_team_parent),
        )
        self.advanced_team_section.content_layout.addLayout(adv_team_form)
        detail_body.addWidget(self.advanced_team_section)

        self.combo_team_primary.currentIndexChanged.connect(self._on_team_detail_edited)
        self.combo_team_secondary.currentIndexChanged.connect(self._on_team_detail_edited)
        self.spin_team_deploy.valueChanged.connect(self._on_team_detail_edited)
        self.combo_team_combat_auto.currentIndexChanged.connect(self._on_team_detail_edited)
        self.chk_team_round1_def.toggled.connect(self._on_team_detail_edited)
        self.chk_team_reform_floor.toggled.connect(self._on_team_detail_edited)

        layout.addWidget(detail_card)
        layout.addStretch(1)
        return page

    def _build_theme_start_shop_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        buff_card, buff_body = make_section_card("Start Buffs", page)
        self.chk_use_starlight_buffs = QCheckBox("Enable Starlight Start Buffs", buff_card)
        apply_no_focus(self.chk_use_starlight_buffs)
        buff_body.addWidget(wrap_with_help(self.chk_use_starlight_buffs, self._help("use_starlight_buffs"), buff_card))
        layout.addWidget(buff_card)

        theme_card, theme_body = make_section_card("Theme Pack Policy & Preview", page)
        self.chk_avoid_white_gossypium = QCheckBox("Avoid White Gossypium", theme_card)
        apply_no_focus(self.chk_avoid_white_gossypium)
        theme_body.addWidget(
            wrap_with_help(self.chk_avoid_white_gossypium, self._help("avoid_white_gossypium"), theme_card)
        )

        self.theme_search_input = QLineEdit(theme_card)
        self.theme_search_input.setPlaceholderText("Filter theme packs by name or ID...")
        self.theme_search_input.textChanged.connect(self.refresh_theme_packs)
        theme_body.addWidget(wrap_with_help(self.theme_search_input, self._help("theme_search"), theme_card))

        self.theme_preview_list = QListWidget(theme_card)
        self.theme_preview_list.setMinimumHeight(110)
        theme_body.addWidget(self.theme_preview_list)

        self.advanced_theme_section = CollapsibleSection("Advanced Theme & Start Tuning", theme_card, expanded=False)
        adv_theme_parent = self.advanced_theme_section.content_widget

        buff_priority_lbl = QLabel("Start Buff Priority:", adv_theme_parent)
        buff_priority_lbl.setObjectName("MonoStat")
        self.advanced_theme_section.content_layout.addWidget(
            wrap_with_help(buff_priority_lbl, self._help("start_buff_priority"), adv_theme_parent)
        )
        self.start_buff_editor = PriorityListEditor(parent=adv_theme_parent)
        self.start_buff_editor.list_widget.setMinimumHeight(92)
        self.advanced_theme_section.content_layout.addWidget(self.start_buff_editor)

        theme_form = QFormLayout()
        theme_form.setContentsMargins(0, 2, 0, 2)
        theme_form.setSpacing(6)

        self.spin_theme_threshold = QDoubleSpinBox(adv_theme_parent)
        self.spin_theme_threshold.setRange(-999.0, 999.0)
        self.spin_theme_threshold.setDecimals(1)
        self.spin_theme_threshold.setSingleStep(5.0)

        self.combo_floor5_event_mode = NoWheelComboBox(adv_theme_parent)
        self.combo_floor5_event_mode.addItem("Prefer", "prefer")
        self.combo_floor5_event_mode.addItem("Neutral", "neutral")
        self.combo_floor5_event_mode.addItem("Avoid", "avoid")

        theme_form.addRow(
            "Preferred Theme Threshold:",
            wrap_with_help(self.spin_theme_threshold, self._help("theme_threshold"), adv_theme_parent),
        )
        theme_form.addRow(
            "Floor-5 Event Pack Policy:",
            wrap_with_help(self.combo_floor5_event_mode, self._help("floor5_event_mode"), adv_theme_parent),
        )
        self.advanced_theme_section.content_layout.addLayout(theme_form)
        theme_body.addWidget(self.advanced_theme_section)
        layout.addWidget(theme_card)

        shop_card, shop_body = make_section_card("Shop Strategy", page)
        self.chk_do_not_heal = QCheckBox("Do Not Heal at Shop", shop_card)
        self.chk_do_not_buy = QCheckBox("Do Not Buy Gifts", shop_card)
        self.chk_do_not_enhance = QCheckBox("Do Not Enhance Gifts", shop_card)
        self.chk_do_not_fuse = QCheckBox("Do Not Fuse Gifts", shop_card)

        for chk in (
            self.chk_do_not_heal,
            self.chk_do_not_buy,
            self.chk_do_not_enhance,
            self.chk_do_not_fuse,
        ):
            apply_no_focus(chk)

        shop_body.addWidget(wrap_with_help(self.chk_do_not_heal, self._help("do_not_heal"), shop_card))
        shop_body.addWidget(wrap_with_help(self.chk_do_not_buy, self._help("do_not_buy"), shop_card))
        shop_body.addWidget(wrap_with_help(self.chk_do_not_enhance, self._help("do_not_enhance"), shop_card))
        shop_body.addWidget(wrap_with_help(self.chk_do_not_fuse, self._help("do_not_fuse"), shop_card))

        self.advanced_shop_section = CollapsibleSection("Advanced Shop Tuning", shop_card, expanded=False)
        adv_shop_parent = self.advanced_shop_section.content_widget

        self.chk_enable_fixed_recipes = QCheckBox("Enable Fixed Recipes", adv_shop_parent)
        self.chk_skill_replacement = QCheckBox("Enable Skill Replacement", adv_shop_parent)
        self.chk_do_not_sell = QCheckBox("Do Not Sell Gifts", adv_shop_parent)
        for chk in (self.chk_enable_fixed_recipes, self.chk_skill_replacement, self.chk_do_not_sell):
            apply_no_focus(chk)

        shop_form = QFormLayout()
        shop_form.setContentsMargins(0, 2, 0, 2)
        shop_form.setSpacing(6)

        self.spin_heal_hp_threshold = QDoubleSpinBox(adv_shop_parent)
        self.spin_heal_hp_threshold.setRange(0.0, 1.0)
        self.spin_heal_hp_threshold.setDecimals(2)
        self.spin_heal_hp_threshold.setSingleStep(0.05)

        self.spin_cost_reserve = QSpinBox(adv_shop_parent)
        self.spin_cost_reserve.setRange(0, 9999)

        self.spin_max_normal_refresh = QSpinBox(adv_shop_parent)
        self.spin_max_normal_refresh.setRange(0, 20)

        self.spin_max_keyword_refresh = QSpinBox(adv_shop_parent)
        self.spin_max_keyword_refresh.setRange(0, 20)

        self.combo_fuse_mode = NoWheelComboBox(adv_shop_parent)
        for mode in VALID_FUSE_MODES:
            label = {
                "system_only": "System Only (Fixed Recipes)",
                "aggressive": "Aggressive",
                "off": "Off",
            }.get(mode, mode)
            self.combo_fuse_mode.addItem(label, mode)

        shop_form.addRow(
            "Heal HP Threshold:",
            wrap_with_help(self.spin_heal_hp_threshold, self._help("heal_hp_threshold"), adv_shop_parent),
        )
        shop_form.addRow(
            "Cost Reserve:",
            wrap_with_help(self.spin_cost_reserve, self._help("cost_reserve"), adv_shop_parent),
        )
        shop_form.addRow(
            "Max Normal Refresh:",
            wrap_with_help(self.spin_max_normal_refresh, self._help("max_normal_refresh"), adv_shop_parent),
        )
        shop_form.addRow(
            "Max Keyword Refresh:",
            wrap_with_help(self.spin_max_keyword_refresh, self._help("max_keyword_refresh"), adv_shop_parent),
        )
        shop_form.addRow(
            "Fuse Mode:",
            wrap_with_help(self.combo_fuse_mode, self._help("fuse_mode"), adv_shop_parent),
        )

        self.advanced_shop_section.content_layout.addLayout(shop_form)
        self.advanced_shop_section.content_layout.addWidget(
            wrap_with_help(self.chk_enable_fixed_recipes, self._help("enable_fixed_recipes"), adv_shop_parent)
        )
        self.advanced_shop_section.content_layout.addWidget(
            wrap_with_help(self.chk_skill_replacement, self._help("skill_replacement"), adv_shop_parent)
        )
        self.advanced_shop_section.content_layout.addWidget(
            wrap_with_help(self.chk_do_not_sell, self._help("do_not_sell"), adv_shop_parent)
        )
        shop_body.addWidget(self.advanced_shop_section)

        layout.addWidget(shop_card)
        layout.addStretch(1)
        return page

    def _build_achievement_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        ach_card, ach_body = make_section_card("Achievement Status & Claim", page)
        form = QFormLayout()
        form.setContentsMargins(0, 2, 0, 2)
        form.setSpacing(6)

        self.ach_level_label = QLabel("--", ach_card)
        self.ach_level_label.setObjectName("MonoStat")
        self.ach_red_dot_label = QLabel("--", ach_card)
        self.ach_red_dot_label.setObjectName("MonoStat")

        form.addRow("Achievement Level / Progress:", self.ach_level_label)
        form.addRow("Claimable Red-Dot Status:", self.ach_red_dot_label)
        ach_body.addLayout(form)

        self.chk_auto_claim_achievements = QCheckBox(
            "Automatically Claim Mirror Dungeon Achievements After Run",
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
        self.claim_achievements_btn = QPushButton("Claim MD Achievements Now", ach_card)
        self.claim_achievements_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.claim_achievements_btn)
        self.claim_achievements_btn.clicked.connect(self.claim_achievements_requested.emit)
        btn_row.addWidget(self.claim_achievements_btn)
        btn_row.addStretch(1)
        ach_body.addLayout(btn_row)

        self.purchase_disabled_note = QLabel(
            "SAFETY LOCK: btn_purchaseLevel is strictly disabled. "
            "LimbudAssist never purchases Mirror Dungeon Achievement levels with Lunacy.",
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
        if self.sub_tab_bar.current_index() != index and 0 <= index < len(self.sub_tab_bar.buttons):
            self.sub_tab_bar.buttons[index].setChecked(True)

    def set_master_db(self, db: MasterDB | None) -> None:
        """Attach a MasterDB instance and refresh theme pack preview."""
        self._db = db
        self.refresh_theme_packs()

    def refresh_theme_packs(self) -> None:
        """Populate the searchable Theme Pack preview list from MasterDB."""
        self.theme_preview_list.clear()
        if self._db is None:
            self.theme_preview_list.addItem("(No MasterDB loaded)")
            return
        query = self.theme_search_input.text().strip().lower()
        packs = self._db.list_theme_packs()
        if not packs:
            self.theme_preview_list.addItem("(No theme packs in MasterDB)")
            return
        matched = 0
        for pack in packs:
            tag = "[Event] " if pack.is_event else ""
            text = f"#{pack.theme_id} {tag}{pack.name}  (N:{pack.normal_weight:g} / H:{pack.hard_weight:g})"
            if query and query not in text.lower():
                continue
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, pack.theme_id)
            self.theme_preview_list.addItem(item)
            matched += 1
        if matched == 0:
            self.theme_preview_list.addItem(f"(No theme packs matching {query!r})")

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
        secondary = f"/{team.secondary_archetype}" if team.secondary_archetype else ""
        return f"#{team.formation_id} {team.name} [{team.primary_archetype}{secondary} x{team.deploy_count}]"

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
                self.combo_team_secondary,
                self.spin_team_deploy,
                self.combo_team_combat_auto,
                self.chk_team_round1_def,
                self.chk_team_reform_floor,
            ):
                widget.setEnabled(enabled)
            if current is None:
                self.selected_team_label.setText("No team selected")
                return
            _, _, team = current
            self.selected_team_label.setText(f"Editing Formation #{team.formation_id}: {team.name}")
            _set_combo_by_data(self.combo_team_primary, team.primary_archetype)
            _set_combo_by_data(self.combo_team_secondary, team.secondary_archetype)
            self.spin_team_deploy.setValue(max(1, min(12, int(team.deploy_count))))
            _set_combo_by_data(self.combo_team_combat_auto, team.combat_auto_mode)
            self.chk_team_round1_def.setChecked(bool(team.round1_defense_for_solo))
            self.chk_team_reform_floor.setChecked(bool(team.re_formation_each_floor))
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
        team.secondary_archetype = str(self.combo_team_secondary.currentData() or "")
        team.deploy_count = self.spin_team_deploy.value()
        team.combat_auto_mode = str(self.combo_team_combat_auto.currentData() or "win_rate")
        team.round1_defense_for_solo = self.chk_team_round1_def.isChecked()
        team.re_formation_each_floor = self.chk_team_reform_floor.isChecked()

        item = self.team_list_editor.list_widget.item(row)
        if item is not None:
            self.team_list_editor._updating = True
            try:
                item.setText(self._team_item_label(team))
            finally:
                self.team_list_editor._updating = False

    def _populate_start_buffs(self, configured: list[str]) -> None:
        items: list[tuple[str, str, bool]] = []
        seen: set[str] = set()
        for buff_id in configured:
            bid = str(buff_id).strip()
            if not bid or bid in seen:
                continue
            seen.add(bid)
            meta = self._db.get_start_buff(bid) if self._db is not None else None
            name = meta.get("name") if isinstance(meta, dict) and meta.get("name") else bid
            items.append((bid, f"{name} ({bid})" if name != bid else bid, True))
        if self._db is not None:
            for bid, meta in sorted(self._db._start_buffs.items()):
                if bid in seen:
                    continue
                seen.add(bid)
                name = meta.get("name") or bid
                items.append((bid, f"{name} ({bid})" if name != bid else bid, False))
        self.start_buff_editor.set_items(items)

    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate all Mirror Dungeon sub-tab widgets from AppConfig."""
        mirror = cfg.mirror
        _set_combo_by_data(self.combo_difficulty, mirror.difficulty)
        self.spin_run_count.setValue(max(1, min(99, int(mirror.run_count))))
        self.chk_infinite_runs.setChecked(bool(mirror.infinite_runs))
        _set_combo_by_data(self.combo_weekly_bonus, mirror.weekly_bonus_mode)
        self.chk_floor_3_exit.setChecked(bool(mirror.floor_3_exit))
        self.chk_save_without_claiming.setChecked(bool(mirror.save_without_claiming))
        self.chk_claim_after_run.setChecked(bool(mirror.claim_rewards_after_run))
        _set_combo_by_data(self.combo_combat_auto, mirror.combat_auto_mode)
        _set_combo_by_data(self.combo_clash_guard, mirror.clash_guard)
        _set_combo_by_data(self.combo_ego_policy, mirror.ego_policy)

        self._base_encounter_weights = dict(mirror.encounter_weights)
        self.encounter_weights_editor.set_items(self._format_encounter_weight_items(self._base_encounter_weights))
        self._encounter_weights_dirty = False
        self._updating_path_preset = True
        try:
            _set_combo_by_data(self.combo_path_preset, self._detect_path_preset(self._base_encounter_weights))
        finally:
            self._updating_path_preset = False

        self._rebuild_team_editor_list(mirror.teams)

        self.chk_use_starlight_buffs.setChecked(bool(mirror.use_starlight_buffs))
        self._populate_start_buffs(mirror.start_buff_priority)
        self.chk_avoid_white_gossypium.setChecked(bool(mirror.avoid_white_gossypium))
        self.spin_theme_threshold.setValue(float(mirror.theme_preferred_threshold))
        _set_combo_by_data(self.combo_floor5_event_mode, mirror.floor5_event_pack_mode)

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
        self.chk_skill_replacement.setChecked(bool(shop.skill_replacement))
        self.chk_do_not_sell.setChecked(bool(shop.do_not_sell))

        self.chk_auto_claim_achievements.setChecked(bool(mirror.auto_claim_achievements))

    def apply_to_config(self, cfg: AppConfig) -> None:
        """Write Mirror Dungeon widget state back into AppConfig."""
        mirror = cfg.mirror
        mirror.difficulty = str(self.combo_difficulty.currentData() or "normal")
        mirror.run_count = self.spin_run_count.value()
        mirror.infinite_runs = self.chk_infinite_runs.isChecked()
        mirror.weekly_bonus_mode = str(self.combo_weekly_bonus.currentData() or "auto")
        mirror.floor_3_exit = self.chk_floor_3_exit.isChecked()
        mirror.save_without_claiming = self.chk_save_without_claiming.isChecked()
        mirror.claim_rewards_after_run = self.chk_claim_after_run.isChecked()
        mirror.combat_auto_mode = str(self.combo_combat_auto.currentData() or "win_rate")
        mirror.clash_guard = str(self.combo_clash_guard.currentData() or "off")
        mirror.ego_policy = str(self.combo_ego_policy.currentData() or "off")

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

        ordered_teams: list[TeamProfile] = []
        for key, _label, checked in self.team_list_editor.get_items():
            team = self._team_by_key.get(key)
            if team is not None:
                ordered_teams.append(
                    replace(team, enabled=checked, sinner_order=list(team.sinner_order))
                )
        if ordered_teams:
            mirror.teams = ordered_teams

        mirror.use_starlight_buffs = self.chk_use_starlight_buffs.isChecked()
        mirror.start_buff_priority = self.start_buff_editor.checked_keys()
        mirror.avoid_white_gossypium = self.chk_avoid_white_gossypium.isChecked()
        mirror.theme_preferred_threshold = self.spin_theme_threshold.value()
        mirror.floor5_event_pack_mode = str(self.combo_floor5_event_mode.currentData() or "neutral")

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
        shop.skill_replacement = self.chk_skill_replacement.isChecked()
        shop.do_not_sell = self.chk_do_not_sell.isChecked()

        mirror.auto_claim_achievements = self.chk_auto_claim_achievements.isChecked()

    def update_formations(self, formations: list[dict[str, Any]]) -> None:
        """Merge formations fetched from `/roster` into the Team Rotation Queue."""
        if not isinstance(formations, list):
            return
        existing_by_id: dict[int, TeamProfile] = {
            t.formation_id: t for t in self._team_by_key.values()
        }
        merged: list[TeamProfile] = []
        seen_ids: set[int] = set()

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

            name = str(raw.get("name", raw.get("teamName", f"Team #{fid}")) or f"Team #{fid}").strip()
            existing = existing_by_id.get(fid)
            if existing is not None:
                merged.append(replace(existing, name=name, sinner_order=list(existing.sinner_order)))
            else:
                merged.append(TeamProfile(formation_id=fid, name=name))

        for fid, existing in existing_by_id.items():
            if fid not in seen_ids:
                merged.append(replace(existing, sinner_order=list(existing.sinner_order)))

        if merged:
            self._rebuild_team_editor_list(merged)

    def update_achievement_status(self, info: dict[str, Any]) -> None:
        """Refresh Mirror Dungeon Achievement Level, progress, and red-dot labels."""
        if not isinstance(info, dict):
            return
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

        red_dot = info.get("redDot", info.get("hasRedDot", info.get("claimable")))
        claimable_count = info.get("claimableCount", info.get("unclaimedCount"))
        if claimable_count is not None:
            self.ach_red_dot_label.setText(f"{claimable_count} Claimable" if claimable_count else "Clear")
        elif isinstance(red_dot, bool):
            self.ach_red_dot_label.setText("Claimable (Red-Dot Active)" if red_dot else "Clear")
        elif red_dot is not None:
            self.ach_red_dot_label.setText(str(red_dot))
        else:
            self.ach_red_dot_label.setText("--")

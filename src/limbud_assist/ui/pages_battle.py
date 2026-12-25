"""Battle tab page covering Auto Battle, Battle Log & Tuning, Runtime Features, and Diagnostics."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.battle_log.registry import (
    DAMAGE_FACTOR_MAX,
    DAMAGE_FACTOR_MIN,
    TRANSFORM_REGISTRY,
)
from limbud_assist.battle_log.transforms import CANONICAL_INVARIANTS
from limbud_assist.battle_log.validator import ValidationConfig
from limbud_assist.bridge.native_bridge import (
    BattleLogConfigPushResult,
    BattleLogDiagnosticsResult,
)
from limbud_assist.config import (
    DAMAGE_FACTOR_WARN_HIGH,
    DAMAGE_FACTOR_WARN_LOW,
    AppConfig,
    BattleLogConfig,
)
from limbud_assist.ui.feature_metadata import (
    INVARIANT_LABELS,
    feature_help_text,
    friendly_feature_name,
)
from limbud_assist.ui.preview import preview_battle_log_config
from limbud_assist.ui.theme import (
    apply_focus_policy_accessible,
    make_section_card_with_eyebrow,
)
from limbud_assist.ui.widgets import (
    BattleLogFlowWidget,
    CollapsibleSection,
    HelpBadge,
    MarkedNoWheelSlider,
    NoWheelComboBox,
    SubTabBar,
    _FlowLayout,
    make_feature_label_row,
    wrap_with_help,
)

_SLIDER_MIN_PCT = round(DAMAGE_FACTOR_MIN * 100)
_SLIDER_MAX_PCT = round(DAMAGE_FACTOR_MAX * 100)
_SLIDER_WARN_LOW_PCT = round(DAMAGE_FACTOR_WARN_LOW * 100)
_SLIDER_WARN_HIGH_PCT = round(DAMAGE_FACTOR_WARN_HIGH * 100)

_INVARIANT_LABELS = INVARIANT_LABELS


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


def _set_feedback_toast(label: QLabel, text: str, tone: str) -> None:
    label.setText(text)
    _set_dynamic_prop(label, "tone", tone)


def _safe_count(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        return default
    return val


def _set_combo_by_data(combo: NoWheelComboBox, value: str) -> None:
    idx = combo.findData(value)
    if idx >= 0:
        combo.setCurrentIndex(idx)
        return
    idx_text = combo.findText(value)
    if idx_text >= 0:
        combo.setCurrentIndex(idx_text)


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


class BattleTabPage(QWidget):
    """Battle tab with 4 sub-tabs: Auto Battle, Battle Log & Tuning, Runtime Features, Diagnostics."""

    push_battle_log_config_requested = Signal()
    refresh_battle_log_diagnostics_requested = Signal()
    push_runtime_features_requested = Signal()
    refresh_runtime_status_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._loading_config = False
        self._vcfg = ValidationConfig()
        self._diag_records: list[dict[str, Any]] = []
        self.feature_help_badges: dict[str, HelpBadge] = {}
        self.runtime_feature_rows: dict[str, QWidget] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.sub_tabs = SubTabBar(
            ["Auto Battle", "Battle Log & Tuning", "Runtime Features", "Diagnostics"],
            self,
        )
        self.sub_tab_bar = self.sub_tabs
        root.addWidget(self.sub_tabs)

        self.sub_stack = QStackedWidget(self)
        self.stack = self.sub_stack
        root.addWidget(self.sub_stack, 1)

        self.sub_pages: list[QWidget] = [
            self._build_auto_battle_page(),
            self._build_battle_log_page(),
            self._build_runtime_features_page(),
            self._build_diagnostics_page(),
        ]
        for page in self.sub_pages:
            self.sub_stack.addWidget(_wrap_scroll(page, self.sub_stack))

        self.sub_tabs.tab_changed.connect(self.set_sub_tab)

        self._update_strategy_controls()
        self._update_damage_factor_warn(self.slider_damage_factor.value())
        self._update_defense_hp_warn(self.spin_defense_hp_delta.value())
        self._update_defense_mp_warn(self.spin_defense_mp_delta.value())
        self._update_preview()

    def set_sub_tab(self, index: int) -> None:
        """Switch active Battle sub-tab page and sync SubTabBar checked state."""
        if not (0 <= index < self.sub_stack.count()):
            return
        self.sub_stack.setCurrentIndex(index)
        if self.sub_tabs.current_index() != index and 0 <= index < len(self.sub_tabs.buttons):
            self.sub_tabs.buttons[index].setChecked(True)

    # ------------------------------------------------------------------
    # Subtab 0: Auto Battle
    # ------------------------------------------------------------------
    def _build_auto_battle_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        cfg_card, cfg_body = make_section_card_with_eyebrow(
            "AUTO BATTLE CONFIGURATION", eyebrow="COMBAT AUTOMATION", parent=page
        )
        form = _make_form_layout()

        self.combo_battle_strategy = _make_combo(cfg_card)
        self.combo_battle_strategy.addItem("Smart Battle (Clash Guard & E.G.O)", "smart")
        self.combo_battle_strategy.addItem("Static Clash Selection", "static")
        self.combo_battle_strategy.currentIndexChanged.connect(self._update_strategy_controls)
        apply_focus_policy_accessible(self.combo_battle_strategy)

        self.combo_combat_auto = _make_combo(cfg_card)
        self.combo_combat_auto.addItem("Win Rate", "win_rate")
        self.combo_combat_auto.addItem("Damage", "damage")
        apply_focus_policy_accessible(self.combo_combat_auto)

        self.combo_watch_mode = _make_combo(cfg_card)
        self.combo_watch_mode.addItem("Continuous Watch (Standby)", "continuous")
        self.combo_watch_mode.addItem("Single Battle", "single")
        apply_focus_policy_accessible(self.combo_watch_mode)

        self.chk_apply_time_scale = QCheckBox(
            "Apply Configured Time Scale in Battle", cfg_card
        )
        self.chk_auto_confirm_result = QCheckBox(
            "Auto-Confirm Battle Result Screen", cfg_card
        )
        for chk in (self.chk_apply_time_scale, self.chk_auto_confirm_result):
            chk.setChecked(True)
            apply_focus_policy_accessible(chk)

        form.addRow("Battle Strategy:", self.combo_battle_strategy)
        form.addRow("Combat Auto Mode:", self.combo_combat_auto)
        form.addRow("Watch Mode:", self.combo_watch_mode)
        form.addRow(self.chk_apply_time_scale)
        form.addRow(self.chk_auto_confirm_result)
        cfg_body.addLayout(form)
        layout.addWidget(cfg_card)

        policy_card, policy_body = make_section_card_with_eyebrow(
            "SMART BATTLE & EVENT POLICIES", eyebrow="COMBAT POLICIES", parent=page
        )
        p_form = _make_form_layout()

        self.combo_clash_guard = _make_combo(policy_card)
        self.combo_clash_guard.addItem("Off", "off")
        self.combo_clash_guard.addItem("Defend Hopeless Clashes", "defend_hopeless")
        self.combo_clash_guard.addItem("Pause on Fatal Clash", "pause_on_fatal")
        apply_focus_policy_accessible(self.combo_clash_guard)

        self.combo_ego_policy = _make_combo(policy_card)
        self.combo_ego_policy.addItem("Off", "off")
        self.combo_ego_policy.addItem("Boss Turn-1", "boss_turn1")
        self.combo_ego_policy.addItem("Clash Rescue", "clash_rescue")
        self.combo_ego_policy.addItem("Both (Boss & Rescue)", "both")
        apply_focus_policy_accessible(self.combo_ego_policy)

        self.chk_round1_solo_def = QCheckBox("Round-1 Defense (Solo Only)", policy_card)
        self.chk_round1_solo_def.setToolTip(
            "Uses defensive skill on Turn 1 strictly when only 1 ally is deployed (solo runs)."
        )
        apply_focus_policy_accessible(self.chk_round1_solo_def)

        self.chk_handle_abno_events = QCheckBox(
            "Handle In-Battle Abnormality Choices", policy_card
        )
        self.chk_handle_abno_events.setChecked(True)
        apply_focus_policy_accessible(self.chk_handle_abno_events)

        self.chk_avoid_white_gossypium = QCheckBox(
            "Avoid White Gossypium in Events", policy_card
        )
        self.chk_avoid_white_gossypium.setChecked(True)
        apply_focus_policy_accessible(self.chk_avoid_white_gossypium)

        p_form.addRow("Clash Guard:", self.combo_clash_guard)
        p_form.addRow("E.G.O Policy:", self.combo_ego_policy)
        p_form.addRow(self.chk_round1_solo_def)
        p_form.addRow(self.chk_handle_abno_events)
        p_form.addRow(self.chk_avoid_white_gossypium)
        policy_body.addLayout(p_form)

        hint_lbl = QLabel(
            "Start Auto Battle from the bottom-right button (or --mode battle). "
            "In Continuous Watch mode, navigate to any stage manually and combat will automate automatically.",
            policy_card,
        )
        hint_lbl.setObjectName("MutedHint")
        hint_lbl.setWordWrap(True)
        policy_body.addWidget(hint_lbl)

        layout.addWidget(policy_card)
        layout.addStretch(1)
        return page

    def _update_strategy_controls(self) -> None:
        is_smart = str(self.combo_battle_strategy.currentData() or "smart") == "smart"
        self.combo_clash_guard.setEnabled(is_smart)
        self.combo_ego_policy.setEnabled(is_smart)
        self.chk_round1_solo_def.setEnabled(is_smart)

    # ------------------------------------------------------------------
    # Subtab 1: Battle Log & Tuning
    # ------------------------------------------------------------------
    def _build_battle_log_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)
        layout.addWidget(self._build_battle_log_card(page))
        layout.addStretch(1)
        return page

    def _build_battle_log_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Battle Log", eyebrow="LOG LAYER", parent=parent
        )

        top_container = QWidget(card)
        top_row = _FlowLayout(top_container, spacing=6)
        top_row.setContentsMargins(0, 2, 0, 2)

        self.battle_log_mode_badge = QLabel("MODE: MONITOR-ONLY", top_container)
        self.battle_log_mode_badge.setObjectName("HeaderStatusBadge")
        self.battle_log_mode_badge.setProperty("status", "idle")
        top_row.addWidget(self.battle_log_mode_badge)

        self.push_battle_log_config_btn = QPushButton("Apply to Bridge", top_container)
        self.push_battle_log_config_btn.setObjectName("ActionSecondary")
        self.push_battle_log_config_btn.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        apply_focus_policy_accessible(self.push_battle_log_config_btn)
        self.push_battle_log_config_btn.clicked.connect(self.push_battle_log_config_requested.emit)
        top_row.addWidget(self.push_battle_log_config_btn)
        body.addWidget(top_container)

        self.battle_log_flow = BattleLogFlowWidget(card)
        self.battle_log_flow.setMinimumWidth(0)
        self.battle_log_flow.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum
        )
        self.battle_log_flow.setMinimumHeight(self.battle_log_flow.sizeHint().height())
        self.battle_log_flow.summary_label.setWordWrap(True)
        self.battle_log_flow.summary_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum
        )
        self.battle_log_flow.summary_label.setMinimumWidth(0)
        body.addWidget(self.battle_log_flow)

        hint_lbl = QLabel(
            "Default is monitor-only (zero memory mutation). Enabling sanitization is an explicit user action.",
            card,
        )
        hint_lbl.setObjectName("MutedHint")
        hint_lbl.setWordWrap(True)
        body.addWidget(hint_lbl)

        form = _make_form_layout()

        self.chk_sanitize_enabled = QCheckBox(
            "Enable Battle Log Sanitization", card
        )
        self.chk_sanitize_enabled.setToolTip(
            "Explicit opt-in: enables configured battle-log transforms on upload."
        )
        self.chk_sanitize_enabled.setChecked(False)
        apply_focus_policy_accessible(self.chk_sanitize_enabled)
        self.chk_sanitize_enabled.toggled.connect(self._on_sanitize_toggled)
        form.addRow(self.chk_sanitize_enabled)

        factor_col = QVBoxLayout()
        factor_col.setContentsMargins(0, 0, 0, 0)
        factor_col.setSpacing(2)

        factor_row = QHBoxLayout()
        factor_row.setContentsMargins(0, 0, 0, 0)
        factor_row.setSpacing(8)
        self.slider_damage_factor = MarkedNoWheelSlider(
            Qt.Orientation.Horizontal,
            card,
            warn_markers=(_SLIDER_WARN_LOW_PCT, _SLIDER_WARN_HIGH_PCT),
        )
        self.slider_damage_factor.setRange(_SLIDER_MIN_PCT, _SLIDER_MAX_PCT)
        self.slider_damage_factor.setSingleStep(1)
        self.slider_damage_factor.setPageStep(5)
        self.slider_damage_factor.setValue(150)
        apply_focus_policy_accessible(self.slider_damage_factor)
        self.damage_factor_value_label = QLabel("1.50x", card)
        self.damage_factor_value_label.setObjectName("MonoStat")
        self.damage_factor_value_label.setMinimumWidth(44)
        self.slider_damage_factor.valueChanged.connect(self._on_damage_factor_changed)
        factor_row.addWidget(self.slider_damage_factor, 1)
        factor_row.addWidget(self.damage_factor_value_label)
        factor_col.addLayout(factor_row)

        self.damage_factor_warn_label = QLabel("", card)
        self.damage_factor_warn_label.setObjectName("WarnHint")
        self.damage_factor_warn_label.setWordWrap(True)
        self.damage_factor_warn_label.setVisible(False)
        factor_col.addWidget(self.damage_factor_warn_label)
        form.addRow("Damage Boost (0.50x–4.00x):", factor_col)

        default_transforms = set(BattleLogConfig().enabled_transforms)
        self.transform_checkboxes: dict[str, QCheckBox] = {}
        transforms_col = QVBoxLayout()
        transforms_col.setContentsMargins(0, 0, 0, 0)
        transforms_col.setSpacing(4)
        for name, spec in TRANSFORM_REGISTRY.items():
            friendly = friendly_feature_name(name)
            help_text = feature_help_text(name) or spec.description
            chk = QCheckBox(friendly, card)
            chk.setToolTip(help_text)
            chk.setChecked(name in default_transforms)
            apply_focus_policy_accessible(chk)
            chk.toggled.connect(self._on_battle_log_control_changed)
            self.transform_checkboxes[name] = chk

            wrapped = wrap_with_help(chk, help_text, card)
            badge = wrapped.findChild(HelpBadge)
            if badge is not None:
                self.feature_help_badges[name] = badge
            transforms_col.addWidget(wrapped)
        form.addRow("Enabled Features:", transforms_col)
        body.addLayout(form)

        self.advanced_battle_log_section = CollapsibleSection(
            "Advanced Tuning", card, expanded=False
        )
        adv_parent = self.advanced_battle_log_section.content_widget
        adv_form = _make_form_layout()

        hp_col = QVBoxLayout()
        hp_col.setContentsMargins(0, 0, 0, 0)
        hp_col.setSpacing(2)
        self.spin_defense_hp_delta = QSpinBox(adv_parent)
        self.spin_defense_hp_delta.setRange(
            -self._vcfg.max_single_hit_damage, self._vcfg.max_single_hit_damage
        )
        self.spin_defense_hp_delta.setValue(0)
        self.spin_defense_hp_delta.valueChanged.connect(self._on_defense_hp_changed)
        self.defense_hp_warn_label = QLabel("", adv_parent)
        self.defense_hp_warn_label.setObjectName("WarnHint")
        self.defense_hp_warn_label.setWordWrap(True)
        self.defense_hp_warn_label.setVisible(False)
        hp_col.addWidget(self.spin_defense_hp_delta)
        hp_col.addWidget(self.defense_hp_warn_label)
        adv_form.addRow("Defense HP Delta:", hp_col)

        mp_col = QVBoxLayout()
        mp_col.setContentsMargins(0, 0, 0, 0)
        mp_col.setSpacing(2)
        self.spin_defense_mp_delta = QSpinBox(adv_parent)
        self.spin_defense_mp_delta.setRange(
            -self._vcfg.max_mp_delta_per_round, self._vcfg.max_mp_delta_per_round
        )
        self.spin_defense_mp_delta.setValue(0)
        self.spin_defense_mp_delta.valueChanged.connect(self._on_defense_mp_changed)
        self.defense_mp_warn_label = QLabel("", adv_parent)
        self.defense_mp_warn_label.setObjectName("WarnHint")
        self.defense_mp_warn_label.setWordWrap(True)
        self.defense_mp_warn_label.setVisible(False)
        mp_col.addWidget(self.spin_defense_mp_delta)
        mp_col.addWidget(self.defense_mp_warn_label)
        adv_form.addRow("Defense MP Delta:", mp_col)

        self.spin_sanitize_max_timescale = QDoubleSpinBox(adv_parent)
        self.spin_sanitize_max_timescale.setRange(0.0, 100.0)
        self.spin_sanitize_max_timescale.setDecimals(1)
        self.spin_sanitize_max_timescale.setSingleStep(0.5)
        self.spin_sanitize_max_timescale.setValue(2.0)
        self.spin_sanitize_max_timescale.valueChanged.connect(self._on_battle_log_control_changed)
        adv_form.addRow("Sanitize Max Time Scale:", self.spin_sanitize_max_timescale)

        self.advanced_battle_log_section.content_layout.addLayout(adv_form)
        body.addWidget(self.advanced_battle_log_section)

        self.preview_panel = QFrame(card)
        self.preview_panel.setObjectName("PreviewPanel")
        preview_layout = QVBoxLayout(self.preview_panel)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(4)

        preview_header = QHBoxLayout()
        preview_header.setContentsMargins(0, 0, 0, 0)
        preview_header.setSpacing(6)
        preview_title = QLabel("Offline Dry-Run Preview", self.preview_panel)
        preview_title.setObjectName("FeatureRowTitle")
        preview_header.addWidget(preview_title)

        self.preview_status_badge = QLabel("PREVIEW: PASS", self.preview_panel)
        self.preview_status_badge.setObjectName("HeaderStatusBadge")
        self.preview_status_badge.setProperty("status", "ok")
        preview_header.addWidget(self.preview_status_badge)
        preview_header.addStretch(1)
        preview_layout.addLayout(preview_header)

        self.preview_summary_label = QLabel("", self.preview_panel)
        self.preview_summary_label.setObjectName("PreviewSummary")
        self.preview_summary_label.setWordWrap(True)
        preview_layout.addWidget(self.preview_summary_label)
        body.addWidget(self.preview_panel)

        self.battle_log_push_status_label = QLabel(
            "Ready — default monitor-only configuration", card
        )
        self.battle_log_push_status_label.setObjectName("FeedbackToast")
        self.battle_log_push_status_label.setProperty("tone", "idle")
        self.battle_log_push_status_label.setWordWrap(True)
        body.addWidget(self.battle_log_push_status_label)
        return card

    # ------------------------------------------------------------------
    # Subtab 2: Runtime Features
    # ------------------------------------------------------------------
    def _build_runtime_features_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)
        layout.addWidget(self._build_runtime_features_card(page))
        layout.addStretch(1)
        return page

    def _make_runtime_feature_block(
        self,
        parent: QWidget,
        key: str,
        tag_text: str,
    ) -> tuple[QFrame, QVBoxLayout]:
        block = QFrame(parent)
        block.setObjectName("PreviewPanel")
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(6, 6, 6, 6)
        block_layout.setSpacing(6)

        header_container = QWidget(block)
        header = _FlowLayout(header_container, spacing=8)
        header.setContentsMargins(0, 0, 0, 0)

        label_row = make_feature_label_row(
            friendly_feature_name(key), feature_help_text(key), header_container
        )
        badge = label_row.findChild(HelpBadge)
        if badge is not None:
            self.feature_help_badges[key] = badge

        tag_lbl = QLabel(tag_text, header_container)
        tag_lbl.setObjectName("MutedHint")

        header.addWidget(label_row)
        header.addWidget(tag_lbl)
        block_layout.addWidget(header_container)

        self.runtime_feature_rows[key] = block
        return block, block_layout

    def _build_runtime_features_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Runtime Features", eyebrow="RUNTIME", parent=parent
        )
        hint = QLabel(
            "Bridge-enforced runtime actions remain off by default and require explicit runtime flags.",
            card,
        )
        hint.setObjectName("MutedHint")
        hint.setWordWrap(True)
        body.addWidget(hint)

        # 1. Battle Speed (battle_skip)
        skip_block, skip_body = self._make_runtime_feature_block(
            card, "battle_skip", "Flag-gated · max 2.0x"
        )
        skip_form = _make_form_layout()
        self.chk_battle_skip_enabled = QCheckBox("Enable Battle Speed", skip_block)
        apply_focus_policy_accessible(self.chk_battle_skip_enabled)
        self.spin_battle_skip_scale = QDoubleSpinBox(skip_block)
        self.spin_battle_skip_scale.setRange(1.0, 2.0)
        self.spin_battle_skip_scale.setDecimals(2)
        self.spin_battle_skip_scale.setSingleStep(0.10)
        self.spin_battle_skip_scale.setSuffix("x")
        self.spin_battle_skip_scale.setValue(1.50)
        apply_focus_policy_accessible(self.spin_battle_skip_scale)
        skip_form.addRow(self.chk_battle_skip_enabled)
        skip_form.addRow("Time Scale (1.00–2.00x):", self.spin_battle_skip_scale)
        skip_body.addLayout(skip_form)
        body.addWidget(skip_block)

        # 2. One-Shot Enemies (instant_kill)
        ik_block, ik_body = self._make_runtime_feature_block(
            card, "instant_kill", "Flag-gated · enemies only"
        )
        ik_form = _make_form_layout()
        self.chk_instant_kill_enabled = QCheckBox("Enable One-Shot Enemies", ik_block)
        self.chk_instant_kill_enemies_only = QCheckBox("Enemies Only", ik_block)
        self.chk_instant_kill_enemies_only.setChecked(True)
        self.chk_instant_kill_respect_immortal = QCheckBox(
            "Respect Immortal Targets", ik_block
        )
        self.chk_instant_kill_respect_immortal.setChecked(True)
        for chk in (
            self.chk_instant_kill_enabled,
            self.chk_instant_kill_enemies_only,
            self.chk_instant_kill_respect_immortal,
        ):
            apply_focus_policy_accessible(chk)
            ik_form.addRow(chk)
        ik_body.addLayout(ik_form)
        body.addWidget(ik_block)

        # 3. Clash Dominance (clash_dominance)
        clash_block, clash_body = self._make_runtime_feature_block(
            card, "clash_dominance", "Flag-gated · dynamic margin"
        )
        clash_form = _make_form_layout()
        self.chk_clash_dominance_enabled = QCheckBox(
            "Enable Clash Dominance", clash_block
        )
        apply_focus_policy_accessible(self.chk_clash_dominance_enabled)
        self.spin_clash_dominance_margin = QSpinBox(clash_block)
        self.spin_clash_dominance_margin.setRange(1, 20)
        self.spin_clash_dominance_margin.setValue(3)
        apply_focus_policy_accessible(self.spin_clash_dominance_margin)
        self.spin_clash_dominance_max_power = QSpinBox(clash_block)
        self.spin_clash_dominance_max_power.setRange(1, 99)
        self.spin_clash_dominance_max_power.setValue(99)
        apply_focus_policy_accessible(self.spin_clash_dominance_max_power)
        clash_form.addRow(self.chk_clash_dominance_enabled)
        clash_form.addRow("Minimum Margin (1–20):", self.spin_clash_dominance_margin)
        clash_form.addRow("Max Power Cap (1–99):", self.spin_clash_dominance_max_power)
        clash_body.addLayout(clash_form)
        body.addWidget(clash_block)

        action_container = QWidget(card)
        action_row = _FlowLayout(action_container, spacing=6)
        action_row.setContentsMargins(0, 4, 0, 0)

        self.push_runtime_features_btn = QPushButton("Apply Runtime Features", action_container)
        self.push_runtime_features_btn.setObjectName("ActionPrimary")
        self.push_runtime_features_btn.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        apply_focus_policy_accessible(self.push_runtime_features_btn)
        self.push_runtime_features_btn.clicked.connect(self.push_runtime_features_requested.emit)

        self.refresh_runtime_status_btn = QPushButton("Refresh Guard Status", action_container)
        self.refresh_runtime_status_btn.setObjectName("ActionSecondary")
        self.refresh_runtime_status_btn.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        apply_focus_policy_accessible(self.refresh_runtime_status_btn)
        self.refresh_runtime_status_btn.clicked.connect(self.refresh_runtime_status_requested.emit)

        action_row.addWidget(self.push_runtime_features_btn)
        action_row.addWidget(self.refresh_runtime_status_btn)
        body.addWidget(action_container)

        self.runtime_features_status_label = QLabel(
            "Ready — all runtime features disabled by default", card
        )
        self.runtime_features_status_label.setObjectName("FeedbackToast")
        self.runtime_features_status_label.setProperty("tone", "idle")
        self.runtime_features_status_label.setWordWrap(True)
        body.addWidget(self.runtime_features_status_label)
        return card

    # ------------------------------------------------------------------
    # Subtab 3: Diagnostics
    # ------------------------------------------------------------------
    def _build_diagnostics_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)
        layout.addWidget(self._build_battle_log_diagnostics_card(page))
        layout.addWidget(self._build_runtime_guard_card(page))
        layout.addStretch(1)
        return page

    def _build_battle_log_diagnostics_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "Battle Log Diagnostics", eyebrow="DIAGNOSTICS", parent=parent
        )

        summary_container = QWidget(card)
        summary_row = _FlowLayout(summary_container, spacing=6)
        summary_row.setContentsMargins(0, 2, 0, 2)

        self.diag_status_badge = QLabel("Diagnostics: No Data", summary_container)
        self.diag_status_badge.setObjectName("HeaderStatusBadge")
        self.diag_status_badge.setProperty("status", "idle")
        summary_row.addWidget(self.diag_status_badge)

        self.refresh_diagnostics_btn = QPushButton("Refresh Diagnostics", summary_container)
        self.refresh_diagnostics_btn.setObjectName("ActionSecondary")
        self.refresh_diagnostics_btn.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
        )
        apply_focus_policy_accessible(self.refresh_diagnostics_btn)
        self.refresh_diagnostics_btn.clicked.connect(
            self.refresh_battle_log_diagnostics_requested.emit
        )
        summary_row.addWidget(self.refresh_diagnostics_btn)
        body.addWidget(summary_container)

        self.diag_counts_label = QLabel(
            "Observed: 0 | PASS: 0 | WARN: 0 | FAIL: 0 | Fail-Closed: 0", card
        )
        self.diag_counts_label.setObjectName("MonoStat")
        self.diag_counts_label.setWordWrap(True)
        body.addWidget(self.diag_counts_label)

        battle_row = QHBoxLayout()
        battle_row.setContentsMargins(0, 0, 0, 0)
        battle_row.setSpacing(6)
        battle_lbl = QLabel("Battle Record:", card)
        battle_lbl.setObjectName("MutedHint")
        self.combo_diag_battle = _make_combo(card)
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

        self.diag_invariants_section = CollapsibleSection(
            "Invariant Breakdown", card, expanded=False
        )
        inv_parent = self.diag_invariants_section.content_widget
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        self.diag_invariant_rows: dict[str, tuple[QLabel, QLabel]] = {}
        for idx, inv_name in enumerate(CANONICAL_INVARIANTS, start=1):
            num_lbl = QLabel(f"#{idx}", inv_parent)
            num_lbl.setObjectName("MutedHint")
            display_name = _INVARIANT_LABELS.get(inv_name, inv_name.replace("_", " ").title())
            name_lbl = QLabel(display_name, inv_parent)
            name_lbl.setObjectName("MonoStat")
            status_badge = QLabel("--", inv_parent)
            status_badge.setObjectName("HeaderStatusBadge")
            status_badge.setProperty("status", "idle")
            status_badge.setMinimumWidth(56)
            status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            detail_lbl = QLabel("", inv_parent)
            detail_lbl.setObjectName("MutedHint")
            detail_lbl.setWordWrap(True)
            row_idx = idx - 1
            grid.addWidget(num_lbl, row_idx, 0)
            grid.addWidget(name_lbl, row_idx, 1)
            grid.addWidget(status_badge, row_idx, 2)
            grid.addWidget(detail_lbl, row_idx, 3)
            self.diag_invariant_rows[inv_name] = (status_badge, detail_lbl)
        grid.setColumnStretch(3, 1)
        self.diag_invariants_section.content_layout.addLayout(grid)
        body.addWidget(self.diag_invariants_section)
        return card

    def _build_runtime_guard_card(self, parent: QWidget) -> QFrame:
        card, body = make_section_card_with_eyebrow(
            "RUNTIME GUARD STATUS", eyebrow="RUNTIME", parent=parent
        )
        self.diag_runtime_summary_label = QLabel(
            "Battle Speed: unknown | One-Shot Enemies: unknown | Clash Dominance: unknown "
            "(click Refresh Guard Status on Runtime Features to query)",
            card,
        )
        self.diag_runtime_summary_label.setObjectName("MonoStat")
        self.diag_runtime_summary_label.setWordWrap(True)
        body.addWidget(self.diag_runtime_summary_label)
        return card

    # ------------------------------------------------------------------
    # Battle Log preview, warnings, and diagnostics handlers
    # ------------------------------------------------------------------
    def _update_damage_factor_warn(self, value: int) -> None:
        factor = value / 100.0
        if factor < DAMAGE_FACTOR_WARN_LOW:
            self.damage_factor_warn_label.setText(
                f"WARN: below {DAMAGE_FACTOR_WARN_LOW:.2f}x recommended threshold"
            )
            self.damage_factor_warn_label.setVisible(True)
        elif factor > DAMAGE_FACTOR_WARN_HIGH:
            self.damage_factor_warn_label.setText(
                f"WARN: above {DAMAGE_FACTOR_WARN_HIGH:.2f}x recommended threshold"
            )
            self.damage_factor_warn_label.setVisible(True)
        else:
            self.damage_factor_warn_label.setText("")
            self.damage_factor_warn_label.setVisible(False)

    def _update_defense_hp_warn(self, value: int) -> None:
        if abs(value) > self._vcfg.warn_single_hit_damage:
            self.defense_hp_warn_label.setText(
                f"WARN: |delta| exceeds {self._vcfg.warn_single_hit_damage} "
                f"(hard cap ±{self._vcfg.max_single_hit_damage})"
            )
            self.defense_hp_warn_label.setVisible(True)
        else:
            self.defense_hp_warn_label.setText("")
            self.defense_hp_warn_label.setVisible(False)

    def _update_defense_mp_warn(self, value: int) -> None:
        if abs(value) > self._vcfg.warn_mp_delta_per_round:
            self.defense_mp_warn_label.setText(
                f"WARN: |delta| exceeds {self._vcfg.warn_mp_delta_per_round} "
                f"(hard cap ±{self._vcfg.max_mp_delta_per_round})"
            )
            self.defense_mp_warn_label.setVisible(True)
        else:
            self.defense_mp_warn_label.setText("")
            self.defense_mp_warn_label.setVisible(False)

    def _on_sanitize_toggled(self, checked: bool) -> None:
        if checked:
            _set_badge(self.battle_log_mode_badge, "MODE: SANITIZE ENABLED", "warn")
        else:
            _set_badge(self.battle_log_mode_badge, "MODE: MONITOR-ONLY", "idle")
        if not self._loading_config:
            self._update_preview()

    def _on_damage_factor_changed(self, value: int) -> None:
        self.damage_factor_value_label.setText(f"{value / 100.0:.2f}x")
        self._update_damage_factor_warn(value)
        if not self._loading_config:
            self._update_preview()

    def _on_defense_hp_changed(self, value: int) -> None:
        self._update_defense_hp_warn(value)
        if not self._loading_config:
            self._update_preview()

    def _on_defense_mp_changed(self, value: int) -> None:
        self._update_defense_mp_warn(value)
        if not self._loading_config:
            self._update_preview()

    def _on_battle_log_control_changed(self, *_args: Any) -> None:
        if not self._loading_config:
            self._update_preview()

    def _current_battle_log_config(self) -> BattleLogConfig:
        return BattleLogConfig(
            sanitize_enabled=bool(self.chk_sanitize_enabled.isChecked()),
            enabled_transforms=[
                name for name, chk in self.transform_checkboxes.items() if chk.isChecked()
            ],
            damage_factor=round(self.slider_damage_factor.value() / 100.0, 2),
            defense_hp_delta=int(self.spin_defense_hp_delta.value()),
            defense_mp_delta=int(self.spin_defense_mp_delta.value()),
            sanitize_max_timescale=float(self.spin_sanitize_max_timescale.value()),
        )

    def _update_preview(self) -> None:
        try:
            cfg = self._current_battle_log_config()
            outcome = preview_battle_log_config(cfg)
        except Exception as exc:
            _set_badge(self.preview_status_badge, "PREVIEW: FAIL", "error")
            self.preview_summary_label.setText(f"Dry-run FAIL — {exc}")
            self.battle_log_flow.set_state(
                "error", f"Preview failed — {exc}", sanitize_active=False, fail_closed=True
            )
            return

        badge_map = {
            "PASS": ("PREVIEW: PASS", "ok", "ok"),
            "WARN": ("PREVIEW: WARN", "warn", "warn"),
            "FAIL": ("PREVIEW: FAIL", "error", "error"),
        }
        badge_text, badge_status, flow_status = badge_map[outcome.status]
        _set_badge(self.preview_status_badge, badge_text, badge_status)
        self.preview_summary_label.setText(outcome.summary)

        sanitize_active = bool(cfg.sanitize_enabled and outcome.applied_transforms)
        self.battle_log_flow.set_state(
            flow_status,
            outcome.summary,
            sanitize_active=sanitize_active,
            fail_closed=True,
        )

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
            [friendly_feature_name(item) for item in applied_raw if isinstance(item, str) and item.strip()]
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

    def update_runtime_features_status(self, summary_text: str, tone: str = "idle") -> None:
        """Update the Runtime Features feedback toast."""
        _set_feedback_toast(self.runtime_features_status_label, summary_text, tone)

    def update_runtime_guard_summary(self, summary_text: str) -> None:
        """Update the Runtime Guard status readout on the Diagnostics subtab."""
        self.diag_runtime_summary_label.setText(summary_text)

    def update_battle_log_push_status(self, result: BattleLogConfigPushResult) -> None:
        """Update the Battle Log feedback toast from a bridge config push result."""
        if result.ok:
            if result.mutation_active:
                cfg_dict = result.config if isinstance(result.config, dict) else {}
                raw_transforms = cfg_dict.get("enabled_transforms")
                if isinstance(raw_transforms, list) and raw_transforms:
                    names = ", ".join(friendly_feature_name(str(t)) for t in raw_transforms)
                else:
                    checked = [
                        friendly_feature_name(name)
                        for name, chk in self.transform_checkboxes.items()
                        if chk.isChecked()
                    ]
                    names = ", ".join(checked) if checked else "Sanitization"
                _set_feedback_toast(
                    self.battle_log_push_status_label,
                    f"Configured — {names} active (SANITIZING) · {result.message}",
                    "ok",
                )
            else:
                _set_feedback_toast(
                    self.battle_log_push_status_label,
                    f"Configured — monitor-only · {result.message}",
                    "idle",
                )
        else:
            tone = "warn" if result.status in ("unsupported", "unreachable") else "error"
            _set_feedback_toast(
                self.battle_log_push_status_label,
                f"Rejected — {result.message}",
                tone,
            )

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
            status_label = result.status.replace("_", " ").title()
            _set_badge(self.diag_status_badge, f"Diagnostics: {status_label}", badge_status)
            self.diag_counts_label.setText(
                "Observed: 0 | PASS: 0 | WARN: 0 | FAIL: 0 | Fail-Closed: 0"
            )
            self.diag_message_label.setText(result.message)
            self._render_diagnostic_record(None)
            self.diag_fail_closed_label.setText("Fail-Closed: --")
            flow_status = "idle" if result.status in ("unsupported", "unreachable") else "error"
            self.battle_log_flow.set_state(
                flow_status,
                result.message,
                sanitize_active=False,
                fail_closed=(flow_status == "error"),
            )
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
            _set_badge(self.diag_status_badge, "Diagnostics: Drift", "error")
        elif mutation_active:
            _set_badge(self.diag_status_badge, "Diagnostics: Sanitizing", "warn")
        else:
            _set_badge(
                self.diag_status_badge,
                "Diagnostics: Monitor-Only",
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

        diag_summary = (
            f"Observed {observed} · PASS {pass_count} · WARN {warn_count} · "
            f"FAIL {fail_count} · Fail-Closed {fail_closed_count}"
        )
        if drift or fail_closed_count > 0 or fail_count > 0:
            self.battle_log_flow.set_state(
                "error" if (drift or fail_closed_count > 0) else "warn",
                diag_summary,
                sanitize_active=mutation_active,
                fail_closed=(fail_closed_count > 0 or not drift),
            )
        else:
            self.battle_log_flow.set_state(
                "ok" if observed > 0 else "idle",
                diag_summary,
                sanitize_active=mutation_active,
                fail_closed=True,
            )

    # ------------------------------------------------------------------
    # Config load / apply
    # ------------------------------------------------------------------
    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate Battle tab widgets from AppConfig."""
        self._loading_config = True
        try:
            battle = cfg.battle
            _set_combo_by_data(self.combo_battle_strategy, battle.strategy)
            _set_combo_by_data(self.combo_combat_auto, battle.combat_auto_mode)
            _set_combo_by_data(self.combo_watch_mode, battle.watch_mode)
            self.chk_apply_time_scale.setChecked(bool(battle.apply_time_scale))
            self.chk_auto_confirm_result.setChecked(bool(battle.auto_confirm_result))
            _set_combo_by_data(self.combo_clash_guard, battle.clash_guard)
            _set_combo_by_data(self.combo_ego_policy, battle.ego_policy)
            self.chk_round1_solo_def.setChecked(bool(battle.round1_defense_for_solo))
            self.chk_handle_abno_events.setChecked(bool(battle.handle_abnormality_events))
            self.chk_avoid_white_gossypium.setChecked(bool(battle.avoid_white_gossypium))
            self._update_strategy_controls()

            rt = cfg.battle_runtime
            self.chk_battle_skip_enabled.setChecked(bool(rt.battle_skip_enabled))
            self.spin_battle_skip_scale.setValue(
                max(1.0, min(2.0, float(rt.battle_skip_time_scale)))
            )
            self.chk_instant_kill_enabled.setChecked(bool(rt.instant_kill_enabled))
            self.chk_instant_kill_enemies_only.setChecked(bool(rt.instant_kill_enemies_only))
            self.chk_instant_kill_respect_immortal.setChecked(
                bool(rt.instant_kill_respect_immortal)
            )
            self.chk_clash_dominance_enabled.setChecked(bool(rt.clash_dominance_enabled))
            self.spin_clash_dominance_margin.setValue(
                max(1, min(20, int(rt.clash_dominance_min_margin)))
            )
            self.spin_clash_dominance_max_power.setValue(
                max(1, min(99, int(rt.clash_dominance_max_power)))
            )

            blog = cfg.battle_log
            sanitize_enabled = bool(blog.sanitize_enabled)
            self.chk_sanitize_enabled.setChecked(sanitize_enabled)
            self._on_sanitize_toggled(sanitize_enabled)

            slider_val = max(
                _SLIDER_MIN_PCT,
                min(_SLIDER_MAX_PCT, round(float(blog.damage_factor) * 100)),
            )
            self.slider_damage_factor.setValue(slider_val)
            self._on_damage_factor_changed(slider_val)

            hp_val = max(
                -self._vcfg.max_single_hit_damage,
                min(self._vcfg.max_single_hit_damage, int(blog.defense_hp_delta)),
            )
            self.spin_defense_hp_delta.setValue(hp_val)
            self._on_defense_hp_changed(hp_val)

            mp_val = max(
                -self._vcfg.max_mp_delta_per_round,
                min(self._vcfg.max_mp_delta_per_round, int(blog.defense_mp_delta)),
            )
            self.spin_defense_mp_delta.setValue(mp_val)
            self._on_defense_mp_changed(mp_val)

            self.spin_sanitize_max_timescale.setValue(
                max(0.0, min(100.0, float(blog.sanitize_max_timescale)))
            )

            enabled_set = set(blog.enabled_transforms)
            for name, chk in self.transform_checkboxes.items():
                chk.setChecked(name in enabled_set)
        finally:
            self._loading_config = False
        self._update_preview()

    def apply_to_config(self, cfg: AppConfig) -> None:
        """Write Battle tab widget values back into AppConfig."""
        battle = cfg.battle
        battle.strategy = str(self.combo_battle_strategy.currentData() or "smart")
        battle.combat_auto_mode = str(self.combo_combat_auto.currentData() or "win_rate")
        battle.watch_mode = str(self.combo_watch_mode.currentData() or "continuous")
        battle.apply_time_scale = bool(self.chk_apply_time_scale.isChecked())
        battle.auto_confirm_result = bool(self.chk_auto_confirm_result.isChecked())
        battle.clash_guard = str(self.combo_clash_guard.currentData() or "off")
        battle.ego_policy = str(self.combo_ego_policy.currentData() or "off")
        battle.round1_defense_for_solo = bool(self.chk_round1_solo_def.isChecked())
        battle.handle_abnormality_events = bool(self.chk_handle_abno_events.isChecked())
        battle.avoid_white_gossypium = bool(self.chk_avoid_white_gossypium.isChecked())

        rt = cfg.battle_runtime
        rt.battle_skip_enabled = bool(self.chk_battle_skip_enabled.isChecked())
        rt.battle_skip_time_scale = round(float(self.spin_battle_skip_scale.value()), 2)
        rt.instant_kill_enabled = bool(self.chk_instant_kill_enabled.isChecked())
        rt.instant_kill_enemies_only = bool(self.chk_instant_kill_enemies_only.isChecked())
        rt.instant_kill_respect_immortal = bool(
            self.chk_instant_kill_respect_immortal.isChecked()
        )
        rt.clash_dominance_enabled = bool(self.chk_clash_dominance_enabled.isChecked())
        rt.clash_dominance_min_margin = int(self.spin_clash_dominance_margin.value())
        rt.clash_dominance_max_power = int(self.spin_clash_dominance_max_power.value())

        cfg.battle_log = self._current_battle_log_config()

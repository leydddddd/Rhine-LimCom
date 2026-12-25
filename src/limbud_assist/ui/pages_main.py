"""Main tab page with Daily Routine, Enkephalin Exchange, and Auto Claim sub-tabs."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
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

from limbud_assist.config import AppConfig
from limbud_assist.ui.theme import apply_no_focus, make_section_card
from limbud_assist.ui.widgets import SubTabBar


def _first_present(mapping: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def _nested_dict(mapping: dict[str, Any], key: str) -> dict[str, Any]:
    val = mapping.get(key)
    return val if isinstance(val, dict) else {}


def _wrap_scroll(content: QWidget, parent: QWidget | None = None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setObjectName("ScrollContent")
    scroll.setWidget(content)
    return scroll


class MainTabPage(QWidget):
    """Main tab containing Daily Routine, Enkephalin Exchange, and Auto Claim sub-tabs."""

    refresh_requested = Signal()
    claim_now_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.sub_tab_bar = SubTabBar(
            ["Daily Routine", "Enkephalin Exchange", "Auto Claim Rewards"],
            self,
        )
        root.addWidget(self.sub_tab_bar)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        self.sub_pages: list[QWidget] = [
            self._build_daily_routine_page(),
            self._build_enkephalin_page(),
            self._build_auto_claim_page(),
        ]
        for page in self.sub_pages:
            self.stack.addWidget(_wrap_scroll(page, self.stack))

        self.sub_tab_bar.tab_changed.connect(self.set_sub_tab)

    def _build_daily_routine_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        status_card, status_body = make_section_card("Account & Daily Status", page)
        status_grid = QFormLayout()
        status_grid.setContentsMargins(0, 2, 0, 2)
        status_grid.setSpacing(5)
        status_grid.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.enkephalin_label = QLabel("--", status_card)
        self.enkephalin_label.setObjectName("MonoStat")
        self.modules_label = QLabel("--", status_card)
        self.modules_label.setObjectName("MonoStat")
        self.bp_label = QLabel("--", status_card)
        self.bp_label.setObjectName("MonoStat")
        self.mail_label = QLabel("--", status_card)
        self.mail_label.setObjectName("MonoStat")
        self.md_bonus_label = QLabel("--", status_card)
        self.md_bonus_label.setObjectName("MonoStat")
        self.active_md_label = QLabel("--", status_card)
        self.active_md_label.setObjectName("MonoStat")

        status_grid.addRow("Enkephalin:", self.enkephalin_label)
        status_grid.addRow("Modules:", self.modules_label)
        status_grid.addRow("Battle Pass / Unclaimed:", self.bp_label)
        status_grid.addRow("Claimable Mail:", self.mail_label)
        status_grid.addRow("MD Weekly Bonuses:", self.md_bonus_label)
        status_grid.addRow("Active MD Status:", self.active_md_label)
        status_body.addLayout(status_grid)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 2, 0, 0)
        btn_row.addStretch(1)
        self.refresh_status_btn = QPushButton("Refresh Status", status_card)
        self.refresh_status_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.refresh_status_btn)
        self.refresh_status_btn.clicked.connect(self.refresh_requested.emit)
        btn_row.addWidget(self.refresh_status_btn)
        status_body.addLayout(btn_row)
        layout.addWidget(status_card)

        seq_card, seq_body = make_section_card("Daily Routine Sequencer", page)
        self.chk_run_enkephalin = QCheckBox("1. Enkephalin Exchange", seq_card)
        self.chk_run_luxcavation = QCheckBox("2. Luxcavation (Coming Soon)", seq_card)
        self.chk_run_luxcavation.setChecked(False)
        self.chk_run_luxcavation.setEnabled(False)
        self.chk_run_mirror = QCheckBox("3. Mirror Dungeon", seq_card)
        self.chk_run_auto_claim = QCheckBox("4. Auto Claim Rewards", seq_card)

        for chk in (
            self.chk_run_enkephalin,
            self.chk_run_luxcavation,
            self.chk_run_mirror,
            self.chk_run_auto_claim,
        ):
            apply_no_focus(chk)
            seq_body.addWidget(chk)

        hint = QLabel(
            "Enabled steps execute sequentially when Start Daily Routine is pressed.",
            seq_card,
        )
        hint.setObjectName("MutedHint")
        hint.setWordWrap(True)
        seq_body.addWidget(hint)

        layout.addWidget(seq_card)
        layout.addStretch(1)
        return page

    def _build_enkephalin_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        conv_card, conv_body = make_section_card("Module Conversion", page)
        self.chk_convert_modules = QCheckBox("Convert Enkephalin into Modules", conv_card)
        apply_no_focus(self.chk_convert_modules)
        conv_body.addWidget(self.chk_convert_modules)

        conv_form = QFormLayout()
        conv_form.setContentsMargins(0, 2, 0, 0)
        conv_form.setSpacing(6)

        self.spin_reserve_enkephalin = QSpinBox(conv_card)
        self.spin_reserve_enkephalin.setRange(0, 9999)
        self.spin_max_modules_per_run = QSpinBox(conv_card)
        self.spin_max_modules_per_run.setRange(0, 999)

        conv_form.addRow("Reserve Enkephalin:", self.spin_reserve_enkephalin)
        conv_form.addRow("Max Modules Per Run (0 = unlimited):", self.spin_max_modules_per_run)
        conv_body.addLayout(conv_form)
        layout.addWidget(conv_card)

        safety_card, safety_body = make_section_card("Lunacy Safety", page)
        self.lunacy_banner = QLabel(
            "WARNING: Lunacy refills and Enkephalin Boxes consume premium/stashed resources. "
            "Keep Lunacy Refill Limit at 0 and Enkephalin Box disabled unless explicitly intended.",
            safety_card,
        )
        self.lunacy_banner.setObjectName("DangerBanner")
        self.lunacy_banner.setWordWrap(True)
        safety_body.addWidget(self.lunacy_banner)

        safety_form = QFormLayout()
        safety_form.setContentsMargins(0, 2, 0, 0)
        safety_form.setSpacing(6)

        self.spin_lunacy_refill_limit = QSpinBox(safety_card)
        self.spin_lunacy_refill_limit.setRange(0, 3)

        self.chk_allow_enkephalin_box = QCheckBox("Allow Opening Enkephalin Boxes", safety_card)
        apply_no_focus(self.chk_allow_enkephalin_box)

        self.spin_box_min_modules = QSpinBox(safety_card)
        self.spin_box_min_modules.setRange(0, 999)

        safety_form.addRow("Lunacy Refill Limit (0..3):", self.spin_lunacy_refill_limit)
        safety_form.addRow("", self.chk_allow_enkephalin_box)
        safety_form.addRow("Minimum Modules Threshold for Box:", self.spin_box_min_modules)
        safety_body.addLayout(safety_form)

        layout.addWidget(safety_card)
        layout.addStretch(1)
        return page

    def _build_auto_claim_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(8)

        claim_card, claim_body = make_section_card("Auto Claim Targets", page)
        self.chk_claim_bp_missions = QCheckBox("Battle Pass Missions", claim_card)
        self.chk_claim_bp_rewards = QCheckBox("Battle Pass Level Rewards", claim_card)
        self.chk_claim_mail = QCheckBox("Inbox Mail Rewards", claim_card)
        self.chk_claim_attendance = QCheckBox("Daily Attendance / Check-In", claim_card)
        self.chk_claim_md_achievements = QCheckBox("Mirror Dungeon Achievements", claim_card)

        for chk in (
            self.chk_claim_bp_missions,
            self.chk_claim_bp_rewards,
            self.chk_claim_mail,
            self.chk_claim_attendance,
            self.chk_claim_md_achievements,
        ):
            apply_no_focus(chk)
            claim_body.addWidget(chk)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 6, 0, 0)
        self.claim_now_btn = QPushButton("Claim Enabled Rewards Now", claim_card)
        self.claim_now_btn.setObjectName("ActionSecondary")
        apply_no_focus(self.claim_now_btn)
        self.claim_now_btn.clicked.connect(self.claim_now_requested.emit)
        btn_row.addWidget(self.claim_now_btn)
        btn_row.addStretch(1)
        claim_body.addLayout(btn_row)

        layout.addWidget(claim_card)
        layout.addStretch(1)
        return page

    def set_sub_tab(self, index: int) -> None:
        """Switch active sub-tab page cleanly and sync SubTabBar checked state."""
        if not (0 <= index < self.stack.count()):
            return
        self.stack.setCurrentIndex(index)
        if self.sub_tab_bar.current_index() != index and 0 <= index < len(self.sub_tab_bar.buttons):
            self.sub_tab_bar.buttons[index].setChecked(True)

    def load_from_config(self, cfg: AppConfig) -> None:
        """Populate Main tab widgets from AppConfig."""
        self.chk_run_enkephalin.setChecked(bool(cfg.daily.run_enkephalin))
        self.chk_run_luxcavation.setChecked(False)
        self.chk_run_luxcavation.setEnabled(False)
        self.chk_run_mirror.setChecked(bool(cfg.daily.run_mirror))
        self.chk_run_auto_claim.setChecked(bool(cfg.daily.run_auto_claim))

        self.chk_convert_modules.setChecked(bool(cfg.enkephalin.convert_modules))
        self.spin_reserve_enkephalin.setValue(max(0, int(cfg.enkephalin.reserve_enkephalin)))
        self.spin_max_modules_per_run.setValue(max(0, int(cfg.enkephalin.max_modules_per_run)))
        self.spin_lunacy_refill_limit.setValue(max(0, min(3, int(cfg.enkephalin.lunacy_refill_limit))))
        self.chk_allow_enkephalin_box.setChecked(bool(cfg.enkephalin.allow_enkephalin_box))
        self.spin_box_min_modules.setValue(max(0, int(cfg.enkephalin.box_min_modules)))

        self.chk_claim_bp_missions.setChecked(bool(cfg.auto_claim.bp_missions))
        self.chk_claim_bp_rewards.setChecked(bool(cfg.auto_claim.bp_rewards))
        self.chk_claim_mail.setChecked(bool(cfg.auto_claim.mail))
        self.chk_claim_attendance.setChecked(bool(cfg.auto_claim.attendance))
        self.chk_claim_md_achievements.setChecked(bool(cfg.auto_claim.md_achievements))

    def apply_to_config(self, cfg: AppConfig) -> None:
        """Write Main tab widget values back into AppConfig."""
        cfg.daily.run_enkephalin = self.chk_run_enkephalin.isChecked()
        cfg.daily.run_luxcavation = False
        cfg.daily.run_mirror = self.chk_run_mirror.isChecked()
        cfg.daily.run_auto_claim = self.chk_run_auto_claim.isChecked()

        cfg.enkephalin.convert_modules = self.chk_convert_modules.isChecked()
        cfg.enkephalin.reserve_enkephalin = self.spin_reserve_enkephalin.value()
        cfg.enkephalin.max_modules_per_run = self.spin_max_modules_per_run.value()
        cfg.enkephalin.lunacy_refill_limit = self.spin_lunacy_refill_limit.value()
        cfg.enkephalin.allow_enkephalin_box = self.chk_allow_enkephalin_box.isChecked()
        cfg.enkephalin.box_min_modules = self.spin_box_min_modules.value()

        cfg.auto_claim.bp_missions = self.chk_claim_bp_missions.isChecked()
        cfg.auto_claim.bp_rewards = self.chk_claim_bp_rewards.isChecked()
        cfg.auto_claim.mail = self.chk_claim_mail.isChecked()
        cfg.auto_claim.attendance = self.chk_claim_attendance.isChecked()
        cfg.auto_claim.md_achievements = self.chk_claim_md_achievements.isChecked()

    def update_account_status(self, account: dict[str, Any]) -> None:
        """Refresh the Account & Daily Status labels from a `/account` payload."""
        if not isinstance(account, dict):
            return

        user_info = _nested_dict(account, "userInfo")
        enkephalin = _first_present(user_info, "enkephalin", "stamina")
        if enkephalin is None:
            enkephalin = _first_present(account, "enkephalin", "stamina", "currentStamina")
        max_enk = _first_present(user_info, "maxEnkephalin", "maxStamina")
        if max_enk is None:
            max_enk = _first_present(account, "maxEnkephalin", "maxStamina", "staminaMax")
        if isinstance(enkephalin, bool):
            enkephalin = None
        if isinstance(max_enk, bool):
            max_enk = None
        if enkephalin is not None and max_enk is not None:
            self.enkephalin_label.setText(f"{enkephalin} / {max_enk}")
        elif enkephalin is not None:
            self.enkephalin_label.setText(str(enkephalin))
        else:
            self.enkephalin_label.setText("--")

        currencies = _nested_dict(account, "currencies")
        modules = _first_present(currencies, "enkephalinModules", "modules", "moduleCount")
        if modules is None:
            modules = _first_present(account, "modules", "enkephalinModules", "moduleCount")
        if isinstance(modules, bool):
            modules = None
        self.modules_label.setText(str(modules) if modules is not None else "--")

        battle_pass = _nested_dict(account, "battlePass")
        bp_level = _first_present(battle_pass, "level", "bpLevel")
        if bp_level is None:
            bp_level = _first_present(account, "bpLevel", "battlePassLevel", "passLevel")
        if isinstance(bp_level, bool):
            bp_level = None

        bp_dot: bool | None = None
        bp_flag_keys = (
            "hasMissionRedDot",
            "hasRewardRedDot",
            "isExRewardExist",
            "isOverLevelRewardRemain",
            "dailyRedDot",
            "weeklyRedDot",
            "seasonRedDot",
        )
        seen_bp_signal = False
        bp_claimable = False
        for key in bp_flag_keys:
            if key in battle_pass and battle_pass[key] is not None:
                seen_bp_signal = True
                if bool(battle_pass[key]):
                    bp_claimable = True
        claimable_mission_total = battle_pass.get("claimableMissionTotal")
        if claimable_mission_total is not None and not isinstance(claimable_mission_total, bool):
            seen_bp_signal = True
            if isinstance(claimable_mission_total, (int, float)) and int(claimable_mission_total) > 0:
                bp_claimable = True
        if seen_bp_signal:
            bp_dot = bp_claimable
        else:
            legacy_dot = _first_present(account, "bpRedDot", "hasBpRedDot", "battlePassRedDot", "passRedDot")
            if isinstance(legacy_dot, bool):
                bp_dot = legacy_dot

        if bp_level is not None or bp_dot is not None:
            lvl_str = f"Lv.{bp_level}" if bp_level is not None else "Lv.--"
            dot_str = "Claimable" if bp_dot is True else ("Clear" if bp_dot is False else "--")
            self.bp_label.setText(f"{lvl_str} ({dot_str})")
        else:
            self.bp_label.setText("--")

        mailbox = _nested_dict(account, "mailbox")
        mail_count = _first_present(mailbox, "collectableCount")
        if mail_count is None:
            mail_count = _first_present(account, "claimableMail", "mailCount", "unreadMail", "unclaimedMail")
        if isinstance(mail_count, bool):
            mail_count = None
        self.mail_label.setText(str(mail_count) if mail_count is not None else "--")

        mirror_dungeon = _nested_dict(account, "mirrorDungeon")
        md_rem = _first_present(mirror_dungeon, "weeklyBonusRemaining")
        md_tot = _first_present(mirror_dungeon, "weeklyBonusTotal")
        if isinstance(md_rem, bool):
            md_rem = None
        if isinstance(md_tot, bool):
            md_tot = None
        if md_rem is not None and md_tot is not None:
            self.md_bonus_label.setText(f"{md_rem} / {md_tot}")
        elif md_rem is not None:
            self.md_bonus_label.setText(str(md_rem))
        else:
            md_bonus = _first_present(
                account,
                "mdWeeklyBonuses",
                "weeklyBonuses",
                "mirrorWeeklyBonuses",
                "weeklyBonusCount",
            )
            if isinstance(md_bonus, bool):
                md_bonus = None
            self.md_bonus_label.setText(str(md_bonus) if md_bonus is not None else "--")

        active_md = _first_present(mirror_dungeon, "isRunning")
        if active_md is None:
            active_md = _first_present(
                account,
                "activeMd",
                "activeMirrorDungeon",
                "inMirrorDungeon",
                "mirrorDungeonActive",
            )
        if isinstance(active_md, bool):
            if active_md:
                details: list[str] = []
                diff = mirror_dungeon.get("difficulty")
                if isinstance(diff, str) and diff.strip():
                    details.append(diff.strip())
                floor = mirror_dungeon.get("currentFloor")
                if not isinstance(floor, bool) and isinstance(floor, (int, float)) and int(floor) > 0:
                    details.append(f"F{int(floor)}")
                if details:
                    self.active_md_label.setText(f"In Progress ({' '.join(details)})")
                else:
                    self.active_md_label.setText("In Progress")
            else:
                self.active_md_label.setText("None")
        elif active_md is not None:
            self.active_md_label.setText(str(active_md))
        else:
            self.active_md_label.setText("--")

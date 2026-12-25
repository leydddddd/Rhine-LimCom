"""Limbus Company Yellow/Red/Black Crisp Tactical Glass theme tokens, QSS, and helpers."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout, QWidget

DEFAULT_WINDOW_SIZE = (980, 620)
MIN_WINDOW_SIZE = (860, 520)
NAV_WIDTH = 148
LOG_WIDTH = 252
HEADER_HEIGHT = 30
GLASS_ALPHA = 224

# Typography Tokens
FONT_DISPLAY = '"Segoe UI Semibold", "Segoe UI", "Noto Sans", sans-serif'
FONT_BODY = '"Segoe UI", "Noto Sans", sans-serif'
FONT_MONO = '"Cascadia Mono", "Consolas", monospace'
TYPE_EYEBROW = "8.5px"
TYPE_CAPTION = "9px"
TYPE_BODY = "10px"
TYPE_HEADING = "11px"
TYPE_TITLE = "12px"

# Spacing & Radius Tokens
SPACE_XS = 4
SPACE_SM = 6
SPACE_MD = 10
SPACE_LG = 14
CARD_RADIUS = 5

# Motion Token (honors reduced motion by default — no bouncy animations or timers)
REDUCED_MOTION = True

# Limbus Company Palette Tokens (Yellow / Red / Black)
OBSIDIAN = "#0E0E11"
VOID_RAIL = "#09090C"
CHARCOAL_CARD = "#18181D"
INPUT_WELL = "#111115"
GOLD = "#F2B705"
GOLD_HOVER = "#FFD23F"
GOLD_DARK_TEXT = "#0B0B0D"
CRIMSON = "#C81D25"
CRIMSON_HOVER = "#E02831"
CRIMSON_BORDER = "#8C141A"
TEXT_PRIMARY = "#F2EFE9"
TEXT_SECONDARY = "#B5AFA4"
TEXT_MUTED = "#7C766D"

# Semantic Surface & Status Tokens
SURFACE_BASE = OBSIDIAN
SURFACE_ELEVATED = CHARCOAL_CARD
SURFACE_WELL = INPUT_WELL
ACCENT_GOLD = GOLD
ACCENT_WARN = "#E59838"
ACCENT_OK = "#69B578"
ACCENT_ERROR = CRIMSON
DIVIDER_SUBTLE = "rgba(242, 183, 5, 38)"


def build_app_qss(
    check_svg: str,
    chevron_down_svg: str,
    chevron_up_svg: str,
    *,
    glass_alpha: int = GLASS_ALPHA,
) -> str:
    """Build the Yellow/Red/Black Crisp Tactical Glass stylesheet using resolved SVG asset paths."""
    check_rule = f'image: url("{check_svg}");' if check_svg else ""
    chevron_down_rule = f'image: url("{chevron_down_svg}");' if chevron_down_svg else ""
    chevron_up_rule = f'image: url("{chevron_up_svg}");' if chevron_up_svg else ""

    return f"""
QWidget, QLabel, QCheckBox, QRadioButton, QPushButton {{
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    outline: none;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget {{
    font-family: {FONT_MONO};
    font-size: 9.5px;
    outline: none;
}}
QWidget#RootWidget {{
    background: transparent;
    color: {TEXT_PRIMARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
}}
QFrame#GlassContainer {{
    background-color: rgba(14, 14, 17, {glass_alpha});
    border: 1px solid rgba(242, 183, 5, 78);
    border-radius: 8px;
}}
QFrame#HeaderBar {{
    background-color: rgba(9, 9, 12, 215);
    border: none;
    border-bottom: 1px solid rgba(242, 183, 5, 56);
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}}
QLabel#HeaderTitle {{
    color: {GOLD};
    font-family: {FONT_DISPLAY};
    font-size: {TYPE_TITLE};
    font-weight: 700;
    letter-spacing: 0.4px;
}}
QLabel#HeaderStatusBadge {{
    background-color: rgba(24, 24, 29, 220);
    border: 1px solid rgba(242, 183, 5, 78);
    border-radius: 3px;
    padding: 2px 6px;
    color: {TEXT_SECONDARY};
    font-family: {FONT_MONO};
    font-size: {TYPE_EYEBROW};
    font-weight: 600;
}}
QLabel#HeaderStatusBadge[status="ok"] {{
    border-color: {GOLD};
    color: {GOLD};
}}
QLabel#HeaderStatusBadge[status="warn"] {{
    background-color: rgba(229, 152, 56, 36);
    border-color: {ACCENT_WARN};
    color: {ACCENT_WARN};
}}
QLabel#HeaderStatusBadge[status="error"] {{
    background-color: rgba(200, 29, 37, 46);
    border-color: {CRIMSON};
    color: {TEXT_PRIMARY};
}}
QPushButton#WindowCtrlBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    color: {TEXT_SECONDARY};
    font-family: {FONT_MONO};
    font-size: 11px;
    font-weight: 700;
    padding-bottom: 1px;
}}
QPushButton#WindowCtrlBtn:hover {{
    background-color: rgba(242, 183, 5, 36);
    border: 1px solid rgba(242, 183, 5, 130);
    color: {GOLD};
}}
QPushButton#WindowCtrlBtn:focus {{
    border: 1px solid rgba(242, 183, 5, 130);
    outline: none;
}}
QPushButton#WindowCtrlBtn[closeBtn="true"]:hover {{
    background-color: {CRIMSON};
    border: 1px solid {CRIMSON_BORDER};
    color: {TEXT_PRIMARY};
}}
QFrame#NavPanel {{
    background-color: rgba(9, 9, 12, 215);
    border: none;
    border-right: 1px solid rgba(242, 183, 5, 48);
    border-bottom-left-radius: 7px;
}}
QFrame#CenterPanel {{
    background: transparent;
    border: none;
}}
QPushButton#NavButton {{
    background: transparent;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 4px;
    padding: 5px 9px;
    text-align: left;
    color: {TEXT_SECONDARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 600;
}}
QPushButton#NavButton:hover {{
    background-color: rgba(242, 183, 5, 22);
    color: {TEXT_PRIMARY};
}}
QPushButton#NavButton:checked {{
    background-color: rgba(242, 183, 5, 36);
    border-left: 3px solid {GOLD};
    color: {GOLD};
    font-weight: 700;
}}
QPushButton#NavButton:focus {{
    border: none;
    border-left: 3px solid {GOLD};
    outline: none;
}}
QPushButton#NavPlaceholderBtn {{
    background: transparent;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 4px;
    padding: 4px 9px;
    text-align: left;
    color: {TEXT_MUTED};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 500;
}}
QPushButton#NavPlaceholderBtn:hover {{
    background-color: rgba(24, 24, 29, 160);
    color: {TEXT_SECONDARY};
}}
QPushButton#NavPlaceholderBtn:checked {{
    background-color: rgba(242, 183, 5, 20);
    border-left: 3px solid rgba(242, 183, 5, 130);
    color: {TEXT_PRIMARY};
    font-weight: 600;
}}
QPushButton#NavPlaceholderBtn:focus {{
    border: none;
    border-left: 3px solid rgba(242, 183, 5, 130);
    outline: none;
}}
QFrame#HairlineH {{
    background-color: {DIVIDER_SUBTLE};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}
QFrame#HairlineV {{
    background-color: {DIVIDER_SUBTLE};
    border: none;
    max-width: 1px;
    min-width: 1px;
}}
QFrame#SectionDivider {{
    background-color: {DIVIDER_SUBTLE};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}
QScrollArea, QWidget#ScrollContent {{
    background: transparent;
    border: none;
}}
QFrame#SectionCard {{
    background-color: rgba(24, 24, 29, 205);
    border: 1px solid {DIVIDER_SUBTLE};
    border-radius: {CARD_RADIUS}px;
}}
QLabel#SectionEyebrow {{
    color: {TEXT_MUTED};
    font-family: {FONT_MONO};
    font-size: {TYPE_EYEBROW};
    font-weight: 700;
    letter-spacing: 0.9px;
}}
QLabel#SectionTitle {{
    color: {GOLD};
    font-family: {FONT_DISPLAY};
    font-size: {TYPE_HEADING};
    font-weight: 700;
    letter-spacing: 0.4px;
}}
QLabel#FeatureRowTitle {{
    color: {TEXT_PRIMARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 600;
}}
QLabel#MonoStat {{
    color: {TEXT_PRIMARY};
    font-family: {FONT_MONO};
    font-size: 9.5px;
    font-weight: 600;
}}
QLabel#MutedHint {{
    color: {TEXT_MUTED};
    font-family: {FONT_BODY};
    font-size: {TYPE_CAPTION};
}}
QLabel#WarnHint {{
    color: {ACCENT_WARN};
    font-family: {FONT_BODY};
    font-size: {TYPE_CAPTION};
    font-weight: 600;
}}
QFrame#PreviewPanel {{
    background-color: {SURFACE_WELL};
    border: 1px solid {DIVIDER_SUBTLE};
    border-radius: 4px;
    padding: 6px 8px;
}}
QLabel#PreviewSummary {{
    color: {TEXT_SECONDARY};
    font-family: {FONT_MONO};
    font-size: {TYPE_CAPTION};
}}
QLabel#FeedbackToast {{
    background-color: rgba(24, 24, 29, 225);
    border: 1px solid {DIVIDER_SUBTLE};
    border-radius: 4px;
    padding: 4px 8px;
    color: {TEXT_SECONDARY};
    font-family: {FONT_MONO};
    font-size: {TYPE_CAPTION};
    font-weight: 600;
}}
QLabel#FeedbackToast[tone="ok"] {{
    background-color: rgba(105, 181, 120, 26);
    border-color: {ACCENT_OK};
    color: {ACCENT_OK};
}}
QLabel#FeedbackToast[tone="warn"] {{
    background-color: rgba(229, 152, 56, 30);
    border-color: {ACCENT_WARN};
    color: {ACCENT_WARN};
}}
QLabel#FeedbackToast[tone="error"] {{
    background-color: rgba(200, 29, 37, 42);
    border-color: {ACCENT_ERROR};
    color: {TEXT_PRIMARY};
}}
QLabel#FeedbackToast[tone="idle"] {{
    background-color: rgba(24, 24, 29, 210);
    border-color: {DIVIDER_SUBTLE};
    color: {TEXT_SECONDARY};
}}
QFrame#BattleLogFlowBar {{
    background-color: {SURFACE_WELL};
    border: 1px solid {DIVIDER_SUBTLE};
    border-radius: 4px;
}}
QLabel#BattleLogStageChip {{
    background-color: rgba(24, 24, 29, 220);
    border: 1px solid {DIVIDER_SUBTLE};
    border-radius: 3px;
    padding: 2px 6px;
    color: {TEXT_MUTED};
    font-family: {FONT_MONO};
    font-size: {TYPE_EYEBROW};
    font-weight: 700;
    letter-spacing: 0.3px;
}}
QLabel#BattleLogStageChip[tone="ok"] {{
    background-color: rgba(105, 181, 120, 28);
    border-color: {ACCENT_OK};
    color: {ACCENT_OK};
}}
QLabel#BattleLogStageChip[tone="warn"] {{
    background-color: rgba(229, 152, 56, 32);
    border-color: {ACCENT_WARN};
    color: {ACCENT_WARN};
}}
QLabel#BattleLogStageChip[tone="error"] {{
    background-color: rgba(200, 29, 37, 46);
    border-color: {ACCENT_ERROR};
    color: {TEXT_PRIMARY};
}}
QLabel#BattleLogStageChip[tone="idle"] {{
    background-color: rgba(24, 24, 29, 190);
    border-color: {DIVIDER_SUBTLE};
    color: {TEXT_MUTED};
}}
QLabel#BattleLogStageArrow {{
    color: {TEXT_MUTED};
    font-family: {FONT_MONO};
    font-size: {TYPE_CAPTION};
    font-weight: 700;
}}
QLabel#BattleLogFlowSummary {{
    color: {TEXT_SECONDARY};
    font-family: {FONT_MONO};
    font-size: {TYPE_CAPTION};
}}
QFrame#DangerBanner {{
    background-color: rgba(200, 29, 37, 46);
    border: 1px solid {CRIMSON};
    border-radius: 4px;
    padding: 4px 8px;
}}
QLabel#DangerBanner {{
    background-color: rgba(200, 29, 37, 46);
    border: 1px solid {CRIMSON};
    border-radius: 4px;
    padding: 4px 8px;
    color: {TEXT_PRIMARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_CAPTION};
    font-weight: 600;
}}
QCheckBox, QRadioButton {{
    spacing: 5px;
    border: none;
    color: {TEXT_PRIMARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    outline: none;
}}
QCheckBox:focus, QRadioButton:focus {{
    color: {GOLD_HOVER};
}}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
    border: 1px solid {GOLD};
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 13px;
    height: 13px;
    border: 1px solid rgba(242, 183, 5, 130);
    background-color: {INPUT_WELL};
}}
QCheckBox::indicator {{
    border-radius: 3px;
}}
QRadioButton::indicator {{
    border-radius: 6px;
}}
QCheckBox::indicator:checked {{
    background-color: {GOLD};
    border: 1px solid {GOLD};
    {check_rule}
}}
QRadioButton::indicator:checked {{
    background-color: qradialgradient(
        cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
        stop:0 {GOLD}, stop:0.5 {GOLD}, stop:0.58 {INPUT_WELL}, stop:1 {INPUT_WELL}
    );
    border: 1px solid {GOLD};
    border-radius: 6px;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: rgba(17, 17, 21, 240);
    border: 1px solid rgba(242, 183, 5, 72);
    border-radius: 3px;
    padding: 3px 7px;
    color: {TEXT_PRIMARY};
    font-family: {FONT_MONO};
    font-size: 9.5px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {GOLD};
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 18px;
}}
QSpinBox QLineEdit, QDoubleSpinBox QLineEdit {{
    border: none;
    background: transparent;
    padding: 0 0 0 2px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 15px;
    border-left: 1px solid rgba(242, 183, 5, 64);
    background-color: rgba(242, 183, 5, 22);
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: rgba(242, 183, 5, 55);
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    {chevron_up_rule}
    width: 7px;
    height: 7px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    {chevron_down_rule}
    width: 7px;
    height: 7px;
}}
QComboBox {{
    padding-right: 18px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 16px;
    border-left: 1px solid rgba(242, 183, 5, 64);
    border-top-right-radius: 3px;
    border-bottom-right-radius: 3px;
    background-color: rgba(242, 183, 5, 22);
}}
QComboBox::down-arrow {{
    {chevron_down_rule}
    width: 10px;
    height: 10px;
}}
QComboBox QAbstractItemView,
QListView {{
    background-color: {OBSIDIAN};
    color: {TEXT_PRIMARY};
    border: 1px solid {GOLD};
    border-radius: 4px;
    selection-background-color: rgba(242, 183, 5, 56);
    selection-color: {GOLD};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    background-color: {OBSIDIAN};
    color: {TEXT_PRIMARY};
    padding: 3px 6px;
    outline: none;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: {CHARCOAL_CARD};
    color: {GOLD_HOVER};
}}
QComboBox QAbstractItemView::item:selected {{
    background-color: rgba(242, 183, 5, 48);
    color: {GOLD};
}}
QComboBoxPrivateContainer {{
    background-color: {OBSIDIAN};
    color: {TEXT_PRIMARY};
    border: 1px solid {GOLD};
    outline: none;
}}
QListWidget {{
    background-color: rgba(17, 17, 21, 240);
    border: 1px solid rgba(242, 183, 5, 64);
    border-radius: 4px;
    padding: 2px;
    color: {TEXT_PRIMARY};
    font-family: {FONT_MONO};
    font-size: 9.5px;
    outline: none;
}}
QListWidget::item {{
    padding: 2px 4px;
    border-radius: 3px;
    outline: none;
}}
QListWidget::item:selected, QListWidget::item:selected:!active {{
    background-color: rgba(242, 183, 5, 36);
    color: {GOLD};
    border-left: 2px solid {GOLD};
}}
QListWidget::indicator {{
    width: 13px;
    height: 13px;
    border: 1px solid rgba(242, 183, 5, 130);
    border-radius: 3px;
    background-color: {INPUT_WELL};
}}
QListWidget::indicator:checked {{
    background-color: {GOLD};
    border: 1px solid {GOLD};
    {check_rule}
}}
QListWidget:focus {{
    border: 1px solid {GOLD};
}}
QPushButton:focus {{
    outline: none;
}}
QPushButton#ActionPrimary {{
    background-color: {GOLD};
    border: 1px solid {GOLD};
    border-radius: 4px;
    padding: 5px 10px;
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 700;
    color: {GOLD_DARK_TEXT};
}}
QPushButton#ActionPrimary:hover {{
    background-color: {GOLD_HOVER};
    border-color: {GOLD_HOVER};
}}
QPushButton#ActionPrimary:focus {{
    background-color: {GOLD_HOVER};
    border: 1px solid {GOLD_HOVER};
    outline: none;
}}
QPushButton#ActionPrimary:disabled {{
    background-color: rgba(242, 183, 5, 56);
    border-color: rgba(242, 183, 5, 48);
    color: {TEXT_MUTED};
}}
QPushButton#ActionSecondary {{
    background-color: rgba(24, 24, 29, 220);
    border: 1px solid rgba(242, 183, 5, 78);
    border-radius: 4px;
    padding: 4px 9px;
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 600;
    color: {TEXT_PRIMARY};
}}
QPushButton#ActionSecondary:hover {{
    background-color: rgba(242, 183, 5, 28);
    border-color: {GOLD};
    color: {GOLD};
}}
QPushButton#ActionSecondary:focus {{
    background-color: rgba(242, 183, 5, 22);
    border: 1px solid {GOLD};
    color: {GOLD};
    outline: none;
}}
QPushButton#ActionDanger {{
    background-color: {CRIMSON};
    border: 1px solid {CRIMSON_BORDER};
    border-radius: 4px;
    padding: 4px 9px;
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 700;
    color: {TEXT_PRIMARY};
}}
QPushButton#ActionDanger:hover {{
    background-color: {CRIMSON_HOVER};
}}
QPushButton#ActionDanger:focus {{
    background-color: {CRIMSON_HOVER};
    border: 1px solid {CRIMSON_HOVER};
    outline: none;
}}
QPushButton#CompactToolBtn {{
    background-color: rgba(24, 24, 29, 220);
    border: 1px solid rgba(242, 183, 5, 72);
    border-radius: 3px;
    padding: 0px;
    color: {GOLD};
    font-family: {FONT_MONO};
    font-size: 10px;
    font-weight: 700;
}}
QPushButton#CompactToolBtn:hover {{
    background-color: rgba(242, 183, 5, 36);
    border-color: {GOLD};
}}
QPushButton#CompactToolBtn:focus {{
    border: 1px solid {GOLD};
    outline: none;
}}
QPushButton#SubTabBtn {{
    text-align: center;
    padding: 4px 8px;
    border-radius: 4px;
    background-color: rgba(24, 24, 29, 180);
    border: 1px solid rgba(242, 183, 5, 48);
    color: {TEXT_SECONDARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 600;
}}
QPushButton#SubTabBtn:hover {{
    background-color: rgba(242, 183, 5, 22);
    color: {TEXT_PRIMARY};
}}
QPushButton#SubTabBtn:checked {{
    background-color: rgba(242, 183, 5, 36);
    border: 1px solid {GOLD};
    border-bottom: 2px solid {GOLD};
    color: {GOLD};
    font-weight: 700;
}}
QPushButton#SubTabBtn:focus {{
    border: 1px solid {GOLD};
    outline: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px 0 2px 0;
}}
QScrollBar::handle:vertical {{
    background: rgba(242, 183, 5, 95);
    border-radius: 3px;
    min-height: 22px;
}}
QScrollBar::handle:vertical:hover {{
    background: {GOLD};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0px;
}}
QFrame#LogPanel {{
    background-color: rgba(9, 9, 12, 215);
    border: none;
    border-left: 1px solid rgba(242, 183, 5, 48);
    border-bottom-right-radius: 7px;
}}
QLabel#LogHeader {{
    color: {GOLD};
    font-family: {FONT_MONO};
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.5px;
}}
QLabel#PanelStatus {{
    background-color: rgba(24, 24, 29, 220);
    border: 1px solid rgba(242, 183, 5, 90);
    border-radius: 3px;
    padding: 3px 6px;
    font-family: {FONT_MONO};
    font-size: 9px;
    font-weight: 600;
    color: {GOLD};
}}
QPlainTextEdit#LogText {{
    background-color: rgba(17, 17, 21, 240);
    border: 1px solid rgba(242, 183, 5, 48);
    border-radius: 4px;
    padding: 4px;
    font-family: {FONT_MONO};
    font-size: 9.5px;
    color: {TEXT_PRIMARY};
}}
QLabel#HelpBadge {{
    background-color: {CHARCOAL_CARD};
    border: 1px solid rgba(242, 183, 5, 110);
    border-radius: 8px;
    color: {GOLD};
    font-family: {FONT_MONO};
    font-size: 9.5px;
    font-weight: 700;
}}
QLabel#HelpBadge:hover {{
    background-color: rgba(242, 183, 5, 42);
    border: 1px solid {GOLD};
    color: {GOLD_HOVER};
}}
QToolTip {{
    background-color: {OBSIDIAN};
    color: {TEXT_PRIMARY};
    border: 1px solid {GOLD};
    border-radius: 4px;
    padding: 4px 7px;
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
}}
QPushButton#CollapsibleToggleBtn {{
    background-color: rgba(24, 24, 29, 180);
    border: 1px solid rgba(242, 183, 5, 56);
    border-radius: 4px;
    padding: 4px 8px;
    text-align: left;
    color: {TEXT_SECONDARY};
    font-family: {FONT_BODY};
    font-size: {TYPE_BODY};
    font-weight: 600;
}}
QPushButton#CollapsibleToggleBtn:hover {{
    background-color: rgba(242, 183, 5, 24);
    border-color: {GOLD};
    color: {GOLD_HOVER};
}}
QPushButton#CollapsibleToggleBtn:checked {{
    background-color: rgba(242, 183, 5, 30);
    border-color: rgba(242, 183, 5, 140);
    color: {GOLD};
}}
QPushButton#CollapsibleToggleBtn:focus {{
    border: 1px solid {GOLD};
    outline: none;
}}
QSlider {{
    border: none;
    background: transparent;
}}
QSlider::groove:horizontal:focus {{
    border: 1px solid {GOLD};
}}
QSlider::handle:horizontal:focus {{
    border: 1px solid {GOLD_HOVER};
}}
QSlider::groove:horizontal {{
    background-color: {SURFACE_WELL};
    border: 1px solid rgba(242, 183, 5, 72);
    height: 6px;
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    background-color: rgba(242, 183, 5, 165);
    border: 1px solid {GOLD};
    height: 6px;
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background-color: {GOLD};
    border: 1px solid {GOLD_DARK_TEXT};
    width: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}
QSlider::handle:horizontal:hover {{
    background-color: {GOLD_HOVER};
    border-color: {GOLD};
}}
"""


def build_dark_palette() -> QPalette:
    """Build an explicit Obsidian/Gold palette so OS light/dark overrides never bleed into popups."""
    palette = QPalette()
    surface_obsidian = QColor(OBSIDIAN)
    surface_card = QColor(CHARCOAL_CARD)
    text_bone = QColor(TEXT_PRIMARY)
    gold_color = QColor(GOLD)
    dark_text = QColor(GOLD_DARK_TEXT)

    palette.setColor(QPalette.ColorRole.Window, surface_obsidian)
    palette.setColor(QPalette.ColorRole.Base, QColor(INPUT_WELL))
    palette.setColor(QPalette.ColorRole.AlternateBase, surface_card)
    palette.setColor(QPalette.ColorRole.Button, surface_card)
    palette.setColor(QPalette.ColorRole.ToolTipBase, surface_obsidian)

    palette.setColor(QPalette.ColorRole.Text, text_bone)
    palette.setColor(QPalette.ColorRole.WindowText, text_bone)
    palette.setColor(QPalette.ColorRole.ButtonText, text_bone)
    palette.setColor(QPalette.ColorRole.ToolTipText, text_bone)
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_MUTED))

    palette.setColor(QPalette.ColorRole.Highlight, gold_color)
    palette.setColor(QPalette.ColorRole.HighlightedText, dark_text)
    return palette


def apply_app_font(app: QApplication | None) -> None:
    """Apply the default monospace font to the QApplication instance."""
    if app is None:
        return
    font = QFont("Cascadia Mono", 9)
    font.setStyleHint(QFont.StyleHint.Monospace)
    if app.font() != font:
        app.setFont(font)


def apply_app_theme(app: QApplication | None, qss: str | None = None) -> None:
    """Apply Fusion style, dark Limbus palette, monospace font, and optional stylesheet."""
    if app is None:
        return
    current_style = app.style()
    style_cls = current_style.metaObject().className() if current_style is not None else ""
    already_fusion = (
        current_style is not None and current_style.name().lower() == "fusion"
    ) or (
        style_cls == "QStyleSheetStyle" and app.property("_la_fusion_applied") is True
    )
    if not already_fusion:
        app.setStyle("Fusion")
    if app.property("_la_fusion_applied") is not True:
        app.setProperty("_la_fusion_applied", True)
    palette = build_dark_palette()
    if app.palette() != palette:
        app.setPalette(palette)
    apply_app_font(app)
    if qss and app.styleSheet() != qss:
        app.setStyleSheet(qss)


def apply_no_focus(widget: QWidget) -> None:
    """Disable focus policy so clickable controls never draw dotted focus rings."""
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def apply_focus_policy_accessible(widget: QWidget) -> None:
    """Enable keyboard TabFocus on interactive controls while keeping pointer clicks clean."""
    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)


def make_hairline(
    orientation: str | QWidget = "horizontal",
    parent: QWidget | None = None,
) -> QFrame:
    """Create a 1px horizontal or vertical hairline separator."""
    if isinstance(orientation, QWidget):
        parent = orientation
        orientation = "horizontal"

    line = QFrame(parent)
    line.setFrameShape(QFrame.Shape.NoFrame)
    if orientation == "horizontal":
        line.setObjectName("HairlineH")
        line.setFixedHeight(1)
    elif orientation == "vertical":
        line.setObjectName("HairlineV")
        line.setFixedWidth(1)
    else:
        raise ValueError(f"Unsupported hairline orientation: {orientation!r}")
    return line


def make_eyebrow_label(text: str, parent: QWidget | None = None) -> QLabel:
    """Create a subtle uppercase category eyebrow label encoding the subsystem layer."""
    label = QLabel(text.strip().upper(), parent)
    label.setObjectName("SectionEyebrow")
    return label


def make_section_card(
    title: str,
    parent: QWidget | None = None,
) -> tuple[QFrame, QVBoxLayout]:
    """Create a section card with an uppercase Limbus Gold title and 1px hairline divider."""
    card = QFrame(parent)
    card.setObjectName("SectionCard")
    body = QVBoxLayout(card)
    body.setContentsMargins(SPACE_MD - 1, SPACE_SM, SPACE_MD - 1, SPACE_MD - 2)
    body.setSpacing(SPACE_SM - 1)

    title_lbl = QLabel(title.upper(), card)
    title_lbl.setObjectName("SectionTitle")
    body.addWidget(title_lbl)

    divider = make_hairline("horizontal", card)
    divider.setObjectName("SectionDivider")
    body.addWidget(divider)
    return card, body


def make_section_card_with_eyebrow(
    title: str,
    eyebrow: str = "",
    parent: QWidget | None = None,
) -> tuple[QFrame, QVBoxLayout]:
    """Create a section card with an optional uppercase eyebrow above the section title."""
    card = QFrame(parent)
    card.setObjectName("SectionCard")
    body = QVBoxLayout(card)
    body.setContentsMargins(SPACE_MD, SPACE_SM, SPACE_MD, SPACE_MD - 2)
    body.setSpacing(SPACE_XS)

    if eyebrow.strip():
        body.addWidget(make_eyebrow_label(eyebrow, card))

    title_lbl = QLabel(title.upper(), card)
    title_lbl.setObjectName("SectionTitle")
    body.addWidget(title_lbl)

    divider = make_hairline("horizontal", card)
    divider.setObjectName("SectionDivider")
    body.addWidget(divider)
    return card, body

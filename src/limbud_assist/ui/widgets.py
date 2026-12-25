"""Reusable shared PySide6 widgets for RhineLimCom."""

from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Any

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.ui.theme import (
    ACCENT_WARN,
    HEADER_HEIGHT,
    REDUCED_MOTION,
    SPACE_SM,
    SPACE_XS,
    apply_no_focus,
)


def escape_qt_mnemonic(text: str) -> str:
    """Escape literal ampersands for Qt labels/buttons without doubling already-escaped pairs."""
    return re.sub(r"(?<!&)&(?!&)", "&&", text)


class DraggableHeaderBar(QFrame):
    """Custom frameless title bar with status badge, minimize, and close buttons."""

    minimize_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._drag_offset: QPoint | None = None
        self.setObjectName("HeaderBar")
        self.setFixedHeight(HEADER_HEIGHT)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 6, 0)
        layout.setSpacing(6)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("HeaderTitle")
        layout.addWidget(self.title_label)

        self.status_badge = QLabel("BRIDGE: OFFLINE", self)
        self.status_badge.setObjectName("HeaderStatusBadge")
        self.status_badge.setProperty("status", "idle")
        layout.addWidget(self.status_badge)
        layout.addStretch(1)

        self.min_btn = QPushButton("\u2212", self)
        self.min_btn.setObjectName("WindowCtrlBtn")
        self.min_btn.setFixedSize(24, 22)
        apply_no_focus(self.min_btn)
        self.min_btn.clicked.connect(self._on_minimize)
        layout.addWidget(self.min_btn)

        self.close_btn = QPushButton("X", self)
        self.close_btn.setObjectName("WindowCtrlBtn")
        self.close_btn.setProperty("closeBtn", "true")
        self.close_btn.setFixedSize(24, 22)
        apply_no_focus(self.close_btn)
        self.close_btn.clicked.connect(self._on_close)
        layout.addWidget(self.close_btn)

    def set_status(self, text: str, *, ok: bool | None = None) -> None:
        """Update the header bridge status badge text and style state."""
        self.status_badge.setText(text)
        state = "ok" if ok is True else ("error" if ok is False else "idle")
        self.status_badge.setProperty("status", state)
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)

    def _on_minimize(self) -> None:
        self.minimize_clicked.emit()
        win = self.window()
        if win is not None:
            win.showMinimized()

    def _on_close(self) -> None:
        self.close_clicked.emit()
        win = self.window()
        if win is not None:
            win.close()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win is not None:
                self._drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            win = self.window()
            if win is not None:
                win.move(event.globalPosition().toPoint() - self._drag_offset)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class NoWheelComboBox(QComboBox):
    """QComboBox that ignores mouse wheel events when its popup menu is closed."""

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.view().isVisible():
            super().wheelEvent(event)
            return
        event.ignore()


class NoWheelSlider(QSlider):
    """QSlider that ignores mouse wheel events so scrolling parent containers won't alter values."""

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt override
        event.ignore()


class MarkedNoWheelSlider(NoWheelSlider):
    """NoWheelSlider that paints subtle amber tick markers at configured warn positions."""

    def __init__(
        self,
        orientation: Qt.Orientation | QWidget | None = Qt.Orientation.Horizontal,
        parent: QWidget | None = None,
        *,
        warn_markers: Sequence[int] = (),
    ) -> None:
        if isinstance(orientation, QWidget):
            parent = orientation
            orientation = Qt.Orientation.Horizontal
        elif orientation is None:
            orientation = Qt.Orientation.Horizontal
        super().__init__(orientation, parent)
        self._warn_markers: list[int] = [int(v) for v in warn_markers]

    def warn_markers(self) -> list[int]:
        """Return configured integer warn-marker positions."""
        return list(self._warn_markers)

    def set_warn_markers(self, values: Sequence[int]) -> None:
        """Update warn-marker positions and repaint the slider groove."""
        self._warn_markers = [int(v) for v in values]
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().paintEvent(event)
        min_val = self.minimum()
        max_val = self.maximum()
        if not self._warn_markers or max_val <= min_val:
            return

        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        style = self.style()
        groove_rect = style.subControlRect(
            QStyle.ComplexControl.CC_Slider,
            opt,
            QStyle.SubControl.SC_SliderGroove,
            self,
        )
        handle_rect = style.subControlRect(
            QStyle.ComplexControl.CC_Slider,
            opt,
            QStyle.SubControl.SC_SliderHandle,
            self,
        )
        if not groove_rect.isValid():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(ACCENT_WARN))
        pen.setWidth(2)
        painter.setPen(pen)

        is_horizontal = self.orientation() == Qt.Orientation.Horizontal
        if is_horizontal:
            span = max(1, groove_rect.width() - handle_rect.width())
            y_top = max(1, groove_rect.top() - 2)
            y_bottom = min(self.height() - 2, groove_rect.bottom() + 2)
            for raw in self._warn_markers:
                if not (min_val <= raw <= max_val):
                    continue
                pos = QStyle.sliderPositionFromValue(
                    min_val,
                    max_val,
                    raw,
                    span,
                    opt.upsideDown,
                )
                x = groove_rect.x() + handle_rect.width() // 2 + pos
                painter.drawLine(x, y_top, x, y_bottom)
        else:
            span = max(1, groove_rect.height() - handle_rect.height())
            x_left = max(1, groove_rect.left() - 2)
            x_right = min(self.width() - 2, groove_rect.right() + 2)
            for raw in self._warn_markers:
                if not (min_val <= raw <= max_val):
                    continue
                pos = QStyle.sliderPositionFromValue(
                    min_val,
                    max_val,
                    raw,
                    span,
                    opt.upsideDown,
                )
                y = groove_rect.y() + handle_rect.height() // 2 + pos
                painter.drawLine(x_left, y, x_right, y)
        painter.end()


class PriorityListEditor(QWidget):
    """Checkable, reorderable priority list with Up/Down buttons and changed signal."""

    changed = Signal()

    def __init__(
        self,
        items: Sequence[tuple[str, str, bool] | tuple[str, bool] | dict[str, Any]] = (),
        parent: QWidget | None = None,
        *,
        removable: bool = False,
    ) -> None:
        super().__init__(parent)
        self._updating = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.list_widget = QListWidget(self)
        self.list_widget.setMinimumHeight(96)
        self.list_widget.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.list_widget, 1)

        btn_col = QVBoxLayout()
        btn_col.setContentsMargins(0, 0, 0, 0)
        btn_col.setSpacing(4)

        self.up_btn = QPushButton("▲", self)
        self.up_btn.setObjectName("CompactToolBtn")
        self.up_btn.setFixedSize(24, 24)
        apply_no_focus(self.up_btn)
        self.up_btn.clicked.connect(lambda: self._move_selected(-1))

        self.down_btn = QPushButton("▼", self)
        self.down_btn.setObjectName("CompactToolBtn")
        self.down_btn.setFixedSize(24, 24)
        apply_no_focus(self.down_btn)
        self.down_btn.clicked.connect(lambda: self._move_selected(1))

        btn_col.addWidget(self.up_btn)
        btn_col.addWidget(self.down_btn)

        if removable:
            self.remove_btn = QPushButton("×", self)
            self.remove_btn.setObjectName("CompactToolBtn")
            self.remove_btn.setFixedSize(24, 24)
            apply_no_focus(self.remove_btn)
            self.remove_btn.clicked.connect(self._remove_selected)
            btn_col.addWidget(self.remove_btn)

        btn_col.addStretch(1)
        layout.addLayout(btn_col)

        if items:
            self.set_items(list(items))

    def _normalize_item(self, raw: tuple[str, str, bool] | tuple[str, bool] | dict[str, Any]) -> tuple[str, str, bool]:
        if isinstance(raw, dict):
            key = str(raw.get("key", raw.get("id", raw.get("label", ""))))
            label = str(raw.get("label", raw.get("name", key)))
            checked = bool(raw.get("checked", raw.get("enabled", True)))
            return key, label, checked
        if len(raw) == 3:
            key, label, checked = raw
            return str(key), str(label), bool(checked)
        if len(raw) == 2:
            label, checked = raw
            return str(label), str(label), bool(checked)
        raise ValueError(f"Unsupported PriorityListEditor item format: {raw!r}")

    def set_items(
        self,
        items: Sequence[tuple[str, str, bool] | tuple[str, bool] | dict[str, Any]],
        tooltips: dict[str, str] | None = None,
    ) -> None:
        """Replace list contents cleanly without emitting intermediate change signals."""
        self._updating = True
        try:
            self.list_widget.clear()
            for raw in items:
                key, label, checked = self._normalize_item(raw)
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                if tooltips and (key in tooltips or label in tooltips):
                    item.setToolTip(tooltips.get(key) or tooltips.get(label, ""))
                self.list_widget.addItem(item)
            if self.list_widget.count() > 0:
                self.list_widget.setCurrentRow(0)
        finally:
            self._updating = False

    def get_items(self) -> list[tuple[str, str, bool]]:
        """Return ordered `(key, label, checked)` tuples."""
        out: list[tuple[str, str, bool]] = []
        for idx in range(self.list_widget.count()):
            item = self.list_widget.item(idx)
            if item is None:
                continue
            key = item.data(Qt.ItemDataRole.UserRole)
            label = item.text()
            checked = item.checkState() == Qt.CheckState.Checked
            out.append((str(key if key is not None else label), label, checked))
        return out

    def checked_keys(self) -> list[str]:
        """Return ordered keys for all checked items."""
        return [key for key, _, checked in self.get_items() if checked]

    def checked_labels(self) -> list[str]:
        """Return ordered display labels for all checked items."""
        return [label for _, label, checked in self.get_items() if checked]

    def add_item(self, key: str, label: str | None = None, *, checked: bool = True, tooltip: str = "") -> bool:
        """Append a new item if its key is not already present."""
        display = label if label is not None else key
        for existing_key, _, _ in self.get_items():
            if existing_key == key:
                return False
        self._updating = True
        try:
            item = QListWidgetItem(display)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            if tooltip:
                item.setToolTip(tooltip)
            self.list_widget.addItem(item)
        finally:
            self._updating = False
        self.changed.emit()
        return True

    def _on_item_changed(self, _item: QListWidgetItem) -> None:
        if not self._updating:
            self.changed.emit()

    def _move_selected(self, delta: int) -> None:
        row = self.list_widget.currentRow()
        if row < 0:
            return
        target = row + delta
        if target < 0 or target >= self.list_widget.count():
            return
        self._updating = True
        try:
            item = self.list_widget.takeItem(row)
            self.list_widget.insertItem(target, item)
            self.list_widget.setCurrentRow(target)
        finally:
            self._updating = False
        self.changed.emit()

    def _remove_selected(self) -> None:
        row = self.list_widget.currentRow()
        if row < 0:
            return
        self._updating = True
        try:
            self.list_widget.takeItem(row)
            remaining = self.list_widget.count()
            self.list_widget.setCurrentRow(min(row, remaining - 1) if remaining > 0 else -1)
        finally:
            self._updating = False
        self.changed.emit()


class _FlowLayout(QLayout):
    """Left-to-right wrapping layout so pill tabs never crush narrower than their text."""

    def __init__(self, parent: QWidget | None = None, *, spacing: int = 5) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacing = spacing

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 - Qt override
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt override
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 - Qt override
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def spacing(self) -> int:
        return self._spacing

    def setSpacing(self, spacing: int) -> None:  # noqa: N802 - Qt override
        self._spacing = max(0, int(spacing))
        self.invalidate()

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 - Qt override
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt override
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt override
        return self._do_layout(QRect(0, 0, max(1, width), 0), apply_geometry=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt override
        super().setGeometry(rect)
        self._do_layout(rect, apply_geometry=True)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt override
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.sizeHint())
        left, top, right, bottom = self.getContentsMargins()
        return size + QSize(left + right, top + bottom)

    def _do_layout(self, rect: QRect, *, apply_geometry: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        eff = rect.adjusted(left, top, -right, -bottom)
        x = eff.x()
        y = eff.y()
        line_height = 0
        space = self._spacing

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + space
            if next_x - space > eff.right() + 1 and line_height > 0:
                x = eff.x()
                y = y + line_height + space
                next_x = x + hint.width() + space
                line_height = 0
            if apply_geometry:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())

        return (y + line_height - rect.y() + bottom) if self._items else (top + bottom)


class SubTabBar(QWidget):
    """Gold-underlined pill toggle strip emitting `tab_changed(int)` on selection."""

    tab_changed = Signal(int)

    def __init__(self, tabs: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons: list[QPushButton] = []

        layout = _FlowLayout(self, spacing=5)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        for idx, title in enumerate(tabs):
            btn = QPushButton(escape_qt_mnemonic(title), self)
            btn.setObjectName("SubTabBtn")
            btn.setCheckable(True)
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            apply_no_focus(btn)
            self._group.addButton(btn, idx)
            self.buttons.append(btn)
            layout.addWidget(btn)

        self._group.idClicked.connect(self.tab_changed.emit)

        if self.buttons:
            self.buttons[0].setChecked(True)

    def current_index(self) -> int:
        """Return currently active tab index (or -1 if empty)."""
        return self._group.checkedId()

    def set_active(self, index: int) -> None:
        """Activate tab at `index` and emit `tab_changed` when valid."""
        if not (0 <= index < len(self.buttons)):
            return
        self.buttons[index].setChecked(True)
        self.tab_changed.emit(index)


class HelpBadge(QLabel):
    """Compact 16x16 circular '?' badge showing instant hover help tooltip."""

    def __init__(self, help_text: str, parent: QWidget | None = None) -> None:
        super().__init__("?", parent)
        self._help_text = help_text
        self.setObjectName("HelpBadge")
        self.setFixedSize(16, 16)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        apply_no_focus(self)
        self.setToolTip(help_text)

    def help_text(self) -> str:
        """Return the configured help tooltip text."""
        return self._help_text

    def set_help_text(self, text: str) -> None:
        """Update the help tooltip text shown on hover."""
        self._help_text = text
        self.setToolTip(text)

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._help_text:
            QToolTip.showText(
                self.mapToGlobal(QPoint(self.width() + 4, 0)),
                self._help_text,
                self,
            )
        super().enterEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._help_text and event.button() == Qt.MouseButton.LeftButton:
            QToolTip.showText(
                self.mapToGlobal(QPoint(self.width() + 4, 0)),
                self._help_text,
                self,
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        QToolTip.hideText()
        super().leaveEvent(event)


def make_help_badge(help_text: str, parent: QWidget | None = None) -> HelpBadge:
    """Create a 16x16 '?' HelpBadge with the given tooltip text."""
    return HelpBadge(help_text, parent)


def make_feature_label_row(
    friendly_name: str,
    help_text: str,
    parent: QWidget | None = None,
) -> QWidget:
    """Create a tight horizontal row pairing a plain-language label with a 16x16 HelpBadge."""
    container = QWidget(parent)
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACE_XS)

    title_lbl = QLabel(friendly_name, container)
    title_lbl.setObjectName("FeatureRowTitle")
    badge = make_help_badge(help_text, container)

    layout.addWidget(title_lbl)
    layout.addWidget(badge)
    layout.addStretch(1)
    return container


def wrap_with_help(
    widget: QWidget,
    help_text: str,
    parent: QWidget | None = None,
) -> QWidget:
    """Wrap `widget` alongside a compact HelpBadge in a tight horizontal container."""
    container = QWidget(parent if parent is not None else widget.parentWidget())
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)

    badge = make_help_badge(help_text, container)
    if isinstance(widget, QCheckBox):
        layout.addWidget(widget)
        layout.addWidget(badge)
        layout.addStretch(1)
    else:
        layout.addWidget(widget, 1)
        layout.addWidget(badge)
    return container


class CollapsibleSection(QWidget):
    """Collapsible disclosure container keeping child widgets instantiated when collapsed."""

    toggled = Signal(bool)

    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        *,
        expanded: bool = False,
    ) -> None:
        super().__init__(parent)
        self._title = title

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 0)
        root.setSpacing(4)

        self.toggle_btn = QPushButton(self)
        self.toggle_btn.setObjectName("CollapsibleToggleBtn")
        self.toggle_btn.setCheckable(True)
        apply_no_focus(self.toggle_btn)
        root.addWidget(self.toggle_btn)

        self.content_widget = QWidget(self)
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(10, 4, 0, 2)
        self.content_layout.setSpacing(6)
        root.addWidget(self.content_widget)

        self.toggle_btn.setChecked(bool(expanded))
        self._apply_state(bool(expanded))
        self.toggle_btn.toggled.connect(self._on_toggled)

    def is_expanded(self) -> bool:
        """Return whether the collapsible section body is currently expanded."""
        return self.toggle_btn.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        """Expand or collapse the section cleanly."""
        target = bool(expanded)
        if self.toggle_btn.isChecked() != target:
            self.toggle_btn.setChecked(target)
        else:
            self._apply_state(target)

    def _on_toggled(self, checked: bool) -> None:
        self._apply_state(checked)
        self.toggled.emit(checked)

    def _apply_state(self, expanded: bool) -> None:
        chevron = "▾" if expanded else "▸"
        self.toggle_btn.setText(f"{chevron} {escape_qt_mnemonic(self._title)}")
        self.content_widget.setVisible(expanded)


class BattleLogFlowWidget(QFrame):
    """Restrained 4-stage battle-log pipeline strip encoding Capture -> Transform -> Invariants -> Upload."""

    STAGES: tuple[str, ...] = ("Capture", "Transform", "Invariants", "Upload")
    _STAGE_TOOLTIPS: dict[str, str] = {
        "Capture": "Captures raw combat events from the game bridge.",
        "Transform": "Applies configured privacy/sanitization transforms to payloads.",
        "Invariants": "Verifies canonical payload invariants before dispatch.",
        "Upload": "Ships verified battle-log batches to the configured endpoint.",
    }
    _DEFAULT_SUMMARIES: dict[str, str] = {
        "idle": "Pipeline idle — awaiting capture or dry-run.",
        "ok": "Pipeline healthy.",
        "warn": "Pipeline active with warnings.",
        "error": "Pipeline blocked or failed.",
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BattleLogFlowBar")
        self._reduced_motion = REDUCED_MOTION
        self._status = "idle"
        self._stage_tones: dict[str, str] = {stage: "idle" for stage in self.STAGES}
        self._stage_chips: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_SM + 2, SPACE_SM, SPACE_SM + 2, SPACE_SM)
        root.setSpacing(SPACE_XS)

        strip = QHBoxLayout()
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(SPACE_XS)

        for idx, stage in enumerate(self.STAGES):
            if idx > 0:
                arrow = QLabel("→", self)
                arrow.setObjectName("BattleLogStageArrow")
                strip.addWidget(arrow)
            chip = QLabel(stage, self)
            chip.setObjectName("BattleLogStageChip")
            chip.setProperty("tone", "idle")
            chip.setToolTip(self._STAGE_TOOLTIPS[stage])
            self._stage_chips[stage] = chip
            strip.addWidget(chip)

        strip.addStretch(1)
        root.addLayout(strip)

        self.summary_label = QLabel(self._DEFAULT_SUMMARIES["idle"], self)
        self.summary_label.setObjectName("BattleLogFlowSummary")
        self.summary_label.setWordWrap(False)
        root.addWidget(self.summary_label)

        self.set_state("idle")

    @staticmethod
    def _normalize_status(status: str) -> str:
        norm = (status or "idle").strip().lower()
        if norm in {"ok", "ready", "active", "synced", "healthy", "running"}:
            return "ok"
        if norm in {"warn", "warning", "degraded", "partial", "caution"}:
            return "warn"
        if norm in {"error", "failed", "fail", "blocked", "tripped"}:
            return "error"
        return "idle"

    def set_state(
        self,
        status: str,
        summary: str = "",
        *,
        sanitize_active: bool = False,
        fail_closed: bool = False,
    ) -> None:
        """Update stage tones and single-line readout without animations."""
        norm = self._normalize_status(status)
        self._status = norm

        if norm == "idle":
            tones = {stage: "idle" for stage in self.STAGES}
        elif norm == "ok":
            tones = {
                "Capture": "ok",
                "Transform": "ok" if sanitize_active else "idle",
                "Invariants": "ok" if fail_closed else "idle",
                "Upload": "ok",
            }
        elif norm == "warn":
            tones = {
                "Capture": "ok",
                "Transform": "ok" if sanitize_active else "warn",
                "Invariants": "ok" if fail_closed else "warn",
                "Upload": "warn",
            }
        else:  # error
            tones = {
                "Capture": "ok",
                "Transform": "ok" if sanitize_active else "idle",
                "Invariants": "error" if fail_closed else "warn",
                "Upload": "error",
            }

        self._stage_tones = tones
        for stage, chip in self._stage_chips.items():
            tone = tones[stage]
            if chip.property("tone") != tone:
                chip.setProperty("tone", tone)
                chip.style().unpolish(chip)
                chip.style().polish(chip)

        readout = summary.strip() if summary else self._DEFAULT_SUMMARIES[norm]
        self.summary_label.setText(readout)

    def stages(self) -> dict[str, str]:
        """Return ordered mapping of stage name -> tone ('ok' | 'warn' | 'error' | 'idle')."""
        return dict(self._stage_tones)

    def summary_text(self) -> str:
        """Return the single-line pipeline status readout text."""
        return self.summary_label.text()


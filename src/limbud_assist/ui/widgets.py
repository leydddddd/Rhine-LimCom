"""Reusable shared PySide6 widgets for LimbudAssist."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from limbud_assist.ui.theme import HEADER_HEIGHT, apply_no_focus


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

        self.min_btn = QPushButton("_", self)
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


class SubTabBar(QWidget):
    """Gold-underlined pill toggle strip emitting `tab_changed(int)` on selection."""

    tab_changed = Signal(int)

    def __init__(self, tabs: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons: list[QPushButton] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        for idx, title in enumerate(tabs):
            btn = QPushButton(title, self)
            btn.setObjectName("SubTabBtn")
            btn.setCheckable(True)
            apply_no_focus(btn)
            self._group.addButton(btn, idx)
            self.buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch(1)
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

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        QToolTip.hideText()
        super().leaveEvent(event)


def make_help_badge(help_text: str, parent: QWidget | None = None) -> HelpBadge:
    """Create a 16x16 '?' HelpBadge with the given tooltip text."""
    return HelpBadge(help_text, parent)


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
        self.toggle_btn.setText(f"{chevron} {self._title}")
        self.content_widget.setVisible(expanded)


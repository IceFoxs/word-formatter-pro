"""Reusable widgets for the PySide6 UI."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QTextOption
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class WheelSafeComboBox(QComboBox):
    """Combo box that ignores mouse-wheel events so page scrolling never edits it."""

    def wheelEvent(self, event):  # noqa: N802 (Qt naming)
        event.ignore()


class PlaceholderListWidget(QListWidget):
    """QListWidget with centered placeholder text and native file drag & drop."""

    filesDropped = Signal(list)

    def __init__(self, placeholder: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._placeholder = placeholder
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setUniformItemSizes(True)
        self.setWordWrap(False)

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.viewport().update()

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if self.count() == 0 and self._placeholder:
            painter = QPainter(self.viewport())
            painter.setPen(self.palette().placeholderText().color())
            font = painter.font()
            font.setPointSizeF(max(11.0, font.pointSizeF()))
            painter.setFont(font)
            option = QTextOption()
            option.setAlignment(Qt.AlignmentFlag.AlignCenter)
            option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            rect = self.viewport().rect().adjusted(24, 24, -24, -24)
            painter.drawText(rect, self._placeholder, option)
            painter.end()

    def _has_local_files(self, event) -> bool:
        mime = event.mimeData()
        if not mime or not mime.hasUrls():
            return False
        return any(url.isLocalFile() for url in mime.urls())

    def dragEnterEvent(self, event):  # noqa: N802
        if self._has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):  # noqa: N802
        if self._has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):  # noqa: N802
        if not self._has_local_files(event):
            event.ignore()
            return
        paths: List[str] = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        if paths:
            self.filesDropped.emit(paths)


class ElidedLabel(QLabel):
    """Single-line label that middle-elides text; full text stays in tooltip."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.setFullText(text)

    def setFullText(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        self._apply_elide()

    def fullText(self) -> str:
        return self._full_text

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        metrics = self.fontMetrics()
        width = max(0, self.width() - 2)
        super().setText(metrics.elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, width))


class HelpBadge(QPushButton):
    def __init__(self, tooltip: str = "", parent: Optional[QWidget] = None):
        super().__init__("?", parent)
        self.setObjectName("HelpBadge")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if tooltip:
            self.setToolTip(tooltip)


class CardFrame(QFrame):
    def __init__(self, parent: Optional[QWidget] = None, padding: int = 14, spacing: int = 10):
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(spacing)

    @property
    def body(self) -> QVBoxLayout:
        return self._layout


def make_hline(parent: Optional[QWidget] = None) -> QFrame:
    line = QFrame(parent)
    line.setObjectName("HLine")
    line.setFrameShape(QFrame.Shape.NoFrame)
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    line.setFixedHeight(1)
    return line


class SectionHeader(QWidget):
    def __init__(self, title: str, help_text: str, on_help_click, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(6)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        bar = QFrame(self)
        bar.setObjectName("SectionBar")
        bar.setFixedSize(4, 15)
        row.addWidget(bar)
        label = QLabel(title, self)
        label.setObjectName("SectionTitle")
        row.addWidget(label)
        if help_text:
            badge = HelpBadge(help_text, self)
            badge.clicked.connect(lambda: on_help_click(f"{title} - 识别规则", help_text))
            row.addWidget(badge)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(make_hline(self))


class _ClickableHeader(QWidget):
    """Header bar that toggles its section when clicked."""

    clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("SectionHeader")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class CollapsibleSection(QWidget):
    """A parameter section with a clickable header that folds/unfolds its body."""

    def __init__(
        self,
        title: str,
        help_text: str,
        on_help_click,
        parent: Optional[QWidget] = None,
        expanded: bool = True,
    ):
        super().__init__(parent)
        self.setObjectName("Section")
        self._title = title
        self._expanded = bool(expanded)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.header = _ClickableHeader(self)
        header_layout = QVBoxLayout(self.header)
        header_layout.setContentsMargins(0, 4, 0, 0)
        header_layout.setSpacing(6)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        self.caret = QLabel("▾", self.header)
        self.caret.setObjectName("SectionCaret")
        self.caret.setFixedWidth(12)
        self.caret.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.caret)
        bar = QFrame(self.header)
        bar.setObjectName("SectionBar")
        bar.setFixedSize(4, 15)
        row.addWidget(bar)
        label = QLabel(title, self.header)
        label.setObjectName("SectionTitle")
        row.addWidget(label)
        if help_text:
            badge = HelpBadge(help_text, self.header)
            badge.clicked.connect(lambda: on_help_click(f"{title} - 识别规则", help_text))
            row.addWidget(badge)
        row.addStretch(1)
        header_layout.addLayout(row)
        header_layout.addWidget(make_hline(self.header))
        self.header.clicked.connect(self.toggle)
        root.addWidget(self.header)

        self.content = QWidget(self)
        self.content.setObjectName("SectionContent")
        self.grid = QGridLayout(self.content)
        self.grid.setContentsMargins(0, 2, 0, 2)
        self.grid.setHorizontalSpacing(9)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(3, 1)
        self.grid.setColumnStretch(5, 1)
        root.addWidget(self.content)
        self.set_expanded(expanded)

    @property
    def expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.content.setVisible(self._expanded)
        self.caret.setText("▾" if self._expanded else "▸")
        self.header.setToolTip("点击折叠此分区" if self._expanded else "点击展开此分区")
        self.header.setAccessibleName(f"{self._title} - {'已展开' if self._expanded else '已折叠'}")


class ToggleSwitch(QAbstractButton):
    """iOS-style animated-free toggle switch following the active QPalette."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        palette = self.palette()
        enabled = self.isEnabled()
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() / 2.0
        if self.isChecked():
            track = palette.color(QPalette.ColorRole.Highlight)
            if not enabled:
                track.setAlpha(120)
        else:
            track = palette.color(QPalette.ColorRole.Mid)
            if not enabled:
                track.setAlpha(110)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(rect, radius, radius)

        knob_size = self.height() - 6.0
        knob_x = (self.width() - knob_size - 3.0) if self.isChecked() else 3.0
        knob = QRectF(knob_x, 3.0, knob_size, knob_size)
        knob_color = QColor("#FFFFFF")
        if not enabled:
            knob_color.setAlpha(210)
        painter.setBrush(knob_color)
        painter.drawEllipse(knob)
        painter.end()

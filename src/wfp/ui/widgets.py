"""Reusable widgets for the PySide6 UI."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPolygonF, QTextOption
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


class TrafficLightButton(QAbstractButton):
    """自绘的红黄绿窗口控制圆点（关闭 / 最小化 / 缩放），不依赖系统标题栏。"""

    # kind -> (常态色, 按下色)
    COLORS = {
        "close": ("#FF5F57", "#E0443E"),
        "minimize": ("#FEBC2E", "#DEA123"),
        "zoom": ("#28C840", "#1FAD33"),
    }
    # 悬停时圆点内显示的深色符号颜色
    GLYPH_COLORS = {
        "close": "#5A0E0A",
        "minimize": "#5C3C00",
        "zoom": "#0B3A10",
    }
    INACTIVE_COLOR = "#D2D5DB"
    LABELS = {"close": "关闭", "minimize": "最小化", "zoom": "缩放"}

    def __init__(self, kind: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(14, 14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        label = self.LABELS.get(kind, kind)
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def _is_active(self) -> bool:
        window = self.window()
        # 未显示（如离屏测试）或窗口处于激活状态时按激活态着色
        return window is None or not window.isVisible() or window.isActiveWindow()

    def _circle_color(self) -> QColor:
        if not self.isEnabled() or not self._is_active():
            return QColor(self.INACTIVE_COLOR)
        base, pressed = self.COLORS.get(self.kind, ("#9AA4B2", "#7A8696"))
        return QColor(pressed if self.isDown() else base)

    def _draw_glyph(self, painter: QPainter) -> None:
        color = QColor(self.GLYPH_COLORS.get(self.kind, "#333333"))
        cx = cy = self.width() / 2.0
        if self.kind == "zoom":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(cx - 3.2, cy - 0.9),
                        QPointF(cx - 3.2, cy - 3.2),
                        QPointF(cx - 0.9, cy - 3.2),
                    ]
                )
            )
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(cx + 3.2, cy + 0.9),
                        QPointF(cx + 3.2, cy + 3.2),
                        QPointF(cx + 0.9, cy + 3.2),
                    ]
                )
            )
            return
        pen = QPen(color)
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        if self.kind == "close":
            painter.drawLine(QPointF(cx - 2.7, cy - 2.7), QPointF(cx + 2.7, cy + 2.7))
            painter.drawLine(QPointF(cx - 2.7, cy + 2.7), QPointF(cx + 2.7, cy - 2.7))
        else:  # minimize
            painter.drawLine(QPointF(cx - 2.9, cy), QPointF(cx + 2.9, cy))

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._circle_color())
        painter.drawEllipse(QRectF(1.0, 1.0, 12.0, 12.0))
        if (self.underMouse() or self.isDown()) and self.isEnabled() and self._is_active():
            self._draw_glyph(painter)
        painter.end()

    def enterEvent(self, event):  # noqa: N802 (Qt naming)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802 (Qt naming)
        self.update()
        super().leaveEvent(event)


class WindowRoot(QWidget):
    """无边框圆角窗口的根容器：按当前主题自绘圆角背景与 1px 边框。

    透明背景的顶层窗口（``WA_TranslucentBackground``）会把 ``Window`` 调色板角色
    清成透明，因此这里不依赖 QSS 的 ``palette(window)``，而是直接按主题令牌绘制。
    """

    def __init__(self, parent: Optional[QWidget] = None, radius: float = 10.0):
        super().__init__(parent)
        self._radius = float(radius)

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        from .theme import current_theme_mode, tokens_for

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = tokens_for(current_theme_mode())
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(tokens.get("border", "#E3E9F2")), 1.0))
        painter.setBrush(QColor(tokens.get("app_bg", "#F2F5FA")))
        painter.drawRoundedRect(rect, self._radius, self._radius)
        painter.end()


class WindowControls(QWidget):
    """标题栏左侧的一组窗口控制按钮：关闭（红）、最小化（黄）、缩放（绿）。"""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.close_btn = TrafficLightButton("close", self)
        self.min_btn = TrafficLightButton("minimize", self)
        self.zoom_btn = TrafficLightButton("zoom", self)
        for button in (self.close_btn, self.min_btn, self.zoom_btn):
            layout.addWidget(button)
        self.setFixedHeight(14)

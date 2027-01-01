"""Reusable widgets for the PySide6 UI."""

from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette, QPen, QPolygonF, QTextOption
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QSplitterHandle,
    QVBoxLayout,
    QWidget,
)


from ..i18n import tr

_COMBO_ARROW_CACHE: dict = {}


def _combo_arrow_pixmap(color: str, dpr: float, size: int = 12) -> QPixmap:
    """Render the chevron SVG for a combo drop-down, cached per color / dpr / size."""
    key = (str(color).lower(), round(float(dpr), 2), size)
    pixmap = _COMBO_ARROW_CACHE.get(key)
    if pixmap is None:
        from .theme import render_svg_pixmap

        if len(_COMBO_ARROW_CACHE) > 160:
            _COMBO_ARROW_CACHE.clear()
        pixmap = render_svg_pixmap("arrow_down.svg", size, size, dpr, color=color)
        _COMBO_ARROW_CACHE[key] = pixmap
    return pixmap


class WheelSafeComboBox(QComboBox):
    """Combo box that ignores mouse-wheel events and paints an SVG chevron arrow."""

    def wheelEvent(self, event):  # noqa: N802 (Qt naming)
        event.ignore()

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        from .theme import current_theme_id, tokens_for

        tokens = tokens_for(current_theme_id())
        if not self.isEnabled():
            color = tokens.get("text_disabled", "#94A3B8")
        elif self.underMouse():
            color = tokens.get("text_body", tokens.get("text", "#1E293B"))
        else:
            color = tokens.get("text_muted", "#64748B")
        dpr = float(self.devicePixelRatioF() or 1.0)
        size = 12
        pixmap = _combo_arrow_pixmap(color, dpr, size)
        painter = QPainter(self)
        # 与 QSS 中 QComboBox::drop-down（宽 20px、贴右）对齐，箭头居中绘制
        x = self.width() - 20 + (20 - size) // 2
        y = (self.height() - size) // 2
        painter.drawPixmap(QPointF(x, y), pixmap)
        painter.end()


class RoundedMenu(QMenu):
    """QMenu with a translucent frameless window so QSS border-radius renders real rounded corners."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)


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
            badge.clicked.connect(lambda: on_help_click(tr("{} - 识别规则").format(title), help_text))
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
        self._title_src = title
        self._help_src = help_text or ""
        self._on_help_click = on_help_click
        self._title = tr(title)
        self._badge: Optional[HelpBadge] = None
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
        label = QLabel(self._title, self.header)
        label.setObjectName("SectionTitle")
        self._title_label = label
        row.addWidget(label)
        if help_text:
            badge = HelpBadge(tr(help_text), self.header)
            badge.clicked.connect(
                lambda: self._on_help_click(
                    tr("{} - 识别规则").format(tr(self._title_src)),
                    tr(self._help_src),
                )
            )
            self._badge = badge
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
        # 参数分区网格每行最多三组「标签 + 控件」：列 0/2/4 为标签，1/3/5 为输入控件
        # （窄宽度时参数面板会自动换成每行两组，只用到前四列）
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
        self._sync_header_texts()

    def _sync_header_texts(self) -> None:
        self.header.setToolTip(tr("点击折叠此分区") if self._expanded else tr("点击展开此分区"))
        self.header.setAccessibleName(
            tr("{} - {}").format(
                self._title, tr("已展开") if self._expanded else tr("已折叠")
            )
        )

    def retranslate_ui(self, previous=None, language=None) -> None:
        self._title = tr(self._title_src)
        self._title_label.setText(self._title)
        if self._badge is not None:
            self._badge.setToolTip(tr(self._help_src))
        self._sync_header_texts()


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


class WindowRoot(QWidget):
    """无边框圆角窗口的根容器：按当前主题自绘圆角背景与 1px 边框。

    透明背景的顶层窗口（``WA_TranslucentBackground``）会把 ``Window`` 调色板角色
    清成透明，因此这里不依赖 QSS 的 ``palette(window)``，而是直接按主题令牌绘制。
    """

    def __init__(self, parent: Optional[QWidget] = None, radius: float = 10.0):
        super().__init__(parent)
        self._radius = float(radius)
        self._maximized = False

    def set_maximized_chrome(self, maximized: bool) -> None:
        """最大化时窗口贴齐屏幕工作区：去掉圆角与 1px 外框，避免四角露底。"""
        maximized = bool(maximized)
        if self._maximized == maximized:
            return
        self._maximized = maximized
        self.update()

    def is_maximized_chrome(self) -> bool:
        return self._maximized

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        from .theme import current_theme_id, tokens_for

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = tokens_for(current_theme_id())
        if self._maximized:
            painter.fillRect(self.rect(), QColor(tokens.get("app_bg", "#F2F5FA")))
            painter.end()
            return
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(tokens.get("border", "#E3E9F2")), 1.0))
        painter.setBrush(QColor(tokens.get("app_bg", "#F2F5FA")))
        painter.drawRoundedRect(rect, self._radius, self._radius)
        painter.end()


class WinWindowButton(QAbstractButton):
    """Windows 风格窗口控制按钮（最小化 / 最大化·还原 / 关闭）。"""

    WIDTH = 46
    HEIGHT = 32
    TOOLTIPS = {"minimize": "最小化", "maximize": "最大化", "close": "关闭"}

    def __init__(self, kind: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.kind = kind
        self._maximized = False
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        tip = tr(self.TOOLTIPS.get(kind, kind))
        self.setToolTip(tip)
        self.setAccessibleName(tip)

    def set_maximized(self, maximized: bool) -> None:
        if self.kind != "maximize":
            return
        self._maximized = bool(maximized)
        tip = tr("还原") if self._maximized else tr("最大化")
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.update()

    def _palette_colors(self):
        from .theme import current_theme_mode

        dark = current_theme_mode() == "dark"
        fg = "#E5E7EB" if dark else "#1F2937"
        hover_bg = "#2E3340" if dark else "#E5E7EB"
        press_bg = "#3B4252" if dark else "#D4D8E0"
        return fg, hover_bg, press_bg

    def _fill_color(self) -> Optional[QColor]:
        _fg, hover_bg, press_bg = self._palette_colors()
        if self.kind == "close" and (self.underMouse() or self.isDown()):
            return QColor("#B10E1E") if self.isDown() else QColor("#E81123")
        if self.isDown():
            return QColor(press_bg)
        if self.underMouse():
            return QColor(hover_bg)
        return None

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill = self._fill_color()
        if fill is not None:
            painter.fillRect(self.rect(), fill)

        fg, _hover_bg, _press_bg = self._palette_colors()
        hovered = self.underMouse() or self.isDown()
        glyph = QColor("#FFFFFF") if (self.kind == "close" and hovered) else QColor(fg)
        pen = QPen(glyph)
        pen.setWidthF(1.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self.kind == "minimize":
            painter.drawLine(QPointF(cx - 5.0, cy), QPointF(cx + 5.0, cy))
        elif self.kind == "maximize":
            if self._maximized:
                # 还原图标：后方框可见折线（左上→右上→右下）+ 前方框完整矩形
                back_poly = QPolygonF(
                    [
                        QPointF(cx - 1.5, cy - 1.5),
                        QPointF(cx - 1.5, cy - 5.0),
                        QPointF(cx + 5.0, cy - 5.0),
                        QPointF(cx + 5.0, cy + 1.5),
                    ]
                )
                painter.drawPolyline(back_poly)
                painter.drawRect(QRectF(cx - 5.0, cy - 1.5, 6.5, 6.5))
            else:
                painter.drawRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0))
        else:  # close
            painter.drawLine(QPointF(cx - 4.5, cy - 4.5), QPointF(cx + 4.5, cy + 4.5))
            painter.drawLine(QPointF(cx - 4.5, cy + 4.5), QPointF(cx + 4.5, cy - 4.5))
        painter.end()


class WinWindowControls(QWidget):
    """Windows 风格窗口控制按钮组：最小化、最大化/还原、关闭，位于顶栏最右侧。"""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.min_btn = WinWindowButton("minimize", self)
        self.max_btn = WinWindowButton("maximize", self)
        self.close_btn = WinWindowButton("close", self)
        for button in (self.min_btn, self.max_btn, self.close_btn):
            layout.addWidget(button)
        self.setFixedSize(WinWindowButton.WIDTH * 3, WinWindowButton.HEIGHT)

    def set_maximized(self, maximized: bool) -> None:
        self.max_btn.set_maximized(maximized)

    def refresh_theme(self) -> None:
        for button in (self.min_btn, self.max_btn, self.close_btn):
            button.update()


# ---- queued-file table roles (shared with MainWindow) ----
FILE_PATH_ROLE = int(Qt.ItemDataRole.UserRole) + 10
FILE_STATUS_ROLE = int(Qt.ItemDataRole.UserRole) + 1
FILE_OUTPUT_ROLE = int(Qt.ItemDataRole.UserRole) + 2
FILE_MESSAGE_ROLE = int(Qt.ItemDataRole.UserRole) + 3
FILE_DETAIL_ROLE = int(Qt.ItemDataRole.UserRole) + 4

FILE_STATUS_TEXT = {
    "pending": "待处理",
    "running": "处理中…",
    "success": "已完成",
    "skipped": "已跳过",
    "failed": "失败",
}

FILE_TABLE_COLUMNS = ("文档", "状态", "操作")


def _is_dark_theme(tokens: dict) -> bool:
    bg = QColor(tokens.get("app_bg", "#FFFFFF"))
    if not bg.isValid():
        return False
    return (0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()) < 140


def _status_accent(status: str, tokens: dict) -> str:
    """状态强调色：成功/进行中跟随主题主色，失败/跳过保留语义色。"""
    if status in ("success", "running"):
        return tokens.get("primary", "#16A34A")
    if status == "failed":
        return tokens.get("danger", "#DC2626")
    if status == "skipped":
        return "#FBBF24" if _is_dark_theme(tokens) else "#D97706"
    return tokens.get("text_faint", "#94A3B8")


def _shorten_path(path: str) -> str:
    home = os.path.expanduser("~")
    if home and path.startswith(home):
        return "~" + path[len(home):]
    return path


def file_detail_text(status: str, path: str, output: str, message: str) -> str:
    """Short text for the 「输出 / 说明」 column (full paths live in tooltip & detail dialog)."""
    if status == "success" and output:
        return tr("输出 · {}").format(os.path.basename(output))
    if status == "failed":
        return message or tr("查看详情")
    if status == "skipped":
        return message or tr("旧格式文件")
    if status == "running":
        return tr("正在处理…")
    folder = os.path.dirname(path) if path else ""
    return tr("原文件 · {}").format(_shorten_path(folder)) if folder else ""


class FileNameDelegate(QStyledItemDelegate):
    """Paints the 文档 column as two lines: file name + output/说明 hint."""

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        from .theme import current_theme_id, tokens_for

        tokens = tokens_for(current_theme_id())
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(option.rect)

        name = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        status = str(index.data(FILE_STATUS_ROLE) or "pending")
        path = str(index.data(FILE_PATH_ROLE) or "")
        output = str(index.data(FILE_OUTPUT_ROLE) or "")
        message = str(index.data(FILE_MESSAGE_ROLE) or "")
        detail = file_detail_text(status, path, output, message)

        title_font = QFont(option.font)
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        small_font = QFont(option.font)
        small_font.setPixelSize(11)
        fm_title = QFontMetrics(title_font)
        fm_small = QFontMetrics(small_font)

        left = rect.left() + 10.0
        width = max(20.0, rect.width() - 18.0)
        title_rect = QRectF(left, rect.top() + 6.0, width, fm_title.height() + 2)
        painter.setPen(QColor(tokens.get("text_strong", "#0F172A")))
        painter.setFont(title_font)
        elided_name = fm_title.elidedText(name, Qt.TextElideMode.ElideMiddle, int(title_rect.width()))
        painter.drawText(title_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), elided_name)

        detail_color = QColor(tokens.get("text_muted", "#64748B"))
        if status in ("success", "failed", "skipped"):
            detail_color = QColor(_status_accent(status, tokens))
        detail_rect = QRectF(left, rect.top() + 26.0, width, fm_small.height() + 2)
        painter.setPen(detail_color)
        painter.setFont(small_font)
        elided_detail = fm_small.elidedText(detail, Qt.TextElideMode.ElideMiddle, int(detail_rect.width()))
        painter.drawText(detail_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), elided_detail)
        painter.restore()


class FileStatusDelegate(QStyledItemDelegate):
    """Paints the status column as a colored pill (待处理 / 处理中 / 已完成 …)."""

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        from .theme import current_theme_id, tokens_for

        tokens = tokens_for(current_theme_id())
        status = str(index.data(FILE_STATUS_ROLE) or "pending")
        text = tr(FILE_STATUS_TEXT.get(status, status))
        accent = QColor(_status_accent(status, tokens))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont(option.font)
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        w = float(fm.horizontalAdvance(text) + 16)
        h = float(fm.height() + 5)
        rect = QRectF(option.rect.left() + 2.0, option.rect.center().y() - h / 2.0 + 0.5, w, h)
        bg = QColor(accent)
        bg.setAlpha(54 if _is_dark_theme(tokens) else 34)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, h / 2.0, h / 2.0)
        painter.setPen(accent)
        painter.setFont(font)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
        painter.restore()


class _DividerHandle(QSplitterHandle):
    """分割条手柄：在正中画一条 1px 细线，颜色取自调色板（随主题切换自动重绘）。"""

    @staticmethod
    def _line_color(handle: "QSplitterHandle") -> QColor:
        """在主题边框色与加深一档的边框色之间取中，既有结构感又不喧宾夺主。"""
        palette = handle.palette()
        base = palette.color(QPalette.ColorRole.Mid)
        deeper = palette.color(QPalette.ColorRole.Dark)
        ratio = 0.5
        return QColor(
            round(base.red() + (deeper.red() - base.red()) * ratio),
            round(base.green() + (deeper.green() - base.green()) * ratio),
            round(base.blue() + (deeper.blue() - base.blue()) * ratio),
            round(base.alpha() + (deeper.alpha() - base.alpha()) * ratio),
        )

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setPen(QPen(self._line_color(self), 1))
        if self.orientation() == Qt.Orientation.Horizontal:
            x = max(0, (self.width() - 1) // 2)
            painter.drawLine(x, 0, x, self.height() - 1)
        else:
            y = max(0, (self.height() - 1) // 2)
            painter.drawLine(0, y, self.width() - 1, y)
        painter.end()


class DividerSplitter(QSplitter):
    """左右/上下分栏的分割容器：仍可拖动调整，但中间会绘制一条可见的分割线。"""

    def createHandle(self) -> QSplitterHandle:  # noqa: N802 (Qt naming)
        return _DividerHandle(self.orientation(), self)


class FileTableWidget(QTableWidget):
    """Queued-file table: 文档 | 状态 | 操作（处理 / 预览 / 详情 / 移除）。

    Keeps a tiny compatibility surface for the old list widget (``count()``,
    ``item(row)``, ``clear()``) so existing call sites stay simple.
    """

    filesDropped = Signal(list)

    def __init__(self, placeholder: str = "", parent: Optional[QWidget] = None):
        super().__init__(0, len(FILE_TABLE_COLUMNS), parent)
        self._placeholder = placeholder
        self.setHorizontalHeaderLabels([tr(column) for column in FILE_TABLE_COLUMNS])
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(52)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        header.setFixedHeight(28)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(1, 70)
        self.setColumnWidth(2, 172)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAlternatingRowColors(False)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setItemDelegateForColumn(0, FileNameDelegate(self))
        self.setItemDelegateForColumn(1, FileStatusDelegate(self))

    # ---- thin compatibility with QListWidget-style call sites
    def count(self) -> int:
        return self.rowCount()

    def item(self, row: int, column: int = 0):
        return super().item(row, column)

    def clear(self) -> None:  # noqa: D401 - keep header labels, drop rows only
        self.setRowCount(0)

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.viewport().update()

    def retranslate_ui(self, previous=None, language=None) -> None:
        self.setHorizontalHeaderLabels([tr(column) for column in FILE_TABLE_COLUMNS])

    # ---- painting (placeholder when empty)
    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.rowCount() == 0 and self._placeholder:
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

    # ---- drag & drop of local files / folders
    def _has_local_files(self, event) -> bool:
        mime = event.mimeData()
        if not mime or not mime.hasUrls():
            return False
        return any(url.isLocalFile() for url in mime.urls())

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        if not self._has_local_files(event):
            event.ignore()
            return
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        if paths:
            self.filesDropped.emit(paths)


class MenuButton(QPushButton):
    """Push button with a dropdown menu; paints a theme-aware chevron on the right."""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.menu() is None:
            return
        from .theme import current_theme_id, tokens_for

        tokens = tokens_for(current_theme_id())
        color = QColor(tokens.get("primary", "#2563EB"))
        if not self.isEnabled():
            color = QColor(tokens.get("text_faint", "#94A3B8"))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color, 1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 13.0
        cy = self.height() / 2.0 - 1.2
        painter.drawLine(QPointF(cx - 3.4, cy), QPointF(cx, cy + 3.2))
        painter.drawLine(QPointF(cx, cy + 3.2), QPointF(cx + 3.4, cy))
        painter.end()


class LanguageSegmented(QWidget):
    """语言分段选择器：English / 简体中文 / 繁體中文（单选胶囊样式）。"""

    languageChanged = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None, current: str = "zh_CN"):
        super().__init__(parent)
        from ..i18n import LANGUAGES, language_label, normalize_language

        self.setObjectName("LanguageSegmented")
        # 普通 QWidget 默认不绘制样式表背景，需要显式开启才能看到胶囊轨道底色
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self._buttons: dict = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for code, label in LANGUAGES:
            btn = QPushButton(language_label(code), self)
            btn.setObjectName("LanguageSegment")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(28)
            btn.setMinimumWidth(84)
            btn.setToolTip(tr("界面语言：{}").format(label))
            btn.setAccessibleName(label)
            btn.clicked.connect(lambda _checked=False, c=code: self._on_button_clicked(c))
            self._group.addButton(btn)
            self._buttons[code] = btn
            layout.addWidget(btn)
        self._current = normalize_language(current)
        self._buttons[self._current].setChecked(True)

    def current_language(self) -> str:
        return self._current

    def set_language(self, code: str, *, emit: bool = False) -> None:
        from ..i18n import normalize_language

        normalized = normalize_language(code)
        if normalized == self._current:
            return
        self._current = normalized
        self._buttons[normalized].setChecked(True)
        if emit:
            self.languageChanged.emit(normalized)

    def button(self, code: str) -> Optional[QPushButton]:
        return self._buttons.get(code)

    def labels(self) -> List[str]:
        return [btn.text() for btn in self._buttons.values()]

    def _on_button_clicked(self, code: str) -> None:
        self.set_language(code, emit=True)

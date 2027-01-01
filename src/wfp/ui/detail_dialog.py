"""Per-file processing detail dialog (theme aware, no raw metadata dump)."""

from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from .theme import current_theme_id, tokens_for
from .widgets import FILE_STATUS_TEXT, ElidedLabel, _is_dark_theme, _status_accent

_STATUS_SUBTITLE = {
    "pending": "尚未处理",
    "running": "正在处理中，请稍候…",
    "success": "处理完成",
    "skipped": "已跳过",
    "failed": "处理失败",
}

_PENDING_HINT = "尚未处理。点击主界面的「开始处理」后，可在此查看该文档的处理细节。"
_RUNNING_HINT = "正在处理中，完成后可在此查看处理细节。"


class StatusPill(QWidget):
    """Rounded status badge (colored dot + label) following the active theme."""

    def __init__(self, status: str = "pending", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._status = status
        self._font = QFont(self.font())
        self._font.setPixelSize(12)
        self._font.setWeight(QFont.Weight.DemiBold)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def status(self) -> str:
        return self._status

    def set_status(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.updateGeometry()
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self._font)
        text = tr(FILE_STATUS_TEXT.get(self._status, self._status))
        return QSize(fm.horizontalAdvance(text) + 38, 26)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # noqa: N802
        tokens = tokens_for(current_theme_id())
        accent = QColor(_status_accent(self._status, tokens))
        text = tr(FILE_STATUS_TEXT.get(self._status, self._status))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        bg = QColor(accent)
        bg.setAlpha(58 if _is_dark_theme(tokens) else 36)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)

        fm = QFontMetrics(self._font)
        dot = 6.0
        gap = 6.0
        text_w = float(fm.horizontalAdvance(text))
        content_w = dot + gap + text_w
        x = rect.left() + (rect.width() - content_w) / 2.0
        painter.setBrush(accent)
        painter.drawEllipse(QRectF(x, rect.center().y() - dot / 2.0, dot, dot))
        painter.setPen(accent)
        painter.setFont(self._font)
        text_rect = QRectF(x + dot + gap, rect.top(), text_w + 2.0, rect.height())
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            text,
        )


def _make_copy_button(value: str, parent: QWidget) -> QPushButton:
    button = QPushButton(tr("复制"), parent)
    button.setObjectName("GhostButton")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setMinimumWidth(46)

    timer = QTimer(button)
    timer.setSingleShot(True)
    timer.setInterval(1100)

    def _reset() -> None:
        button.setText(tr("复制"))

    def _copy() -> None:
        QGuiApplication.clipboard().setText(value)
        button.setText(tr("已复制"))
        timer.start()

    timer.timeout.connect(_reset)
    button.clicked.connect(_copy)
    return button


class FileDetailDialog(QDialog):
    """处理详情：标题 + 状态胶囊 + 信息卡片（可复制路径）+ 处理日志 + 操作栏。"""

    def __init__(
        self,
        parent: Optional[QWidget],
        *,
        name: str,
        path: str,
        status: str,
        output: str = "",
        message: str = "",
        details: str = "",
        on_reveal: Optional[Callable[[str], None]] = None,
        on_open: Optional[Callable[[str], None]] = None,
    ):
        super().__init__(parent)
        self.setObjectName("FileDetailDialog")
        # 原生标题栏用与对话框内容相同的主题底色（surface），避免标题栏与内容出现色差
        self.setProperty("wfpTitlebarBg", "surface")
        self.setWindowTitle(tr("处理详情"))
        self._path = path
        self._output = output
        self._on_reveal = on_reveal
        self._on_open = on_open

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        root.addLayout(self._build_header(name, status))
        root.addWidget(self._build_info_card(status, path, output, message))

        section = QLabel(tr("处理日志"), self)
        section.setObjectName("DetailSectionTitle")
        root.addWidget(section)

        self.detail_view = QPlainTextEdit(self)
        self.detail_view.setObjectName("DetailView")
        self.detail_view.setReadOnly(True)
        self.detail_view.setMinimumHeight(250)
        if details:
            self.detail_view.setPlainText(details)
        else:
            self.detail_view.setPlaceholderText(
                tr(_RUNNING_HINT) if status == "running" else tr(_PENDING_HINT)
            )
        root.addWidget(self.detail_view, 1)

        root.addLayout(self._build_footer(output))

        self.resize(700, 600)

    # ------------------------------------------------------------------ blocks
    def _build_header(self, name: str, status: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title = ElidedLabel(name, self)
        title.setObjectName("DetailTitle")
        subtitle = QLabel(tr(_STATUS_SUBTITLE.get(status, status)), self)
        subtitle.setObjectName("DetailSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        row.addLayout(title_box, 1)
        self.status_pill = StatusPill(status, self)
        row.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _build_info_card(self, status: str, path: str, output: str, message: str) -> QFrame:
        card = QFrame(self)
        card.setObjectName("DetailCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(9)

        rows = [(tr("原文档"), path, "DetailPath", True)]
        if output:
            rows.append((tr("输出文件"), output, "DetailPath", True))
        if message:
            rows.append((tr("说明"), message, "DetailNote", False))
        for label, value, object_name, copyable in rows:
            layout.addLayout(self._info_row(card, label, value, object_name, copyable, status))
        return card

    def _info_row(
        self,
        parent: QFrame,
        label: str,
        value: str,
        object_name: str,
        copyable: bool,
        status: str,
    ) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        key = QLabel(label, parent)
        key.setObjectName("DetailKey")
        key.setFixedWidth(56)
        key.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        val = ElidedLabel(value, parent)
        val.setObjectName(object_name)
        if object_name == "DetailNote":
            tokens = tokens_for(current_theme_id())
            val.setStyleSheet(f"color: {_status_accent(status, tokens)};")
        row.addWidget(key)
        row.addWidget(val, 1)
        if copyable:
            row.addWidget(_make_copy_button(value, parent))
        return row

    def _build_footer(self, output: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        reveal_btn = QPushButton(tr("定位原文档"), self)
        reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reveal_btn.clicked.connect(self._handle_reveal)
        row.addWidget(reveal_btn)

        self.open_btn = QPushButton(tr("打开输出文件"), self)
        self.open_btn.setObjectName("DetailPrimary")
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.setEnabled(bool(output) and os.path.exists(output))
        self.open_btn.clicked.connect(self._handle_open)
        row.addWidget(self.open_btn)

        row.addStretch(1)
        close_btn = QPushButton(tr("关闭"), self)
        close_btn.setMinimumWidth(84)
        close_btn.setAutoDefault(False)
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        return row

    # ------------------------------------------------------------------ actions
    def _handle_reveal(self) -> None:
        if self._on_reveal is not None:
            self._on_reveal(self._path)
        self.accept()

    def _handle_open(self) -> None:
        if self._on_open is not None and self._output:
            self._on_open(self._output)
        self.accept()

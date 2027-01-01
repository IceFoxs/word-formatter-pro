"""Custom bubble tooltip: a rounded bubble with a small pointer arrow.

Replaces the default rectangular ``QToolTip`` for short hint texts (nav
buttons, icon buttons, settings hints) so the app shows the polished
"rounded bubble + arrow" tooltip style. Colors come from the active theme's
``tooltip_bg`` / ``tooltip_text`` tokens, so the bubble follows every theme
(light themes get an ink-tinted dark bubble, dark themes a slightly lifted
surface bubble).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QPainter, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget

from .theme import current_theme_id, tokens_for

# Texts longer than this (or containing markup) keep the native tooltip so
# long help paragraphs do not turn into giant floating bubbles.
MAX_BUBBLE_TEXT_LEN = 120
_GAP = 8
_TTL_MS = 5000


def should_use_bubble_tooltip(text: Optional[str]) -> bool:
    cleaned = (text or "").strip()
    if not cleaned or len(cleaned) > MAX_BUBBLE_TEXT_LEN:
        return False
    return "<" not in cleaned


class BubbleToolTip(QWidget):
    """Frameless translucent tooltip window painted as bubble + arrow."""

    ARROW_W = 14.0
    ARROW_H = 6.0
    PAD_X = 11
    PAD_Y = 7
    RADIUS = 9.0
    MAX_W = 260

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._text = ""
        self._anchor: Optional[QWidget] = None
        self._arrow_up = True
        self._arrow_cx = 0.0
        self._bubble = QRectF()

        self._ttl = QTimer(self)
        self._ttl.setSingleShot(True)
        self._ttl.timeout.connect(self.hide)
        self._tracker = QTimer(self)
        self._tracker.setInterval(120)
        self._tracker.timeout.connect(self._check_pointer)

    # ------------------------------------------------------------------ public
    def show_for(self, anchor: QWidget, text: str) -> None:
        self._anchor = anchor
        self._text = text
        self._relayout(anchor, text)
        self.show()
        self.raise_()
        self._ttl.start(_TTL_MS)
        self._tracker.start()

    # ------------------------------------------------------------------ fonts/geometry
    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        return font

    def _content_size(self, text: str) -> QSize:
        fm = QFontMetricsF(self._font())
        flags = int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap)
        rect = fm.boundingRect(QRectF(0, 0, self.MAX_W, 1000), flags, text)
        width = min(float(self.MAX_W), max(8.0, rect.width()) + 1.0)
        height = max(float(fm.height()), rect.height()) + 1.0
        return QSize(int(width + 0.999), int(height + 0.999))

    def _relayout(self, anchor: QWidget, text: str) -> None:
        content = self._content_size(text)
        bubble_w = float(content.width() + self.PAD_X * 2)
        bubble_h = float(content.height() + self.PAD_Y * 2)
        total_h = bubble_h + self.ARROW_H
        self.resize(int(round(bubble_w)), int(round(total_h)))

        top_left = anchor.mapToGlobal(QPoint(0, 0))
        anchor_rect = QRect(top_left, anchor.size())
        center_x = anchor_rect.center().x()
        screen = anchor.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)

        below_y = anchor_rect.bottom() + 1 + _GAP
        place_below = below_y + int(total_h) <= avail.bottom() - 4
        if place_below:
            win_y = below_y
            self._arrow_up = True
            self._bubble = QRectF(0.0, self.ARROW_H, bubble_w, bubble_h)
        else:
            win_y = anchor_rect.top() - _GAP - int(round(total_h))
            self._arrow_up = False
            self._bubble = QRectF(0.0, 0.0, bubble_w, bubble_h)

        win_x = int(round(center_x - bubble_w / 2.0))
        win_x = max(avail.left() + 4, min(win_x, avail.right() - int(round(bubble_w)) - 4))
        self.move(win_x, win_y)

        # Arrow centre (in widget coordinates), clamped inside the rounded corners.
        margin = self.RADIUS + self.ARROW_W / 2.0 - 1.0
        self._arrow_cx = max(margin, min(float(center_x - win_x), bubble_w - margin))

    # ------------------------------------------------------------------ painting
    def paintEvent(self, event) -> None:  # noqa: N802
        tokens = tokens_for(current_theme_id())
        bg = QColor(tokens.get("tooltip_bg", "#1E293B"))
        fg = QColor(tokens.get("tooltip_text", "#F8FAFC"))

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)

        bubble = self._bubble
        painter.drawRoundedRect(bubble, self.RADIUS, self.RADIUS)

        half = self.ARROW_W / 2.0
        cx = self._arrow_cx
        if self._arrow_up:
            base_y = bubble.top() + 1.0
            arrow = QPolygonF(
                [
                    QPointF(cx, 0.0),
                    QPointF(cx - half, base_y),
                    QPointF(cx + half, base_y),
                ]
            )
        else:
            base_y = bubble.bottom() - 1.0
            arrow = QPolygonF(
                [
                    QPointF(cx - half, base_y),
                    QPointF(cx + half, base_y),
                    QPointF(cx, float(self.height())),
                ]
            )
        painter.drawPolygon(arrow)

        painter.setPen(fg)
        painter.setFont(self._font())
        text_rect = bubble.adjusted(self.PAD_X, self.PAD_Y, -self.PAD_X, -self.PAD_Y)
        flags = int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap)
        painter.drawText(text_rect, flags, self._text)
        painter.end()

    # ------------------------------------------------------------------ lifecycle
    def _check_pointer(self) -> None:
        anchor = self._anchor
        if anchor is None:
            self.hide()
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self.hide()
            return
        try:
            if not anchor.isVisible():
                self.hide()
                return
            cursor = QCursor.pos()
            anchor_rect = QRect(anchor.mapToGlobal(QPoint(0, 0)), anchor.size()).adjusted(-4, -4, 4, 4)
            if anchor_rect.contains(cursor):
                self._ttl.start(_TTL_MS)
                return
            if self.geometry().adjusted(-2, -2, 2, 2).contains(cursor):
                return
            self.hide()
        except RuntimeError:
            self.hide()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._tracker.stop()
        self._ttl.stop()
        self._anchor = None
        super().hideEvent(event)


_instance: Optional[BubbleToolTip] = None


def show_bubble_tooltip(anchor: QWidget, text: str) -> None:
    """Show (or re-point) the shared bubble tooltip for ``anchor``."""
    global _instance
    if QApplication.instance() is None:
        return
    if _instance is None:
        _instance = BubbleToolTip()
    _instance.show_for(anchor, text)


class _BubbleTooltipFilter(QObject):
    """App-level event filter: turn short QEvent.ToolTip hints into bubbles."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.ToolTip and isinstance(obj, QWidget):
            text = obj.toolTip()
            if should_use_bubble_tooltip(text):
                show_bubble_tooltip(obj, text)
                return True
        return False


_filter: Optional[_BubbleTooltipFilter] = None


def set_bubble_tooltips_enabled(app: QApplication, enabled: bool) -> None:
    """Attach/detach the app-level tooltip filter.

    Qt WebEngine is incompatible with Python-level application event filters
    (it crashes during renderer start-up), so the preview dialog temporarily
    detaches this filter while its web view is alive.
    """
    global _filter
    if enabled:
        if _filter is None or _filter.parent() is not app:
            _filter = _BubbleTooltipFilter(app)
        if app.property("_wfpBubbleTooltipInstalled"):
            return
        app.installEventFilter(_filter)
        app.setProperty("_wfpBubbleTooltipInstalled", True)
    elif _filter is not None and _filter.parent() is app:
        if app.property("_wfpBubbleTooltipInstalled"):
            app.removeEventFilter(_filter)
            app.setProperty("_wfpBubbleTooltipInstalled", False)


def install_bubble_tooltips(app: QApplication) -> None:
    """Install the bubble tooltip event filter once per application."""
    set_bubble_tooltips_enabled(app, True)

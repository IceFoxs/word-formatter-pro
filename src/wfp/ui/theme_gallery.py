"""Theme picker gallery for the settings dialog.

Renders a mini preview swatch for every built-in theme (driven entirely by
``theme_presets.THEME_SPECS`` so adding a new preset automatically shows up).
Each swatch caches its preview as a QPixmap, so hover/selection repaints are
cheap and theme switches only repaint the lightweight text/outline layer.
"""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QGridLayout, QLabel, QVBoxLayout, QWidget

from ..i18n import tr
from .theme import current_theme_id, normalize_theme_id, theme_display_name, tokens_for
from .theme_presets import THEME_SPECS, THEMES

_PREVIEW_W = 132
_PREVIEW_H = 84
_CELL_W = 148
_CELL_H = 130
_COLUMNS = 4
_CORNER = 10.0


class ThemeSwatchButton(QAbstractButton):
    """A single theme card: mini window preview + bilingual name, checkable."""

    def __init__(self, spec: dict, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_id = str(spec["id"])
        self.spec = spec
        self._tokens: Dict[str, str] = THEMES[self.theme_id]
        self._preview: Optional[QPixmap] = None
        self._preview_key = None
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(_CELL_W, _CELL_H)
        label = theme_display_name(self.theme_id)
        self.setAccessibleName(label)
        self.setToolTip(label)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_CELL_W, _CELL_H)

    # ------------------------------------------------------------ preview cache
    def _preview_pixmap(self) -> QPixmap:
        dpr = float(self.devicePixelRatioF() or 1.0)
        key = (dpr, _PREVIEW_W, _PREVIEW_H)
        if self._preview is not None and self._preview_key == key:
            return self._preview
        pm = QPixmap(int(round(_PREVIEW_W * dpr)), int(round(_PREVIEW_H * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = self._tokens
        w, h = float(_PREVIEW_W), float(_PREVIEW_H)

        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), _CORNER, _CORNER)
        painter.setClipPath(path)
        painter.fillRect(QRectF(0, 0, w, h), QColor(t["app_bg"]))

        # left sidebar strip (lighter/darker than the app background)
        side_w = w * 0.25
        painter.fillRect(QRectF(0, 0, side_w, h), QColor(t["surface_alt"]))
        # mini sidebar items
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t["primary"]))
        painter.drawRoundedRect(QRectF(side_w * 0.16, h * 0.58, side_w * 0.68, h * 0.105), 3, 3)
        painter.setBrush(QColor(t["text_faint"]))
        painter.drawRoundedRect(QRectF(side_w * 0.16, h * 0.30, side_w * 0.68, h * 0.085), 3, 3)
        painter.drawRoundedRect(QRectF(side_w * 0.16, h * 0.44, side_w * 0.48, h * 0.085), 3, 3)

        # right pane content
        cx = side_w + w * 0.075
        content_w = w - cx - w * 0.085
        # title bar
        painter.setBrush(QColor(t["text_strong"]))
        painter.drawRoundedRect(QRectF(cx, h * 0.15, content_w * 0.36, h * 0.08), 2.5, 2.5)
        # text lines
        painter.setBrush(QColor(t["text_faint"]))
        painter.drawRoundedRect(QRectF(cx, h * 0.33, content_w * 0.62, h * 0.055), 2, 2)
        painter.setBrush(QColor(t["text_muted"]))
        painter.drawRoundedRect(QRectF(cx, h * 0.45, content_w * 0.45, h * 0.055), 2, 2)
        # small surface card
        painter.setBrush(QColor(t["surface"]))
        painter.setPen(QPen(QColor(t["border"]), 1.0))
        painter.drawRoundedRect(QRectF(cx, h * 0.60, content_w * 0.58, h * 0.27), 4, 4)
        # accent chip + dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t["primary"]))
        chip_r = h * 0.095
        painter.drawEllipse(QRectF(cx + content_w * 0.70, h * 0.60, chip_r * 1.8, chip_r * 1.8))
        painter.setBrush(QColor(t["primary"]))
        painter.drawRoundedRect(
            QRectF(cx + content_w * 0.70, h * 0.60 + chip_r * 2.3, content_w * 0.26, h * 0.06), 2, 2
        )
        painter.end()
        # thin border around the preview
        border_painter = QPainter(pm)
        border_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        border_painter.setPen(QPen(QColor(t["border"]), 1.0))
        border_painter.setBrush(Qt.BrushStyle.NoBrush)
        border_painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), _CORNER, _CORNER)
        border_painter.end()
        self._preview = pm
        self._preview_key = key
        return pm

    # ------------------------------------------------------------ painting
    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        cur = tokens_for(current_theme_id())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.drawPixmap(0, 0, self._preview_pixmap())

        checked = self.isChecked()
        hover = self.underMouse() and not checked
        if checked:
            pen = QPen(QColor(cur["primary"]), 2.0)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(1.0, 1.0, _PREVIEW_W - 2.0, _PREVIEW_H - 2.0), _CORNER, _CORNER)
            # check badge
            badge_r = 9.0
            bx = _PREVIEW_W - badge_r - 3.0
            by = 3.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(cur["primary"]))
            painter.drawEllipse(QPointF(bx + badge_r * 0.0 + 0.0, by + badge_r), badge_r, badge_r)
            check_pen = QPen(QColor("#FFFFFF"), 1.8)
            check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(check_pen)
            painter.drawPolyline(
                [
                    QPointF(bx - 3.2, by + badge_r + 0.4),
                    QPointF(bx - 0.4, by + badge_r + 3.2),
                    QPointF(bx + 4.6, by + badge_r - 2.6),
                ]
            )
        elif hover:
            painter.setPen(QPen(QColor(cur["primary"]), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(0.7, 0.7, _PREVIEW_W - 1.4, _PREVIEW_H - 1.4), _CORNER, _CORNER)

        # label below preview: bilingual in Chinese, localized otherwise
        text_top = _PREVIEW_H + 10
        name_zh = str(self.spec.get("name", ""))
        name_en = str(self.spec.get("name_en", ""))
        raw_label = f"{name_zh} {name_en}".strip()
        display = theme_display_name(self.theme_id)
        font_zh = QFont(self.font())
        font_zh.setPixelSize(13)
        font_zh.setWeight(QFont.Weight.DemiBold if checked else QFont.Weight.Medium)
        fm_zh = QFontMetrics(font_zh)
        baseline_y = text_top + fm_zh.ascent() + 2
        painter.setFont(font_zh)
        painter.setPen(QColor(cur["text_strong"] if checked else cur["text_body"]))
        if display == raw_label:
            font_en = QFont(self.font())
            font_en.setPixelSize(12)
            fm_en = QFontMetrics(font_en)
            w_zh = fm_zh.horizontalAdvance(name_zh)
            w_en = fm_en.horizontalAdvance(name_en)
            gap = 6
            total = w_zh + gap + w_en
            x = (_CELL_W - total) / 2.0
            painter.drawText(QPointF(x, baseline_y), name_zh)
            painter.setFont(font_en)
            painter.setPen(QColor(cur["text_muted"]))
            painter.drawText(QPointF(x + w_zh + gap, baseline_y), name_en)
        else:
            width = fm_zh.horizontalAdvance(display)
            painter.drawText(QPointF((_CELL_W - width) / 2.0, baseline_y), display)
        painter.end()


class ThemeGallery(QWidget):
    """Two groups of swatches (light themes / dark themes), 4 per row."""

    themeSelected = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("ThemeGallery")
        self._buttons: Dict[str, ThemeSwatchButton] = {}
        self._current = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 6, 16, 16)
        layout.setSpacing(6)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        for mode, title in (("light", "浅色主题"), ("dark", "深色主题")):
            label = QLabel(tr(title), self)
            label.setObjectName("ThemeGroupTitle")
            layout.addWidget(label)
            grid = QGridLayout()
            grid.setContentsMargins(0, 2, 0, 8)
            grid.setHorizontalSpacing(14)
            grid.setVerticalSpacing(12)
            specs = [s for s in THEME_SPECS if s["mode"] == mode]
            for index, spec in enumerate(specs):
                button = ThemeSwatchButton(spec, self)
                self._buttons[button.theme_id] = button
                self._group.addButton(button)
                button.clicked.connect(
                    lambda checked=False, tid=button.theme_id: self._on_clicked(tid)
                )
                grid.addWidget(button, index // _COLUMNS, index % _COLUMNS)
            for col in range(_COLUMNS):
                grid.setColumnStretch(col, 1)
            layout.addLayout(grid)

    # ------------------------------------------------------------------ API
    def buttons(self) -> Dict[str, ThemeSwatchButton]:
        return dict(self._buttons)

    def button(self, theme_id: str) -> Optional[ThemeSwatchButton]:
        return self._buttons.get(normalize_theme_id(theme_id))

    def current_theme(self) -> str:
        return self._current

    def set_current(self, theme_id: str) -> None:
        target = normalize_theme_id(theme_id)
        if target not in self._buttons:
            return
        self._current = target
        for tid, button in self._buttons.items():
            button.setChecked(tid == target)
            button.update()

    def _on_clicked(self, theme_id: str) -> None:
        self._current = theme_id
        for tid, button in self._buttons.items():
            button.setChecked(tid == theme_id)
            button.update()
        self.themeSelected.emit(theme_id)

    def refresh_theme(self) -> None:
        """Repaint swatch chrome (labels, borders, badge) after the app theme changes."""
        for button in self._buttons.values():
            button.update()


__all__ = ["ThemeGallery", "ThemeSwatchButton"]

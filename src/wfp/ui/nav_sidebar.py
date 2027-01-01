"""Left navigation sidebar for switching main-window module pages."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from .theme import normalize_theme_id, render_svg_pixmap, tokens_for
from .widgets import make_hline

NAV_EXPANDED_WIDTH = 188
NAV_COLLAPSED_WIDTH = 0
NAV_ITEM_HEIGHT = 40
NAV_ITEM_ICON_SIZE = 20
_TOGGLE_ICON_SIZE = 20


def _app_theme_id() -> str:
    app = QApplication.instance()
    if app is None:
        return "light"
    return normalize_theme_id(app.property("wfpThemeId") or app.property("wfpTheme") or "light")


class NavItemButton(QPushButton):
    """一个功能模块入口（或底部操作项）：图标 + 名称。"""

    def __init__(
        self,
        key: str,
        title: str,
        icon_name: str,
        parent: Optional[QWidget] = None,
        *,
        checkable: bool = True,
        tooltip: Optional[str] = None,
    ):
        super().__init__(parent)
        self.key = key
        self._title_src = title
        self._tooltip_src = tooltip or title
        self.title = tr(title)
        self._tooltip = tr(tooltip or title)
        self.icon_name = icon_name
        self._collapsed = False
        self._selectable = bool(checkable)
        self.setObjectName("NavItem")
        self.setCheckable(self._selectable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(NAV_ITEM_HEIGHT)
        self.setFixedHeight(NAV_ITEM_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setIconSize(QSize(NAV_ITEM_ICON_SIZE, NAV_ITEM_ICON_SIZE))
        self.refresh_icon()

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self.setText("" if self._collapsed else self.title)
        self.setToolTip(self._tooltip)
        self.setAccessibleName(self.title)
        self.setProperty("collapsed", self._collapsed)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def retranslate_ui(self, previous=None, language=None) -> None:
        self.title = tr(self._title_src)
        self._tooltip = tr(self._tooltip_src)
        self.set_collapsed(self._collapsed)

    def refresh_icon(self, theme: Optional[str] = None) -> None:
        target = normalize_theme_id(theme or _app_theme_id())
        tokens = tokens_for(target)
        ratio = float(self.devicePixelRatioF() or 1.0)
        icon = QIcon()
        normal = render_svg_pixmap(
            self.icon_name, NAV_ITEM_ICON_SIZE, NAV_ITEM_ICON_SIZE, ratio, tokens["text_body"]
        )
        hover = render_svg_pixmap(
            self.icon_name, NAV_ITEM_ICON_SIZE, NAV_ITEM_ICON_SIZE, ratio, tokens["text_strong"]
        )
        checked = render_svg_pixmap(
            self.icon_name, NAV_ITEM_ICON_SIZE, NAV_ITEM_ICON_SIZE, ratio, tokens["primary"]
        )
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(checked, QIcon.Mode.Normal, QIcon.State.On)
        icon.addPixmap(checked, QIcon.Mode.Active, QIcon.State.On)
        self.setIcon(icon)


class NavSidebar(QFrame):
    """主界面左侧导航栏：承载各功能模块页面入口，支持完全收起隐藏。"""

    itemSelected = Signal(str)
    collapsedChanged = Signal(bool)
    settingsRequested = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        toggle_button: Optional[QPushButton] = None,
    ):
        super().__init__(parent)
        self.setObjectName("NavSidebar")
        self._collapsed = False
        self._items: Dict[str, NavItemButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 12)
        outer.setSpacing(6)

        # 侧边栏开关默认置于主窗口顶栏（由 MainWindow 传入），未传入时保留内置按钮
        if toggle_button is None:
            self.toggle_btn = QPushButton(self)
            self.toggle_btn.setObjectName("IconButton")
            self.toggle_btn.setFixedSize(36, 36)
            self.toggle_btn.setIconSize(QSize(_TOGGLE_ICON_SIZE, _TOGGLE_ICON_SIZE))
            outer.addWidget(self.toggle_btn, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            self.toggle_btn = toggle_button
            self.toggle_btn.setObjectName("IconButton")
            self.toggle_btn.setIconSize(QSize(_TOGGLE_ICON_SIZE, _TOGGLE_ICON_SIZE))
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle_collapsed)

        self._item_layout = QVBoxLayout()
        self._item_layout.setContentsMargins(0, 0, 0, 0)
        self._item_layout.setSpacing(4)
        outer.addLayout(self._item_layout)
        outer.addStretch(1)

        # 底部功能栏：设置入口固定在导航栏底部
        self._footer_layout = QVBoxLayout()
        self._footer_layout.setContentsMargins(0, 0, 0, 0)
        self._footer_layout.setSpacing(8)
        self._footer_separator = make_hline(self)
        self._footer_layout.addWidget(self._footer_separator)
        self.settings_btn = NavItemButton(
            "settings",
            "设置",
            "settings.svg",
            self,
            checkable=False,
            tooltip="设置（主题、配置模板与常用操作）",
        )
        self.settings_btn.clicked.connect(self.settingsRequested.emit)
        self._footer_layout.addWidget(self.settings_btn)
        outer.addLayout(self._footer_layout)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.buttonClicked.connect(self._on_button_clicked)

        self.setFixedWidth(NAV_EXPANDED_WIDTH)
        self._refresh_toggle_icon()
        self._sync_toggle_tooltip()

    # ------------------------------------------------------------------ items
    def add_item(self, key: str, title: str, icon_name: str) -> NavItemButton:
        button = NavItemButton(key, title, icon_name, self)
        self._items[key] = button
        self._item_layout.addWidget(button)
        self._group.addButton(button)
        button.set_collapsed(self._collapsed)
        return button

    def item_button(self, key: str) -> Optional[NavItemButton]:
        return self._items.get(key)

    def keys(self):
        return list(self._items.keys())

    def set_current(self, key: str, emit: bool = False) -> None:
        button = self._items.get(key)
        if button is None:
            return
        if not button.isChecked():
            button.setChecked(True)
        if emit:
            self.itemSelected.emit(key)

    def current_key(self) -> Optional[str]:
        for key, button in self._items.items():
            if button.isChecked():
                return key
        return None

    def _on_button_clicked(self, button: QPushButton) -> None:
        key = getattr(button, "key", None)
        if key:
            self.itemSelected.emit(str(key))

    # ------------------------------------------------------------------ collapse
    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool, emit: bool = True) -> None:
        collapsed = bool(collapsed)
        self._collapsed = collapsed
        # 一次性提交整条侧栏的宽度/文字/图标变化，避免逐项刷新触发多次中间重绘
        self.setUpdatesEnabled(False)
        try:
            if collapsed:
                # 收起时完全隐藏侧边栏（不保留图标窄条），仅留顶栏开关用于重新展开
                self.setFixedWidth(NAV_COLLAPSED_WIDTH)
                self.setVisible(False)
            else:
                self.setFixedWidth(NAV_EXPANDED_WIDTH)
                self.setVisible(True)
            for button in self._items.values():
                button.set_collapsed(collapsed)
            self.settings_btn.set_collapsed(collapsed)
            self._refresh_toggle_icon()
            self._sync_toggle_tooltip()
        finally:
            self.setUpdatesEnabled(True)
        self.update()
        if emit:
            self.collapsedChanged.emit(collapsed)

    def _sync_toggle_tooltip(self) -> None:
        text = tr("展开侧边栏") if self._collapsed else tr("收起侧边栏")
        self.toggle_btn.setToolTip(text)
        self.toggle_btn.setAccessibleName(text)
        self.toggle_btn.setAccessibleDescription(text)

    def _refresh_toggle_icon(self, theme: Optional[str] = None) -> None:
        target = normalize_theme_id(theme or _app_theme_id())
        tokens = tokens_for(target)
        ratio = float(self.toggle_btn.devicePixelRatioF() or self.devicePixelRatioF() or 1.0)
        name = "sidebar_toggle.svg"
        icon = QIcon()
        normal = render_svg_pixmap(
            name, _TOGGLE_ICON_SIZE, _TOGGLE_ICON_SIZE, ratio, tokens["text_label"]
        )
        hover = render_svg_pixmap(
            name, _TOGGLE_ICON_SIZE, _TOGGLE_ICON_SIZE, ratio, tokens["primary"]
        )
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        self.toggle_btn.setIcon(icon)

    def refresh_theme(self, theme: Optional[str] = None) -> None:
        target = normalize_theme_id(theme or _app_theme_id())
        self._refresh_toggle_icon(target)
        for button in self._items.values():
            button.refresh_icon(target)
        self.settings_btn.refresh_icon(target)

    def retranslate_ui(self, previous=None, language=None) -> None:
        self.setUpdatesEnabled(False)
        try:
            for button in self._items.values():
                button.retranslate_ui()
            self.settings_btn.retranslate_ui()
            self._sync_toggle_tooltip()
        finally:
            self.setUpdatesEnabled(True)
        self.update()


__all__ = [
    "NAV_EXPANDED_WIDTH",
    "NAV_COLLAPSED_WIDTH",
    "NavItemButton",
    "NavSidebar",
]

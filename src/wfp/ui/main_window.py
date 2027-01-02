"""Main application window (PySide6)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    QUrl,
    QVariantAnimation,
)
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QFontDatabase, QGuiApplication, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import DEFAULT_CONFIG
from ..engine.core import LARGE_FOLDER_FILE_CONFIRM_THRESHOLD, SUPPORTED_FILE_EXTENSIONS
from ..platform import config_store
from ..platform.config_store import load_initial_config
from ..platform.fonts import FontResolver
from ..platform.paths import unique_output_path
from ..i18n import tr
from ..version import APP_NAME, APP_TITLE, PROJECT_URL, __version__
from .app_log import app_log
from .detail_dialog import FileDetailDialog
from .help_text import build_help_text, should_confirm_processing, warning_message
from .nav_sidebar import NavSidebar
from .params_panel import ParamsPanel
from .template_dialog import SettingsDialog
from .update_manager import UpdateManager
from .theme_presets import THEME_SPECS
from .theme import (
    apply_theme,
    apply_window_theme,
    asset_path,
    normalize_theme_id,
    normalize_theme_mode,
    render_svg_pixmap,
    align_macos_traffic_lights,
    macos_titlebar_needs_refresh,
    macos_unified_titlebar_lost,
    macos_window_is_fullscreen,
    refresh_macos_titlebar,
    theme_display_name,
    theme_mode,
    tokens_for,
)
from .widgets import (
    FILE_DETAIL_ROLE,
    FILE_MESSAGE_ROLE,
    FILE_OUTPUT_ROLE,
    FILE_PATH_ROLE,
    FILE_STATUS_ROLE,
    FILE_STATUS_TEXT,
    CardFrame,
    DividerSplitter,
    ElidedLabel,
    RoundedMenu,
    FileTableWidget,
    MenuButton,
    WinWindowControls,
    WindowRoot,
    file_detail_text,
)
from .worker import FormatWorker


# macOS 一体化标题栏顶栏左侧留白：普通窗口给原生红黄绿按钮（与 WorkBuddy 相同的
# 间距，按钮 27..81pt、侧边栏开关从 123pt 开始），原生全屏时按钮隐藏，开关贴左。
_MACOS_TOP_BAR_MARGIN_WINDOWED = 123
_MACOS_TOP_BAR_MARGIN_FULLSCREEN = 12


class MainWindow(QMainWindow):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.is_processing = False
        self.worker: Optional[FormatWorker] = None
        self.setWindowTitle(f"{tr(APP_TITLE)} v{__version__}")
        self.setWindowIcon(QIcon(asset_path("app_icon.png")))
        # macOS 保留系统原生红黄绿按钮（左上角）；Windows / Linux 使用无边框窗口 +
        # 自绘 Windows 风格窗口按钮（右上角：最小化 / 最大化·还原 / 关闭）。
        self._use_native_titlebar = QApplication.platformName() == "cocoa"
        if self._use_native_titlebar:
            self.setProperty("wfpTitlebarBg", "surface")
            self.setProperty("wfpTitlebarUnified", True)
        else:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.installed_fonts = self._load_installed_fonts()
        self.font_resolver = FontResolver(self.installed_fonts)
        config, source = load_initial_config()
        self._session_output_dir: Optional[Path] = None
        # 预览功能由「设置 → 预览配置」控制：默认关闭，开启后列表才出现「预览」按钮
        self._preview_enabled = config_store.load_preview_enabled()
        self._preview_browser_id = config_store.load_preview_browser()

        self._configure_geometry()
        # 合并高频刷新：窗口 resize / 侧栏收起展开后的布局与原生标题栏贴齐，
        # 都经由单个复用定时器调度，避免连续操作时堆积大量 0ms 回调与重复布局。
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.setInterval(0)
        self._layout_timer.timeout.connect(self._apply_splitter_defaults)
        self._titlebar_timer = QTimer(self)
        self._titlebar_timer.setSingleShot(True)
        self._titlebar_timer.setInterval(0)
        self._titlebar_timer.timeout.connect(self._fill_native_titlebar_area)
        self._titlebar_reapply_timer = QTimer(self)
        self._titlebar_reapply_timer.setSingleShot(True)
        self._titlebar_reapply_timer.setInterval(80)
        self._titlebar_reapply_timer.timeout.connect(self._reapply_native_titlebar)
        # macOS 退出全屏后 Qt 会重置窗口样式并连带缩小窗口高度；记录进入全屏前的
        # 普通窗口几何，在恢复一体化标题栏后把它还原回来。
        self._windowed_geometry: Optional[QRect] = None
        self._pending_drag_origin: Optional[QPoint] = None
        self._margin_anim: Optional[QVariantAnimation] = None
        self._was_fullscreen = False
        self._restoring_fullscreen = False
        # 窗口是否曾铺满整屏（原生全屏期间为 True），用于在 Qt 的
        # isFullScreen() 滞后时判断当前应使用全屏还是普通窗口布局。
        self._fs_covered = False
        self._fullscreen_restore_timer = QTimer(self)
        self._fullscreen_restore_timer.setSingleShot(True)
        self._fullscreen_restore_timer.setInterval(1200)
        self._fullscreen_restore_timer.timeout.connect(self._finish_fullscreen_restore)
        # 退出全屏动画期间系统会多次重置标题栏透明属性与红绿灯位置，
        # 恢复窗口尺寸的 1.2s 内定时巡检并即时补回，避免顶栏被盖住闪一下。
        self._fullscreen_watch_timer = QTimer(self)
        self._fullscreen_watch_timer.setInterval(100)
        self._fullscreen_watch_timer.timeout.connect(self._watch_fullscreen_titlebar)
        self._build_ui()
        self._apply_layout_minimum_width()
        self.update_manager = UpdateManager(self, log_callback=self.append_app_log)
        self.update_manager.install_finished.connect(self._on_update_install_finished)
        self.update_manager.state_changed.connect(self._refresh_update_button)
        self._refresh_output_dir_label()
        self.panel.apply_config(config)
        self._log_config_and_fonts(config, source)
        self.update_manager.start_auto_check()

    # ------------------------------------------------------------------ environment
    @staticmethod
    def _load_installed_fonts() -> List[str]:
        families = QFontDatabase.families()
        cleaned = {f for f in families if f and not f.startswith("@")}
        return sorted(cleaned, key=str.lower)

    def _configure_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            sw, sh = avail.width(), avail.height()
        else:  # pragma: no cover
            avail = None
            sw, sh = 1280, 800
        width = min(1220, max(920, sw - 80))
        height = min(880, max(660, sh - 90))
        min_width = min(1100, max(980, sw - 120))
        min_height = min(720, max(620, sh - 150))
        self.resize(width, height)
        self.setMinimumSize(min_width, min_height)
        if avail is not None:
            self.move(avail.x() + max(0, (sw - width) // 2), avail.y() + max(0, (sh - height) // 2))

    # 功能模块页面注册表：key -> (标题, 图标)；现有主界面作为首个模块页面
    MODULE_PAGES = (
        ("layout", "文档排版", "nav_layout.svg"),
    )

    # ------------------------------------------------------------------ UI construction
    def _build_ui(self) -> None:
        self._init_theme_actions()
        if self._use_native_titlebar:
            # 原生标题栏由系统绘制圆角与阴影，这里不再自绘边框
            central = QWidget(self)
            root_margins = (0, 0, 0, 0)
        else:
            central = WindowRoot(self)
            root_margins = (1, 1, 1, 1)
        central.setObjectName("AppRoot")
        root = QVBoxLayout(central)
        root.setContentsMargins(*root_margins)
        root.setSpacing(0)
        root.addWidget(self._build_top_bar())
        if self._use_native_titlebar:
            # macOS：沿用系统顶部菜单栏，应用菜单（关于/检查更新/偏好设置/退出）+「主题」菜单
            self._install_native_app_menu()
            self._install_native_theme_menu()

        # 左侧导航栏 + 右侧模块页面容器：支持收起/展开侧边栏，页面按模块切换
        workspace = QWidget(central)
        self.workspace = workspace
        workspace_layout = QHBoxLayout(workspace)
        workspace_layout.setContentsMargins(13, 12, 13, 13)
        workspace_layout.setSpacing(16)

        self.nav_sidebar = NavSidebar(workspace, toggle_button=self.sidebar_toggle_btn)
        workspace_layout.addWidget(self.nav_sidebar)

        self.page_stack = QStackedWidget(workspace)
        self.page_stack.setObjectName("PageStack")
        workspace_layout.addWidget(self.page_stack, 1)

        # 现有主界面作为第一个功能模块页面：整页一张圆角内容卡（内部卡片融入卡面）
        body = QFrame(self.page_stack)
        body.setObjectName("PageSurface")
        self.body = body
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 12, 12, 12)
        body_layout.setSpacing(0)
        self.splitter = DividerSplitter(Qt.Orientation.Horizontal, body)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(10)
        self.splitter.addWidget(self._build_left_panel())
        self.splitter.addWidget(self._build_right_panel())
        self.splitter.setStretchFactor(0, 4)
        self.splitter.setStretchFactor(1, 5)
        body_layout.addWidget(self.splitter)

        self._page_indices: dict = {}
        self._register_module_page("layout", body)

        self.nav_sidebar.itemSelected.connect(self._on_nav_item_selected)
        self.nav_sidebar.collapsedChanged.connect(self._on_nav_collapsed_changed)
        self.nav_sidebar.settingsRequested.connect(self._open_settings)
        self.nav_sidebar.set_current("layout")
        self.nav_sidebar.set_collapsed(config_store.load_nav_collapsed(), emit=False)

        root.addWidget(workspace, 1)
        self.setCentralWidget(central)
        body.installEventFilter(self)
        workspace.installEventFilter(self)
        self.nav_sidebar.installEventFilter(self)
        self._sync_frameless_chrome()
        self._layout_timer.start()

    def _register_module_page(self, key: str, widget: QWidget) -> None:
        """把一个功能模块页面加入页面堆叠，并在左侧导航栏生成对应入口。"""
        spec = next((item for item in self.MODULE_PAGES if item[0] == key), None)
        if spec is None:
            raise KeyError(f"未注册的模块页面：{key!r}")
        _, title, icon_name = spec
        index = self.page_stack.addWidget(widget)
        self._page_indices[key] = index
        self.nav_sidebar.add_item(key, title, icon_name)

    def _on_nav_item_selected(self, key: str) -> None:
        index = self._page_indices.get(key)
        if index is not None:
            self.page_stack.setCurrentIndex(index)

    def _on_nav_collapsed_changed(self, collapsed: bool) -> None:
        config_store.save_nav_collapsed(collapsed)
        self._layout_timer.start()

    def _build_top_bar(self) -> QFrame:
        bar = QFrame(self)
        bar.setObjectName("TopBar")
        self.top_bar = bar
        if self._use_native_titlebar:
            # macOS 原生一体化标题栏：顶栏内容在整条顶栏高度内垂直居中，
            # 使 Logo/标题/版本/设置相对顶栏底部（分割线）上下居中。
            bar.setFixedHeight(44)
            layout = QHBoxLayout(bar)
            layout.setContentsMargins(
                _MACOS_TOP_BAR_MARGIN_WINDOWED, 0, 12, 0
            )
            layout.setSpacing(8)
            self.window_controls = None
        else:
            bar.setFixedHeight(50)
            layout = QHBoxLayout(bar)
            # 右侧不留边距，让 Windows 风格窗口按钮紧贴右上角
            layout.setContentsMargins(16, 0, 0, 0)
            layout.setSpacing(10)
            self.window_controls = WinWindowControls(bar)
            self.window_controls.close_btn.clicked.connect(self.close)
            self.window_controls.min_btn.clicked.connect(self.showMinimized)
            self.window_controls.max_btn.clicked.connect(self._toggle_maximized)
        self._top_bar_layout = layout

        # 侧边栏开关注销原先侧栏内部顶部的按钮，改放在顶栏最左侧（Logo 左侧）
        self.sidebar_toggle_btn = QPushButton(bar)
        self.sidebar_toggle_btn.setObjectName("IconButton")
        self.sidebar_toggle_btn.setFixedSize(32, 32)
        self.sidebar_toggle_btn.setIconSize(QSize(20, 20))
        self.sidebar_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle_btn.setToolTip(tr("收起侧边栏"))
        self.sidebar_toggle_btn.setAccessibleName(tr("收起侧边栏"))
        layout.addWidget(self.sidebar_toggle_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addStretch(1)

        if not self._use_native_titlebar:
            # Windows / Linux 无原生菜单栏：在标题栏提供与 macOS 菜单栏一致的「主题」下拉菜单
            self.theme_menu_btn = MenuButton(tr("主题"), bar)
            self.theme_menu_btn.setObjectName("TitleMenuButton")
            self.theme_menu_btn.setToolTip(tr("切换主题（14 套内置主题）"))
            self.theme_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.theme_menu_btn.setFixedHeight(30)
            self.theme_menu_btn.setMenu(self._build_theme_menu(self.theme_menu_btn))
            layout.addWidget(self.theme_menu_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # 有新版本时在顶栏右侧（主题按钮左侧）显示更新图标，点击进入更新管理
        self.update_btn = QPushButton(bar)
        self.update_btn.setObjectName("IconButton")
        self.update_btn.setFixedSize(32, 32)
        self.update_btn.setIconSize(QSize(20, 20))
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.setVisible(False)
        self.update_btn.clicked.connect(lambda: self._open_settings_page("updates"))
        self._refresh_update_icon()
        layout.addWidget(self.update_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # 主题切换按钮位于设置按钮左侧
        self.theme_btn = QPushButton(bar)
        self.theme_btn.setObjectName("IconButton")
        self.theme_btn.setFixedSize(32, 32)
        self.theme_btn.setIconSize(QSize(20, 20))
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setAccessibleName(tr("切换主题"))
        self.theme_btn.clicked.connect(self._toggle_theme_mode)
        self._refresh_theme_icon()
        layout.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addSpacing(4)

        # GitHub 仓库入口位于主题切换与设置按钮之间
        self.github_btn = QPushButton(bar)
        self.github_btn.setObjectName("IconButton")
        self.github_btn.setFixedSize(32, 32)
        self.github_btn.setIconSize(QSize(20, 20))
        self.github_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.github_btn.setToolTip(tr("打开 GitHub 仓库"))
        self.github_btn.setAccessibleName(tr("GitHub 仓库"))
        self.github_btn.setAccessibleDescription(tr("在浏览器中打开项目仓库：{}").format(PROJECT_URL))
        self.github_btn.clicked.connect(self._open_project_repo)
        self._refresh_github_icon()
        layout.addWidget(self.github_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addSpacing(4)

        # 设置按钮位于顶栏右侧（Windows 下紧邻最右侧窗口按钮的左边；macOS 下位于最右）
        self.settings_btn = QPushButton(bar)
        self.settings_btn.setObjectName("IconButton")
        self.settings_btn.setFixedSize(32, 32)
        self.settings_btn.setIconSize(QSize(20, 20))
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setToolTip(tr("设置（主题、配置模板与常用操作）"))
        self.settings_btn.setAccessibleName(tr("设置"))
        self.settings_btn.setAccessibleDescription(tr("打开设置：主题、配置模板与常用操作"))
        self.settings_btn.clicked.connect(self._open_settings)
        self._refresh_settings_icon()
        layout.addWidget(self.settings_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        if self.window_controls is not None:
            layout.addSpacing(6)
            layout.addWidget(self.window_controls, 0, Qt.AlignmentFlag.AlignVCenter)
        bar.installEventFilter(self)
        return bar

    # 无边框窗口：拖动边缘调整大小
    _RESIZE_MARGIN = 6

    @staticmethod
    def _cursor_shape_for(edges):
        if edges is None:
            return None
        left = bool(edges & Qt.Edge.LeftEdge)
        right = bool(edges & Qt.Edge.RightEdge)
        top = bool(edges & Qt.Edge.TopEdge)
        bottom = bool(edges & Qt.Edge.BottomEdge)
        if (left and top) or (right and bottom):
            return Qt.CursorShape.SizeFDiagCursor
        if (right and top) or (left and bottom):
            return Qt.CursorShape.SizeBDiagCursor
        if left or right:
            return Qt.CursorShape.SizeHorCursor
        if top or bottom:
            return Qt.CursorShape.SizeVerCursor
        return None

    def _edges_at(self, pos):
        """返回窗口坐标 ``pos`` 命中的可缩放边缘（None 表示不在边缘）。"""
        if self.isMaximized() or self._in_fullscreen_layout():
            return None
        rect = self.rect()
        margin = self._RESIZE_MARGIN
        edges = Qt.Edge(0)
        hit = False
        if pos.x() <= margin:
            edges |= Qt.Edge.LeftEdge
            hit = True
        elif pos.x() >= rect.width() - margin:
            edges |= Qt.Edge.RightEdge
            hit = True
        if pos.y() <= margin:
            edges |= Qt.Edge.TopEdge
            hit = True
        elif pos.y() >= rect.height() - margin:
            edges |= Qt.Edge.BottomEdge
            hit = True
        return edges if hit else None

    def _apply_resize_cursor(self, widget, edges) -> None:
        shape = self._cursor_shape_for(edges)
        previous = getattr(self, "_resize_cursor_widget", None)
        if shape is None:
            if previous is not None:
                previous.unsetCursor()
                self._resize_cursor_widget = None
            return
        if previous is not None and previous is not widget:
            previous.unsetCursor()
        widget.setCursor(shape)
        self._resize_cursor_widget = widget

    def eventFilter(self, obj, event):  # noqa: N802
        """自绘标题栏交互：拖动顶栏空白处移动窗口、双击最大化/还原、拖动边缘缩放。"""
        etype = event.type()
        if self._use_native_titlebar and obj is self.centralWidget() and etype in (
            QEvent.Type.Move,
            QEvent.Type.Resize,
        ):
            self._fill_native_titlebar_area()
        if isinstance(obj, QWidget) and obj.window() is self and etype in (
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.Leave,
        ):
            on_top_bar = obj is getattr(self, "top_bar", None)
            on_body = obj in (
                getattr(self, "body", None),
                getattr(self, "workspace", None),
                getattr(self, "nav_sidebar", None),
            )
            if etype == QEvent.Type.Leave:
                if obj is getattr(self, "_resize_cursor_widget", None):
                    self._apply_resize_cursor(obj, None)
                return False
            pos = obj.mapTo(self, event.position().toPoint())
            edges = self._edges_at(pos) if (on_top_bar or on_body) else None
            if etype == QEvent.Type.MouseMove:
                if self._pending_drag_origin is not None:
                    # 最大化时按住顶栏：移动超过系统拖拽阈值再还原窗口并跟随拖动。
                    if not (event.buttons() & Qt.MouseButton.LeftButton):
                        self._pending_drag_origin = None
                    else:
                        delta = event.globalPosition().toPoint() - self._pending_drag_origin
                        if abs(delta.x()) + abs(delta.y()) >= QApplication.startDragDistance():
                            origin = self._pending_drag_origin
                            self._pending_drag_origin = None
                            self._restore_for_window_drag(origin)
                            handle = self.windowHandle()
                            if handle is not None:
                                handle.startSystemMove()
                            return True
                if on_top_bar or on_body:
                    self._apply_resize_cursor(obj, edges)
                return False
            if etype == QEvent.Type.MouseButtonRelease:
                self._pending_drag_origin = None
                return False
            if etype == QEvent.Type.MouseButtonPress and (
                event.button() == Qt.MouseButton.LeftButton
            ):
                handle = self.windowHandle()
                if edges is not None and handle is not None:
                    handle.startSystemResize(edges)
                    return True
                if on_top_bar and handle is not None:
                    if not self._use_native_titlebar and self.isMaximized():
                        # 最大化时单击顶栏不立刻还原（留给双击），按住拖动才还原。
                        self._pending_drag_origin = event.globalPosition().toPoint()
                        return True
                    handle.startSystemMove()
                    return True
            if etype == QEvent.Type.MouseButtonDblClick and on_top_bar:
                self._pending_drag_origin = None
                self._toggle_maximized()
                return True
        return super().eventFilter(obj, event)

    def _window_covers_screen(self) -> bool:
        """窗口当前是否铺满整屏（原生全屏 / 全屏切换中窗口已变为全屏尺寸）。"""
        screen = self.screen()
        if screen is None:
            return False
        full = screen.geometry()
        geo = self.geometry()
        return geo.width() >= full.width() and geo.height() >= full.height()

    def _in_fullscreen_layout(self) -> bool:
        """当前是否应按全屏布局顶栏（系统按钮隐藏、侧边栏开关贴左）。

        原生全屏切换时 Qt 的 ``isFullScreen()`` 与窗口实际状态不同步：
        进入时窗口已铺满屏幕但 Qt 仍报非全屏；退出时窗口已缩回普通尺寸但
        Qt 仍报全屏（长达数百毫秒）。这里结合窗口是否铺满整屏与
        ``_fs_covered`` 判断，避免过渡期间顶栏按钮与红绿灯错位、中心控件
        被挤回标题栏下方（y=28）。
        """
        if not self._use_native_titlebar:
            return self.isFullScreen()
        if self._restoring_fullscreen:
            return False
        covers = self._window_covers_screen()
        if covers and (self.isFullScreen() or self._fs_covered):
            return True
        if self.isFullScreen() and self._fs_covered and not covers:
            return False
        return self.isFullScreen()

    def _sync_top_bar_margins(self, *, animate: bool = False) -> None:
        """macOS 顶栏左侧为红黄绿按钮预留 84px；进入全屏后系统按钮隐藏，
        侧边栏开关自动贴到最左侧，退出全屏再让回按钮位置。
        ``animate=True`` 时（进出全屏切换）用缓动过渡让按钮平滑滑到位，
        与系统全屏过渡动画同步，而不是瞬间跳 72px。"""
        if not self._use_native_titlebar:
            return
        layout = getattr(self, "_top_bar_layout", None)
        if layout is None:
            return
        target = (
            _MACOS_TOP_BAR_MARGIN_FULLSCREEN
            if self._in_fullscreen_layout()
            else _MACOS_TOP_BAR_MARGIN_WINDOWED
        )
        running = getattr(self, "_margin_anim", None)
        if running is not None and running.state() == QAbstractAnimation.State.Running:
            running.stop()
        current = layout.contentsMargins().left()
        if current == target:
            return
        if not animate or not self.isVisible():
            layout.setContentsMargins(target, 0, 12, 0)
            return
        animation = QVariantAnimation(self)
        animation.setStartValue(float(current))
        animation.setEndValue(float(target))
        animation.setDuration(280)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(self._on_top_bar_margin_step)
        self._margin_anim = animation
        animation.start()

    def _on_top_bar_margin_step(self, value) -> None:
        layout = getattr(self, "_top_bar_layout", None)
        if layout is None:
            return
        left = int(round(float(value)))
        margins = layout.contentsMargins()
        if margins.left() != left:
            layout.setContentsMargins(left, 0, margins.right(), margins.bottom())

    def _top_bar_margin_animating(self) -> bool:
        animation = getattr(self, "_margin_anim", None)
        return animation is not None and animation.state() == QAbstractAnimation.State.Running

    def _fill_native_titlebar_area(self) -> None:
        """macOS 原生一体化标题栏：NSWindow 启用 fullSizeContentView 后 Qt 仍把
        中心控件放在标题栏下方（y=28），这里把中心控件还原为铺满整窗，
        使自绘顶栏与系统原生红黄绿按钮处于同一行。"""
        if not self._use_native_titlebar or getattr(self, "_filling_central", False):
            return
        if not self._top_bar_margin_animating():
            # 已显示的窗口进出全屏时平滑过渡边距；首次构建（尚不可见）直接设定。
            self._sync_top_bar_margins(animate=self.isVisible())
        if not self._in_fullscreen_layout():
            align_macos_traffic_lights(self)
        central = self.centralWidget()
        if central is None:
            return
        if not self._in_fullscreen_layout() and macos_unified_titlebar_lost(self):
            # styleMask 被系统 / Qt 重置后补回一体化标题栏，布局稳定后再贴齐一次。
            if not getattr(self, "_reapplying_titlebar", False):
                self._titlebar_reapply_timer.start()
            return
        rect = central.geometry()
        if (
            rect.x() == 0
            and rect.y() == 0
            and rect.width() == self.width()
            and rect.height() == self.height()
        ):
            return
        self._filling_central = True
        try:
            QWidget.setGeometry(central, 0, 0, self.width(), self.height())
        finally:
            self._filling_central = False
        self._remember_windowed_geometry()

    def _remember_windowed_geometry(self) -> None:
        """记录普通窗口几何；全屏 / 最大化 / 全屏过渡期间不记录。

        系统原生全屏切换（点绿色按钮）时 ``isFullScreen()`` 与窗口实际
        frame 并不同步：进入全屏瞬间窗口可能已铺满屏幕而 Qt 仍报告非全屏，
        若此时记录会把全屏尺寸当成普通窗口尺寸，退出全屏后又把它还原回去，
        窗口就会突然变成铺满屏幕的大窗口。
        """
        if not self._use_native_titlebar:
            return
        if (
            self.isFullScreen()
            or self.isMaximized()
            or self._restoring_fullscreen
            or macos_window_is_fullscreen(self)
            or macos_unified_titlebar_lost(self)
        ):
            return
        self._windowed_geometry = self.geometry()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self._use_native_titlebar:
            if self._window_covers_screen():
                self._fs_covered = True
            elif not self.isFullScreen() and not self._restoring_fullscreen:
                self._fs_covered = False
            self._remember_windowed_geometry()
            # AppKit 在窗口缩放后会把红黄绿按钮重置回默认位置，需重新对齐。
            if not self._in_fullscreen_layout():
                align_macos_traffic_lights(self)
            self._titlebar_timer.start()
            # 首次显示 / 缩放结束后 AppKit 还会再布局一次标题栏，稍后再校准一次。
            self._titlebar_reapply_timer.start()

    def _toggle_maximized(self) -> None:
        if self.isMaximized() or self._in_fullscreen_layout() or self.isFullScreen():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_frameless_chrome()
        if self.window_controls is not None:
            self.window_controls.set_maximized(self.isMaximized() or self.isFullScreen())

    def _sync_frameless_chrome(self) -> None:
        """Windows / Linux 无边框窗口：最大化时贴齐屏幕工作区，去掉圆角与 1px
        外框（避免四角露出桌面或留细边）；还原后恢复圆角边框。"""
        if self._use_native_titlebar:
            return
        central = self.centralWidget()
        if central is None:
            return
        maximized = self.isMaximized() or self._in_fullscreen_layout()
        if isinstance(central, WindowRoot):
            central.set_maximized_chrome(maximized)
        layout = central.layout()
        if layout is not None:
            margin = 0 if maximized else 1
            margins = layout.contentsMargins()
            if (margins.left(), margins.top(), margins.right(), margins.bottom()) != (
                margin,
                margin,
                margin,
                margin,
            ):
                layout.setContentsMargins(margin, margin, margin, margin)

    def _restore_for_window_drag(self, global_pos: QPoint) -> None:
        """Windows 标准行为：最大化时按住顶栏拖动，把窗口还原为原普通尺寸并让
        鼠标保持在顶栏相同的相对位置，随后由系统接管拖动。"""
        normal = self.normalGeometry()
        if normal.width() < self.minimumWidth() or normal.height() < self.minimumHeight():
            # 没有可用的普通几何（例如启动即最大化）：按当前尺寸的 3/4 还原，
            # 不小于窗口最小尺寸。
            normal = QRect(
                0,
                0,
                max(self.minimumWidth(), int(self.width() * 0.75)),
                max(self.minimumHeight(), int(self.height() * 0.75)),
            )
        ratio = 0.5
        if self.width() > 0:
            ratio = (global_pos.x() - self.x()) / float(self.width())
            ratio = min(max(ratio, 0.05), 0.95)
        offset_y = min(max(global_pos.y() - self.y(), 0), 20)
        self.showNormal()
        self.setGeometry(
            int(global_pos.x() - ratio * normal.width()),
            int(global_pos.y() - offset_y),
            normal.width(),
            normal.height(),
        )
        self._sync_frameless_chrome()
        if self.window_controls is not None:
            self.window_controls.set_maximized(self.isMaximized() or self.isFullScreen())

    def _reapply_native_titlebar(self) -> None:
        """恢复 macOS 一体化标题栏样式掩码（退出全屏/缩放后系统会重置）。"""
        if not self._use_native_titlebar or self._in_fullscreen_layout():
            return
        if getattr(self, "_reapplying_titlebar", False):
            return
        self._reapplying_titlebar = True
        try:
            # styleMask 由 _install_macos_style_guard 在系统重置时即时补回，
            # 过渡动画期间样式不会再丢失；只有确实丢失时才重新套用标题栏属性，
            # 避免在动画中途重复设置外观/背景导致闪烁。
            if macos_unified_titlebar_lost(self):
                apply_window_theme(self, self._current_theme_id())
            elif macos_titlebar_needs_refresh(self):
                # 退出全屏后透明属性被系统重置：系统用不透明标题栏盖住顶栏，
                # 只重设标题栏原生属性即可恢复，不必重套整窗主题。
                refresh_macos_titlebar(self, self._current_theme_id())
        finally:
            self._reapplying_titlebar = False
        target = self._windowed_geometry
        if (
            self._restoring_fullscreen
            and target is not None
            and not self.isMaximized()
            and not self._in_fullscreen_layout()
            and self.geometry() != target
        ):
            self.setGeometry(target)
        align_macos_traffic_lights(self)
        self._titlebar_timer.start()

    def _finish_fullscreen_restore(self) -> None:
        self._fullscreen_watch_timer.stop()
        self._restoring_fullscreen = False
        self._fs_covered = False
        # 退出全屏动画结束时 Qt 还会再重置一次标题栏透明属性，这里再校准一次。
        refresh_macos_titlebar(self, self._current_theme_id())
        align_macos_traffic_lights(self)
        self._remember_windowed_geometry()

    def _watch_fullscreen_titlebar(self) -> None:
        if not self._use_native_titlebar or self._in_fullscreen_layout():
            return
        if macos_titlebar_needs_refresh(self):
            refresh_macos_titlebar(self, self._current_theme_id())
        align_macos_traffic_lights(self)

    # Windows 原生消息：无边框窗口最大化时限制在屏幕工作区内，不遮盖任务栏。
    _WM_GETMINMAXINFO = 0x0024
    _MONITOR_DEFAULTTONEAREST = 2

    def nativeEvent(self, eventType, message):  # noqa: N802
        if sys.platform == "win32" and not self._use_native_titlebar:
            try:
                handled, result = self._handle_windows_native_message(eventType, message)
                if handled:
                    return True, result
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def _handle_windows_native_message(self, event_type, message):
        try:
            if isinstance(event_type, str):
                name = event_type.encode()
            else:
                name = bytes(event_type)
        except Exception:
            return False, 0
        if name not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0
        import ctypes
        from ctypes import wintypes

        try:
            address = int(message)
        except Exception:
            try:
                address = message.__int__()
            except Exception:
                return False, 0
        msg = wintypes.MSG.from_address(address)
        if msg.message != self._WM_GETMINMAXINFO:
            return False, 0

        class _MINMAXINFO(ctypes.Structure):
            _fields_ = [
                ("ptReserved", wintypes.POINT),
                ("ptMaxSize", wintypes.POINT),
                ("ptMaxPosition", wintypes.POINT),
                ("ptMinTrackSize", wintypes.POINT),
                ("ptMaxTrackSize", wintypes.POINT),
            ]

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        monitor = user32.MonitorFromWindow(ctypes.c_void_p(msg.hWnd), self._MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return False, 0
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False, 0
        work, monitor_rect = info.rcWork, info.rcMonitor
        mmi = _MINMAXINFO.from_address(msg.lParam)
        mmi.ptMaxPosition.x = work.left - monitor_rect.left
        mmi.ptMaxPosition.y = work.top - monitor_rect.top
        mmi.ptMaxSize.x = work.right - work.left
        mmi.ptMaxSize.y = work.bottom - work.top
        return True, 0

    def changeEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange:
            fullscreen = self._in_fullscreen_layout()
            if not self._use_native_titlebar:
                # 最大化 / 还原（含 Win+↑↓、拖拽吸附、双击顶栏）都同步圆角与外框。
                self._sync_frameless_chrome()
            if self.window_controls is not None:
                self.window_controls.set_maximized(self.isMaximized() or fullscreen)
            toggled_fullscreen = fullscreen != self._was_fullscreen
            if not self._top_bar_margin_animating():
                self._sync_top_bar_margins(animate=toggled_fullscreen)
            if fullscreen and not self._was_fullscreen:
                self._restoring_fullscreen = False
                self._fullscreen_restore_timer.stop()
                self._fullscreen_watch_timer.stop()
            left_fullscreen = self._was_fullscreen and not fullscreen
            self._was_fullscreen = fullscreen
            if left_fullscreen:
                self._restoring_fullscreen = True
                self._fullscreen_restore_timer.start()
                self._fullscreen_watch_timer.start()
                # Qt 会把中心控件重新放回标题栏下方（y=28），立即贴齐一次。
                self._titlebar_timer.start()
            if self._use_native_titlebar and not fullscreen:
                # macOS 退出全屏 / 缩放后系统会重置窗口 styleMask，丢掉
                # fullSizeContentView，使原生红黄绿按钮与自绘顶栏重新分居两行。
                # 延迟到状态切换动画结束后重新套用主题，恢复一体化标题栏。
                self._titlebar_reapply_timer.start()
        super().changeEvent(event)

    def _build_left_panel(self) -> QWidget:
        left = QWidget(self)
        left.setMinimumWidth(370)
        layout = QVBoxLayout(left)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # ---- segmented tab switch ----
        tab_switch = QFrame(left)
        tab_switch.setObjectName("TabSwitch")
        tab_switch.setFixedHeight(42)
        tab_layout = QHBoxLayout(tab_switch)
        tab_layout.setContentsMargins(4, 4, 4, 4)
        tab_layout.setSpacing(4)
        self.tab_file_btn = QPushButton(tr("文档处理"), tab_switch)
        self.tab_text_btn = QPushButton(tr("文本处理"), tab_switch)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        for btn in (self.tab_file_btn, self.tab_text_btn):
            btn.setObjectName("TabButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            tab_layout.addWidget(btn)
            self._tab_group.addButton(btn)
        self.tab_file_btn.setChecked(True)
        self.tab_file_btn.toggled.connect(self._on_tab_toggled)
        layout.addWidget(tab_switch)

        # ---- stacked pages ----
        self.stack = QStackedWidget(left)
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.stack.setMinimumHeight(168)
        self.stack.addWidget(self._build_file_page())
        self.stack.addWidget(self._build_text_page())
        layout.addWidget(self.stack, 5)

        # ---- output directory (session override; default comes from settings) ----
        layout.addWidget(self._build_output_bar(left))

        # ---- start button ----
        self.start_btn = QPushButton(tr("开始处理"), left)
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setMinimumHeight(46)
        self.start_btn.clicked.connect(self._start_processing)
        layout.addWidget(self.start_btn)

        # ---- progress ----
        progress_box = QWidget(left)
        progress_layout = QVBoxLayout(progress_box)
        progress_layout.setContentsMargins(2, 0, 2, 0)
        progress_layout.setSpacing(5)
        self.progress_bar = QProgressBar(progress_box)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        progress_layout.addWidget(self.progress_bar)
        self.progress_label = QLabel(tr("就绪"), progress_box)
        self.progress_label.setObjectName("ProgressLabel")
        progress_layout.addWidget(self.progress_label)
        layout.addWidget(progress_box)

        # ---- log card ----
        log_card = CardFrame(left, padding=12, spacing=8)
        log_card.setMinimumHeight(160)
        log_header = QHBoxLayout()
        log_header.setContentsMargins(0, 0, 0, 0)
        log_title = QLabel(tr("操作日志"), log_card)
        log_title.setObjectName("CardHeading")
        log_header.addWidget(log_title)
        log_header.addStretch(1)
        log_hint = QLabel(tr("实时输出"), log_card)
        log_hint.setObjectName("CardHint")
        log_header.addWidget(log_hint)
        log_card.body.addLayout(log_header)
        self.log_view = QPlainTextEdit(log_card)
        self.log_view.setObjectName("LogView")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(6000)
        self.log_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        log_card.body.addWidget(self.log_view, 1)
        layout.addWidget(log_card, 4)
        return left

    def _build_file_page(self) -> QWidget:
        card = CardFrame(self, padding=14, spacing=10)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        heading = QLabel(tr("文档处理列表"), card)
        heading.setObjectName("CardHeading")
        header.addWidget(heading)
        hint = QLabel(tr("可拖拽文件或文件夹"), card)
        hint.setObjectName("CardHint")
        header.addWidget(hint)
        header.addStretch(1)
        card.body.addLayout(header)

        # 文件操作栏：「添加文件」合并了文件/文件夹两种方式（下拉菜单）
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(6)
        self.add_files_btn = MenuButton(tr("添加文件"), card)
        self.add_files_btn.setObjectName("AccentButton")
        self.add_files_btn.setToolTip(tr("添加文件或文件夹到待处理列表"))
        self._add_menu = RoundedMenu(self.add_files_btn)
        self._act_add_files = self._add_menu.addAction(tr("添加文件…"))
        self._act_add_files.triggered.connect(lambda _=False: self._add_files())
        self._act_add_folder = self._add_menu.addAction(tr("添加文件夹…"))
        self._act_add_folder.triggered.connect(lambda _=False: self._add_folder())
        self.add_files_btn.setMenu(self._add_menu)

        self.remove_files_btn = QPushButton(tr("移除文件"), card)
        self.remove_files_btn.setToolTip(tr("移除选中的文件"))
        self.remove_files_btn.clicked.connect(self._remove_files)
        self.clear_list_btn = QPushButton(tr("清空列表"), card)
        self.clear_list_btn.setToolTip(tr("清空整个文件列表"))
        self.clear_list_btn.clicked.connect(self._clear_list)
        for btn in (self.add_files_btn, self.remove_files_btn, self.clear_list_btn):
            btn.setMinimumHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(btn)
        actions.addStretch(1)

        self.reveal_file_btn = QPushButton(tr("定位原文档"), card)
        self.reveal_file_btn.setObjectName("LinkButton")
        self.reveal_file_btn.setMinimumHeight(28)
        self.reveal_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reveal_file_btn.setToolTip(tr("在文件管理器中显示选中的原文档"))
        self.reveal_file_btn.clicked.connect(self._reveal_selected_source)
        actions.addWidget(self.reveal_file_btn)
        card.body.addLayout(actions)

        # 文件计数胶囊放在操作按钮下方
        self.count_chip = QLabel(tr("{} 个文件").format(0), card)
        self.count_chip.setObjectName("CountChip")
        self.count_chip.setFixedHeight(22)
        count_row = QHBoxLayout()
        count_row.setContentsMargins(0, 0, 0, 0)
        count_row.setSpacing(0)
        count_row.addWidget(self.count_chip)
        count_row.addStretch(1)
        card.body.addLayout(count_row)

        self.file_list = FileTableWidget(tr("可以拖拽文件或文件夹到这里"), card)
        self.file_list.setObjectName("FileTable")
        self.file_list.setMinimumHeight(120)
        self.file_list.filesDropped.connect(self._add_paths)
        self.file_list.itemDoubleClicked.connect(self._on_file_double_clicked)
        self.file_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self._on_file_context_menu)
        card.body.addWidget(self.file_list, 1)

        self.file_list.itemSelectionChanged.connect(self._update_file_actions)
        self._update_file_actions()
        return card

    def _build_text_page(self) -> QWidget:
        card = CardFrame(self, padding=14, spacing=10)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        heading = QLabel(tr("文本处理"), card)
        heading.setObjectName("CardHeading")
        header.addWidget(heading)
        hint = QLabel(tr("按 TXT 规则排版，自动 A4"), card)
        hint.setObjectName("CardHint")
        header.addWidget(hint)
        header.addStretch(1)
        card.body.addLayout(header)

        self.text_input = QPlainTextEdit(card)
        self.text_input.setPlaceholderText(tr("在此处输入或粘贴需要排版的文本…"))
        self.text_input.setMinimumHeight(96)
        card.body.addWidget(self.text_input, 1)
        return card

    def _build_output_bar(self, parent: QWidget) -> QFrame:
        bar = QFrame(parent)
        bar.setObjectName("OutputBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 7, 8, 7)
        layout.setSpacing(8)
        title = QLabel(tr("输出目录"), bar)
        title.setObjectName("OutputDirTitle")
        layout.addWidget(title)
        self.output_dir_label = ElidedLabel("", bar)
        self.output_dir_label.setObjectName("OutputDirPath")
        layout.addWidget(self.output_dir_label, 1)
        self.change_output_btn = QPushButton(tr("更改"), bar)
        self.change_output_btn.setObjectName("OutputDirButton")
        self.change_output_btn.setMinimumHeight(28)
        self.change_output_btn.setMinimumWidth(58)
        self.change_output_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_output_btn.setToolTip(
            tr("临时更改本次运行的输出目录（永久修改请到 设置 → 常规 → 输出目录）")
        )
        self.change_output_btn.clicked.connect(self._on_change_output_dir)
        layout.addWidget(self.change_output_btn)
        return bar

    # ------------------------------------------------------------------ output directory
    def _effective_output_dir(self) -> Path:
        if self._session_output_dir is not None:
            return self._session_output_dir
        return config_store.resolved_output_dir()

    def _refresh_output_dir_label(self) -> None:
        if not hasattr(self, "output_dir_label"):
            return
        path = self._effective_output_dir()
        suffix = tr("（临时）") if self._session_output_dir is not None else ""
        self.output_dir_label.setFullText(f"{path}{suffix}")
        self.output_dir_label.setToolTip(
            tr("输出目录：{}{}\n转换时文件将直接保存到该目录，不再弹出选择框。").format(path, suffix)
        )

    def _on_change_output_dir(self) -> None:
        start_dir = self._effective_output_dir()
        if not start_dir.is_dir():
            start_dir = start_dir.parent if start_dir.parent.is_dir() else Path.home()
        selected = QFileDialog.getExistingDirectory(
            self, tr("临时更改输出目录（仅本次运行生效）"), str(start_dir)
        )
        if not selected:
            return
        self._session_output_dir = Path(selected)
        self._refresh_output_dir_label()
        self.append_log(tr("输出目录已临时修改为：{}（仅本次运行生效）").format(self._session_output_dir))

    def _on_output_dir_setting_changed(self) -> None:
        self._session_output_dir = None
        self._refresh_output_dir_label()

    def _apply_layout_minimum_width(self) -> None:
        """窗口最小宽度至少要容纳左侧功能区 + 右侧参数区最小宽度 + 周边留白。

        否则左右栏最小宽之和会超过分割条可用宽度，导致分割条被锁死拖不动。
        """
        left_min = self.splitter.widget(0).minimumWidth()
        right_min = self.panel.minimumWidth()
        # 周边固定占用：workspace 左右留白 13×2 + 间距 16 + 侧栏展开 188 + body 左右 12×2 + 分割条手柄 10
        chrome = 13 * 2 + 16 + 188 + 12 * 2 + 10
        needed = left_min + right_min + chrome + 12
        min_w, min_h = self.minimumWidth(), self.minimumHeight()
        self.setMinimumSize(max(min_w, needed), min_h)
        if self.width() < needed:
            self.resize(needed, self.height())

    def _build_right_panel(self) -> QWidget:
        self.panel = ParamsPanel(
            installed_fonts=self.installed_fonts,
            log_callback=self.append_app_log,
            on_help=self._on_help,
            parent=self,
        )
        # 右侧参数区设置最小宽度（2 组「标签 + 控件」完整显示所需），避免被拖窄后布局变形
        self.panel.setMinimumWidth(self.panel.min_content_width())
        return self.panel

    # ------------------------------------------------------------------ startup info
    def _log_config_and_fonts(self, config: dict, source: str) -> None:
        self.append_log(tr("已加载配置：{}").format(source))
        report = self.font_resolver.missing_report(config)
        if report:
            self.append_log(tr("字体检查：以下配置字体在当前系统缺失，排版时将自动回退："))
            for role, font, replacement in report:
                if replacement:
                    self.append_log("  · " + tr("{}字体 “{}” → “{}”").format(role, font, replacement))
                else:
                    self.append_log("  · " + tr("{}字体 “{}” → 未找到替代字体，将保留原字体名").format(role, font))
        else:
            self.append_log(tr("字体检查：配置字体均可用。"))

    # ------------------------------------------------------------------ helpers
    def append_log(self, message: str) -> None:
        """文档排版模块的操作日志（文件、字体检查、输出、处理步骤）。"""
        self.log_view.appendPlainText(str(message))
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def append_app_log(self, message: str) -> None:
        """软件级运行日志（主题切换、更新检查、参数/模板设置等）。

        与操作日志分开存储，在「设置 → 软件日志」中查看，不写入主界面操作日志框。
        """
        app_log.add(str(message))

    def _clear_log(self) -> None:
        self.log_view.clear()

    def _set_progress(self, value: float, text: str) -> None:
        self.progress_bar.setValue(int(round(max(0.0, min(100.0, float(value))))))
        self.progress_label.setText(text)

    def _on_help(self, title: str, message: str) -> None:
        QMessageBox.information(self, title, message)

    def _on_tab_toggled(self, checked: bool) -> None:
        self.stack.setCurrentIndex(0 if self.tab_file_btn.isChecked() else 1)

    def _apply_splitter_defaults(self) -> None:
        total = self.splitter.width()
        if total <= 0:
            sidebar_width = self.nav_sidebar.width() if hasattr(self, "nav_sidebar") else 0
            total = max(1, self.width() - sidebar_width - 13 * 2 - 12)
        # 左右栏最小宽度要小于分割条可用宽度，否则 QSplitter 拖不动（被最小宽度锁死）
        left_min, right_min = self.splitter.widget(0).minimumWidth(), self.panel.minimumWidth()
        # 左侧「文档处理列表」功能区略宽（约 44%），右侧参数面板保留足够宽度
        left = max(left_min, int(total * 0.44))
        if total - left < right_min:
            left = max(left_min, total - right_min)
        self.splitter.setSizes([left, max(1, total - left)])

    def _reset_layout(self) -> None:
        self._apply_splitter_defaults()
        self.append_app_log(tr("已重置界面布局。"))

    # ------------------------------------------------------------------ settings / theme
    def _current_theme_id(self) -> str:
        app = QApplication.instance()
        if app is None:
            return "light"
        raw = app.property("wfpThemeId") or app.property("wfpTheme") or "light"
        return normalize_theme_id(raw)

    def _current_theme_mode(self) -> str:
        return theme_mode(self._current_theme_id())

    def _refresh_update_icon(self, theme: Optional[str] = None) -> None:
        """Render the update SVG icon for the given theme (neutral label colors)."""
        button = getattr(self, "update_btn", None)
        if button is None:
            return
        tokens = tokens_for(normalize_theme_id(theme or self._current_theme_id()))
        ratio = float(button.devicePixelRatioF() or self.devicePixelRatioF() or 1.0)
        icon = QIcon()
        normal = render_svg_pixmap("update_ready.svg", 20, 20, ratio, color=tokens["text_label"])
        hover = render_svg_pixmap("update_ready.svg", 20, 20, ratio, color=tokens["text_strong"])
        disabled = render_svg_pixmap("update_ready.svg", 20, 20, ratio, color=tokens["text_disabled"])
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Selected, QIcon.State.Off)
        icon.addPixmap(disabled, QIcon.Mode.Disabled, QIcon.State.Off)
        button.setIcon(icon)

    def _refresh_update_button(self) -> None:
        """软件有新版本时在顶栏右侧显示 SVG 更新图标。"""
        button = getattr(self, "update_btn", None)
        if button is None:
            return
        manager = getattr(self, "update_manager", None)
        result = getattr(manager, "result", None) if manager is not None else None
        latest = str(getattr(result, "latest_version", "") or "") if result is not None else ""
        if result is None or not getattr(result, "has_update", False) or not latest:
            button.setVisible(False)
            return
        button.setToolTip(tr("发现新版本 v{}，点击前往更新管理").format(latest))
        button.setAccessibleName(tr("发现新版本 v{}").format(latest))
        button.setAccessibleDescription(tr("打开设置—更新管理，查看并安装 v{}").format(latest))
        self._refresh_update_icon()
        button.setVisible(True)

    def _refresh_settings_icon(self, theme: Optional[str] = None) -> None:
        """Render the gear icon for the given theme, keeping it crisp on HiDPI."""
        button = getattr(self, "settings_btn", None)
        if button is None:
            return
        tokens = tokens_for(normalize_theme_id(theme or self._current_theme_id()))
        ratio = float(button.devicePixelRatioF() or self.devicePixelRatioF() or 1.0)
        icon = QIcon()
        normal = render_svg_pixmap("settings.svg", 20, 20, ratio, color=tokens["text_label"])
        hover = render_svg_pixmap("settings.svg", 20, 20, ratio, color=tokens["text_strong"])
        disabled = render_svg_pixmap("settings.svg", 20, 20, ratio, color=tokens["text_disabled"])
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Selected, QIcon.State.Off)
        icon.addPixmap(disabled, QIcon.Mode.Disabled, QIcon.State.Off)
        button.setIcon(icon)

    def _refresh_github_icon(self, theme: Optional[str] = None) -> None:
        """Render the GitHub mark for the given theme, crisp on HiDPI."""
        button = getattr(self, "github_btn", None)
        if button is None:
            return
        tokens = tokens_for(normalize_theme_id(theme or self._current_theme_id()))
        ratio = float(button.devicePixelRatioF() or self.devicePixelRatioF() or 1.0)
        icon = QIcon()
        normal = render_svg_pixmap("github.svg", 20, 20, ratio, color=tokens["text_label"])
        hover = render_svg_pixmap("github.svg", 20, 20, ratio, color=tokens["text_strong"])
        disabled = render_svg_pixmap("github.svg", 20, 20, ratio, color=tokens["text_disabled"])
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Selected, QIcon.State.Off)
        icon.addPixmap(disabled, QIcon.Mode.Disabled, QIcon.State.Off)
        button.setIcon(icon)

    def _open_project_repo(self) -> None:
        QDesktopServices.openUrl(QUrl(PROJECT_URL))

    def _refresh_theme_icon(self, mode: Optional[str] = None, theme: Optional[str] = None) -> None:
        """Render the sun/moon SVG in neutral label colors (accent only as hover feedback)."""
        button = getattr(self, "theme_btn", None)
        if button is None:
            return
        target = normalize_theme_mode(mode or self._current_theme_mode())
        # 浅色模式显示月亮（提示可切到深色），深色模式显示太阳
        icon_name = "theme_moon.svg" if target == "light" else "theme_sun.svg"
        tip = tr("切换为深色模式") if target == "light" else tr("切换为浅色模式")
        button.setToolTip(tip)
        button.setAccessibleDescription(tip)
        tokens = tokens_for(normalize_theme_id(theme or self._current_theme_id()))
        ratio = float(button.devicePixelRatioF() or self.devicePixelRatioF() or 1.0)
        normal = render_svg_pixmap(icon_name, 20, 20, ratio, color=tokens["text_label"])
        hover = render_svg_pixmap(icon_name, 20, 20, ratio, color=tokens["text_strong"])
        disabled = render_svg_pixmap(icon_name, 20, 20, ratio, color=tokens["text_disabled"])
        icon = QIcon()
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Selected, QIcon.State.Off)
        icon.addPixmap(disabled, QIcon.Mode.Disabled, QIcon.State.Off)
        button.setIcon(icon)

    def _init_theme_actions(self) -> None:
        """创建 14 套主题的互斥菜单动作（macOS 系统菜单栏与 Windows 标题栏菜单共用）。"""
        self._theme_actions: dict = {}
        self._theme_action_group = QActionGroup(self)
        self._theme_action_group.setExclusive(True)
        current = self._current_theme_id()
        for spec in THEME_SPECS:
            theme_id = spec["id"]
            action = QAction(theme_display_name(theme_id), self)
            action.setCheckable(True)
            action.setChecked(theme_id == current)
            action.setData(theme_id)
            action.triggered.connect(
                lambda _=False, tid=theme_id: self._apply_theme_id(tid)
            )
            self._theme_action_group.addAction(action)
            self._theme_actions[theme_id] = action

    def _populate_theme_menu(self, menu: QMenu) -> None:
        previous_mode = None
        for spec in THEME_SPECS:
            mode = spec.get("mode", "light")
            if previous_mode is not None and mode != previous_mode:
                menu.addSeparator()
            previous_mode = mode
            action = self._theme_actions.get(spec["id"])
            if action is not None:
                menu.addAction(action)

    def _build_theme_menu(self, parent=None) -> QMenu:
        menu = RoundedMenu(parent or self)
        self._populate_theme_menu(menu)
        return menu

    def _install_native_app_menu(self) -> None:
        """macOS 应用菜单：关于 / 检查更新… / 偏好设置… / 退出（隐藏、服务等由 Qt 标准项提供）。

        Qt 6 Cocoa 只把「位于 QMenu 内」的角色动作合并进系统应用菜单：直接
        ``menuBar().addAction(...)`` 的动作不会出现在菜单栏（会被静默丢弃）。
        因此这里用一个承载菜单放入四项，Qt 迁移动作后该菜单会自动隐藏。
        关于 / 检查更新 / 偏好设置使用 ApplicationSpecificRole，以保留自定义中文
        文案与顺序（AboutRole / PreferencesRole 会被强制替换为 Qt 标准标题）。
        """
        menu_bar = self.menuBar()
        holder = menu_bar.addMenu(tr("应用"))
        self._native_app_menu_holder = holder

        self._native_about_action = QAction(tr("关于 {}").format(APP_NAME), self)
        self._native_about_action.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
        self._native_about_action.triggered.connect(lambda: self._open_settings_page("about"))

        self._native_check_update_action = QAction(tr("检查更新…"), self)
        self._native_check_update_action.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
        self._native_check_update_action.triggered.connect(
            lambda: self._open_settings_page("updates", check_updates=True)
        )

        self._native_preferences_action = QAction(tr("偏好设置…"), self)
        self._native_preferences_action.setMenuRole(QAction.MenuRole.ApplicationSpecificRole)
        self._native_preferences_action.setShortcut(QKeySequence.StandardKey.Preferences)
        self._native_preferences_action.triggered.connect(self._open_settings)

        self._native_quit_action = QAction(tr("退出 {}").format(APP_NAME), self)
        self._native_quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        self._native_quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self._native_quit_action.triggered.connect(self.close)

        for action in (
            self._native_about_action,
            self._native_check_update_action,
            self._native_preferences_action,
            self._native_quit_action,
        ):
            holder.addAction(action)

    def _install_native_theme_menu(self) -> None:
        """macOS 系统菜单栏增加「主题」菜单（Qt 会自动移到屏幕顶部菜单栏）。"""
        menu_bar = self.menuBar()
        self._native_theme_menu = menu_bar.addMenu(tr("主题"))
        self._populate_theme_menu(self._native_theme_menu)

    def _sync_theme_actions(self, theme_id: str) -> None:
        actions = getattr(self, "_theme_actions", None)
        if not actions:
            return
        action = actions.get(normalize_theme_id(theme_id))
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def _toggle_theme_mode(self) -> None:
        target = "dark" if self._current_theme_mode() == "light" else "light"
        self._apply_theme_mode(target)

    def _apply_theme_mode(self, mode: str) -> None:
        """切换到指定深浅模式：沿用该模式上次选用的主题（无记录则用默认主题）。"""
        raw = str(mode or "").strip().lower()
        target = config_store.load_theme_for_mode(raw) if raw in ("light", "dark") else raw
        self._apply_theme_id(target)

    def _apply_theme_id(self, theme_id: str) -> None:
        """应用某个具体主题（浅色/深色共 14 套），并记住当前与同模式上次选择。"""
        app = QApplication.instance()
        current_id = self._current_theme_id()
        target = normalize_theme_id(theme_id)
        if app is not None:
            apply_theme(app, target)
        config_store.save_theme_for_mode(target)
        target_mode = theme_mode(target)
        self.panel.refresh_theme()
        self._refresh_settings_icon(target)
        self._refresh_github_icon(target)
        self._refresh_theme_icon(target_mode, target)
        self._refresh_update_icon(target)
        self.nav_sidebar.refresh_theme(target)
        if self.window_controls is not None:
            self.window_controls.refresh_theme()
        self.log_view.viewport().update()
        self.file_list.viewport().update()
        self.update()
        self._sync_theme_actions(target)
        if target != current_id:
            if target_mode != theme_mode(current_id):
                self.append_app_log(tr("已切换为{}模式。").format(tr("深色") if target_mode == "dark" else tr("浅色")))
            else:
                self.append_app_log(tr("已切换为「{}」主题。").format(theme_display_name(target)))

    def _open_settings(self) -> None:
        self._open_settings_page(None)

    def _open_settings_page(self, page: Optional[str] = None, *, check_updates: bool = False) -> None:
        dialog = SettingsDialog(
            self.panel.collect_config,
            self.panel.apply_named_template,
            self.append_app_log,
            on_theme_change=self._apply_theme_id,
            current_theme_provider=self._current_theme_id,
            on_show_help=self._show_help_window,
            on_reset_layout=self._reset_layout,
            on_reload_config=self._reload_config_from_disk,
            on_output_dir_change=self._on_output_dir_setting_changed,
            on_preview_change=self._set_preview_enabled,
            on_preview_browser_change=self._set_preview_browser,
            installed_fonts=self.installed_fonts,
            on_help=self._on_help,
            update_manager=self.update_manager,
            parent=self,
            initial_page=page,
        )
        if check_updates and hasattr(dialog, "start_update_check"):
            dialog.start_update_check()
        dialog.exec()
        self.panel.refresh_templates()

    def retranslate_ui(self, previous=None, language=None) -> None:
        """界面语言切换后刷新主窗口里按当前状态动态拼接的文案。"""
        self.setWindowTitle(f"{tr(APP_TITLE)} v{__version__}")
        self._refresh_output_dir_label()
        self._refresh_theme_icon()
        self._refresh_update_button()
        self.count_chip.setText(tr("{} 个文件").format(self.file_list.count()))
        self.start_btn.setText(
            tr("处理中，请稍候...") if self.is_processing else tr("开始处理")
        )
        self.file_list.set_placeholder(tr("可以拖拽文件或文件夹到这里"))
        self.file_list.retranslate_ui(previous, language)
        for row in range(self.file_list.count()):
            path = self._row_file_path(row)
            name_item = self.file_list.item(row, 0)
            if name_item is not None:
                status = str(name_item.data(FILE_STATUS_ROLE) or "pending")
                status_item = self.file_list.item(row, 1)
                if status_item is not None:
                    status_item.setText(tr(FILE_STATUS_TEXT.get(status, status)))
                self._update_row_tooltip(row)
            if path:
                self.file_list.setCellWidget(row, 2, self._build_row_actions(path))
        if self.is_processing:
            self._set_row_actions_enabled(False)
        if previous and language:
            self.update_manager.retranslate_messages(previous, language)

    # ------------------------------------------------------------------ updates
    def _on_update_install_finished(self, result) -> None:
        if result.success:
            QTimer.singleShot(900, self._quit_for_update)
        else:
            self.append_app_log(tr("更新失败：{}").format(result.message))

    def _quit_for_update(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.quit()
        # 兜底：若模态对话框等阻塞了退出流程，1.5s 后强制结束旧进程，
        # 后台重启脚本只会在旧进程退出后启动新实例，避免出现两个图标。
        QTimer.singleShot(1500, self._force_exit_for_update)

    @staticmethod
    def _force_exit_for_update() -> None:
        os._exit(0)

    def _reload_config_from_disk(self) -> None:
        config, source = load_initial_config()
        self.panel.apply_config(config)
        self._log_config_and_fonts(config, source)

    # ------------------------------------------------------------------ help window
    def _show_help_window(self, parent: Optional[QWidget] = None) -> None:
        anchor = parent if isinstance(parent, QWidget) else self
        dialog = QDialog(anchor)
        dialog.setProperty("wfpTitlebarBg", "surface")
        dialog.setWindowTitle(tr("使用说明"))
        dialog.resize(660, 680)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        viewer = QPlainTextEdit(dialog)
        viewer.setObjectName("HelpView")
        viewer.setReadOnly(True)
        viewer.setPlainText(build_help_text())
        layout.addWidget(viewer, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close_btn = QPushButton(tr("关闭"), dialog)
        close_btn.setMinimumWidth(88)
        close_btn.clicked.connect(dialog.accept)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)
        dialog.exec()

    # ------------------------------------------------------------------ file list management
    def _update_list_placeholder(self) -> None:
        self.count_chip.setText(tr("{} 个文件").format(self.file_list.count()))
        self.file_list.viewport().update()
        self._update_file_actions()

    def _update_file_actions(self) -> None:
        """空列表 / 未选中时禁用「移除文件」「清空列表」「定位原文档」。"""
        remove_btn = getattr(self, "remove_files_btn", None)
        clear_btn = getattr(self, "clear_list_btn", None)
        if remove_btn is None or clear_btn is None:
            return
        has_selection = bool(self.file_list.selectedItems())
        remove_btn.setEnabled(has_selection)
        clear_btn.setEnabled(self.file_list.count() > 0)
        reveal_btn = getattr(self, "reveal_file_btn", None)
        if reveal_btn is not None:
            reveal_btn.setEnabled(has_selection)

    def _add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            tr("添加文件"),
            "",
            tr("所有支持的文件 (*.docx *.doc *.wps *.txt *.md);;"
               "Word 文档 (*.docx *.doc);;WPS 文档 (*.wps);;"
               "纯文本 (*.txt);;Markdown (*.md)"),
        )
        if files:
            self._add_paths(files)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("添加文件夹"))
        if folder:
            self._add_paths([folder])

    def _remove_files(self) -> None:
        rows = sorted(
            {item.row() for item in self.file_list.selectedItems()}, reverse=True
        )
        for row in rows:
            self.file_list.removeRow(row)
        self._update_list_placeholder()

    def _clear_list(self) -> None:
        self.file_list.clear()
        self._update_list_placeholder()

    def _should_scan_folder(self, folder_path: str) -> bool:
        file_count = 0
        for _root, _dirs, files in os.walk(folder_path):
            file_count += len(files)
            if file_count > LARGE_FOLDER_FILE_CONFIRM_THRESHOLD:
                folder_name = os.path.basename(os.path.normpath(folder_path)) or folder_path
                reply = QMessageBox.question(
                    self,
                    tr("确认"),
                    tr(
                        "文件夹“{}”包含超过 {} 个文件，继续扫描可能需要较长时间。\n\n确定继续扫描吗？"
                    ).format(folder_name, LARGE_FOLDER_FILE_CONFIRM_THRESHOLD),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                return reply == QMessageBox.StandardButton.Yes
        return True

    def _add_paths(self, paths: List[str]) -> None:
        existing = {self._row_file_path(i) for i in range(self.file_list.count())}
        added_count = 0
        skipped_dirs = 0
        for path in paths:
            if os.path.isdir(path):
                if not self._should_scan_folder(path):
                    skipped_dirs += 1
                    self.append_log(tr("已跳过文件夹: {}").format(path))
                    continue
                for root, _dirs, files in os.walk(path):
                    for name in files:
                        if name.lower().endswith(SUPPORTED_FILE_EXTENSIONS):
                            full_path = os.path.join(root, name)
                            if full_path not in existing:
                                self._append_file_item(full_path)
                                existing.add(full_path)
                                added_count += 1
            elif os.path.isfile(path):
                if path.lower().endswith(SUPPORTED_FILE_EXTENSIONS) and path not in existing:
                    self._append_file_item(path)
                    existing.add(path)
                    added_count += 1
        if added_count > 0:
            self.append_log(tr("通过按钮或拖拽添加了 {} 个新文件。").format(added_count))
        if skipped_dirs > 0:
            self.append_log(tr("已跳过 {} 个大文件夹。").format(skipped_dirs))
        self._update_list_placeholder()

    def _row_file_path(self, row: int) -> str:
        item = self.file_list.item(row, 0)
        if item is None:
            return ""
        return str(item.data(FILE_PATH_ROLE) or item.text())

    def _find_file_row(self, path: str) -> int:
        for row in range(self.file_list.count()):
            if self._row_file_path(row) == path:
                return row
        return -1

    def _append_file_item(self, path: str) -> None:
        row = self.file_list.rowCount()
        self.file_list.insertRow(row)
        display_name = os.path.basename(path.rstrip("/\\")) or path
        name_item = QTableWidgetItem(display_name)
        name_item.setData(FILE_PATH_ROLE, path)
        self.file_list.setItem(row, 0, name_item)
        status_item = QTableWidgetItem(tr(FILE_STATUS_TEXT["pending"]))
        self.file_list.setItem(row, 1, status_item)
        self.file_list.setCellWidget(row, 2, self._build_row_actions(path))
        self._apply_row_state(row, "pending", "", "", "")

    def _build_row_actions(self, path: str) -> QWidget:
        """操作列：单独处理 / 预览 / 查看详情 / 从列表移除（按钮随行，不依赖固定行号）。"""
        holder = QWidget(self.file_list)
        holder.setObjectName("RowActions")
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        process_btn = QPushButton(tr("处理"), holder)
        process_btn.setObjectName("LinkButton")
        process_btn.setFixedHeight(24)
        process_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        process_btn.setToolTip(tr("仅用当前参数处理这个文档"))
        process_btn.clicked.connect(lambda _=False, p=path: self._process_single_file(p))

        preview_btn = None
        if self._preview_enabled:
            preview_btn = QPushButton(tr("预览"), holder)
            preview_btn.setObjectName("LinkButton")
            preview_btn.setFixedHeight(24)
            preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            from .preview_dialog import preview_support

            support = preview_support()
            if support.supported:
                preview_btn.setToolTip(tr("高保真预览该文档（支持 .docx，使用系统浏览器打开）"))
            else:
                preview_btn.setEnabled(False)
                preview_btn.setToolTip(tr("当前系统不支持预览：{}").format(support.reason))
            preview_btn.clicked.connect(lambda _=False, p=path: self._preview_file(p))

        btn = QPushButton(tr("详情"), holder)
        btn.setObjectName("LinkButton")
        btn.setFixedHeight(24)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tr("查看该文档的处理详情"))
        btn.clicked.connect(lambda _=False, p=path: self._show_file_detail(p))

        remove_btn = QPushButton(tr("移除"), holder)
        remove_btn.setObjectName("LinkButton")
        remove_btn.setFixedHeight(24)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setToolTip(tr("从列表中移除该文档（不删除原文件）"))
        remove_btn.clicked.connect(lambda _=False, p=path: self._remove_file_path(p))

        layout.addWidget(process_btn)
        if preview_btn is not None:
            layout.addWidget(preview_btn)
        layout.addWidget(btn)
        layout.addWidget(remove_btn)
        holder.process_btn = process_btn
        holder.preview_btn = preview_btn
        holder.remove_btn = remove_btn
        return holder

    def _set_preview_enabled(self, enabled: bool) -> None:
        """设置「预览配置」的启用开关变化后，即时刷新所有行的操作列。"""
        enabled = bool(enabled)
        if enabled == self._preview_enabled:
            return
        self._preview_enabled = enabled
        self.file_list.setUpdatesEnabled(False)
        try:
            for row in range(self.file_list.rowCount()):
                path = self._row_file_path(row)
                if not path:
                    continue
                self.file_list.setCellWidget(row, 2, self._build_row_actions(path))
        finally:
            self.file_list.setUpdatesEnabled(True)
        if self.is_processing:
            self._set_row_actions_enabled(False)

    def _set_preview_browser(self, browser_id: str) -> None:
        """设置「预览配置」的预览浏览器（default 表示系统默认浏览器）。"""
        self._preview_browser_id = str(browser_id or "default").strip().lower() or "default"

    def _set_row_actions_enabled(self, enabled: bool) -> None:
        """批量/单独处理期间禁用每行的「处理」「移除」，避免并发与行变动。"""
        for row in range(self.file_list.count()):
            holder = self.file_list.cellWidget(row, 2)
            if holder is None:
                continue
            for name in ("process_btn", "remove_btn"):
                button = getattr(holder, name, None)
                if button is not None:
                    button.setEnabled(enabled)

    def _remove_file_path(self, path: str) -> None:
        """移除单个文件（只移出列表，不动磁盘上的文件）。"""
        row = self._find_file_row(path)
        if row < 0:
            return
        self.file_list.removeRow(row)
        self._update_list_placeholder()

    def _apply_row_state(self, row: int, status: str, output: str, message: str, details=None) -> None:
        name_item = self.file_list.item(row, 0)
        if name_item is None:
            return
        name_item.setData(FILE_STATUS_ROLE, status)
        name_item.setData(FILE_OUTPUT_ROLE, output or "")
        name_item.setData(FILE_MESSAGE_ROLE, message or "")
        if details is not None:
            name_item.setData(FILE_DETAIL_ROLE, details)
        status_item = self.file_list.item(row, 1)
        if status_item is not None:
            status_item.setText(tr(FILE_STATUS_TEXT.get(status, status)))
            status_item.setData(FILE_STATUS_ROLE, status)
        self._update_row_tooltip(row)

    def _update_row_tooltip(self, row: int) -> None:
        path = self._row_file_path(row)
        name_item = self.file_list.item(row, 0)
        if name_item is None:
            return
        status = str(name_item.data(FILE_STATUS_ROLE) or "pending")
        output = str(name_item.data(FILE_OUTPUT_ROLE) or "")
        message = str(name_item.data(FILE_MESSAGE_ROLE) or "")
        lines = [tr("原文档：{}").format(path)]
        if output:
            lines.append(tr("输出文件：{}").format(output))
        if message and status in ("failed", "skipped"):
            lines.append(tr("说明：{}").format(message))
        lines.append(tr("双击：已完成打开输出 / 其它状态定位原文档；右键更多操作"))
        tip = "\n".join(lines)
        for col in (0, 1):
            item = self.file_list.item(row, col)
            if item is not None:
                item.setToolTip(tip)

    def _reset_file_states(self) -> None:
        for row in range(self.file_list.count()):
            self._apply_row_state(row, "pending", "", "")
        self.file_list.viewport().update()

    def _on_file_state(self, data: dict) -> None:
        row = int(data.get("index", -1))
        if self.file_list.item(row, 0) is None:
            return
        status = str(data.get("status") or "pending")
        output = str(data.get("output") or "")
        message = str(data.get("message") or "")
        details = data.get("details")
        self._apply_row_state(row, status, output, message, None if details is None else str(details))
        self.file_list.viewport().update()

    # ------------------------------------------------------------------ file open / reveal / details
    def _open_local_path(self, path: str) -> None:
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _reveal_path(self, path: str) -> None:
        """在系统文件管理器中显示文件（并选中它）；不存在时打开所在目录。"""
        if not path:
            return
        target = Path(path)
        if not target.exists():
            parent = target.parent
            if parent.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(parent)))
            return
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(target)])
            elif os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))
        except Exception:  # noqa: BLE001
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))

    def _reveal_selected_source(self) -> None:
        items = self.file_list.selectedItems()
        if items:
            self._reveal_path(self._row_file_path(items[0].row()))

    def _on_file_double_clicked(self, item) -> None:
        row = item.row() if hasattr(item, "row") else -1
        name_item = self.file_list.item(row, 0)
        if name_item is None:
            return
        status = str(name_item.data(FILE_STATUS_ROLE) or "pending")
        output = str(name_item.data(FILE_OUTPUT_ROLE) or "")
        if status == "success" and output and Path(output).exists():
            self._open_local_path(output)
        else:
            self._reveal_path(self._row_file_path(row))

    def _on_file_context_menu(self, pos) -> None:
        index = self.file_list.indexAt(pos)
        if not index.isValid():
            return
        row = index.row()
        selected_rows = {it.row() for it in self.file_list.selectedItems()}
        if row not in selected_rows:
            self.file_list.clearSelection()
            self.file_list.selectRow(row)
        path = self._row_file_path(row)
        name_item = self.file_list.item(row, 0)
        if name_item is None:
            return
        output = str(name_item.data(FILE_OUTPUT_ROLE) or "")
        has_output = bool(output) and Path(output).exists()
        menu = RoundedMenu(self)
        act_process_this = menu.addAction(tr("单独处理该文件"))
        act_process_this.setEnabled(not self.is_processing)
        act_process_this.triggered.connect(lambda _=False, p=path: self._process_single_file(p))
        if self._preview_enabled:
            act_preview = menu.addAction(tr("预览文档…"))
            from .preview_dialog import preview_support

            preview_state = preview_support()
            act_preview.setEnabled(preview_state.supported)
            if not preview_state.supported:
                act_preview.setToolTip(tr("当前系统不支持预览：{}").format(preview_state.reason))
            act_preview.triggered.connect(lambda _=False, p=path: self._preview_file(p))
        act_detail = menu.addAction(tr("查看处理详情…"))
        act_detail.triggered.connect(lambda _=False, p=path: self._show_file_detail(p))
        menu.addSeparator()
        act_open = menu.addAction(tr("打开输出文件"))
        act_open.setEnabled(has_output)
        act_open.triggered.connect(lambda _=False: self._open_local_path(output))
        act_show_output = menu.addAction(tr("在文件管理器中显示输出"))
        act_show_output.setEnabled(bool(output))
        act_show_output.triggered.connect(lambda _=False: self._reveal_path(output))
        menu.addSeparator()
        act_reveal = menu.addAction(tr("定位原文档位置"))
        act_reveal.triggered.connect(lambda _=False: self._reveal_path(path))
        act_remove_one = menu.addAction(tr("从列表移除该文件"))
        act_remove_one.setEnabled(not self.is_processing)
        act_remove_one.triggered.connect(lambda _=False, p=path: self._remove_file_path(p))
        act_remove = menu.addAction(tr("从列表移除选中项"))
        act_remove.triggered.connect(lambda _=False: self._remove_files())
        menu.exec(self.file_list.viewport().mapToGlobal(pos))

    def _show_file_detail(self, path: str) -> None:
        row = self._find_file_row(path)
        if row < 0:
            return
        name_item = self.file_list.item(row, 0)
        status = str(name_item.data(FILE_STATUS_ROLE) or "pending")
        output = str(name_item.data(FILE_OUTPUT_ROLE) or "")
        message = str(name_item.data(FILE_MESSAGE_ROLE) or "")
        details = str(name_item.data(FILE_DETAIL_ROLE) or "")

        dialog = FileDetailDialog(
            self,
            name=os.path.basename(path),
            path=path,
            status=status,
            output=output,
            message=message,
            details=details,
            on_reveal=self._reveal_path,
            on_open=self._open_local_path,
        )
        dialog.exec()

    def _preview_file(self, path: str) -> None:
        """高保真预览 .docx 原文档：生成本地离线预览页并用系统浏览器打开。"""
        if not path or not Path(path).is_file():
            QMessageBox.warning(self, tr("文档预览"), tr("文件不存在：\n{}").format(path))
            return
        from .preview_dialog import open_docx_preview, preview_support

        support = preview_support()
        if not support.supported:
            QMessageBox.information(
                self,
                tr("文档预览"),
                tr("当前系统不支持文档预览：{}。\n可使用系统程序打开原文件。").format(support.reason),
            )
            return
        ext = os.path.splitext(path)[1].lower()
        if ext != ".docx":
            if ext in (".doc", ".wps"):
                message = tr("当前仅支持预览 .docx 文档。\n.doc / .wps 文件请先处理后再预览输出文件，或用系统程序打开。")
            else:
                message = tr("当前仅支持预览 .docx 文档。")
            QMessageBox.information(self, tr("文档预览"), message)
            return
        try:
            open_docx_preview(path, browser_id=self._preview_browser_id)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, tr("文档预览"), tr("无法打开文档预览：\n{}").format(exc))

    # ------------------------------------------------------------------ processing
    def _prepare_output_dir(self) -> Optional[Path]:
        """确认输出目录可用（不存在则创建）；失败时提示并返回 None。"""
        output_dir_path = self._effective_output_dir()
        try:
            if output_dir_path.exists() and not output_dir_path.is_dir():
                raise NotADirectoryError(tr("不是文件夹：{}").format(output_dir_path))
            output_dir_path.mkdir(parents=True, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            message = tr("无法创建或访问输出目录：\n{}\n\n{}").format(output_dir_path, exc)
            self.append_log(tr("输出目录不可用：{}（{}）").format(output_dir_path, exc))
            QMessageBox.critical(self, tr("输出目录不可用"), message)
            return None
        return output_dir_path

    def _begin_processing_ui(self, output_dir_path: Path, extra_log: Optional[str] = None) -> None:
        self._clear_log()
        self.append_log(tr("输出目录：{}").format(output_dir_path))
        if extra_log:
            self.append_log(extra_log)
        self.is_processing = True
        self.start_btn.setEnabled(False)
        self.start_btn.setText(tr("处理中，请稍候..."))
        self._set_row_actions_enabled(False)
        self._set_progress(0, tr("开始处理..."))

    def _process_single_file(self, path: str) -> None:
        """只处理列表中的某一个文件，其它行状态保持不变。"""
        if self.is_processing:
            QMessageBox.information(self, tr("提示"), tr("正在处理中，请稍候..."))
            return
        row = self._find_file_row(path)
        if row < 0:
            return
        collected_config = self.panel.collect_config()
        if should_confirm_processing([path]):
            reply = QMessageBox.question(
                self,
                tr("处理前重要提示"),
                warning_message(),
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Ok,
            )
            if reply != QMessageBox.StandardButton.Ok:
                self.append_log(tr("用户已取消操作。"))
                return

        output_dir_path = self._prepare_output_dir()
        if output_dir_path is None:
            return

        self._begin_processing_ui(
            output_dir_path,
            tr("单独处理：{}").format(os.path.basename(path)),
        )
        self._apply_row_state(row, "pending", "", "")
        self.file_list.viewport().update()

        worker = FormatWorker(
            collected_config,
            "files",
            files=[path],
            output_dir=str(output_dir_path),
            font_resolver=self.font_resolver.resolve,
            single_mode=True,
        )
        # worker 里只有 1 个文件（index=0），需要映射回列表中的实际行
        worker.log.connect(self.append_log)
        worker.progress.connect(self._set_progress)
        worker.file_state.connect(lambda data, r=row: self._on_file_state({**data, "index": r}))
        worker.error.connect(self._on_worker_error)
        worker.finished.connect(self._restore_after_processing)
        self.worker = worker
        worker.start()

    def _start_processing(self) -> None:
        if self.is_processing:
            QMessageBox.information(self, tr("提示"), tr("正在处理中，请稍候..."))
            return
        active_tab_index = 0 if self.tab_file_btn.isChecked() else 1
        collected_config = self.panel.collect_config()
        file_list: List[str] = []
        text_content = ""

        if active_tab_index == 0:
            file_list = [self._row_file_path(i) for i in range(self.file_list.count())]
            if not file_list:
                QMessageBox.warning(self, tr("警告"), tr("文件列表为空，请先添加文件！"))
                return
        else:
            text_content = self.text_input.toPlainText().strip()
            if not text_content:
                QMessageBox.warning(self, tr("警告"), tr("文本框内容为空！"))
                return

        # 只有本次任务真的会调用 Word/WPS 时才弹出处理前确认
        if should_confirm_processing(file_list, text_mode=active_tab_index == 1):
            reply = QMessageBox.question(
                self,
                tr("处理前重要提示"),
                warning_message(),
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Ok,
            )
            if reply != QMessageBox.StandardButton.Ok:
                self.append_log(tr("用户已取消操作。"))
                return

        output_dir_path = self._prepare_output_dir()
        if output_dir_path is None:
            return

        output_dir = str(output_dir_path)
        output_path: Optional[str] = None
        if active_tab_index == 1:
            output_path = str(unique_output_path(output_dir_path, "formatted_document"))

        self._reset_file_states()
        self._begin_processing_ui(output_dir_path, tr("输出文件：{}").format(output_path) if output_path else None)

        worker = FormatWorker(
            collected_config,
            "files" if active_tab_index == 0 else "text",
            files=file_list,
            output_dir=output_dir,
            text_content=text_content,
            output_path=output_path,
            font_resolver=self.font_resolver.resolve,
        )
        worker.log.connect(self.append_log)
        worker.progress.connect(self._set_progress)
        worker.summary.connect(self._on_worker_summary)
        worker.text_done.connect(self._on_worker_text_done)
        worker.file_state.connect(self._on_file_state)
        worker.error.connect(self._on_worker_error)
        worker.finished.connect(self._restore_after_processing)
        self.worker = worker
        worker.start()

    def _on_worker_summary(self, payload: dict) -> None:
        QMessageBox.information(self, tr("完成"), payload.get("message", tr("批量处理完成！")))

    def _on_worker_text_done(self, path: str) -> None:
        QMessageBox.information(self, tr("完成"), tr("文档排版成功！\n文件已保存至：\n{}").format(path))

    def _on_worker_error(self, message: str) -> None:
        QMessageBox.critical(self, tr("错误"), tr("处理过程中发生错误：\n{}").format(message))

    def _restore_after_processing(self) -> None:
        self.is_processing = False
        self.worker = None
        self.start_btn.setEnabled(True)
        self.start_btn.setText(tr("开始处理"))
        self._set_row_actions_enabled(True)

    # ------------------------------------------------------------------ close handling
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self.styleSheet():
            apply_window_theme(self, self._current_theme_id())
        if self._use_native_titlebar:
            central = self.centralWidget()
            if central is not None:
                central.installEventFilter(self)
            self._titlebar_timer.start()
            self._titlebar_reapply_timer.start()

    def closeEvent(self, event):  # noqa: N802
        if self.is_processing:
            reply = QMessageBox.question(
                self,
                tr("确认"),
                tr("任务仍在进行中，确定要退出吗？"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.panel.flush_autosave()
        event.accept()

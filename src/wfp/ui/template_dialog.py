"""Settings dialog with a left navigation sidebar and grouped setting cards."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Callable, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import i18n
from ..i18n import tr
from ..platform import config_store
from ..platform import templates as template_store
from ..platform import updater
from ..version import (
    APP_NAME,
    LICENSE_NAME,
    LICENSE_SUMMARY,
    PROJECT_URL,
    SUBTITLE,
    about_info_items,
    about_info_text,
)
from .app_log import app_log
from .markdown_view import MarkdownView
from .params_panel import ParamsPanel
from .rename_dialog import TemplateRenameDialog
from .theme import (
    apply_window_theme,
    current_theme_id,
    normalize_theme_id,
    normalize_theme_mode,
    render_app_logo,
    render_svg_pixmap,
    theme_display_name,
    theme_mode,
    tokens_for,
)
from .theme_gallery import ThemeGallery
from .update_manager import UpdateManager
from .widgets import ElidedLabel, LanguageSegmented, RoundedMenu, ToggleSwitch, WheelSafeComboBox


class _SettingsNavList(QListWidget):
    """侧栏导航列表：支持分组分隔线，以及把“关于”固定到侧栏底部。

    列表里插入一个不可选中、不可见的占位项（spacer），其高度随侧栏高度
    自动伸缩，使最后一项“关于”始终贴近底部；搜索过滤时占位高度同步收缩。
    """

    SPACER_KEY = "__spacer__"

    def __init__(self, parent: Optional[QWidget] = None, row_height: int = 44):
        super().__init__(parent)
        self._row_height = int(row_height)
        self._spacer_row = -1
        self._divider_rows: List[int] = []
        self._divider_color = QColor("#E3E9F2")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setIconSize(QSize(18, 18))

    def set_divider_rows(self, rows) -> None:
        self._divider_rows = list(rows)
        self.viewport().update()

    def set_divider_color(self, color: str) -> None:
        self._divider_color = QColor(color)
        self.viewport().update()

    def set_spacer_row(self, row: int) -> None:
        self._spacer_row = int(row)
        self._fit_spacer()

    def refresh_layout(self) -> None:
        self._fit_spacer()
        self.viewport().update()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit_spacer()

    def _fit_spacer(self) -> None:
        row = self._spacer_row
        if row < 0 or row >= self.count():
            return
        visible = sum(
            1
            for index in range(self.count())
            if index != row and not self.item(index).isHidden()
        )
        available = self.viewport().height() - visible * self._row_height - 10
        height = max(12, int(available))
        spacer = self.item(row)
        hint = spacer.sizeHint()
        if hint.height() != height:
            hint.setHeight(height)
            spacer.setSizeHint(hint)

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if not self._divider_rows:
            return
        painter = QPainter(self.viewport())
        pen = QPen(self._divider_color)
        pen.setWidth(1)
        painter.setPen(pen)
        for row in self._divider_rows:
            if row < 0 or row >= self.count():
                continue
            item = self.item(row)
            if item is None or item.isHidden():
                continue
            rect = self.visualItemRect(item)
            if not rect.isValid() or rect.height() <= 0:
                continue
            y = rect.top()
            painter.drawLine(rect.left() + 10, y, rect.right() - 10, y)
        painter.end()


class SettingsDialog(QDialog):
    """Settings: left nav (常规 / 配置模板 / 模板与迁移 / 更新管理 / 关于) + cards."""

    NAV_ROW_HEIGHT = 44
    NAV_GROUP_STARTS = ("templates", "updates")
    NAV_ICONS = {
        "general": "nav_general.svg",
        "appearance": "nav_appearance.svg",
        "preview": "nav_preview.svg",
        "templates": "nav_templates.svg",
        "storage": "nav_storage.svg",
        "updates": "nav_updates.svg",
        "logs": "nav_log.svg",
        "about": "app_logo.svg",
    }
    NAV_ITEMS = (
        ("general", "常规", ("输出", "目录", "保存", "布局", "帮助", "说明", "重置")),
        ("appearance", "外观", ("外观", "主题", "配色", "颜色", "浅色", "深色", "外观主题")),
        ("preview", "预览配置", ("预览", "文档", "docx", "浏览器", "按钮", "预览配置")),
        ("templates", "配置模板", ("模板", "保存", "编辑", "参数", "重命名", "删除")),
        ("storage", "模板与迁移", ("目录", "路径", "迁移", "导入", "存储", "旧版")),
        ("updates", "更新管理", ("更新", "检查", "下载", "升级", "自动", "新版", "安装", "github")),
        ("logs", "软件日志", ("日志", "调试", "记录", "软件", "运行", "log")),
        ("about", "关于", ("关于", "版本", "构建", "运行时", "平台", "许可", "开源", "仓库", "反馈", "license")),
    )

    def __init__(
        self,
        current_config_provider: Callable[[], dict],
        apply_callback: Callable[[str], None],
        log_callback: Optional[Callable[[str], None]] = None,
        on_theme_change: Optional[Callable[[str], None]] = None,
        current_theme_provider: Optional[Callable[[], str]] = None,
        on_show_help: Optional[Callable[[QWidget], None]] = None,
        on_reset_layout: Optional[Callable[[], None]] = None,
        on_reload_config: Optional[Callable[[], None]] = None,
        on_output_dir_change: Optional[Callable[[], None]] = None,
        on_preview_change: Optional[Callable[[bool], None]] = None,
        on_preview_browser_change: Optional[Callable[[str], None]] = None,
        installed_fonts: Optional[List[str]] = None,
        on_help: Optional[Callable[[str, str], None]] = None,
        update_manager: Optional[UpdateManager] = None,
        parent: Optional[QWidget] = None,
        initial_page: Optional[str] = None,
    ):
        super().__init__(parent)
        self._current_config = current_config_provider
        self._apply_callback = apply_callback
        self._log = log_callback or (lambda message: None)
        self._on_theme_change = on_theme_change
        self._current_theme_provider = current_theme_provider
        self._on_show_help = on_show_help
        self._on_reset_layout = on_reset_layout
        self._on_reload_config = on_reload_config
        self._on_output_dir_change = on_output_dir_change
        self._on_preview_change = on_preview_change
        self._on_preview_browser_change = on_preview_browser_change
        self._on_help = on_help or (lambda title, message: None)
        self._installed_fonts = list(installed_fonts or [])
        self._entries: List[dict] = []
        self._editor: Optional[ParamsPanel] = None
        self._editor_container: Optional[QWidget] = None
        self._editor_layout: Optional[QVBoxLayout] = None
        self._copy_reset_timer: Optional[QTimer] = None
        self.update_manager = update_manager or UpdateManager(self, log_callback=self._log)
        self._release_rows: List[QWidget] = []
        self._releases_requested = False

        self.setObjectName("SettingsDialog")
        # 设置对话框内容底色为 @app_bg，原生标题栏跟随同色
        self.setProperty("wfpTitlebarBg", "app_bg")
        self.setWindowTitle(tr("设置"))
        self.setMinimumSize(1000, 680)
        self.resize(1120, 780)
        self._build_ui()
        self.update_manager.state_changed.connect(self._refresh_update_section)
        self.update_manager.releases_changed.connect(self._rebuild_release_list)
        self._refresh_update_section()
        self._rebuild_release_list()
        self._reload()
        if initial_page:
            self.select_page(initial_page)

    # ------------------------------------------------------------------ UI skeleton
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(14, 14, 14, 14)
        body.setSpacing(12)
        root.addLayout(body, 1)

        body.addWidget(self._build_sidebar(), 0)
        body.addLayout(self._build_content(), 1)

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget(self)
        sidebar.setObjectName("SettingsSidebar")
        sidebar.setFixedWidth(224)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.search_edit = QLineEdit(sidebar)
        self.search_edit.setObjectName("SettingsSearch")
        self.search_edit.setPlaceholderText(tr("搜索设置"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(38)
        self.search_edit.textChanged.connect(self._on_search_changed)
        self.search_icon_action = self.search_edit.addAction(
            QIcon(), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search_icon_action.setEnabled(False)  # 仅作图标展示，不响应点击
        layout.addWidget(self.search_edit)

        self.nav_list = _SettingsNavList(sidebar, row_height=self.NAV_ROW_HEIGHT)
        self.nav_list.setObjectName("SettingsNav")
        self.nav_list.setMinimumWidth(190)
        divider_rows: List[int] = []
        spacer_row = -1
        for key, label, keywords in self.NAV_ITEMS:
            if key in self.NAV_GROUP_STARTS:
                divider_rows.append(self.nav_list.count())
            if key == "about":
                # 占位项把“关于”顶到侧栏底部，高度随侧栏高度自适应
                spacer = QListWidgetItem("")
                spacer.setFlags(Qt.ItemFlag.NoItemFlags)
                spacer.setData(Qt.ItemDataRole.UserRole, _SettingsNavList.SPACER_KEY)
                spacer.setSizeHint(QSize(1, 12))
                spacer_row = self.nav_list.count()
                self.nav_list.addItem(spacer)
            item = QListWidgetItem(tr(label))
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setData(Qt.ItemDataRole.UserRole + 1, " ".join((label, tr(label)) + keywords))
            item.setSizeHint(QSize(190, self.NAV_ROW_HEIGHT))
            self.nav_list.addItem(item)
        self.nav_list.set_divider_rows(divider_rows)
        self.nav_list.set_spacer_row(spacer_row)
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        layout.addWidget(self.nav_list, 1)
        self._refresh_nav_icons()
        return sidebar

    def _refresh_nav_icons(self) -> None:
        """按当前主题给侧栏搜索/导航图标着色并更新分组分隔线颜色。"""
        if not hasattr(self, "nav_list"):
            return
        tokens = tokens_for(self._resolve_theme_id())
        icon_color = tokens.get("text_body", "#334155")
        dpr = float(self.devicePixelRatioF() or 1.0)
        for name in {self.NAV_ICONS[key] for key, _, _ in self.NAV_ITEMS} | {"search.svg"}:
            if name == "app_logo.svg":
                # 品牌 Logo 保持主题主色着色，不做单色蒙版染色
                pixmap = render_app_logo(18, dpr, self._resolve_theme_id())
            else:
                pixmap = render_svg_pixmap(name, 18, 18, dpr, icon_color)
            icon = QIcon(pixmap)
            if name == "search.svg":
                self.search_icon_action.setIcon(icon)
                continue
            for row in range(self.nav_list.count()):
                item = self.nav_list.item(row)
                if self.NAV_ICONS.get(item.data(Qt.ItemDataRole.UserRole)) == name:
                    item.setIcon(icon)
        self.nav_list.set_divider_color(tokens.get("border", "#E3E9F2"))
        about_logo = getattr(self, "about_logo", None)
        if about_logo is not None:
            about_logo.setPixmap(render_app_logo(56, dpr, self._resolve_theme_id()))

    def _build_content(self) -> QVBoxLayout:
        wrapper = QVBoxLayout()
        wrapper.setContentsMargins(0, 0, 0, 0)
        wrapper.setSpacing(0)
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("SettingsStack")
        self.general_page = self._build_general_page()
        self.appearance_page = self._build_appearance_page()
        self.preview_page = self._build_preview_page()
        self.templates_page = self._build_templates_page()
        self.storage_page = self._build_storage_page()
        self.updates_page = self._build_updates_page()
        self.logs_page = self._build_logs_page()
        self.about_page = self._build_about_page()
        # 导航 key → 页面索引（按此表顺序排列，新增页面只需登记一项）
        self._page_stack = (
            ("general", self.general_page),
            ("appearance", self.appearance_page),
            ("preview", self.preview_page),
            ("templates", self.templates_page),
            ("storage", self.storage_page),
            ("updates", self.updates_page),
            ("logs", self.logs_page),
            ("about", self.about_page),
        )
        self._page_indices: Dict[str, int] = {}
        for key, page in self._page_stack:
            self._page_indices[key] = self.stack.count()
            self.stack.addWidget(page)
        wrapper.addWidget(self.stack, 1)
        return wrapper

    # ---- shared card helpers ----
    def _scroll_page(self, page: QWidget) -> QScrollArea:
        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return scroll

    def _section_label(self, text: str, parent: QWidget) -> QLabel:
        label = QLabel(tr(text), parent)
        label.setObjectName("SettingsSectionTitle")
        return label

    def _card(self, parent: QWidget) -> QFrame:
        card = QFrame(parent)
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        return card

    def _setting_row(
        self,
        card: QFrame,
        title: str,
        description: str,
        control: Optional[QWidget],
        *,
        first: bool = False,
    ) -> QWidget:
        row = QWidget(card)
        row.setObjectName("SettingRow")
        outer = QVBoxLayout(row)
        outer.setContentsMargins(16, 14 if first else 12, 16, 13)
        outer.setSpacing(0)
        inner = QHBoxLayout()
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(16)
        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(3)
        title_label = QLabel(tr(title), row)
        title_label.setObjectName("SettingRowTitle")
        text_box.addWidget(title_label)
        if description:
            desc_label = QLabel(tr(description), row)
            desc_label.setObjectName("SettingRowDesc")
            desc_label.setWordWrap(True)
            text_box.addWidget(desc_label)
        inner.addLayout(text_box, 1)
        if control is not None:
            control.setParent(row)
            inner.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(inner)
        card_layout = card.layout()
        if not first and card_layout is not None and card_layout.count() > 0:
            line = QFrame(card)
            line.setObjectName("HLine")
            line.setFixedHeight(1)
            line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            card_layout.addWidget(line)
        card_layout.addWidget(row)
        return row

    # ---- page: 常规 ----
    def _build_general_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)

        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        # 语言：分段胶囊选择器（English / 简体中文 / 繁體中文），选择后立即保存
        language_card = self._card(content)
        self.language_switcher = LanguageSegmented(
            language_card, current=config_store.load_language()
        )
        self.language_switcher.languageChanged.connect(self._on_language_changed)
        self._setting_row(
            language_card,
            tr("语言"),
            "",
            self.language_switcher,
            first=True,
        )
        layout.addWidget(language_card)

        # 外观（主题选择已独立为「外观」页，这里展示当前主题并提供入口）
        layout.addWidget(self._section_label(tr("外观"), content))
        appearance_card = self._card(content)
        self.open_appearance_btn = QPushButton(tr("更改外观"), appearance_card)
        self.open_appearance_btn.setMinimumHeight(34)
        self.open_appearance_btn.setMinimumWidth(110)
        self.open_appearance_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_appearance_btn.clicked.connect(self._goto_appearance)
        self._setting_row(
            appearance_card,
            tr("主题外观"),
            tr("浅色 / 深色共 14 套主题，点击右侧按钮前往「外观」选择，修改后立即生效并自动记住。"),
            self.open_appearance_btn,
            first=True,
        )
        self.current_theme_label = ElidedLabel("", appearance_card)
        self.current_theme_label.setObjectName("SettingPathValue")
        self.current_theme_label.setContentsMargins(16, 0, 16, 10)
        self._refresh_current_theme_label()
        appearance_card.layout().addWidget(self.current_theme_label)
        layout.addWidget(appearance_card)

        # 输出
        layout.addWidget(self._section_label(tr("输出"), content))
        output_card = self._card(content)
        self._setting_row(
            output_card,
            tr("输出目录"),
            tr("文档处理与文本处理均保存到该目录，转换时不再弹出选择框；默认为系统“下载”目录，主界面也可临时修改。"),
            None,
            first=True,
        )
        self.output_path_label = ElidedLabel("", output_card)
        self.output_path_label.setObjectName("SettingPathValue")
        self.output_path_label.setContentsMargins(16, 0, 16, 6)
        self._refresh_output_path_label()
        output_card.layout().addWidget(self.output_path_label)
        output_buttons = QWidget(output_card)
        output_button_layout = QHBoxLayout(output_buttons)
        output_button_layout.setContentsMargins(16, 10, 16, 14)
        output_button_layout.setSpacing(8)
        self.change_output_dir_btn = self._make_button(tr("更改目录…"), self._on_change_output_dir)
        self.restore_output_dir_btn = self._make_button(tr("恢复默认"), self._on_restore_output_dir)
        self.open_output_dir_btn = self._make_button(tr("打开目录"), self._on_open_output_dir)
        for btn in (self.change_output_dir_btn, self.restore_output_dir_btn, self.open_output_dir_btn):
            btn.setParent(output_buttons)
            output_button_layout.addWidget(btn)
        output_button_layout.addStretch(1)
        output_card.layout().addWidget(output_buttons)
        self._refresh_output_path_label()
        layout.addWidget(output_card)

        # 界面与帮助
        layout.addWidget(self._section_label(tr("界面与帮助"), content))
        misc_card = self._card(content)
        self.help_btn = QPushButton(tr("打开使用说明"), misc_card)
        self.help_btn.setMinimumHeight(34)
        self.help_btn.setMinimumWidth(122)
        self.help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_btn.setEnabled(self._on_show_help is not None)
        self.help_btn.clicked.connect(self._on_help_clicked)
        self._setting_row(
            misc_card,
            tr("使用说明"),
            tr("查看排版规则、配置模板与格式支持说明。"),
            self.help_btn,
            first=True,
        )
        self.reset_layout_btn = QPushButton(tr("重置界面布局"), misc_card)
        self.reset_layout_btn.setMinimumHeight(34)
        self.reset_layout_btn.setMinimumWidth(122)
        self.reset_layout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_layout_btn.setEnabled(self._on_reset_layout is not None)
        self.reset_layout_btn.clicked.connect(self._on_reset_layout_clicked)
        self._setting_row(
            misc_card,
            tr("界面布局"),
            tr("把左右分栏宽度恢复为默认比例。"),
            self.reset_layout_btn,
        )
        layout.addWidget(misc_card)
        layout.addStretch(1)
        return page

    # ---- page: 外观 ----
    def _build_appearance_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)
        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        layout.addWidget(self._section_label("主题外观", content))
        card = self._card(content)
        self.theme_gallery = ThemeGallery(card)
        self.theme_gallery.set_current(self._resolve_theme_id())
        self.theme_gallery.themeSelected.connect(self._on_theme_picked)
        card.layout().addWidget(self.theme_gallery)
        layout.addWidget(card)
        layout.addStretch(1)
        return page

    # ---- page: 预览配置 ----
    def _build_preview_page(self) -> QWidget:
        from ..platform import browsers as browser_store
        from .preview_dialog import preview_support

        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)
        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        layout.addWidget(self._section_label("预览配置", content))
        card = self._card(content)

        self.preview_switch = ToggleSwitch(card)
        self.preview_switch.setObjectName("PreviewEnabledSwitch")
        self.preview_switch.setChecked(config_store.load_preview_enabled())
        self.preview_switch.setToolTip(tr("开启后文件列表每行显示「预览」按钮"))
        self.preview_switch.toggled.connect(self._on_preview_toggled)
        self._setting_row(
            card,
            tr("启用文档预览"),
            tr(
                "开启后，文件列表每行显示「预览」按钮，右键菜单同步出现「预览文档…」："
                "离线高保真查看 .docx（按纸张自动分页、字体回退、支持缩放）。"
                "关闭后隐藏预览入口；修改立即生效并记住。"
            ),
            self.preview_switch,
            first=True,
        )

        self.preview_browser_combo = WheelSafeComboBox(card)
        self.preview_browser_combo.setObjectName("PreviewBrowserCombo")
        self.preview_browser_combo.setMinimumWidth(240)
        self.preview_browser_combo.setToolTip(tr("选择打开预览页面的浏览器"))
        self._populate_preview_browser_combo()
        self.preview_browser_combo.currentIndexChanged.connect(
            self._on_preview_browser_changed
        )
        self._setting_row(
            card,
            tr("预览浏览器"),
            tr(
                "自动检测本机已安装的浏览器（macOS / Windows 兼容）；"
                "默认使用系统默认浏览器，也可固定用某个浏览器打开预览页。"
            ),
            self.preview_browser_combo,
        )

        support = preview_support()
        detected = browser_store.detect_browsers()
        if support.supported:
            status_text = tr("可用（已检测到 {} 个浏览器）").format(len(detected)) if detected else tr("可用")
        else:
            status_text = tr("不可用：{}").format(support.reason)
        self.preview_support_chip = QLabel(status_text, card)
        self.preview_support_chip.setObjectName("SettingValueChip")
        self._setting_row(
            card,
            tr("系统预览能力"),
            tr(
                "预览页完全在本机离线渲染，不联网、不调用外部 Office 程序。"
                "若系统缺少默认浏览器或预览资源，可把预览浏览器指定为已检测到的浏览器。"
            ),
            self.preview_support_chip,
        )

        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def _populate_preview_browser_combo(self) -> None:
        from ..platform import browsers as browser_store

        combo = self.preview_browser_combo
        combo.blockSignals(True)
        combo.clear()
        default_id = browser_store.default_browser_id()
        default_name = browser_store.browser_display_name(default_id)
        if default_name and default_name != tr("系统默认浏览器"):
            default_label = tr("系统默认浏览器（{}）").format(default_name)
        else:
            default_label = tr("系统默认浏览器")
        combo.addItem(default_label, "default")
        for browser in browser_store.detect_browsers():
            combo.addItem(browser.name, browser.id)
        saved = config_store.load_preview_browser()
        index = combo.findData(saved)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _on_language_changed(self, code: str) -> None:
        previous = i18n.current_language()
        normalized = i18n.normalize_language(code)
        config_store.save_language(normalized)
        app = QApplication.instance()
        if app is not None:
            i18n.apply_qt_language(app, normalized, previous=previous)
        else:
            i18n.set_active_language(normalized)
        self._log(tr("界面语言已切换为：{}。").format(i18n.language_label(normalized)))

    def _retranslate_nav_items(self) -> None:
        labels = {key: label for key, label, _ in self.NAV_ITEMS}
        keywords = {key: extra for key, _, extra in self.NAV_ITEMS}
        for row in range(self.nav_list.count()):
            item = self.nav_list.item(row)
            if item is None:
                continue
            key = item.data(Qt.ItemDataRole.UserRole)
            if key not in labels:
                continue
            label = labels[key]
            item.setText(tr(label))
            item.setData(
                Qt.ItemDataRole.UserRole + 1,
                " ".join((label, tr(label)) + keywords[key]),
            )
        if hasattr(self, "search_edit"):
            self._on_search_changed(self.search_edit.text())

    def retranslate_ui(self, previous=None, language=None) -> None:
        self.setWindowTitle(tr("设置"))
        self._retranslate_nav_items()
        self._refresh_current_theme_label()
        if hasattr(self, "output_path_label"):
            self._refresh_output_path_label()
        if hasattr(self, "template_path_label"):
            self._refresh_template_path_label()
        gallery = getattr(self, "theme_gallery", None)
        if gallery is not None:
            gallery.refresh_theme()
        if getattr(self, "update_manager", None) is not None and previous and language:
            self.update_manager.retranslate_messages(previous, language)
        self._rebuild_release_list()

    def _on_preview_toggled(self, checked: bool) -> None:
        enabled = bool(checked)
        config_store.save_preview_enabled(enabled)
        self._log(tr("文档预览已开启。") if enabled else tr("文档预览已关闭。"))
        if self._on_preview_change is not None:
            self._on_preview_change(enabled)

    def _on_preview_browser_changed(self, index: int) -> None:
        browser_id = str(self.preview_browser_combo.itemData(index) or "default")
        config_store.save_preview_browser(browser_id)
        label = self.preview_browser_combo.itemText(index) or tr("系统默认浏览器")
        self._log(tr("预览浏览器已设置为：{}。").format(label))
        if self._on_preview_browser_change is not None:
            self._on_preview_browser_change(browser_id)

    # ---- page: 软件日志 ----
    def _build_logs_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)
        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        layout.addWidget(self._section_label("软件运行日志", content))
        card = self._card(content)
        inner = QVBoxLayout()
        inner.setContentsMargins(14, 12, 14, 12)
        inner.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        desc = QLabel(
            tr(
                "记录主题切换、检查更新、参数与模板设置等软件级操作；"
                "「文档排版」的操作日志在主界面的「操作日志」中查看。"
            ),
            card,
        )
        desc.setObjectName("SettingRowDesc")
        desc.setWordWrap(True)
        top.addWidget(desc, 1)
        self.app_log_copy_btn = QPushButton(tr("复制全部"), card)
        self.app_log_copy_btn.setMinimumHeight(30)
        self.app_log_copy_btn.setMinimumWidth(84)
        self.app_log_copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.app_log_copy_btn.clicked.connect(self._copy_app_log)
        top.addWidget(self.app_log_copy_btn)
        self.app_log_clear_btn = QPushButton(tr("清空"), card)
        self.app_log_clear_btn.setMinimumHeight(30)
        self.app_log_clear_btn.setMinimumWidth(64)
        self.app_log_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.app_log_clear_btn.clicked.connect(self._clear_app_log)
        top.addWidget(self.app_log_clear_btn)
        inner.addLayout(top)

        self.app_log_view = QPlainTextEdit(card)
        self.app_log_view.setObjectName("AppLogView")
        self.app_log_view.setReadOnly(True)
        self.app_log_view.setMaximumBlockCount(2000)
        self.app_log_view.setMinimumHeight(300)
        self.app_log_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        inner.addWidget(self.app_log_view, 1)

        self.app_log_status = QLabel("", card)
        self.app_log_status.setObjectName("SettingRowDesc")
        inner.addWidget(self.app_log_status)
        self._app_log_status_timer = QTimer(self)
        self._app_log_status_timer.setSingleShot(True)
        self._app_log_status_timer.timeout.connect(lambda: self.app_log_status.setText(""))
        card.layout().addLayout(inner)
        layout.addWidget(card, 1)

        self._refresh_app_log_view()
        app_log.subscribe(self._on_app_log_changed)
        self.destroyed.connect(lambda *_: app_log.unsubscribe(self._on_app_log_changed))
        return page

    def _on_app_log_changed(self) -> None:
        self._refresh_app_log_view()

    def _refresh_app_log_view(self) -> None:
        view = getattr(self, "app_log_view", None)
        if view is None:
            return
        text = app_log.text()
        if view.toPlainText() != text:
            view.setPlainText(text)
            bar = view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _copy_app_log(self) -> None:
        text = app_log.text()
        QApplication.clipboard().setText(text)
        self._flash_app_log_status(tr("已复制 {} 条日志").format(len(text.splitlines()) if text else 0))

    def _clear_app_log(self) -> None:
        app_log.clear()
        self._refresh_app_log_view()
        self._flash_app_log_status(tr("日志已清空"))

    def _flash_app_log_status(self, text: str) -> None:
        self.app_log_status.setText(text)
        self._app_log_status_timer.start(1800)

    # ---- page: 配置模板 ----
    def _build_templates_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(12)

        left_box = QVBoxLayout()
        left_box.setContentsMargins(0, 0, 0, 0)
        left_box.setSpacing(6)
        list_label = self._section_label("配置模板", page)
        left_box.addWidget(list_label)
        self.template_list = QListWidget(page)
        self.template_list.setObjectName("TemplateList")
        # 模板名称是用户数据，不随界面语言翻译
        self.template_list.setProperty("wfpSkipI18nItems", True)
        self.template_list.setMinimumWidth(180)
        self.template_list.setMaximumWidth(210)
        self.template_list.currentRowChanged.connect(self._on_selection_changed)
        self.template_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.template_list.customContextMenuRequested.connect(self._on_template_context_menu)
        left_box.addWidget(self.template_list, 1)
        body.addLayout(left_box)

        right_box = QVBoxLayout()
        right_box.setContentsMargins(0, 0, 0, 0)
        right_box.setSpacing(6)
        self.editor_title = QLabel(tr("编辑模板"), page)
        self.editor_title.setObjectName("SectionTitle")
        self.editor_title.setContentsMargins(0, 2, 0, 0)
        right_box.addWidget(self.editor_title)
        # The full parameter panel is heavy (hundreds of widgets), so it is
        # built lazily on first access / when the templates page is opened.
        self._editor_container = QWidget(page)
        self._editor_container.setObjectName("SettingsPageContent")
        self._editor_layout = QVBoxLayout(self._editor_container)
        self._editor_layout.setContentsMargins(0, 0, 0, 0)
        self._editor_layout.setSpacing(0)
        right_box.addWidget(self._editor_container, 1)
        body.addLayout(right_box, 1)
        page_layout.addLayout(body, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.save_as_btn = self._make_button("另存为新模板…", self._on_save_as_new)
        self.delete_btn = self._make_button("删除", self._on_delete)
        for btn in (self.save_as_btn, self.delete_btn):
            actions.addWidget(btn)
        actions.addStretch(1)
        self.apply_btn = QPushButton(tr("应用此模板"), page)
        self.apply_btn.setMinimumHeight(36)
        self.apply_btn.setMinimumWidth(116)
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.clicked.connect(self._on_apply)
        actions.addWidget(self.apply_btn)
        self.save_btn = QPushButton(tr("保存模板"), page)
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setMinimumHeight(38)
        self.save_btn.setMinimumWidth(116)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._on_save_template)
        actions.addWidget(self.save_btn)
        page_layout.addLayout(actions)
        return page

    def _make_button(self, text: str, slot) -> QPushButton:
        btn = QPushButton(tr(text), self)
        btn.setMinimumHeight(34)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    # ---- page: 模板与迁移 ----
    def _build_storage_page(self) -> QWidget:
        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)

        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        layout.addWidget(self._section_label("模板目录", content))
        dir_card = self._card(content)
        default_dir = template_store.default_template_dir()
        self._setting_row(
            dir_card,
            "当前模板目录",
            tr("模板以 JSON 文件保存在该目录；默认为 <用户家目录>/.icewords/template（当前用户：{}）。").format(default_dir),
            None,
            first=True,
        )
        self.template_path_label = ElidedLabel("", dir_card)
        self.template_path_label.setObjectName("SettingPathValue")
        self.template_path_label.setContentsMargins(16, 0, 16, 6)
        self._refresh_template_path_label()
        dir_card.layout().addWidget(self.template_path_label)

        buttons_row = QWidget(dir_card)
        button_layout = QHBoxLayout(buttons_row)
        button_layout.setContentsMargins(16, 10, 16, 14)
        button_layout.setSpacing(8)
        self.change_dir_btn = self._make_button("更改目录…", self._on_change_template_dir)
        self.restore_dir_btn = self._make_button("恢复默认", self._on_restore_default_dir)
        self.open_dir_btn = self._make_button("打开目录", self._on_open_dir)
        for btn in (self.change_dir_btn, self.restore_dir_btn, self.open_dir_btn):
            btn.setParent(buttons_row)
            button_layout.addWidget(btn)
        button_layout.addStretch(1)
        dir_card.layout().addWidget(buttons_row)
        self._refresh_template_path_label()
        layout.addWidget(dir_card)

        layout.addWidget(self._section_label("配置迁移", content))
        migrate_card = self._card(content)
        self.migrate_btn = QPushButton(tr("立即迁移"), migrate_card)
        self.migrate_btn.setMinimumHeight(34)
        self.migrate_btn.setMinimumWidth(122)
        self.migrate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.migrate_btn.clicked.connect(self._on_migrate_legacy)
        self._setting_row(
            migrate_card,
            "迁移旧版配置",
            "从旧版存储位置（含旧的 hs-words 配置目录）迁移主配置、界面设置与旧模板到当前目录（不覆盖已有文件）。",
            self.migrate_btn,
            first=True,
        )
        layout.addWidget(migrate_card)
        layout.addStretch(1)
        return page

    # ---- page: 更新管理 ----
    def _build_updates_page(self) -> QWidget:
        from ..version import __version__

        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)

        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        title = QLabel(tr("更新管理"), content)
        title.setObjectName("SettingsPageTitle")
        layout.addWidget(title)

        card = self._card(content)
        source_chip = QLabel("GitHub Releases", card)
        source_chip.setObjectName("SettingValueChip")
        self._setting_row(
            card,
            "更新源",
            "软件更新与版本日志来自 GitHub Releases；没有可用的更新源（接口受限或不可达）时，自动改从 Release 页面直接下载安装包。下载在本机后台进行，不影响当前操作。",
            source_chip,
            first=True,
        )

        self.auto_check_switch = ToggleSwitch(card)
        self.auto_check_switch.setObjectName("AutoCheckSwitch")
        self.auto_check_switch.setChecked(self.update_manager.auto_check)
        self.auto_check_switch.setToolTip(tr("启动 5 秒后及每小时检查一次更新"))
        self.auto_check_switch.toggled.connect(self.update_manager.set_auto_check_enabled)
        self._setting_row(
            card,
            "自动检查",
            "启动 5 秒后及每小时检查一次更新；更新服务器能看到你的 IP 地址。",
            self.auto_check_switch,
        )

        self.auto_download_switch = ToggleSwitch(card)
        self.auto_download_switch.setObjectName("AutoDownloadSwitch")
        self.auto_download_switch.setChecked(self.update_manager.auto_download)
        self.auto_download_switch.setToolTip(tr("发现新版本后在后台下载，完成后提示安装"))
        self.auto_download_switch.toggled.connect(
            self.update_manager.set_auto_download_enabled
        )
        self._setting_row(
            card,
            "自动下载更新",
            "发现新版本后在后台下载，完成后提示安装。",
            self.auto_download_switch,
        )

        button_box = QWidget(card)
        button_layout = QHBoxLayout(button_box)
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.setSpacing(8)
        self.check_update_btn = self._make_button("立即检查", self._on_check_update_clicked)
        self.check_update_btn.setMinimumWidth(96)
        self.update_now_btn = self._make_button("更新", self._on_update_button_clicked)
        self.update_now_btn.setMinimumWidth(80)
        button_layout.addWidget(self.check_update_btn)
        button_layout.addWidget(self.update_now_btn)
        check_row = self._setting_row(
            card,
            "检查更新",
            tr("当前版本 v{}，尚未检查更新。").format(__version__),
            button_box,
        )
        self.update_status_label = check_row.findChild(QLabel, "SettingRowDesc")
        if self.update_status_label is not None:
            self.update_status_label.setObjectName("UpdateStatusLabel")
            self.update_status_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )

        progress_wrap = QWidget(card)
        progress_wrap.setObjectName("SettingRow")
        progress_layout = QVBoxLayout(progress_wrap)
        progress_layout.setContentsMargins(16, 0, 16, 12)
        progress_layout.setSpacing(0)
        self.update_progress = QProgressBar(progress_wrap)
        self.update_progress.setObjectName("UpdateProgress")
        self.update_progress.setFixedHeight(8)
        self.update_progress.setTextVisible(False)
        self.update_progress.setRange(0, 100)
        self.update_progress.setVisible(False)
        progress_layout.addWidget(self.update_progress)
        card.layout().addWidget(progress_wrap)
        layout.addWidget(card)

        layout.addWidget(self._section_label("更新日志", content))
        self.releases_card = self._card(content)
        layout.addWidget(self.releases_card)

        footer = QWidget(content)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 4, 0, 0)
        footer_layout.setSpacing(8)
        footer_layout.addStretch(1)
        self.load_more_releases_btn = self._make_button(
            "加载更多", self._on_load_more_releases
        )
        self.load_more_releases_btn.setMinimumWidth(96)
        self.open_releases_btn = self._make_button("在官网查看", self._on_open_releases)
        self.open_releases_btn.setMinimumWidth(104)
        footer_layout.addWidget(self.load_more_releases_btn)
        footer_layout.addWidget(self.open_releases_btn)
        layout.addWidget(footer)
        layout.addStretch(1)
        return page

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                SettingsDialog._clear_layout(child)

    @staticmethod
    def _format_release_date(published_at: str) -> str:
        from datetime import datetime

        raw = str(published_at or "").strip()
        if not raw:
            return tr("未知日期")
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return tr("{}年{}月{}日").format(dt.year, dt.month, dt.day)
        except ValueError:
            return raw[:10]

    def _build_release_row(self, parent: QWidget, release, current_key, is_newest: bool) -> QWidget:
        from ..version import __version__

        row = QWidget(parent)
        row.setObjectName("ReleaseRow")
        outer = QVBoxLayout(row)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget(row)
        header.setObjectName("ReleaseHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 10, 12, 10)
        header_layout.setSpacing(10)
        version_chip = QLabel(f"v{release.version}", header)
        version_chip.setObjectName("ReleaseVersionChip")
        header_layout.addWidget(version_chip)
        new_badge = None
        if is_newest and updater.is_newer_version(release.version, __version__):
            new_badge = QLabel("NEW", header)
            new_badge.setObjectName("ReleaseNewBadge")
            header_layout.addWidget(new_badge)
        date_label = QLabel(tr("发布于 {}").format(self._format_release_date(release.published_at)), header)
        date_label.setObjectName("ReleaseDate")
        header_layout.addWidget(date_label)
        header_layout.addStretch(1)
        toggle_btn = QPushButton("⌄", header)
        toggle_btn.setObjectName("ReleaseToggleButton")
        toggle_btn.setFixedSize(28, 28)
        toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        toggle_btn.setToolTip(tr("展开更新说明"))
        header_layout.addWidget(toggle_btn)
        outer.addWidget(header)

        # 更新说明按 Markdown 渲染（标题 / 粗体 / 列表 / 代码块 / 链接 / 表格）。
        # 首次展开才创建渲染控件并解析：一页可能有多条版本记录，避免打开设置
        # 页时一次性创建多个 QTextBrowser、解析全部说明。
        notes_text = release.notes or tr("暂无更新说明。")
        placeholder = QWidget(row)
        placeholder.setVisible(False)
        outer.addWidget(placeholder)

        state = {"expanded": False, "view": None}

        def toggle() -> None:
            state["expanded"] = not state["expanded"]
            view = state["view"]
            if view is None:
                view = MarkdownView(row)
                view.setObjectName("ReleaseNotes")
                outer.insertWidget(1, view)
                outer.removeWidget(placeholder)
                placeholder.deleteLater()
                view.setVisible(False)
                state["view"] = view
                row.details = view
                view.setMarkdown(notes_text)
            view.setVisible(state["expanded"])
            toggle_btn.setText("⌃" if state["expanded"] else "⌄")
            toggle_btn.setToolTip(tr("收起更新说明") if state["expanded"] else tr("展开更新说明"))

        toggle_btn.clicked.connect(toggle)
        row.release = release
        row.header = header
        row.details = placeholder
        row.toggle_btn = toggle_btn
        row.version_chip = version_chip
        row.new_badge = new_badge
        row.toggle = toggle
        return row

    def _rebuild_release_list(self) -> None:
        from ..version import __version__

        card = getattr(self, "releases_card", None)
        if card is None:
            return
        layout = card.layout()
        self._clear_layout(layout)
        self._release_rows = []
        manager = self.update_manager
        if manager.releases_loading and not manager.releases:
            label = QLabel(tr("正在加载更新日志…"), card)
            label.setObjectName("UpdateStatusLabel")
            label.setContentsMargins(16, 14, 16, 14)
            layout.addWidget(label)
        elif manager.releases_error and not manager.releases:
            label = QLabel(
                manager.releases_error + tr("可点击“在官网查看”浏览发布记录。"), card
            )
            label.setObjectName("UpdateStatusLabel")
            label.setProperty("state", "error")
            label.setWordWrap(True)
            label.setContentsMargins(16, 14, 16, 14)
            layout.addWidget(label)
        elif not manager.releases:
            label = QLabel(tr("暂无发布记录。"), card)
            label.setObjectName("UpdateStatusLabel")
            label.setContentsMargins(16, 14, 16, 14)
            layout.addWidget(label)
        else:
            current_key = updater.parse_version(__version__)
            for index, release in enumerate(manager.releases):
                if index > 0:
                    line = QFrame(card)
                    line.setObjectName("HLine")
                    line.setFixedHeight(1)
                    line.setSizePolicy(
                        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
                    )
                    layout.addWidget(line)
                row = self._build_release_row(card, release, current_key, index == 0)
                layout.addWidget(row)
                self._release_rows.append(row)
        if hasattr(self, "load_more_releases_btn"):
            has_releases = bool(manager.releases)
            self.load_more_releases_btn.setVisible(
                has_releases and (manager.releases_has_more or manager.releases_loading)
            )
            self.load_more_releases_btn.setEnabled(not manager.releases_loading)
            self.load_more_releases_btn.setText(
                tr("加载中…") if manager.releases_loading else tr("加载更多")
            )

    def _ensure_updates_loaded(self) -> None:
        manager = self.update_manager
        if not self._releases_requested or (
            manager.releases_error
            and not manager.releases
            and not manager.releases_loading
        ):
            self._releases_requested = True
            manager.load_releases(reset=True)

    def _refresh_update_section(self) -> None:
        label = getattr(self, "update_status_label", None)
        if label is None:
            return
        from ..version import __version__

        manager = self.update_manager
        state = "info"
        if manager.installing:
            text = tr("正在安装更新…")
        elif manager.downloading:
            received = manager.download_received
            total = manager.download_total
            if total > 0:
                percent = min(100, int(received * 100 / total))
                text = tr("正在下载更新包… {}%（{} MB / {} MB）").format(
                    percent, f"{received / 1048576:.1f}", f"{total / 1048576:.1f}"
                )
            else:
                text = tr("正在下载更新包… {} MB").format(f"{received / 1048576:.1f}")
        elif manager.install_result is not None:
            text = manager.install_result.message
            state = "success" if manager.install_result.success else "error"
        elif manager.last_error:
            text = manager.last_error
            state = "error"
        elif manager.checking:
            text = tr("正在检查更新…")
        elif manager.result is None:
            text = tr("当前版本 v{}，尚未检查更新。").format(__version__)
        elif manager.result.status == "error":
            text = manager.result.message
            state = "error"
        elif manager.result.has_update:
            if manager.is_downloaded():
                text = tr("新版本 v{} 已下载，可以安装。").format(manager.result.latest_version)
            else:
                text = tr("发现新版本 v{}（当前 v{}）。").format(manager.result.latest_version, manager.result.current_version)
            state = "success"
        else:
            text = (
                manager.result.message
                or tr("当前已是最新版本（v{}）。").format(manager.result.current_version)
            )
        label.setText(text)
        if manager.result is not None and manager.result.has_update:
            label.setToolTip(manager.result.release_notes)
        else:
            label.setToolTip("")
        if label.property("state") != state:
            label.setProperty("state", state)
            label.style().unpolish(label)
            label.style().polish(label)

        busy = manager.is_busy()
        self.check_update_btn.setEnabled(not busy)
        self.check_update_btn.setText(tr("检查中…") if manager.checking else tr("立即检查"))
        can_update = bool(manager.result and manager.result.has_update)
        installed = bool(manager.install_result and manager.install_result.success)
        self.update_now_btn.setEnabled(can_update and not busy and not installed)
        if manager.downloading:
            self.update_now_btn.setText(tr("下载中…"))
        elif manager.installing:
            self.update_now_btn.setText(tr("安装中…"))
        else:
            self.update_now_btn.setText(tr("更新"))

        for switch, value in (
            (self.auto_check_switch, manager.auto_check),
            (self.auto_download_switch, manager.auto_download),
        ):
            if switch.isChecked() != value:
                switch.blockSignals(True)
                switch.setChecked(value)
                switch.blockSignals(False)

        if manager.downloading:
            self.update_progress.setVisible(True)
            if manager.download_total > 0:
                self.update_progress.setRange(0, 100)
                percent = min(
                    100,
                    int(manager.download_received * 100 / manager.download_total),
                )
                self.update_progress.setValue(percent)
            else:
                self.update_progress.setRange(0, 0)
        elif manager.installing:
            self.update_progress.setVisible(True)
            self.update_progress.setRange(0, 0)
        else:
            self.update_progress.setVisible(False)
            self.update_progress.setRange(0, 100)
            self.update_progress.setValue(0)

    def _on_check_update_clicked(self) -> None:
        self.start_update_check()

    def _on_update_button_clicked(self) -> None:
        manager = self.update_manager
        result = manager.result
        if manager.is_busy() or not result or not result.has_update:
            return
        latest = result.latest_version
        if manager.is_downloaded():
            answer = QMessageBox.question(
                self,
                tr("安装更新"),
                tr("新版本 v{} 已下载，是否立即安装？\n\n安装完成后软件将自动重新启动。").format(latest),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                manager.install_downloaded()
            return
        if result.asset is None:
            QMessageBox.information(
                self,
                tr("手动下载"),
                tr("当前发布版本暂未提供适用于当前系统的自动安装包。\n将打开发布页面，请手动下载安装。"),
            )
            self._open_url(result.release_url or updater.RELEASES_PAGE_URL)
            return
        answer = QMessageBox.question(
            self,
            tr("确认更新"),
            tr(
                "发现新版本 v{}（当前 v{}）。\n\n"
                "是否立即下载并自动安装更新？\n下载完成后软件将自动完成安装并重新启动。\n\n"
                "下载在后台进行，不影响继续使用软件。"
            ).format(latest, result.current_version),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            manager.start_download(auto_install=True)

    def _on_open_releases(self) -> None:
        self._open_url(updater.RELEASES_PAGE_URL)

    def _on_load_more_releases(self) -> None:
        self.update_manager.load_releases(reset=False)

    # ---- page: 关于 ----
    def _build_about_page(self) -> QWidget:
        from ..version import __version__

        page = QWidget(self)
        page.setObjectName("SettingsPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(4, 2, 4, 0)
        page_layout.setSpacing(8)

        scroll = self._scroll_page(page)
        content = QWidget()
        content.setObjectName("SettingsPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 8, 12)
        layout.setSpacing(8)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)

        # 应用信息头：Logo + 名称 + 版本胶囊 + 复制按钮
        header = QWidget(content)
        header.setObjectName("AboutHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(6, 2, 0, 6)
        header_layout.setSpacing(14)
        logo = QLabel(header)
        logo.setObjectName("AboutLogo")
        logo.setFixedSize(56, 56)
        dpr = float(self.devicePixelRatioF() or 1.0)
        logo.setPixmap(render_app_logo(56, dpr, self._resolve_theme_id()))
        self.about_logo = logo
        header_layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)

        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        self.about_name_label = QLabel(APP_NAME, header)
        self.about_name_label.setObjectName("AboutTitle")
        title_row.addWidget(self.about_name_label)
        self.about_version_chip = QLabel(f"v{__version__}", header)
        self.about_version_chip.setObjectName("AboutVersionChip")
        title_row.addWidget(self.about_version_chip)
        title_row.addStretch(1)
        text_box.addLayout(title_row)
        subtitle_label = QLabel(tr(SUBTITLE), header)
        subtitle_label.setObjectName("AboutSubtitle")
        subtitle_label.setWordWrap(True)
        text_box.addWidget(subtitle_label)
        header_layout.addLayout(text_box, 1)

        self.copy_info_btn = self._make_button("复制版本信息", self._on_copy_about_info)
        self.copy_info_btn.setParent(header)
        self.copy_info_btn.setMinimumWidth(118)
        header_layout.addWidget(self.copy_info_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header)

        # 版本信息：四宫格卡片（版本 / 运行平台 / 构建 / 运行时）
        layout.addWidget(self._section_label("版本信息", content))
        info_grid = QGridLayout()
        info_grid.setContentsMargins(0, 0, 0, 0)
        info_grid.setHorizontalSpacing(12)
        info_grid.setVerticalSpacing(12)
        self.about_info_labels: dict = {}
        for index, (caption, value) in enumerate(about_info_items()):
            card = QFrame(content)
            card.setObjectName("AboutInfoCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 11, 14, 12)
            card_layout.setSpacing(4)
            caption_label = QLabel(tr(caption), card)
            caption_label.setObjectName("AboutInfoCaption")
            card_layout.addWidget(caption_label)
            value_label = QLabel(value, card)
            value_label.setObjectName("AboutInfoValue")
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card_layout.addWidget(value_label)
            info_grid.addWidget(card, index // 2, index % 2)
            self.about_info_labels[caption] = value_label
        info_grid.setColumnStretch(0, 1)
        info_grid.setColumnStretch(1, 1)
        layout.addLayout(info_grid)

        # 项目链接
        layout.addWidget(self._section_label("项目", content))
        project_card = self._card(content)
        self.open_repo_btn = self._make_button("打开仓库", lambda: self._open_url(PROJECT_URL))
        self.open_repo_btn.setParent(project_card)
        self._setting_row(project_card, "开源仓库", PROJECT_URL, self.open_repo_btn, first=True)
        self.open_issues_btn = self._make_button("问题反馈", lambda: self._open_url(f"{PROJECT_URL}/issues"))
        self.open_issues_btn.setParent(project_card)
        self._setting_row(project_card, "问题反馈", "提交 Issue、功能建议或问题报告。", self.open_issues_btn)
        layout.addWidget(project_card)

        # 开源许可
        layout.addWidget(self._section_label("开源许可", content))
        license_card = self._card(content)
        self._setting_row(license_card, LICENSE_NAME, LICENSE_SUMMARY, None, first=True)
        layout.addWidget(license_card)
        layout.addStretch(1)
        return page

    def about_info_text(self) -> str:
        return about_info_text()

    def _on_copy_about_info(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.about_info_text())
        self.copy_info_btn.setText(tr("已复制"))
        if self._copy_reset_timer is None:
            self._copy_reset_timer = QTimer(self)
            self._copy_reset_timer.setSingleShot(True)
            self._copy_reset_timer.timeout.connect(self._reset_copy_button_text)
        self._copy_reset_timer.start(1600)

    def _reset_copy_button_text(self) -> None:
        if hasattr(self, "copy_info_btn"):
            self.copy_info_btn.setText(tr("复制版本信息"))

    def _open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))


    # ------------------------------------------------------------------ navigation
    @property
    def editor(self) -> ParamsPanel:
        return self._ensure_editor()

    def _ensure_editor(self) -> ParamsPanel:
        if self._editor is None:
            self._editor = ParamsPanel(
                installed_fonts=self._installed_fonts,
                log_callback=self._log,
                on_help=self._handle_editor_help,
                show_template_bar=False,
                show_footer=False,
                enable_autosave=False,
                parent=self._editor_container,
            )
            if self._editor_layout is not None:
                self._editor_layout.addWidget(self._editor)
            self._on_selection_changed(self.template_list.currentRow())
        return self._editor

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        parent = self.parentWidget()
        if not self.styleSheet() and (parent is None or not parent.styleSheet()):
            apply_window_theme(self, self._resolve_theme_id())
        self._refresh_nav_icons()

    def select_page(self, key: str) -> None:
        """选中左侧导航的指定页面（供菜单栏「关于」「检查更新…」等入口调用）。"""
        for row in range(self.nav_list.count()):
            if self.nav_list.item(row).data(Qt.ItemDataRole.UserRole) == key:
                self.nav_list.setCurrentRow(row)
                self._on_nav_changed(row)
                return

    def start_update_check(self) -> None:
        """手动检查更新（供菜单栏「检查更新…」调用）。"""
        self.update_manager.check(silent=False)

    def _on_nav_changed(self, row: int) -> None:
        if row < 0:
            return
        key = self.nav_list.item(row).data(Qt.ItemDataRole.UserRole)
        if key == _SettingsNavList.SPACER_KEY:
            return
        self.stack.setCurrentIndex(getattr(self, "_page_indices", {}).get(key, 0))
        if key == "templates":
            self._ensure_editor()
        elif key == "updates":
            self._ensure_updates_loaded()

    def _on_search_changed(self, text: str) -> None:
        query = (text or "").strip().lower()
        current_row = self.nav_list.currentRow()
        first_visible = -1
        for row in range(self.nav_list.count()):
            item = self.nav_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == _SettingsNavList.SPACER_KEY:
                continue
            haystack = str(item.data(Qt.ItemDataRole.UserRole + 1) or item.text()).lower()
            visible = not query or query in haystack
            item.setHidden(not visible)
            if visible and first_visible < 0:
                first_visible = row
        if first_visible >= 0:
            item = self.nav_list.item(current_row) if current_row >= 0 else None
            if item is None or item.isHidden():
                self.nav_list.setCurrentRow(first_visible)
        self.nav_list.refresh_layout()

    # ------------------------------------------------------------------ data helpers
    def _selected_name(self) -> Optional[str]:
        item = self.template_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _selected_entry(self) -> Optional[dict]:
        name = self._selected_name()
        if not name:
            return None
        for entry in self._entries:
            if entry["name"] == name:
                return entry
        return None

    def _reload(self, select_name: Optional[str] = None) -> None:
        self._entries = template_store.list_templates()
        previous = select_name if select_name is not None else self._selected_name()
        self.template_list.blockSignals(True)
        self.template_list.clear()
        target_row = 0
        for row, entry in enumerate(self._entries):
            item = QListWidgetItem(entry["name"])
            item.setData(Qt.ItemDataRole.UserRole, entry["name"])
            self.template_list.addItem(item)
            if previous and entry["name"] == previous:
                target_row = row
        if self._entries:
            self.template_list.setCurrentRow(target_row)
        self.template_list.blockSignals(False)
        self._on_selection_changed(self.template_list.currentRow())

    def _on_selection_changed(self, row: int) -> None:
        entry = self._selected_entry()
        has_entry = entry is not None
        self.save_btn.setEnabled(has_entry)
        self.apply_btn.setEnabled(has_entry)
        self.delete_btn.setEnabled(has_entry)
        if entry:
            self.editor_title.setText(tr("编辑模板：{}").format(entry["name"]))
        elif not self._entries:
            self.editor_title.setText(tr("当前参数（尚未保存为模板）"))
        else:
            self.editor_title.setText(tr("请选择左侧模板"))
        if self._editor is None:
            return
        if entry:
            self._editor.apply_config(entry["config"])
        elif not self._entries:
            try:
                self._editor.apply_config(self._current_config())
            except Exception:
                pass

    # ------------------------------------------------------------------ theme / misc actions
    def _resolve_theme_id(self) -> str:
        if self._current_theme_provider is not None:
            try:
                return normalize_theme_id(self._current_theme_provider())
            except Exception:
                pass
        return current_theme_id()

    def _resolve_theme_mode(self) -> str:
        return theme_mode(self._resolve_theme_id())

    def _refresh_current_theme_label(self) -> None:
        label = getattr(self, "current_theme_label", None)
        if label is not None:
            label.setFullText(tr("当前主题：{}").format(theme_display_name(current_theme_id())))

    def _goto_appearance(self) -> None:
        for row in range(self.nav_list.count()):
            item = self.nav_list.item(row)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == "appearance":
                self.nav_list.setCurrentRow(row)
                return

    def _on_theme_picked(self, theme_id: str) -> None:
        if self._on_theme_change is not None and theme_id:
            self._on_theme_change(str(theme_id))
        self._refresh_nav_icons()
        gallery = getattr(self, "theme_gallery", None)
        if gallery is not None:
            gallery.set_current(theme_id)
            gallery.refresh_theme()
        self._refresh_current_theme_label()

    def _on_help_clicked(self) -> None:
        if self._on_show_help is not None:
            self._on_show_help(self)

    def _on_reset_layout_clicked(self) -> None:
        if self._on_reset_layout is not None:
            self._on_reset_layout()

    def _handle_editor_help(self, title: str, message: str) -> None:
        self._on_help(title, message)

    # ------------------------------------------------------------------ output directory
    def _refresh_output_path_label(self) -> None:
        current = config_store.resolved_output_dir()
        is_custom = config_store.load_output_dir_setting() is not None
        suffix = tr("（自定义）") if is_custom else ""
        self.output_path_label.setFullText(f"{current}{suffix}")
        if hasattr(self, "restore_output_dir_btn"):
            self.restore_output_dir_btn.setEnabled(is_custom)

    def _on_change_output_dir(self) -> None:
        start_dir = config_store.resolved_output_dir()
        if not start_dir.is_dir():
            start_dir = start_dir.parent if start_dir.parent.is_dir() else Path.home()
        selected = QFileDialog.getExistingDirectory(self, tr("选择输出目录"), str(start_dir))
        if not selected:
            return
        config_store.save_output_dir_setting(selected)
        self._refresh_output_path_label()
        self._log(tr("输出目录已设置为：{}").format(config_store.resolved_output_dir()))
        if self._on_output_dir_change is not None:
            self._on_output_dir_change()

    def _on_restore_output_dir(self) -> None:
        config_store.save_output_dir_setting(None)
        self._refresh_output_path_label()
        self._log(tr("输出目录已恢复默认：{}").format(config_store.resolved_output_dir()))
        if self._on_output_dir_change is not None:
            self._on_output_dir_change()

    def _on_open_output_dir(self) -> None:
        directory = config_store.resolved_output_dir()
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    # ------------------------------------------------------------------ template directory
    def _refresh_template_path_label(self) -> None:
        current = template_store.template_dir()
        suffix = "" if template_store.is_default_template_dir() else tr("（自定义）")
        self.template_path_label.setFullText(f"{current}{suffix}")
        if hasattr(self, "restore_dir_btn"):
            self.restore_dir_btn.setEnabled(not template_store.is_default_template_dir())

    def _prompt_migrate_choice(self, new_dir, count: int) -> str:
        answer = QMessageBox.question(
            self,
            tr("迁移现有模板"),
            tr(
                "当前目录中有 {} 个模板。\n是否将它们迁移到新目录？\n\n"
                "新目录：{}\n\n"
                "是：移动到新目录　否：仅切换目录　取消：放弃更改"
            ).format(count, new_dir),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            return "move"
        if answer == QMessageBox.StandardButton.No:
            return "keep"
        return "cancel"

    def _switch_template_dir(self, new_dir, restore_default: bool = False) -> None:
        old_dir = template_store.template_dir()
        new_path = Path(new_dir).expanduser()
        if old_dir.resolve() == new_path.resolve():
            return
        existing = len(template_store.list_templates())
        choice = "keep"
        if existing > 0:
            choice = self._prompt_migrate_choice(new_path, existing)
            if choice == "cancel":
                return
        moved, skipped = 0, 0
        if choice == "move":
            new_path.mkdir(parents=True, exist_ok=True)
            moved, skipped = template_store.migrate_templates(old_dir, new_path, move=True)
        if restore_default:
            template_store.set_template_dir(None)
        else:
            template_store.set_template_dir(str(new_path))
        self._refresh_template_path_label()
        self._reload(select_name=None)
        message = tr("模板目录已切换为：{}").format(template_store.template_dir())
        if moved:
            message += tr("（已迁移 {} 个模板）").format(moved)
        if skipped:
            message += tr("（跳过 {} 个同名或无效模板）").format(skipped)
        self._log(message)

    def _on_change_template_dir(self) -> None:
        start_dir = template_store.template_dir()
        if not start_dir.is_dir():
            start_dir = template_store.default_template_dir()
        selected = QFileDialog.getExistingDirectory(self, tr("选择模板目录"), str(start_dir))
        if not selected:
            return
        self._switch_template_dir(selected)

    def _on_restore_default_dir(self) -> None:
        self._switch_template_dir(template_store.default_template_dir(), restore_default=True)

    def _on_migrate_legacy(self) -> None:
        report = template_store.migrate_legacy_configuration()
        self._refresh_template_path_label()
        self._reload(select_name=None)
        if (report.get("config_migrated") or report.get("home_migrated")) and self._on_reload_config is not None:
            self._on_reload_config()
        details = report.get("details") or []
        for line in details:
            self._log(str(line))
        migrated_config = 1 if report.get("config_migrated") else 0
        migrated_home = 1 if report.get("home_migrated") else 0
        migrated_templates = int(report.get("templates_migrated") or 0)
        if migrated_config or migrated_templates or migrated_home:
            parts = []
            if migrated_home:
                parts.append(tr("旧配置目录 1 个"))
            parts.append(tr("旧版配置 {} 份").format(migrated_config))
            parts.append(tr("模板 {} 个").format(migrated_templates))
            summary = tr("迁移完成：") + tr("，").join(parts) + tr("。")
            if details:
                summary += "\n\n" + "\n".join(str(d) for d in details[:6])
            QMessageBox.information(self, "配置迁移", summary)
        else:
            QMessageBox.information(self, tr("配置迁移"), tr("未发现可迁移的旧版配置或旧模板。"))

    def _on_open_dir(self) -> None:
        directory = template_store.template_dir()
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    # ------------------------------------------------------------------ template actions
    def _on_save_template(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        name = entry["name"]
        try:
            path = template_store.save_template(name, self.editor.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, tr("保存失败"), tr("保存模板失败：{}").format(exc))
            return
        self._log(tr("已更新配置模板：“{}”（{}）").format(name, path))
        QMessageBox.information(self, tr("保存成功"), tr("已更新配置模板：“{}”").format(name))

    def _on_save_as_new(self) -> None:
        default_name = template_store.unique_template_name(tr("我的模板"))
        text, ok = QInputDialog.getText(self, tr("另存为新模板"), tr("模板名称："), text=default_name)
        if not ok:
            return
        ok_name, message = template_store.validate_template_name(text)
        if not ok_name:
            QMessageBox.warning(self, tr("名称无效"), tr(message))
            return
        name = text.strip()
        if template_store.template_exists(name):
            answer = QMessageBox.question(
                self,
                tr("覆盖确认"),
                tr("已存在名为“{}”的模板，是否覆盖？").format(name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            path = template_store.save_template(name, self.editor.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, tr("保存失败"), tr("保存模板失败：{}").format(exc))
            return
        self._log(tr("已保存配置模板：“{}”（{}）").format(name, path))
        self._reload(select_name=name)
        QMessageBox.information(self, tr("保存成功"), tr("已保存配置模板：“{}”").format(name))

    def _on_template_context_menu(self, pos) -> None:
        item = self.template_list.itemAt(pos)
        if item is None or not item.data(Qt.ItemDataRole.UserRole):
            return
        self.template_list.setCurrentItem(item)
        menu = RoundedMenu(self.template_list)
        act_rename = menu.addAction(tr("重命名…"))
        chosen = menu.exec(self.template_list.viewport().mapToGlobal(pos))
        if chosen is act_rename:
            self._on_rename()

    def _on_rename(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        old_name = entry["name"]
        dialog = TemplateRenameDialog(self, old_name)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = dialog.new_name
        if not new_name or new_name == old_name:
            return
        try:
            template_store.rename_template(old_name, new_name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, tr("重命名失败"), tr(str(exc)))
            return
        self._log(tr("已将模板“{}”重命名为“{}”").format(old_name, new_name))
        self._reload(select_name=new_name)

    def _on_delete(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        name = entry["name"]
        answer = QMessageBox.question(
            self,
            tr("删除确认"),
            tr("确定删除模板“{}”吗？").format(name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        template_store.delete_template(name)
        self._log(tr("已删除配置模板：“{}”").format(name))
        self._reload(select_name=None)

    def _on_apply(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        name = entry["name"]
        try:
            template_store.save_template(name, self.editor.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, tr("保存失败"), tr("保存模板失败：{}").format(exc))
            return
        self._apply_callback(name)
        self._log(tr("已应用配置模板：“{}”").format(name))
        self.accept()

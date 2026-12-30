"""Settings dialog with a left navigation sidebar and grouped setting cards."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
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
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..platform import config_store
from ..platform import templates as template_store
from ..version import (
    APP_NAME,
    LICENSE_NAME,
    LICENSE_SUMMARY,
    PROJECT_URL,
    SUBTITLE,
    about_info_items,
    about_info_text,
)
from .params_panel import ParamsPanel
from .theme import apply_window_theme, normalize_theme_mode, render_svg_pixmap
from .widgets import ElidedLabel, WheelSafeComboBox


class SettingsDialog(QDialog):
    """Settings: left nav (常规 / 配置模板 / 模板与迁移 / 关于) + grouped cards on the right."""

    NAV_ITEMS = (
        ("general", "常规", ("外观", "主题", "输出", "目录", "保存", "展示", "布局", "帮助", "说明", "重置")),
        ("templates", "配置模板", ("模板", "保存", "编辑", "参数", "重命名", "删除")),
        ("storage", "模板与迁移", ("目录", "路径", "迁移", "导入", "存储", "旧版")),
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
        installed_fonts: Optional[List[str]] = None,
        on_help: Optional[Callable[[str, str], None]] = None,
        parent: Optional[QWidget] = None,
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
        self._on_help = on_help or (lambda title, message: None)
        self._installed_fonts = list(installed_fonts or [])
        self._entries: List[dict] = []
        self._editor: Optional[ParamsPanel] = None
        self._editor_container: Optional[QWidget] = None
        self._editor_layout: Optional[QVBoxLayout] = None
        self._copy_reset_timer: Optional[QTimer] = None

        self.setObjectName("SettingsDialog")
        self.setWindowTitle("设置")
        self.setMinimumSize(1000, 680)
        self.resize(1120, 780)
        self._build_ui()
        self._reload()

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
        sidebar.setFixedWidth(210)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(10)

        self.search_edit = QLineEdit(sidebar)
        self.search_edit.setObjectName("SettingsSearch")
        self.search_edit.setPlaceholderText("搜索设置项")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(36)
        self.search_edit.textChanged.connect(self._on_search_changed)
        layout.addWidget(self.search_edit)

        section_label = QLabel("设置", sidebar)
        section_label.setObjectName("SettingsNavSection")
        layout.addWidget(section_label)

        self.nav_list = QListWidget(sidebar)
        self.nav_list.setObjectName("SettingsNav")
        self.nav_list.setFrameShape(QFrame.Shape.NoFrame)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setMinimumWidth(196)
        for key, label, keywords in self.NAV_ITEMS:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setData(Qt.ItemDataRole.UserRole + 1, " ".join((label,) + keywords))
            item.setSizeHint(item.sizeHint().expandedTo(item.sizeHint().__class__(196, 42)))
            self.nav_list.addItem(item)
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        layout.addWidget(self.nav_list)
        layout.addStretch(1)
        return sidebar

    def _build_content(self) -> QVBoxLayout:
        wrapper = QVBoxLayout()
        wrapper.setContentsMargins(0, 0, 0, 0)
        wrapper.setSpacing(0)
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("SettingsStack")
        self.general_page = self._build_general_page()
        self.templates_page = self._build_templates_page()
        self.storage_page = self._build_storage_page()
        self.about_page = self._build_about_page()
        self.stack.addWidget(self.general_page)
        self.stack.addWidget(self.templates_page)
        self.stack.addWidget(self.storage_page)
        self.stack.addWidget(self.about_page)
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
        label = QLabel(text, parent)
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
        title_label = QLabel(title, row)
        title_label.setObjectName("SettingRowTitle")
        text_box.addWidget(title_label)
        if description:
            desc_label = QLabel(description, row)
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

        # 外观
        layout.addWidget(self._section_label("外观", content))
        appearance_card = self._card(content)
        self.theme_combo = WheelSafeComboBox(self)
        self.theme_combo.addItem("浅色模式", "light")
        self.theme_combo.addItem("深色模式", "dark")
        self.theme_combo.setMinimumWidth(170)
        self.theme_combo.setMinimumHeight(34)
        theme_mode = self._resolve_theme_mode()
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(theme_mode)))
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self._setting_row(
            appearance_card,
            "外观主题",
            "切换浅色 / 深色主题，修改后立即生效并自动记住。",
            self.theme_combo,
            first=True,
        )
        layout.addWidget(appearance_card)

        # 输出
        layout.addWidget(self._section_label("输出", content))
        output_card = self._card(content)
        self._setting_row(
            output_card,
            "输出目录",
            "文件批量处理与直接输入文本均保存到该目录，转换时不再弹出选择框；默认为系统“下载”目录，主界面也可临时修改。",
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
        self.change_output_dir_btn = self._make_button("更改目录…", self._on_change_output_dir)
        self.restore_output_dir_btn = self._make_button("恢复默认", self._on_restore_output_dir)
        self.open_output_dir_btn = self._make_button("打开目录", self._on_open_output_dir)
        for btn in (self.change_output_dir_btn, self.restore_output_dir_btn, self.open_output_dir_btn):
            btn.setParent(output_buttons)
            output_button_layout.addWidget(btn)
        output_button_layout.addStretch(1)
        output_card.layout().addWidget(output_buttons)
        self._refresh_output_path_label()
        layout.addWidget(output_card)

        # 界面与帮助
        layout.addWidget(self._section_label("界面与帮助", content))
        misc_card = self._card(content)
        self.help_btn = QPushButton("打开使用说明", misc_card)
        self.help_btn.setMinimumHeight(34)
        self.help_btn.setMinimumWidth(122)
        self.help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_btn.setEnabled(self._on_show_help is not None)
        self.help_btn.clicked.connect(self._on_help_clicked)
        self._setting_row(
            misc_card,
            "使用说明",
            "查看排版规则、配置模板与格式支持说明。",
            self.help_btn,
            first=True,
        )
        self.reset_layout_btn = QPushButton("重置界面布局", misc_card)
        self.reset_layout_btn.setMinimumHeight(34)
        self.reset_layout_btn.setMinimumWidth(122)
        self.reset_layout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_layout_btn.setEnabled(self._on_reset_layout is not None)
        self.reset_layout_btn.clicked.connect(self._on_reset_layout_clicked)
        self._setting_row(
            misc_card,
            "界面布局",
            "把左右分栏宽度恢复为默认比例。",
            self.reset_layout_btn,
        )
        layout.addWidget(misc_card)
        layout.addStretch(1)
        return page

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
        self.template_list.setMinimumWidth(180)
        self.template_list.setMaximumWidth(210)
        self.template_list.currentRowChanged.connect(self._on_selection_changed)
        left_box.addWidget(self.template_list, 1)
        body.addLayout(left_box)

        right_box = QVBoxLayout()
        right_box.setContentsMargins(0, 0, 0, 0)
        right_box.setSpacing(6)
        self.editor_title = QLabel("编辑模板", page)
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
        self.rename_btn = self._make_button("重命名", self._on_rename)
        self.delete_btn = self._make_button("删除", self._on_delete)
        for btn in (self.save_as_btn, self.rename_btn, self.delete_btn):
            actions.addWidget(btn)
        actions.addStretch(1)
        self.apply_btn = QPushButton("应用此模板", page)
        self.apply_btn.setMinimumHeight(36)
        self.apply_btn.setMinimumWidth(116)
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.clicked.connect(self._on_apply)
        actions.addWidget(self.apply_btn)
        self.save_btn = QPushButton("保存模板", page)
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setMinimumHeight(38)
        self.save_btn.setMinimumWidth(116)
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._on_save_template)
        actions.addWidget(self.save_btn)
        page_layout.addLayout(actions)
        return page

    def _make_button(self, text: str, slot) -> QPushButton:
        btn = QPushButton(text, self)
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
            f"模板以 JSON 文件保存在该目录；默认为 <用户家目录>/hs-words/template（当前用户：{default_dir}）。",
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
        self.migrate_btn = QPushButton("立即迁移", migrate_card)
        self.migrate_btn.setMinimumHeight(34)
        self.migrate_btn.setMinimumWidth(122)
        self.migrate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.migrate_btn.clicked.connect(self._on_migrate_legacy)
        self._setting_row(
            migrate_card,
            "迁移旧版配置",
            "从旧版存储位置迁移主配置与旧模板到当前目录（不覆盖已有文件）。",
            self.migrate_btn,
            first=True,
        )
        layout.addWidget(migrate_card)
        layout.addStretch(1)
        return page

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
        logo.setPixmap(render_svg_pixmap("app_icon.svg", 56, 56, dpr))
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
        subtitle_label = QLabel(SUBTITLE, header)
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
            caption_label = QLabel(caption, card)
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
        self.copy_info_btn.setText("已复制")
        if self._copy_reset_timer is None:
            self._copy_reset_timer = QTimer(self)
            self._copy_reset_timer.setSingleShot(True)
            self._copy_reset_timer.timeout.connect(self._reset_copy_button_text)
        self._copy_reset_timer.start(1600)

    def _reset_copy_button_text(self) -> None:
        if hasattr(self, "copy_info_btn"):
            self.copy_info_btn.setText("复制版本信息")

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
            apply_window_theme(self, self._resolve_theme_mode())

    def _on_nav_changed(self, row: int) -> None:
        if row < 0:
            return
        key = self.nav_list.item(row).data(Qt.ItemDataRole.UserRole)
        mapping = {"general": 0, "templates": 1, "storage": 2, "about": 3}
        self.stack.setCurrentIndex(mapping.get(key, 0))
        if key == "templates":
            self._ensure_editor()

    def _on_search_changed(self, text: str) -> None:
        query = (text or "").strip().lower()
        current_row = self.nav_list.currentRow()
        first_visible = -1
        for row in range(self.nav_list.count()):
            item = self.nav_list.item(row)
            haystack = str(item.data(Qt.ItemDataRole.UserRole + 1) or item.text()).lower()
            visible = not query or query in haystack
            item.setHidden(not visible)
            if visible and first_visible < 0:
                first_visible = row
        if first_visible >= 0:
            item = self.nav_list.item(current_row) if current_row >= 0 else None
            if item is None or item.isHidden():
                self.nav_list.setCurrentRow(first_visible)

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
        self.rename_btn.setEnabled(has_entry)
        self.delete_btn.setEnabled(has_entry)
        if entry:
            self.editor_title.setText(f"编辑模板：{entry['name']}")
        elif not self._entries:
            self.editor_title.setText("当前参数（尚未保存为模板）")
        else:
            self.editor_title.setText("请选择左侧模板")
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
    def _resolve_theme_mode(self) -> str:
        if self._current_theme_provider is not None:
            try:
                return normalize_theme_mode(self._current_theme_provider())
            except Exception:
                pass
        app = QApplication.instance()
        return normalize_theme_mode(app.property("wfpTheme") if app is not None else "light")

    def _on_theme_changed(self, index: int) -> None:
        if index < 0:
            return
        mode = self.theme_combo.itemData(index)
        if self._on_theme_change is not None and mode:
            self._on_theme_change(str(mode))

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
        suffix = "（自定义）" if is_custom else ""
        self.output_path_label.setFullText(f"{current}{suffix}")
        if hasattr(self, "restore_output_dir_btn"):
            self.restore_output_dir_btn.setEnabled(is_custom)

    def _on_change_output_dir(self) -> None:
        start_dir = config_store.resolved_output_dir()
        if not start_dir.is_dir():
            start_dir = start_dir.parent if start_dir.parent.is_dir() else Path.home()
        selected = QFileDialog.getExistingDirectory(self, "选择输出目录", str(start_dir))
        if not selected:
            return
        config_store.save_output_dir_setting(selected)
        self._refresh_output_path_label()
        self._log(f"输出目录已设置为：{config_store.resolved_output_dir()}")
        if self._on_output_dir_change is not None:
            self._on_output_dir_change()

    def _on_restore_output_dir(self) -> None:
        config_store.save_output_dir_setting(None)
        self._refresh_output_path_label()
        self._log(f"输出目录已恢复默认：{config_store.resolved_output_dir()}")
        if self._on_output_dir_change is not None:
            self._on_output_dir_change()

    def _on_open_output_dir(self) -> None:
        directory = config_store.resolved_output_dir()
        directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    # ------------------------------------------------------------------ template directory
    def _refresh_template_path_label(self) -> None:
        current = template_store.template_dir()
        suffix = "" if template_store.is_default_template_dir() else "（自定义）"
        self.template_path_label.setFullText(f"{current}{suffix}")
        if hasattr(self, "restore_dir_btn"):
            self.restore_dir_btn.setEnabled(not template_store.is_default_template_dir())

    def _prompt_migrate_choice(self, new_dir, count: int) -> str:
        answer = QMessageBox.question(
            self,
            "迁移现有模板",
            f"当前目录中有 {count} 个模板。\n是否将它们迁移到新目录？\n\n"
            f"新目录：{new_dir}\n\n"
            "是：移动到新目录　否：仅切换目录　取消：放弃更改",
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
        message = f"模板目录已切换为：{template_store.template_dir()}"
        if moved:
            message += f"（已迁移 {moved} 个模板）"
        if skipped:
            message += f"（跳过 {skipped} 个同名或无效模板）"
        self._log(message)

    def _on_change_template_dir(self) -> None:
        start_dir = template_store.template_dir()
        if not start_dir.is_dir():
            start_dir = template_store.default_template_dir()
        selected = QFileDialog.getExistingDirectory(self, "选择模板目录", str(start_dir))
        if not selected:
            return
        self._switch_template_dir(selected)

    def _on_restore_default_dir(self) -> None:
        self._switch_template_dir(template_store.default_template_dir(), restore_default=True)

    def _on_migrate_legacy(self) -> None:
        report = template_store.migrate_legacy_configuration()
        self._refresh_template_path_label()
        self._reload(select_name=None)
        if report.get("config_migrated") and self._on_reload_config is not None:
            self._on_reload_config()
        details = report.get("details") or []
        for line in details:
            self._log(str(line))
        migrated_config = 1 if report.get("config_migrated") else 0
        migrated_templates = int(report.get("templates_migrated") or 0)
        if migrated_config or migrated_templates:
            summary = f"迁移完成：旧版配置 {migrated_config} 份，模板 {migrated_templates} 个。"
            if details:
                summary += "\n\n" + "\n".join(str(d) for d in details[:6])
            QMessageBox.information(self, "配置迁移", summary)
        else:
            QMessageBox.information(self, "配置迁移", "未发现可迁移的旧版配置或旧模板。")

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
            QMessageBox.critical(self, "保存失败", f"保存模板失败：{exc}")
            return
        self._log(f"已更新配置模板：“{name}”（{path}）")
        QMessageBox.information(self, "保存成功", f"已更新配置模板：“{name}”")

    def _on_save_as_new(self) -> None:
        default_name = template_store.unique_template_name("我的模板")
        text, ok = QInputDialog.getText(self, "另存为新模板", "模板名称：", text=default_name)
        if not ok:
            return
        ok_name, message = template_store.validate_template_name(text)
        if not ok_name:
            QMessageBox.warning(self, "名称无效", message)
            return
        name = text.strip()
        if template_store.template_exists(name):
            answer = QMessageBox.question(
                self,
                "覆盖确认",
                f"已存在名为“{name}”的模板，是否覆盖？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            path = template_store.save_template(name, self.editor.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存失败", f"保存模板失败：{exc}")
            return
        self._log(f"已保存配置模板：“{name}”（{path}）")
        self._reload(select_name=name)
        QMessageBox.information(self, "保存成功", f"已保存配置模板：“{name}”")

    def _on_rename(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        old_name = entry["name"]
        text, ok = QInputDialog.getText(self, "重命名模板", "新的模板名称：", text=old_name)
        if not ok:
            return
        new_name = text.strip()
        if not new_name or new_name == old_name:
            return
        ok_name, message = template_store.validate_template_name(new_name)
        if not ok_name:
            QMessageBox.warning(self, "名称无效", message)
            return
        if template_store.template_exists(new_name):
            QMessageBox.warning(self, "名称冲突", f"已存在名为“{new_name}”的模板，请换一个名称。")
            return
        try:
            template_store.rename_template(old_name, new_name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "重命名失败", str(exc))
            return
        self._log(f"已将模板“{old_name}”重命名为“{new_name}”")
        self._reload(select_name=new_name)

    def _on_delete(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        name = entry["name"]
        answer = QMessageBox.question(
            self,
            "删除确认",
            f"确定删除模板“{name}”吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        template_store.delete_template(name)
        self._log(f"已删除配置模板：“{name}”")
        self._reload(select_name=None)

    def _on_apply(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        name = entry["name"]
        try:
            template_store.save_template(name, self.editor.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存失败", f"保存模板失败：{exc}")
            return
        self._apply_callback(name)
        self._log(f"已应用配置模板：“{name}”")
        self.accept()

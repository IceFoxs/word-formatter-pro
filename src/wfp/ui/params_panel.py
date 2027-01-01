"""Right-hand parameter panel (all formatting options + config actions)."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..i18n import tr
from ..config import (
    BLANK_LINE_MODE_OPTIONS,
    DEFAULT_CONFIG,
    FONT_SIZE_MAP,
    PRESET_FONT_OPTIONS,
)
from ..platform import config_store
from ..platform import templates as template_store
from ..platform.config_store import (
    normalize_loaded_config,
    save_user_config,
)
from .help_text import (
    HEADINGS_HELP,
    OTHER_HELP,
    SEPARATOR_TEXT,
    TABLE_HELP,
    TITLE_HELP,
)
from .rename_dialog import TemplateRenameDialog
from .theme import normalize_theme_id, render_svg_pixmap, tokens_for
from .widgets import (
    CardFrame,
    CollapsibleSection,
    ElidedLabel,
    RoundedMenu,
    WheelSafeComboBox,
    make_hline,
)


class ParamsPanel(QWidget):
    def __init__(
        self,
        installed_fonts: Optional[List[str]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        on_help: Optional[Callable[[str, str], None]] = None,
        show_template_bar: bool = True,
        show_footer: bool = True,
        enable_autosave: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._log = log_callback or (lambda message: None)
        self._on_help = on_help or (lambda title, message: None)
        self._show_template_bar = show_template_bar
        self._show_footer = show_footer
        self._enable_autosave = enable_autosave
        self.installed_fonts = list(installed_fonts or [])
        self.entries: Dict[str, QWidget] = {}
        self.checks: Dict[str, QCheckBox] = {}
        self.sections: List[CollapsibleSection] = []
        # 自适应网格：记录每个分区的控件规格，按面板宽度在 3 组 / 2 组 / 1 组每行之间切换
        self._section_specs: List[tuple] = []
        self._grid_pairs = 3
        self._wide_threshold = 580
        self._narrow_threshold = 460
        self._templates: List[dict] = []
        self._template_refreshing = False
        self._suspend_autosave = False
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(450)
        self._autosave_timer.timeout.connect(self._autosave_config)
        self._build_ui()
        if self._show_template_bar:
            self.refresh_templates()

    # ------------------------------------------------------------------ template bar
    def _build_template_bar(self) -> QFrame:
        bar = QFrame(self)
        bar.setObjectName("TemplateBar")
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(14, 11, 14, 12)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        title = QLabel(tr("配置模板"), bar)
        title.setObjectName("TemplateTitle")
        top.addWidget(title)
        hint = QLabel(tr("选择模板一键套用，或把当前参数保存为模板"), bar)
        hint.setObjectName("TemplateHint")
        top.addWidget(hint)
        top.addStretch(1)
        layout.addLayout(top)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.template_combo = WheelSafeComboBox(bar)
        self.template_combo.setObjectName("TemplateCombo")
        # 模板名属于用户数据，不随界面语言翻译（首项占位提示由 retranslate_ui 更新）
        self.template_combo.setProperty("wfpSkipI18nItems", True)
        self.template_combo.setMinimumHeight(34)
        self.template_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.template_combo.setMaxVisibleItems(16)
        self.template_combo.setToolTip(tr("选择模板后立即套用到下方全部参数"))
        self.template_combo.currentIndexChanged.connect(self._on_template_selected)
        combo_view = self.template_combo.view()
        combo_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        combo_view.customContextMenuRequested.connect(self._on_template_context_menu)
        row.addWidget(self.template_combo, 1)

        self.save_template_btn = QPushButton(tr("新建模板"), bar)
        self.save_template_btn.setObjectName("TemplateSaveButton")
        self.save_template_btn.setMinimumHeight(34)
        self.save_template_btn.setMinimumWidth(104)
        self.save_template_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_template_btn.setToolTip(tr("未选择模板时把当前参数保存为新模板；选择模板后点击可更新该模板"))
        self.save_template_btn.clicked.connect(self._on_save_template_clicked)
        row.addWidget(self.save_template_btn)
        layout.addLayout(row)
        return bar

    # ------------------------------------------------------------------ template actions
    def _current_template_name(self) -> Optional[str]:
        if self.template_combo.count() == 0:
            return None
        data = self.template_combo.currentData()
        return str(data) if data else None

    def _find_template_entry(self, name: str) -> Optional[dict]:
        for entry in self._templates:
            if entry["name"] == name:
                return entry
        return None

    def refresh_templates(self, select_name: Optional[str] = None) -> None:
        preserve = select_name if select_name is not None else self._current_template_name()
        self._templates = template_store.list_templates()
        self._template_refreshing = True
        self.template_combo.clear()
        self.template_combo.addItem(tr("选择配置模板…"), None)
        for entry in self._templates:
            self.template_combo.addItem(entry["name"], entry["name"])
        target = 0
        if preserve:
            found = self.template_combo.findData(preserve)
            if found >= 0:
                target = found
        self.template_combo.setCurrentIndex(target)
        self._template_refreshing = False
        self._update_template_save_button()

    def _update_template_save_button(self) -> None:
        if not hasattr(self, "save_template_btn"):
            return
        current = self._current_template_name()
        if current:
            self.save_template_btn.setText(tr("保存模板"))
            self.save_template_btn.setToolTip(tr("把当前参数保存到模板“{}”，覆盖其原配置").format(current))
        else:
            self.save_template_btn.setText(tr("新建模板"))
            self.save_template_btn.setToolTip(tr("把当前参数保存为一个新模板（自动命名为“我的模板 N”）"))

    def _on_template_selected(self, index: int) -> None:
        if self._template_refreshing or index < 0:
            return
        name = self.template_combo.itemData(index)
        self._update_template_save_button()
        if not name:
            return
        entry = self._find_template_entry(str(name))
        if entry is None:
            return
        self.apply_config(entry["config"])
        self._schedule_autosave()
        self._log(tr("已套用配置模板：“{}”").format(entry["name"]))

    def apply_named_template(self, name: str) -> bool:
        entry = self._find_template_entry(name)
        if entry is None:
            self.refresh_templates()
            entry = self._find_template_entry(name)
        if entry is None:
            return False
        self.refresh_templates(select_name=name)
        self.apply_config(entry["config"])
        self._schedule_autosave()
        self._log(tr("已套用配置模板：“{}”").format(name))
        return True

    def _on_save_template_clicked(self) -> None:
        current = self._current_template_name()
        if current and template_store.template_exists(current):
            try:
                path = template_store.save_template(current, self.collect_config())
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, tr("保存失败"), tr("更新模板失败：{}").format(exc))
                return
            self._log(tr("已更新配置模板：“{}”（{}）").format(current, path))
            QMessageBox.information(self, tr("保存成功"), tr("已更新配置模板：“{}”").format(current))
            return
        # 新建模板：不再弹名称输入框，直接自动生成唯一名称保存并选中
        name = template_store.unique_template_name(tr("我的模板"))
        try:
            path = template_store.save_template(name, self.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, tr("保存失败"), tr("保存模板失败：{}").format(exc))
            return
        self.refresh_templates(select_name=name)
        self._log(tr("已保存配置模板：“{}”（{}）").format(name, path))

    def _on_template_context_menu(self, pos) -> None:
        """模板下拉列表项右键菜单：重命名该模板。"""
        view = self.template_combo.view()
        index = view.indexAt(pos)
        if not index.isValid():
            return
        name = self.template_combo.itemData(index.row())
        if not name:
            return
        self.template_combo.setCurrentIndex(index.row())
        menu = RoundedMenu(view)
        act_rename = menu.addAction(tr("重命名…"))
        chosen = menu.exec(view.viewport().mapToGlobal(pos))
        if chosen is act_rename:
            self._on_rename_template_clicked()

    def _on_rename_template_clicked(self) -> None:
        current = self._current_template_name()
        if not current or not template_store.template_exists(current):
            self.refresh_templates()
            return
        dialog = TemplateRenameDialog(self, current)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = dialog.new_name
        if not new_name or new_name == current:
            return
        try:
            renamed = template_store.rename_template(current, new_name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, tr("重命名失败"), str(exc))
            return
        if not renamed:
            QMessageBox.warning(self, tr("重命名失败"), tr("模板“{}”不存在或已被删除。").format(current))
            self.refresh_templates()
            return
        self.refresh_templates(select_name=new_name)
        self._log(tr("已将模板“{}”重命名为“{}”").format(current, new_name))

    # ------------------------------------------------------------------ UI skeleton
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10 if self._show_template_bar else 0)
        if self._show_template_bar:
            outer.addWidget(self._build_template_bar())
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # 任何宽度都不显示横向滚动条：面板变窄时网格自动降到 2 组 / 1 组布局
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("ScrollContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 8, 0)
        content_layout.setSpacing(0)
        self.card = CardFrame(content, padding=16, spacing=12)
        content_layout.addWidget(self.card)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 2)
        header.setSpacing(8)
        title = QLabel(tr("参数设置"), self.card)
        title.setObjectName("CardTitle")
        header.addWidget(title)
        subtitle = QLabel(tr("按公文排版习惯自动识别并格式化"), self.card)
        subtitle.setObjectName("CardSubtitle")
        header.addWidget(subtitle)
        header.addStretch(1)
        self.toggle_sections_btn = QPushButton(self.card)
        self.toggle_sections_btn.setObjectName("IconButton")
        self.toggle_sections_btn.setFixedSize(32, 32)
        self.toggle_sections_btn.setIconSize(QSize(20, 20))
        self.toggle_sections_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_sections_btn.setAccessibleName(tr("全部折叠或展开参数分区"))
        self.toggle_sections_btn.clicked.connect(self._toggle_all_sections)
        header.addWidget(self.toggle_sections_btn)
        self.card.body.addLayout(header)

        self._build_sections()
        # 依次测量 3 组 / 2 组布局所需的最小面板宽度（最宽网格 + 卡片内边距 + 右留白 +
        # 纵向滚动条占位）；低于 2 组阈值时降到 1 组布局，任何宽度都不需要横向滚动条
        card_margins = self.card.layout().contentsMargins() if self.card.layout() else None
        card_padding = (card_margins.left() + card_margins.right()) if card_margins else 32
        extra = 8 + 18  # content 右侧留白 + 纵向滚动条占位
        self._apply_section_layout(3)
        grid_wide = self._grid_min_width()
        self._apply_section_layout(2)
        grid_narrow = self._grid_min_width()
        self._apply_section_layout(3)
        # 3 组布局需要每个控件列都放得下完整字体名/字号（约 140px），因此设置较高阈值；
        # 2 组布局加上 16px 余量，避免窄边界上标签被截字
        self._wide_threshold = max(840, grid_wide + card_padding + extra + 80)
        self._narrow_threshold = grid_narrow + card_padding + extra + 16
        self._sync_toggle_sections_button()

        # 底部状态栏与「恢复内置默认」固定在面板底部，不随参数滚动
        if self._show_footer:
            footer_holder = QWidget(self)
            holder_layout = QVBoxLayout(footer_holder)
            # 右侧预留 8px 与滚动区卡片右边缘对齐
            holder_layout.setContentsMargins(0, 4, 8, 0)
            self.footer_bar = QFrame(footer_holder)
            self.footer_bar.setObjectName("ConfigFooterBar")
            footer_layout = QHBoxLayout(self.footer_bar)
            footer_layout.setContentsMargins(14, 8, 14, 8)
            self._build_config_buttons(footer_layout)
            holder_layout.addWidget(self.footer_bar)
            outer.addWidget(footer_holder)
        if self._enable_autosave:
            self._connect_autosave_signals()

    # ------------------------------------------------------------------ autosave
    def _connect_autosave_signals(self) -> None:
        for checkbox in self.checks.values():
            checkbox.toggled.connect(self._on_param_changed)
        for widget in self.entries.values():
            if isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._on_param_changed)
            elif isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._on_param_changed)

    def refresh_theme(self) -> None:
        """Re-apply palette-dependent painting after a light/dark switch."""
        combo = getattr(self, "template_combo", None)
        if combo is not None:
            combo.view().viewport().update()
        self._sync_toggle_sections_button()
        self.update()

    def _on_param_changed(self, *_args) -> None:
        if self._suspend_autosave or not self._enable_autosave:
            return
        self._autosave_timer.start()

    def _schedule_autosave(self) -> None:
        self._autosave_timer.start()

    def _autosave_config(self) -> None:
        try:
            path = save_user_config(self.collect_config())
        except Exception as exc:  # noqa: BLE001
            self.config_status_label.setFullText(tr("自动保存失败：{}").format(exc))
            self._log(tr("自动保存配置失败：{}").format(exc))
            return
        self.config_status_label.setFullText(tr("参数已自动保存至：{}").format(path))

    def cancel_autosave(self) -> None:
        self._autosave_timer.stop()

    def flush_autosave(self) -> None:
        if self._autosave_timer.isActive():
            self._autosave_timer.stop()
            self._autosave_config()

    # ------------------------------------------------------------------ widget factories
    def _font_options(self, role: str) -> List[str]:
        presets = list(PRESET_FONT_OPTIONS.get(role, []))
        extras = [f for f in self.installed_fonts if f not in presets]
        if extras:
            return presets + [SEPARATOR_TEXT] + extras
        return presets

    def _make_label(self, text: str) -> QLabel:
        label = QLabel(tr(text), self.card)
        label.setObjectName("FieldLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return label

    @staticmethod
    def _pair(label: QLabel, field: QWidget) -> List[tuple]:
        """一个「标签 + 控件」格：占 1 组宽度（宽布局 2 列）。"""
        return [(label, 0, 1), (field, 1, 1)]

    def _entry_cell(self, label: str, key: str) -> List[tuple]:
        edit = QLineEdit(self.card)
        edit.setMinimumWidth(56)
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.entries[key] = edit
        return self._pair(self._make_label(label), edit)

    def _font_combo_cell(self, label: str, key: str, role: str) -> List[tuple]:
        combo = WheelSafeComboBox(self.card)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.setMaxVisibleItems(18)
        # 字体名属于数据（回写配置），仅分隔提示随界面语言翻译
        for option in self._font_options(role):
            combo.addItem(tr(option) if option == SEPARATOR_TEXT else option, option)
        combo.setMinimumWidth(110)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        completer = combo.completer()
        if completer is not None:
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
        combo.setProperty("lastValidFont", "")
        combo.currentTextChanged.connect(
            lambda text, c=combo: self._on_font_text_changed(c, text)
        )
        self.entries[key] = combo
        return self._pair(self._make_label(label), combo)

    def _size_combo_cell(self, label: str, key: str) -> List[tuple]:
        combo = WheelSafeComboBox(self.card)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.addItems([tr(label) for label in FONT_SIZE_MAP.keys()])
        combo.setMinimumWidth(84)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        completer = combo.completer()
        if completer is not None:
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.entries[key] = combo
        return self._pair(self._make_label(label), combo)

    def _combo_cell(self, label: str, key: str, options: List[str]) -> List[tuple]:
        combo = WheelSafeComboBox(self.card)
        # 显示译文、数据保存原始中文值，确保配置/引擎逻辑不随界面语言变化
        for option in options:
            combo.addItem(tr(option), option)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.entries[key] = combo
        return self._pair(self._make_label(label), combo)

    def _check(self, text: str, key: str, tooltip: str = "") -> QCheckBox:
        cb = QCheckBox(tr(text), self.card)
        if tooltip:
            cb.setToolTip(tr(tooltip))
        self.checks[key] = cb
        return cb

    @staticmethod
    def _check_cell(checkbox: QCheckBox) -> List[tuple]:
        return [(checkbox, 0, 2)]

    def _on_font_text_changed(self, combo: QComboBox, text: str) -> None:
        if text in (SEPARATOR_TEXT, tr(SEPARATOR_TEXT)):
            last_valid = combo.property("lastValidFont") or ""
            combo.blockSignals(True)
            combo.setEditText(last_valid)
            combo.blockSignals(False)
        elif text.strip():
            combo.setProperty("lastValidFont", text.strip())

    # ------------------------------------------------------------------ sections
    def _add_section(self, title: str, help_text: Optional[str]) -> None:
        section = CollapsibleSection(title, help_text or "", self._on_help, self.card)
        self.sections.append(section)
        self.card.body.addWidget(section)
        # 手动折叠/展开单个分区后同步「全部折叠/展开」按钮图标
        section.header.clicked.connect(self._sync_toggle_sections_button)
        self._active_spec: List[tuple] = []
        self._section_specs.append((section.grid, self._active_spec))

    def _add_row(self, *cells: List[tuple]) -> None:
        """一行若干「标签 + 控件」格（宽布局每行最多 3 组，窄布局自动换行成 2 组）。"""
        self._active_spec.append(("row", list(cells)))

    def _add_full_row(self, checkbox: QCheckBox) -> None:
        self._active_spec.append(("full", checkbox))

    def _apply_section_layout(self, pairs: int) -> None:
        """按每行 ``pairs`` 组重新排布各分区网格（3 组宽布局 / 2 组窄布局）。"""
        self._grid_pairs = pairs
        for grid, spec in self._section_specs:
            # 只让当前用到的控件列（1/3/5…）分配多余宽度，空列不占空间，
            # 否则 1 组 / 2 组布局右侧会留出一大块空白、输入框被挤窄
            for col in range(6):
                grid.setColumnStretch(col, 1 if col % 2 == 1 and col < pairs * 2 else 0)
            while grid.count():
                grid.takeAt(0)
            row = 0
            for kind, payload in spec:
                if kind == "full":
                    grid.addWidget(payload, row, 0, 1, pairs * 2)
                    row += 1
                    continue
                cells = payload
                for start in range(0, len(cells), pairs):
                    chunk = cells[start : start + pairs]
                    for slot, cell in enumerate(chunk):
                        base_col = slot * 2
                        for widget, offset, span in cell:
                            if span == "fill":
                                span = pairs * 2 - offset
                            grid.addWidget(widget, row, base_col + offset, 1, span)
                    row += 1
            grid.invalidate()
        # 列数切换后刷新卡片布局缓存，否则滚动区仍按旧布局计算最小宽，会短暂溢出
        card_layout = self.card.layout()
        if card_layout is not None:
            card_layout.invalidate()
        self.card.updateGeometry()

    def _grid_min_width(self) -> int:
        """各分区网格在“当前列数”下的最小宽度（取最宽分区）。"""
        return max((int(grid.minimumSize().width()) for grid, _ in self._section_specs), default=0)

    def min_content_width(self) -> int:
        """面板完整显示 2 组「标签 + 控件」布局所需的最小宽度（含滚动条占位）。

        右侧参数区按此值设置最小宽度，避免被拖得过窄导致内容压缩或出现横向滚动条。
        """
        return int(self._narrow_threshold)

    def _update_grid_columns(self) -> None:
        if not self._section_specs:
            return
        width = self.width()
        if width >= self._wide_threshold:
            target = 3
        elif width >= self._narrow_threshold:
            target = 2
        else:
            target = 1
        if target != self._grid_pairs:
            self._apply_section_layout(target)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._update_grid_columns()

    def _build_sections(self) -> None:
        # ---------------- 页面设置 ----------------
        self._add_section("页面设置", None)
        self._add_row(
            self._entry_cell("上边距(cm)", "margin_top"),
            self._entry_cell("下边距(cm)", "margin_bottom"),
            self._entry_cell("页脚距(cm)", "footer_distance"),
        )
        self._add_row(
            self._entry_cell("左边距(cm)", "margin_left"),
            self._entry_cell("右边距(cm)", "margin_right"),
            self._check_cell(self._check("强制设置为A4纸张", "force_a4")),
        )
        self._add_row(
            self._combo_cell("页码对齐", "page_number_align", ["奇偶分页", "居中"]),
            self._font_combo_cell("页码字体", "page_number_font", "page_number"),
            self._size_combo_cell("页码字号", "page_number_size"),
        )

        # ---------------- 标题样式 ----------------
        self._add_section("标题样式", TITLE_HELP)
        self._add_row(
            self._font_combo_cell("题目字体", "title_font", "title"),
            self._size_combo_cell("题目字号", "title_size"),
            self._entry_cell("题目行距(磅)", "title_line_spacing"),
        )
        self._add_row(
            self._font_combo_cell("副标题字体", "subtitle_font", "subtitle"),
            self._size_combo_cell("副标题字号", "subtitle_size"),
            self._entry_cell("副标题行距(磅)", "subtitle_line_spacing"),
        )

        # ---------------- 正文与层级 ----------------
        self._add_section("正文与层级", HEADINGS_HELP)
        self._add_row(
            self._font_combo_cell("一级标题字体", "h1_font", "h1"),
            self._size_combo_cell("一级标题字号", "h1_size"),
        )
        self._add_row(
            self._font_combo_cell("二级标题字体", "h2_font", "h2"),
            self._size_combo_cell("二级标题字号", "h2_size"),
        )
        self._add_row(
            self._font_combo_cell("正文/三四级字体", "body_font", "body"),
            self._size_combo_cell("正文/三四级字号", "body_size"),
            self._entry_cell("正文行距(磅)", "line_spacing"),
        )
        self._add_row(
            self._entry_cell("段落左缩进(cm)", "left_indent_cm"),
            self._entry_cell("段落右缩进(cm)", "right_indent_cm"),
        )

        # ---------------- 表格内容 ----------------
        self._add_section("表格内容（实验功能）", TABLE_HELP)
        enable_table = self._check("启用表格自动调整（总开关）", "enable_table_formatting")
        enable_table.toggled.connect(self._update_table_state)
        self._add_full_row(enable_table)
        auto_col = self._check("自动调整列宽", "table_auto_col_width")
        unified = self._check("统一表格边框", "table_unified_borders")
        self._add_row(self._check_cell(auto_col), self._check_cell(unified))
        self._add_row(
            self._font_combo_cell("表头字体", "table_header_font", "table"),
            self._font_combo_cell("表格字体", "table_font", "table"),
            self._size_combo_cell("表格字号", "table_size"),
        )
        self._add_row(
            self._entry_cell("表格行距(磅)", "table_line_spacing"),
            self._entry_cell("表格行高(cm)", "table_row_height_cm"),
            self._entry_cell("表格宽度(%)", "table_width_percent"),
        )
        header_bold = self._check("表头行加粗", "table_header_bold")
        self._add_row(
            self._entry_cell("边框粗细(pt)", "table_border_size_pt"),
            self._check_cell(header_bold),
        )
        smart_align = self._check("智能调整单元格对齐", "table_smart_align")
        self._add_row(self._check_cell(smart_align))
        self.table_dependent_widgets = [
            auto_col,
            unified,
            self.entries["table_header_font"],
            self.entries["table_font"],
            self.entries["table_size"],
            self.entries["table_line_spacing"],
            self.entries["table_row_height_cm"],
            self.entries["table_width_percent"],
            self.entries["table_border_size_pt"],
            header_bold,
            smart_align,
        ]

        # ---------------- 其他元素 ----------------
        self._add_section("其他元素", OTHER_HELP)
        self._add_row(
            self._font_combo_cell("表格标题字体", "table_caption_font", "table_caption"),
            self._size_combo_cell("表格标题字号", "table_caption_size"),
        )
        self._add_row(
            self._font_combo_cell("图形标题字体", "figure_caption_font", "figure_caption"),
            self._size_combo_cell("图形标题字号", "figure_caption_size"),
        )
        enable_att = self._check("启用附件格式化", "enable_attachment_formatting")
        enable_att.toggled.connect(self._update_attachment_state)
        self._add_row(self._check_cell(enable_att))
        self._add_row(
            self._font_combo_cell("附件标识字体", "attachment_font", "attachment"),
            self._size_combo_cell("附件标识字号", "attachment_size"),
        )
        self.attachment_dependent_widgets = [
            self.entries["attachment_font"],
            self.entries["attachment_size"],
        ]

        # ---------------- 通用开关 ----------------
        self._add_section("通用开关", None)
        self._add_full_row(
            self._check("自动设置大纲级别", "set_outline", "用于生成导航目录")
        )
        use_english = self._check("自定义数字和字母字体", "use_custom_english_font")
        use_english.toggled.connect(self._update_english_font_state)
        english_combo = self._font_combo_cell("数字和字母字体", "english_font", "english")
        self._add_row(self._check_cell(use_english), english_combo)
        self.english_dependent_widgets = [self.entries["english_font"]]
        blank_label = self._make_label("TXT/MD空行处理")
        blank_mode = WheelSafeComboBox(self.card)
        for option in BLANK_LINE_MODE_OPTIONS:
            blank_mode.addItem(tr(option), option)
        blank_mode.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # 最小宽度不跟着最长选项文字走（否则窄面板放不下）；下拉弹窗里仍显示完整选项
        blank_mode.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        blank_mode.setMinimumContentsLength(6)
        blank_mode.setMinimumWidth(72)
        self.entries["blank_line_mode"] = blank_mode
        self._add_row(
            [(blank_label, 0, 1), (blank_mode, 1, "fill")],
        )
        self._add_full_row(
            self._check(
                "启用符号标准化",
                "normalize_punctuation",
                "实验功能：保守修复中英文标点混用",
            )
        )

    def _build_config_buttons(self, target_layout: Optional[QVBoxLayout] = None) -> None:
        parent = target_layout.parentWidget() if target_layout is not None else self.card
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(10)
        self.config_status_label = ElidedLabel("", parent)
        self.config_status_label.setObjectName("ConfigPathHint")
        self.config_status_label.setFullText(
            tr("参数修改自动保存至：{}").format(config_store.user_config_path())
        )
        row.addWidget(self.config_status_label, 1)
        self.reset_defaults_btn = QPushButton(tr("恢复内置默认"), parent)
        self.reset_defaults_btn.setMinimumHeight(34)
        self.reset_defaults_btn.setMinimumWidth(112)
        self.reset_defaults_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_defaults_btn.setToolTip(tr("将所有参数恢复为内置默认值"))
        self.reset_defaults_btn.clicked.connect(self.reset_defaults)
        row.addWidget(self.reset_defaults_btn)
        (target_layout if target_layout is not None else self.card.body).addLayout(row)

    # ------------------------------------------------------------------ expand / collapse all
    def _toggle_all_sections(self) -> None:
        """全部展开时分区全部折叠，否则全部展开。"""
        if not self.sections:
            return
        expand = not all(section.expanded for section in self.sections)
        for section in self.sections:
            section.set_expanded(expand)
        self._sync_toggle_sections_button()
        self._log(tr("已展开所有参数分区。") if expand else tr("已折叠所有参数分区。"))

    def retranslate_ui(self, previous=None, language=None) -> None:
        combo = getattr(self, "template_combo", None)
        if combo is not None and combo.count() > 0 and combo.itemData(0) is None:
            block = combo.blockSignals(True)
            try:
                combo.setItemText(0, tr("选择配置模板…"))
            finally:
                combo.blockSignals(block)
        self._update_template_save_button()
        self._sync_toggle_sections_button()

    def _sync_toggle_sections_button(self) -> None:
        button = getattr(self, "toggle_sections_btn", None)
        if button is None or not self.sections:
            return
        all_expanded = all(section.expanded for section in self.sections)
        icon_name = "collapse_all.svg" if all_expanded else "expand_all.svg"
        tooltip = tr("全部折叠") if all_expanded else tr("全部展开")
        button.setToolTip(tooltip)
        button.setAccessibleDescription(tooltip)
        tokens = tokens_for(self._current_theme_id())
        ratio = float(button.devicePixelRatioF() or self.devicePixelRatioF() or 1.0)
        icon = QIcon()
        normal = render_svg_pixmap(icon_name, 20, 20, ratio, color=tokens["text_label"])
        hover = render_svg_pixmap(icon_name, 20, 20, ratio, color=tokens["primary"])
        icon.addPixmap(normal, QIcon.Mode.Normal, QIcon.State.Off)
        icon.addPixmap(hover, QIcon.Mode.Active, QIcon.State.Off)
        button.setIcon(icon)

    @staticmethod
    def _current_theme_id() -> str:
        app = QApplication.instance()
        raw = (app.property("wfpThemeId") or app.property("wfpTheme")) if app is not None else "light"
        return normalize_theme_id(raw)

    # ------------------------------------------------------------------ dependent states
    def _update_table_state(self) -> None:
        enabled = self.checks["enable_table_formatting"].isChecked()
        for widget in self.table_dependent_widgets:
            widget.setEnabled(enabled)

    def _update_attachment_state(self) -> None:
        enabled = self.checks["enable_attachment_formatting"].isChecked()
        for widget in self.attachment_dependent_widgets:
            widget.setEnabled(enabled)

    def _update_english_font_state(self) -> None:
        enabled = self.checks["use_custom_english_font"].isChecked()
        for widget in self.english_dependent_widgets:
            widget.setEnabled(enabled)

    def _update_all_states(self) -> None:
        self._update_table_state()
        self._update_attachment_state()
        self._update_english_font_state()

    # ------------------------------------------------------------------ config <-> widgets
    @staticmethod
    def _size_to_label(value) -> str:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return str(value)
        for label, pts in FONT_SIZE_MAP.items():
            if abs(float(pts) - numeric) < 1e-6:
                return tr(label)
        return f"{numeric:g}"

    @staticmethod
    def _size_label_to_pts(text: str) -> Optional[float]:
        if text in FONT_SIZE_MAP:
            return FONT_SIZE_MAP[text]
        for label, pts in FONT_SIZE_MAP.items():
            if tr(label) == text:
                return pts
        return None

    def _set_widget_value(self, widget: QWidget, key: str, value) -> None:
        if isinstance(widget, QComboBox):
            if key.endswith("_size"):
                text = self._size_to_label(value)
                widget.setCurrentText(text)
                if widget.isEditable():
                    widget.setEditText(text)
                line_edit = widget.lineEdit()
                if line_edit is not None:
                    line_edit.setCursorPosition(0)
            else:
                text = "" if value is None else str(value)
                if widget.isEditable():
                    widget.setCurrentText(text)
                    widget.setEditText(text)
                    widget.setProperty("lastValidFont", text)
                else:
                    idx = widget.findData(text)
                    if idx < 0:
                        idx = widget.findText(text)
                    if idx >= 0:
                        widget.setCurrentIndex(idx)
                    else:
                        widget.setCurrentText(text)
                line_edit = widget.lineEdit()
                if line_edit is not None:
                    line_edit.setCursorPosition(0)
        elif isinstance(widget, QLineEdit):
            if isinstance(value, bool):
                text = "1" if value else "0"
            elif isinstance(value, float):
                text = f"{value:g}"
            else:
                text = str(value)
            widget.setText(text)

    def apply_config(self, config: Optional[dict]) -> None:
        normalized = normalize_loaded_config(config)
        self._suspend_autosave = True
        try:
            for key, checkbox in self.checks.items():
                checkbox.setChecked(bool(normalized.get(key, DEFAULT_CONFIG.get(key, False))))
            for key, widget in self.entries.items():
                if key in normalized:
                    self._set_widget_value(widget, key, normalized[key])
            self._update_all_states()
        finally:
            self._suspend_autosave = False

    def collect_config(self) -> dict:
        config: dict = {}
        for key, widget in self.entries.items():
            if isinstance(widget, QComboBox):
                if not widget.isEditable() and widget.currentData() is not None:
                    value = str(widget.currentData()).strip()
                else:
                    value = widget.currentText().strip()
            elif isinstance(widget, QLineEdit):
                value = widget.text().strip()
            else:  # pragma: no cover - defensive
                value = str(widget.property("value") or "")
            if isinstance(widget, QComboBox) and widget.isEditable() and value in (SEPARATOR_TEXT, tr(SEPARATOR_TEXT)):
                value = str(widget.property("lastValidFont") or "").strip()
            if value == "" and key in DEFAULT_CONFIG:
                config[key] = DEFAULT_CONFIG[key]
            elif key.endswith("_size"):
                size_pts = self._size_label_to_pts(value) if isinstance(widget, QComboBox) else None
                if size_pts is not None:
                    config[key] = size_pts
                else:
                    try:
                        config[key] = float(value)
                    except (TypeError, ValueError):
                        self._log(tr("警告: 无效的字号值 '{}' for '{}'. 使用默认值 16pt。").format(value, key))
                        config[key] = 16.0
            else:
                try:
                    config[key] = float(value) if "." in value else int(value)
                except (TypeError, ValueError):
                    config[key] = value
        for key, checkbox in self.checks.items():
            config[key] = checkbox.isChecked()
        # keep stable schema ordering
        return {key: config[key] for key in DEFAULT_CONFIG if key in config}

    # ------------------------------------------------------------------ config actions
    def reset_defaults(self) -> None:
        self.apply_config(DEFAULT_CONFIG)
        self._schedule_autosave()
        self._log(tr("已恢复内置默认配置。"))

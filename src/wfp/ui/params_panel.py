"""Right-hand parameter panel (all formatting options + config actions)."""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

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
from .theme import normalize_theme_id, render_svg_pixmap, tokens_for
from .widgets import (
    CardFrame,
    CollapsibleSection,
    ElidedLabel,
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
        self._grid_row = 0
        self.sections: List[CollapsibleSection] = []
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
        title = QLabel("配置模板", bar)
        title.setObjectName("TemplateTitle")
        top.addWidget(title)
        hint = QLabel("选择模板一键套用，或把当前参数保存为模板", bar)
        hint.setObjectName("TemplateHint")
        top.addWidget(hint)
        top.addStretch(1)
        layout.addLayout(top)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.template_combo = WheelSafeComboBox(bar)
        self.template_combo.setObjectName("TemplateCombo")
        self.template_combo.setMinimumHeight(34)
        self.template_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.template_combo.setMaxVisibleItems(16)
        self.template_combo.setToolTip("选择模板后立即套用到下方全部参数")
        self.template_combo.currentIndexChanged.connect(self._on_template_selected)
        row.addWidget(self.template_combo, 1)

        self.save_template_btn = QPushButton("新建模板", bar)
        self.save_template_btn.setObjectName("TemplateSaveButton")
        self.save_template_btn.setMinimumHeight(34)
        self.save_template_btn.setMinimumWidth(104)
        self.save_template_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_template_btn.setToolTip("未选择模板时把当前参数保存为新模板；选择模板后点击可更新该模板")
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
        self.template_combo.addItem("选择配置模板…", None)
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
            self.save_template_btn.setText("保存模板")
            self.save_template_btn.setToolTip(f"把当前参数保存到模板“{current}”，覆盖其原配置")
        else:
            self.save_template_btn.setText("新建模板")
            self.save_template_btn.setToolTip("把当前参数保存为一个新模板")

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
        self._log(f"已套用配置模板：“{entry['name']}”")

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
        self._log(f"已套用配置模板：“{name}”")
        return True

    def _on_save_template_clicked(self) -> None:
        current = self._current_template_name()
        if current and template_store.template_exists(current):
            try:
                path = template_store.save_template(current, self.collect_config())
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, "保存失败", f"更新模板失败：{exc}")
                return
            self._log(f"已更新配置模板：“{current}”（{path}）")
            QMessageBox.information(self, "保存成功", f"已更新配置模板：“{current}”")
            return
        default_name = template_store.unique_template_name("我的模板")
        text, ok = QInputDialog.getText(self, "新建模板", "模板名称：", text=default_name)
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
            path = template_store.save_template(name, self.collect_config())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存失败", f"保存模板失败：{exc}")
            return
        self.refresh_templates(select_name=name)
        self._log(f"已保存配置模板：“{name}”（{path}）")
        QMessageBox.information(self, "保存成功", f"已保存配置模板：“{name}”\n{path}")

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
        title = QLabel("参数设置", self.card)
        title.setObjectName("CardTitle")
        header.addWidget(title)
        subtitle = QLabel("按公文排版习惯自动识别并格式化", self.card)
        subtitle.setObjectName("CardSubtitle")
        header.addWidget(subtitle)
        header.addStretch(1)
        self.toggle_sections_btn = QPushButton(self.card)
        self.toggle_sections_btn.setObjectName("IconButton")
        self.toggle_sections_btn.setFixedSize(32, 32)
        self.toggle_sections_btn.setIconSize(QSize(20, 20))
        self.toggle_sections_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_sections_btn.setAccessibleName("全部折叠或展开参数分区")
        self.toggle_sections_btn.clicked.connect(self._toggle_all_sections)
        header.addWidget(self.toggle_sections_btn)
        self.card.body.addLayout(header)

        self._build_sections()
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
            self.config_status_label.setFullText(f"自动保存失败：{exc}")
            self._log(f"自动保存配置失败：{exc}")
            return
        self.config_status_label.setFullText(f"参数已自动保存至：{path}")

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

    def _add_label(self, text: str, row: int, col: int) -> QLabel:
        label = QLabel(text, self.card)
        label.setObjectName("FieldLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(label, row, col)
        return label

    def _add_entry(self, label: str, key: str, row: int, col: int) -> QLineEdit:
        self._add_label(label, row, col)
        edit = QLineEdit(self.card)
        edit.setMinimumWidth(72)
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.grid.addWidget(edit, row, col + 1)
        self.entries[key] = edit
        return edit

    def _add_font_combo(self, label: str, key: str, role: str, row: int, col: int) -> QComboBox:
        self._add_label(label, row, col)
        combo = WheelSafeComboBox(self.card)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.setMaxVisibleItems(18)
        combo.addItems(self._font_options(role))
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
        self.grid.addWidget(combo, row, col + 1)
        self.entries[key] = combo
        return combo

    def _add_size_combo(self, label: str, key: str, row: int, col: int) -> QComboBox:
        self._add_label(label, row, col)
        combo = WheelSafeComboBox(self.card)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.addItems(list(FONT_SIZE_MAP.keys()))
        combo.setMinimumWidth(96)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        completer = combo.completer()
        if completer is not None:
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.grid.addWidget(combo, row, col + 1)
        self.entries[key] = combo
        return combo

    def _add_combo(self, label: str, key: str, options: List[str], row: int, col: int) -> QComboBox:
        self._add_label(label, row, col)
        combo = WheelSafeComboBox(self.card)
        combo.addItems(list(options))
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.grid.addWidget(combo, row, col + 1)
        self.entries[key] = combo
        return combo

    def _add_check(self, grid_row: int, col: int, span: int, text: str, key: str) -> QCheckBox:
        cb = QCheckBox(text, self.card)
        self.grid.addWidget(cb, grid_row, col, 1, span)
        self.checks[key] = cb
        return cb

    def _add_section(self, title: str, help_text: Optional[str]) -> None:
        section = CollapsibleSection(title, help_text or "", self._on_help, self.card)
        self.sections.append(section)
        self.card.body.addWidget(section)
        # 手动折叠/展开单个分区后同步「全部折叠/展开」按钮图标
        section.header.clicked.connect(self._sync_toggle_sections_button)
        self.grid = section.grid
        self._grid_row = 0

    def _on_font_text_changed(self, combo: QComboBox, text: str) -> None:
        if text == SEPARATOR_TEXT:
            last_valid = combo.property("lastValidFont") or ""
            combo.blockSignals(True)
            combo.setEditText(last_valid)
            combo.blockSignals(False)
        elif text.strip():
            combo.setProperty("lastValidFont", text.strip())

    # ------------------------------------------------------------------ sections
    def _build_sections(self) -> None:
        # ---------------- 页面设置 ----------------
        self._add_section("页面设置", None)
        r = self._grid_row
        self._add_entry("上边距(cm)", "margin_top", r, 0)
        self._add_entry("下边距(cm)", "margin_bottom", r, 2)
        self._add_entry("页脚距(cm)", "footer_distance", r, 4)
        r += 1
        self._add_entry("左边距(cm)", "margin_left", r, 0)
        self._add_entry("右边距(cm)", "margin_right", r, 2)
        self._add_check(r, 4, 2, "强制设置为A4纸张", "force_a4")
        r += 1
        self._add_combo("页码对齐", "page_number_align", ["奇偶分页", "居中"], r, 0)
        self._add_font_combo("页码字体", "page_number_font", "page_number", r, 2)
        self._add_size_combo("页码字号", "page_number_size", r, 4)
        self._grid_row = r + 1

        # ---------------- 标题样式 ----------------
        self._add_section("标题样式", TITLE_HELP)
        r = self._grid_row
        self._add_font_combo("题目字体", "title_font", "title", r, 0)
        self._add_size_combo("题目字号", "title_size", r, 2)
        self._add_entry("题目行距(磅)", "title_line_spacing", r, 4)
        r += 1
        self._add_font_combo("副标题字体", "subtitle_font", "subtitle", r, 0)
        self._add_size_combo("副标题字号", "subtitle_size", r, 2)
        self._add_entry("副标题行距(磅)", "subtitle_line_spacing", r, 4)
        self._grid_row = r + 1

        # ---------------- 正文与层级 ----------------
        self._add_section("正文与层级", HEADINGS_HELP)
        r = self._grid_row
        self._add_font_combo("一级标题字体", "h1_font", "h1", r, 0)
        self._add_size_combo("一级标题字号", "h1_size", r, 2)
        r += 1
        self._add_font_combo("二级标题字体", "h2_font", "h2", r, 0)
        self._add_size_combo("二级标题字号", "h2_size", r, 2)
        r += 1
        self._add_font_combo("正文/三四级字体", "body_font", "body", r, 0)
        self._add_size_combo("正文/三四级字号", "body_size", r, 2)
        self._add_entry("正文行距(磅)", "line_spacing", r, 4)
        r += 1
        self._add_entry("段落左缩进(cm)", "left_indent_cm", r, 0)
        self._add_entry("段落右缩进(cm)", "right_indent_cm", r, 2)
        self._grid_row = r + 1

        # ---------------- 表格内容 ----------------
        self._add_section("表格内容（实验功能）", TABLE_HELP)
        r = self._grid_row
        enable_table = self._add_check(r, 0, 2, "启用表格自动调整（总开关）", "enable_table_formatting")
        auto_col = self._add_check(r, 2, 2, "自动调整列宽", "table_auto_col_width")
        unified = self._add_check(r, 4, 2, "统一表格边框", "table_unified_borders")
        enable_table.toggled.connect(self._update_table_state)
        r += 1
        header_font = self._add_font_combo("表头字体", "table_header_font", "table", r, 0)
        table_font = self._add_font_combo("表格字体", "table_font", "table", r, 2)
        table_size = self._add_size_combo("表格字号", "table_size", r, 4)
        r += 1
        line_spacing = self._add_entry("表格行距(磅)", "table_line_spacing", r, 0)
        row_height = self._add_entry("表格行高(cm)", "table_row_height_cm", r, 2)
        width_pct = self._add_entry("表格宽度(%)", "table_width_percent", r, 4)
        r += 1
        border_size = self._add_entry("边框粗细(pt)", "table_border_size_pt", r, 0)
        header_bold = self._add_check(r, 2, 2, "表头行加粗", "table_header_bold")
        smart_align = self._add_check(r, 4, 2, "智能调整单元格对齐", "table_smart_align")
        r += 1
        self.table_dependent_widgets = [
            auto_col,
            unified,
            header_font,
            table_font,
            table_size,
            line_spacing,
            row_height,
            width_pct,
            border_size,
            header_bold,
            smart_align,
        ]
        self._grid_row = r

        # ---------------- 其他元素 ----------------
        self._add_section("其他元素", OTHER_HELP)
        r = self._grid_row
        self._add_font_combo("表格标题字体", "table_caption_font", "table_caption", r, 0)
        self._add_size_combo("表格标题字号", "table_caption_size", r, 2)
        r += 1
        self._add_font_combo("图形标题字体", "figure_caption_font", "figure_caption", r, 0)
        self._add_size_combo("图形标题字号", "figure_caption_size", r, 2)
        r += 1
        enable_att = self._add_check(r, 0, 2, "启用附件格式化", "enable_attachment_formatting")
        enable_att.toggled.connect(self._update_attachment_state)
        att_font = self._add_font_combo("附件标识字体", "attachment_font", "attachment", r, 2)
        att_size = self._add_size_combo("附件标识字号", "attachment_size", r, 4)
        self.attachment_dependent_widgets = [att_font, att_size]
        self._grid_row = r + 1

        # ---------------- 通用开关 ----------------
        self._add_section("通用开关", None)
        r = self._grid_row
        self._add_check(r, 0, 6, "自动设置大纲级别 (用于生成导航目录)", "set_outline")
        r += 1
        use_english = self._add_check(r, 0, 2, "自定义数字和字母字体", "use_custom_english_font")
        use_english.toggled.connect(self._update_english_font_state)
        english_combo = self._add_font_combo("数字和字母字体", "english_font", "english", r, 2)
        self.english_dependent_widgets = [english_combo]
        r += 1
        self._add_label("TXT/MD空行处理", r, 0)
        blank_mode = WheelSafeComboBox(self.card)
        blank_mode.addItems(BLANK_LINE_MODE_OPTIONS)
        blank_mode.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.grid.addWidget(blank_mode, r, 1, 1, 5)
        self.entries["blank_line_mode"] = blank_mode
        r += 1
        self._add_check(r, 0, 6, "启用符号标准化（实验功能，保守修复中英文标点混用）", "normalize_punctuation")
        self._grid_row = r + 1

    def _build_config_buttons(self, target_layout: Optional[QVBoxLayout] = None) -> None:
        parent = target_layout.parentWidget() if target_layout is not None else self.card
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(10)
        self.config_status_label = ElidedLabel("", parent)
        self.config_status_label.setObjectName("ConfigPathHint")
        self.config_status_label.setFullText(
            f"参数修改自动保存至：{config_store.user_config_path()}"
        )
        row.addWidget(self.config_status_label, 1)
        self.reset_defaults_btn = QPushButton("恢复内置默认", parent)
        self.reset_defaults_btn.setMinimumHeight(34)
        self.reset_defaults_btn.setMinimumWidth(112)
        self.reset_defaults_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_defaults_btn.setToolTip("将所有参数恢复为内置默认值")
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
        self._log("已展开所有参数分区。" if expand else "已折叠所有参数分区。")

    def _sync_toggle_sections_button(self) -> None:
        button = getattr(self, "toggle_sections_btn", None)
        if button is None or not self.sections:
            return
        all_expanded = all(section.expanded for section in self.sections)
        icon_name = "collapse_all.svg" if all_expanded else "expand_all.svg"
        tooltip = "全部折叠" if all_expanded else "全部展开"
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
                return label
        return f"{numeric:g}"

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
                value = widget.currentText().strip()
            elif isinstance(widget, QLineEdit):
                value = widget.text().strip()
            else:  # pragma: no cover - defensive
                value = str(widget.property("value") or "")
            if isinstance(widget, QComboBox) and widget.isEditable() and value == SEPARATOR_TEXT:
                value = str(widget.property("lastValidFont") or "").strip()
            if value == "" and key in DEFAULT_CONFIG:
                config[key] = DEFAULT_CONFIG[key]
            elif key.endswith("_size"):
                if isinstance(widget, QComboBox) and value in FONT_SIZE_MAP:
                    config[key] = FONT_SIZE_MAP[value]
                else:
                    try:
                        config[key] = float(value)
                    except (TypeError, ValueError):
                        self._log(f"警告: 无效的字号值 '{value}' for '{key}'. 使用默认值 16pt。")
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
        self._log("已恢复内置默认配置。")

"""Qt stylesheet, palettes and asset helpers (light + dark themes)."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QByteArray, QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QDialog, QWidget

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

from ..i18n import tr
from .theme_presets import (
    ALIASES as THEME_ALIASES,
    DEFAULT_DARK_ID,
    DEFAULT_LIGHT_ID,
    SPEC_BY_ID as THEME_SPEC_BY_ID,
    THEME_SPECS,
    THEMES,
)

# 兼容别名：默认浅色主题（素雪）与默认深色主题（墨夜）的 tokens
LIGHT_TOKENS: Dict[str, str] = THEMES[DEFAULT_LIGHT_ID]
DARK_TOKENS: Dict[str, str] = THEMES[DEFAULT_DARK_ID]

_QSS_TEMPLATE = """
QWidget {
    color: @text;
}

QMainWindow {
    background: transparent;
}
/* 主窗口根容器为透明背景的无边框圆角窗口，背景由 WindowRoot 自绘（见 widgets.py） */
QWidget#AppRoot {
    background: transparent;
    border: none;
}

/* ---------------- top bar ---------------- */
QFrame#TopBar {
    background: @surface;
    border-bottom: 1px solid @border;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
}
QPushButton#LinkButton {
    background: transparent;
    border: none;
    color: @link_color;
    font-size: 12px;
    font-weight: 600;
    padding: 5px 10px;
    border-radius: 6px;
}
QPushButton#LinkButton:hover {
    background: @link_hover_bg;
    color: @link_hover_text;
}
QPushButton#LinkButton:pressed {
    background: @link_pressed_bg;
}
QPushButton#LinkButton:disabled {
    color: @text_faint;
    background: transparent;
}
/* 文件表格操作列（处理 / 详情 / 移除）：按钮更紧凑，三枚可并排放下 */
QTableWidget#FileTable QPushButton#LinkButton {
    padding: 3px 5px;
    font-size: 12px;
}
QPushButton#IconButton {
    background: transparent;
    border: none;
    border-radius: 8px;
    padding: 0px;
}
QPushButton#IconButton:hover {
    background: @link_hover_bg;
}
QPushButton#IconButton:pressed {
    background: @link_pressed_bg;
}

/* ---------------- main nav sidebar ---------------- */
/* 参考「左灰侧栏 + 右白内容卡」格局：侧栏直接置于窗口底色之上，无边框无圆角 */
QFrame#NavSidebar {
    background: transparent;
    border: none;
    border-radius: 0px;
}
QFrame#PageSurface {
    background: @surface;
    border: 1px solid @border;
    border-radius: 12px;
}
/* 页面内的卡片融入整页白色大卡，避免「卡中卡」 */
QFrame#PageSurface QFrame#Card {
    background: transparent;
    border: none;
}
QFrame#PageSurface QFrame#ConfigFooterBar {
    background: transparent;
    border: none;
    border-top: 1px solid @border_soft;
    border-radius: 0px;
}
QLabel#ThemeGroupTitle {
    color: @text_strong;
    font-size: 13px;
    font-weight: 600;
    padding: 8px 2px 2px 2px;
    background: transparent;
}
QPushButton#NavItem {
    background: transparent;
    border: none;
    border-radius: 9px;
    color: @text_body;
    font-size: 13px;
    font-weight: 500;
    text-align: left;
    padding: 0px 10px;
}
QPushButton#NavItem[collapsed="true"] {
    padding: 0px;
    text-align: center;
}
QPushButton#NavItem:hover {
    background: @nav_hover_bg;
}
QPushButton#NavItem:checked {
    background: @nav_selected_bg;
    color: @text_strong;
    font-weight: 600;
}
QStackedWidget#PageStack {
    background: transparent;
}

/* ---------------- cards ---------------- */
QFrame#Card {
    background: @surface;
    border: 1px solid @border;
    border-radius: 12px;
}
QLabel#CardHeading {
    font-size: 13px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#CardHint {
    color: @text_faint;
    font-size: 11px;
}
QLabel#CountChip {
    background: @surface_muted;
    color: @text_label;
    border-radius: 11px;
    padding: 0px 10px;
    font-size: 11px;
    font-weight: 600;
}
QFrame#HLine {
    background: @border_soft;
    border: none;
    min-height: 1px;
    max-height: 1px;
}

/* ---------------- tab switch ---------------- */
QFrame#TabSwitch {
    background: @tab_track;
    border: none;
    border-radius: 10px;
}
QPushButton#TabButton {
    background: transparent;
    border: none;
    border-radius: 8px;
    color: @tab_text;
    font-size: 13px;
    font-weight: 600;
    padding: 7px 12px;
}
QPushButton#TabButton:hover {
    color: @tab_hover_text;
    background: @tab_hover_bg;
}
QPushButton#TabButton:checked {
    background: @tab_active_bg;
    color: @tab_active_text;
}
/* 设置 → 常规 → 语言：分段选择器（English / 简体中文 / 繁體中文） */
QWidget#LanguageSegmented {
    background: @tab_track;
    border-radius: 10px;
}
QPushButton#LanguageSegment {
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 4px 14px;
    color: @tab_text;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#LanguageSegment:hover {
    background: transparent;
    color: @tab_hover_text;
}
QPushButton#LanguageSegment:pressed {
    background: transparent;
}
QPushButton#LanguageSegment:checked {
    background: @tab_active_bg;
    color: @tab_active_text;
}

/* ---------------- buttons ---------------- */
QPushButton {
    background: @surface;
    border: 1px solid @border_button;
    border-radius: 8px;
    padding: 6px 12px;
    color: @text_button;
    font-weight: 600;
    outline: none;
}
QPushButton:hover {
    background: @primary_soft3_bg;
    border-color: @primary_soft_border;
    color: @link_hover_text;
}
QPushButton:pressed {
    background: @primary_soft4_bg;
}
QPushButton:disabled {
    color: @text_faint;
    background: @surface_alt;
    border-color: @border_button_disabled;
}
QPushButton#AccentButton {
    background: @primary_soft_bg;
    border: 1px solid @primary_soft_border;
    color: @primary;
    padding: 6px 26px 6px 12px;
}
QPushButton#AccentButton::menu-indicator {
    image: none;
    width: 0px;
    height: 0px;
}
QPushButton#AccentButton:hover {
    background: @primary_soft2_bg;
    border-color: @primary_soft_border;
    color: @primary_hover;
}
QPushButton#AccentButton:pressed {
    background: @primary_soft4_bg;
}
QPushButton#AccentButton:disabled {
    color: @text_faint;
    background: @surface_alt;
    border-color: @border_button_disabled;
}
QPushButton#TitleMenuButton {
    background: transparent;
    border: none;
    border-radius: 7px;
    color: @text_body;
    font-size: 12.5px;
    padding: 0px 26px 0px 12px;
}
QPushButton#TitleMenuButton::menu-indicator {
    image: none;
    width: 0px;
    height: 0px;
}
QPushButton#TitleMenuButton:hover {
    background: @link_hover_bg;
    color: @text_strong;
}
QPushButton#TitleMenuButton:pressed {
    background: @link_pressed_bg;
}
QPushButton#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 @grad_from, stop:1 @grad_to);
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    font-size: 15px;
    font-weight: 700;
    padding: 11px 16px;
}
QPushButton#PrimaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 @grad_hover_from, stop:1 @grad_hover_to);
}
QPushButton#PrimaryButton:pressed {
    background: @grad_pressed;
}
QPushButton#PrimaryButton:disabled {
    background: @grad_disabled;
    color: @grad_disabled_text;
}
QPushButton#HelpBadge {
    background: @badge_bg;
    color: @primary;
    border: none;
    border-radius: 9px;
    min-width: 18px;
    max-width: 18px;
    min-height: 18px;
    max-height: 18px;
    padding: 0px;
    font-size: 11px;
    font-weight: 700;
}
QPushButton#HelpBadge:hover {
    background: @primary;
    color: @badge_hover_text;
}

/* ---------------- inputs ---------------- */
QLineEdit, QComboBox {
    background-color: @surface_alt;
    border: 1px solid @border_input;
    border-radius: 7px;
    padding: 5px 7px;
    min-height: 18px;
    color: @text_strong;
    font-size: 12px;
    selection-background-color: @selection_bg;
    selection-color: @selection_text;
    outline: none;
}
QLineEdit:hover, QComboBox:hover {
    border-color: @border_input_hover;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid @primary;
    background: @input_focus_bg;
}
QLineEdit:disabled, QComboBox:disabled {
    background: @disabled_bg;
    color: @text_disabled;
    border-color: @disabled_border;
}
QComboBox {
    combobox-popup: 0;
    padding-right: 0px;
}
QComboBox QLineEdit {
    padding-right: 0px;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 20px;
    border: none;
    background: transparent;
}
/* 下拉箭头由 WheelSafeComboBox 用 arrow_down.svg 自绘（颜色随主题），这里不再绘制 QSS 图片 */
QComboBox::down-arrow {
    image: none;
    width: 12px;
    height: 12px;
}
QComboBox QLineEdit {
    background: transparent;
    border: none;
    padding: 0px;
    margin: 0px;
    min-height: 18px;
}
QComboBox QAbstractItemView {
    background: @surface;
    color: @text;
    border: 1px solid @border_input;
    border-radius: 6px;
    padding: 4px;
    outline: 0;
    selection-background-color: @combo_sel_bg;
    selection-color: @combo_sel_text;
}
QComboBox QAbstractItemView::item {
    padding: 6px 10px;
    border-radius: 5px;
    min-height: 22px;
    color: @text;
}
QComboBox QAbstractItemView::item:hover {
    background: @primary_soft_hover;
    color: @text_strong;
}
QComboBox QAbstractItemView::item:selected {
    background: @combo_sel_bg;
    color: @combo_sel_text;
}

QPlainTextEdit {
    background-color: @surface_alt;
    border: 1px solid @border_input;
    border-radius: 9px;
    padding: 8px;
    color: @text_strong;
    selection-background-color: @selection_bg;
    selection-color: @selection_text;
}
QPlainTextEdit:focus {
    border: 1px solid @primary;
    background: @input_focus_bg;
}
/* 日志框跟随当前主题：浅色主题为浅底深字，深色主题为深底浅字
   LogView 为主界面「操作日志」，AppLogView 为设置「软件日志」 */
QPlainTextEdit#LogView, QPlainTextEdit#AppLogView, QPlainTextEdit#DetailView {
    background-color: palette(base);
    color: palette(text);
    border: 1px solid palette(mid);
    border-radius: 10px;
    padding: 9px 10px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: 12px;
    selection-background-color: palette(highlight);
    selection-color: palette(highlighted-text);
}
QPlainTextEdit#HelpView {
    background: @surface_alt;
    border: 1px solid @border;
    border-radius: 10px;
    padding: 12px;
    font-size: 13px;
    line-height: 150%;
}

QListWidget {
    background: @surface_alt;
    border: 1px solid @border_list;
    border-radius: 9px;
    padding: 4px;
    outline: 0;
    color: @text;
}
QListWidget::item {
    padding: 6px 8px;
    border-radius: 6px;
    color: @text_body;
}
QListWidget::item:hover {
    background: @link_hover_bg;
}
QListWidget::item:selected {
    background: @primary_soft2_bg;
    color: @link_hover_text;
}
/* 文档处理列表（表格）：文档 / 状态 / 输出·说明 / 操作（查看详情） */
QTableWidget#FileTable {
    background: @surface_alt;
    border: 1px solid @border_list;
    border-radius: 9px;
    gridline-color: transparent;
    outline: 0;
    font-size: 12.5px;
    color: @text_body;
}
QTableWidget#FileTable::item {
    padding: 0px 6px;
    border: none;
    color: @text_body;
}
QTableWidget#FileTable::item:hover {
    background: @link_hover_bg;
}
QTableWidget#FileTable::item:selected {
    background: @primary_soft2_bg;
    color: @text_strong;
}
QTableWidget#FileTable QHeaderView {
    background: transparent;
    border: none;
}
QTableWidget#FileTable QHeaderView::section {
    background: transparent;
    border: none;
    border-bottom: 1px solid @border_soft;
    color: @text_faint;
    font-size: 11px;
    font-weight: 600;
    padding: 4px 6px;
}
QTableWidget#FileTable QTableCornerButton::section {
    background: transparent;
    border: none;
}

/* ---------------- checkbox ---------------- */
QCheckBox {
    spacing: 7px;
    color: @text_body;
    font-size: 12.5px;
    padding: 2px 0px;
    outline: none;
}
QCheckBox:disabled {
    color: @text_disabled;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid @checkbox_border;
    background: @checkbox_bg;
}
QCheckBox::indicator:hover {
    border-color: @primary;
}
QCheckBox::indicator:checked {
    background: @checkbox_checked;
    border-color: @checkbox_checked;
    image: url("@check");
}
QCheckBox::indicator:checked:disabled {
    background: @checkbox_checked_disabled;
    border-color: @checkbox_checked_disabled;
}
QCheckBox::indicator:disabled {
    background: @disabled_bg;
    border-color: @checkbox_disabled_border;
}

/* ---------------- progress ---------------- */
QProgressBar {
    background: @progress_track;
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    border-radius: 4px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 @progress_grad_from, stop:1 @progress_grad_to);
}
QLabel#ProgressLabel {
    color: @text_muted;
    font-size: 12px;
}

/* ---------------- parameters panel ---------------- */
QLabel#CardTitle {
    font-size: 15px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#CardSubtitle {
    color: @text_faint;
    font-size: 11.5px;
}
QWidget#SectionHeader {
    background: transparent;
    border-radius: 6px;
}
QWidget#SectionHeader:hover {
    background: @primary_soft_hover;
}
QLabel#SectionCaret {
    color: @text_muted;
    font-size: 11px;
    font-weight: 700;
}
QFrame#SectionBar {
    background: @section_bar;
    border-radius: 2px;
    min-width: 4px;
    max-width: 4px;
    min-height: 15px;
    max-height: 15px;
}
QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 700;
    color: @section_title;
}
QLabel#FieldLabel {
    color: @text_label;
    font-size: 11.5px;
}
QLabel#ConfigPathHint {
    color: @text_faint;
    font-size: 11px;
}
QFrame#ConfigFooterBar {
    background: @surface;
    border: 1px solid @border;
    border-radius: 12px;
}

/* ---------------- config templates ---------------- */
QFrame#TemplateBar {
    background: @template_bar_bg;
    border: 1px solid @template_bar_border;
    border-radius: 12px;
}
QLabel#TemplateTitle {
    font-size: 13px;
    font-weight: 700;
    color: @section_title;
}
QLabel#TemplateHint {
    font-size: 11px;
    color: @text_faint;
}
QComboBox#TemplateCombo {
    background-color: @template_combo_bg;
    border: 1px solid @template_combo_border;
    border-radius: 8px;
    padding: 6px 10px;
    color: @text_strong;
    font-size: 12.5px;
    font-weight: 600;
}
QComboBox#TemplateCombo:hover {
    border-color: @primary_soft_border;
}
QComboBox#TemplateCombo:focus {
    border: 1px solid @primary;
}
QPushButton#TemplateSaveButton {
    background: @primary;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton#TemplateSaveButton:hover {
    background: @primary_hover;
}
QPushButton#TemplateSaveButton:pressed {
    background: @primary_pressed;
}

/* ---------------- output directory bar ---------------- */
QFrame#OutputBar {
    background: palette(alternate-base);
    border: 1px solid palette(mid);
    border-radius: 9px;
}
QLabel#OutputDirTitle {
    color: palette(bright-text);
    font-size: 11.5px;
    font-weight: 600;
}
QLabel#OutputDirPath {
    color: palette(text);
    font-size: 12px;
}
QPushButton#OutputDirButton {
    padding: 3px 10px;
    min-height: 24px;
    font-size: 12px;
    border-radius: 7px;
}

/* ---------------- settings dialog ---------------- */
QLabel#DialogTitle {
    font-size: 18px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#DialogSubtitle {
    font-size: 12px;
    color: @text_muted;
}
/* ---------------- file detail dialog ---------------- */
QDialog#FileDetailDialog {
    background: @surface;
}
QFrame#DetailCard {
    background: @surface_alt;
    border: 1px solid @border;
    border-radius: 12px;
}
QLabel#DetailTitle {
    font-size: 17px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#DetailSubtitle {
    font-size: 12px;
    color: @text_muted;
}
QLabel#DetailKey {
    color: @text_muted;
    font-size: 12px;
}
QLabel#DetailPath, QLabel#DetailNote {
    color: @text;
    font-size: 12.5px;
}
QLabel#DetailSectionTitle {
    color: @text_label;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#GhostButton {
    background: transparent;
    border: 1px solid @border_soft;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
    color: @text_muted;
}
QPushButton#GhostButton:hover {
    background: @primary_soft3_bg;
    border-color: @primary_soft_border;
    color: @primary;
}
QPushButton#GhostButton:pressed {
    background: @primary_soft4_bg;
}
QPushButton#DetailPrimary {
    background: @primary_soft_bg;
    border: 1px solid @primary_soft_border;
    color: @primary;
    padding: 6px 16px;
}
QPushButton#DetailPrimary:hover {
    background: @primary_soft2_bg;
    border-color: @primary_soft_border;
    color: @primary_hover;
}
QPushButton#DetailPrimary:pressed {
    background: @primary_soft4_bg;
}
QPushButton#DetailPrimary:disabled {
    color: @text_faint;
    background: @surface_alt;
    border-color: @border_button_disabled;
}

/* ---------------- docx preview dialog ---------------- */
QDialog#DocxPreviewDialog {
    background: @surface;
}
QLabel#PreviewTitle {
    font-size: 15px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#PreviewStatus {
    font-size: 12px;
    color: @text_muted;
}
QLabel#PreviewZoom {
    font-size: 12px;
    color: @text_body;
}
QLabel#PreviewHint, QLabel#PreviewFallback {
    font-size: 12px;
    color: @text_muted;
}
QFrame#PreviewFrame {
    background: @app_bg;
    border: 1px solid @border;
    border-radius: 10px;
}


/* ---------------- settings dialog (sidebar + cards) ---------------- */
QDialog#SettingsDialog {
    background: @app_bg;
}
QWidget#SettingsSidebar {
    background: @surface;
    border-right: 1px solid @border;
}
QLineEdit#SettingsSearch {
    background: @surface_muted;
    border: 1px solid @border;
    border-radius: 10px;
    padding: 6px 10px 6px 4px;
    color: @text;
    font-size: 12.5px;
}
QLineEdit#SettingsSearch:focus {
    border: 1px solid @primary;
    background: @surface;
}
QListWidget#SettingsNav {
    background: transparent;
    border: none;
    padding: 0px;
    outline: 0;
}
QListWidget#SettingsNav::item {
    padding: 0px 10px;
    border-radius: 9px;
    color: @text_body;
    font-size: 13px;
}
QListWidget#SettingsNav::item:hover {
    background: @nav_hover_bg;
}
QListWidget#SettingsNav::item:selected {
    background: @nav_selected_bg;
    color: @text_strong;
    font-weight: 600;
}
QStackedWidget#SettingsStack, QWidget#SettingsPage, QWidget#SettingsPageContent {
    background: transparent;
}
QLabel#SettingsSectionTitle {
    color: @text_muted;
    font-size: 12px;
    font-weight: 600;
    padding: 8px 2px 2px 2px;
    background: transparent;
}
QFrame#SettingsCard {
    background: @surface;
    border: 1px solid @border;
    border-radius: 12px;
}
QWidget#SettingRow, QLabel#SettingRowTitle, QLabel#SettingRowDesc, QLabel#SettingPathValue {
    background: transparent;
}
QLabel#SettingRowTitle {
    color: @text_strong;
    font-size: 13px;
    font-weight: 700;
}
QLabel#SettingRowDesc {
    color: @text_muted;
    font-size: 11.5px;
}
QLabel#SettingPathValue {
    color: @text;
    font-size: 12px;
}
QLabel#UpdateStatusLabel {
    color: @text_muted;
    font-size: 12px;
    background: transparent;
}
QLabel#UpdateStatusLabel[state="success"] {
    color: @primary;
    font-weight: 600;
}
QLabel#UpdateStatusLabel[state="error"] {
    color: @danger;
}
QLabel#SettingsPageTitle {
    color: @text_strong;
    font-size: 20px;
    font-weight: 700;
    padding: 4px 2px 8px 2px;
    background: transparent;
}
QLabel#SettingValueChip {
    background: @surface_muted;
    color: @text_body;
    border: 1px solid @border;
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 600;
}
QProgressBar#UpdateProgress {
    background: @progress_track;
    border: none;
    border-radius: 4px;
}
QProgressBar#UpdateProgress::chunk {
    background: @primary;
    border-radius: 4px;
}
QWidget#ReleaseRow, QWidget#ReleaseHeader, QLabel#ReleaseDate, QLabel#ReleaseNotes, QTextBrowser#ReleaseNotes {
    background: transparent;
}
QLabel#ReleaseVersionChip {
    background: @surface_muted;
    color: @text_body;
    border-radius: 6px;
    padding: 4px 9px;
    font-size: 12px;
    font-weight: 700;
}
QLabel#ReleaseNewBadge {
    background: @primary_soft_bg;
    color: @primary;
    border-radius: 6px;
    padding: 3px 7px;
    font-size: 10px;
    font-weight: 700;
}
QLabel#ReleaseDate {
    color: @text_muted;
    font-size: 12px;
}
QPushButton#ReleaseToggleButton {
    background: transparent;
    border: none;
    color: @text_muted;
    font-size: 16px;
    padding: 0px;
    border-radius: 6px;
}
QPushButton#ReleaseToggleButton:hover {
    background: @nav_hover_bg;
    color: @primary;
}
QTextBrowser#ReleaseNotes {
    color: @text_body;
    background: transparent;
    border: none;
    font-size: 12.5px;
}

/* ---------------- about page ---------------- */
QWidget#AboutHeader, QLabel#AboutLogo, QLabel#AboutTitle, QLabel#AboutSubtitle {
    background: transparent;
}
QLabel#AboutTitle {
    color: @text_strong;
    font-size: 22px;
    font-weight: 700;
}
QLabel#AboutVersionChip {
    background: @badge_user_bg;
    color: @badge_user_text;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11.5px;
    font-weight: 600;
}
QLabel#AboutSubtitle {
    color: @text_muted;
    font-size: 12.5px;
}
QFrame#AboutInfoCard {
    background: @surface_alt;
    border: 1px solid @border_soft;
    border-radius: 10px;
}
QLabel#AboutInfoCaption {
    color: @text_faint;
    font-size: 11.5px;
    background: transparent;
}
QLabel#AboutInfoValue {
    color: @text_strong;
    font-size: 14px;
    font-weight: 700;
    background: transparent;
}

/* ---------------- scrollbars ---------------- */
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px 2px 2px 0px;
}
QScrollBar::handle:vertical {
    background: @scroll_handle;
    border-radius: 4px;
    min-height: 32px;
}
QScrollBar::handle:vertical:hover {
    background: @scroll_handle_hover;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 0px 2px 2px 2px;
}
QScrollBar::handle:horizontal {
    background: @scroll_handle;
    border-radius: 4px;
    min-width: 32px;
}
QScrollBar::handle:horizontal:hover {
    background: @scroll_handle_hover;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

QScrollArea {
    background: transparent;
    border: none;
}
QWidget#ScrollContent {
    background: transparent;
}
QSplitter::handle {
    background: transparent;
    width: 10px;
}

/* ---------------- dialogs ---------------- */
QDialog, QMessageBox, QFileDialog {
    background: @surface;
}
/* ---------------- template rename dialog ---------------- */
QDialog#TemplateRenameDialog {
    background: @surface;
}
QLabel#RenamePrompt {
    font-size: 13px;
    font-weight: 600;
    color: @text_label;
}
QLabel#RenameError {
    font-size: 12px;
    color: @danger;
}
QLineEdit#RenameInput {
    font-size: 13px;
}
QMessageBox QLabel {
    color: @text;
    font-size: 13px;
}
QMessageBox QPushButton {
    min-width: 78px;
    padding: 6px 14px;
}
QMenu {
    background: @surface;
    border: 1px solid @border;
    border-radius: 8px;
    padding: 5px;
}
QMenu::item {
    padding: 7px 18px 7px 12px;
    border-radius: 6px;
    color: @text;
    font-size: 12.5px;
    background: transparent;
}
QMenu::item:selected {
    background: @primary_soft_bg;
    color: @primary;
}
QMenu::item:disabled {
    color: @text_faint;
}
QMenu::separator {
    height: 1px;
    background: @border_soft;
    margin: 4px 8px;
}
"""

# QToolTip 是独立的顶层弹窗，不继承窗口级样式表，必须在应用级单独设置。
# 颜色全部走 QPalette 角色（随主题切换），所以只需设置一次，切换主题不用重建。
_TOOLTIP_STYLESHEET = """QToolTip {
    background-color: palette(alternate-base);
    color: palette(text);
    border: 1px solid palette(mid);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
}"""

_TOKEN_RE = re.compile(r"@([a-z_][a-z0-9_]*)")

# The QSS is written once and resolves colors through palette roles, so switching
# between the 14 themes only swaps the application palette (+ a light re-polish)
# instead of re-parsing a new stylesheet for hundreds of widgets.
_QSS_TOKEN_MAP: Dict[str, str] = {
    "app_bg": "palette(window)",
    "surface": "palette(alternate-base)",
    "surface_alt": "palette(base)",
    "surface_muted": "palette(midlight)",
    "disabled_bg": "rgba(128, 128, 128, 0.08)",
    "disabled_border": "palette(midlight)",
    "border": "palette(mid)",
    "border_soft": "palette(midlight)",
    "border_list": "palette(mid)",
    "border_input": "palette(shadow)",
    "border_input_hover": "palette(dark)",
    "border_button": "palette(shadow)",
    "border_button_disabled": "palette(midlight)",
    "text": "palette(window-text)",
    "text_strong": "palette(text)",
    "text_body": "palette(window-text)",
    "text_label": "palette(bright-text)",
    "text_button": "palette(button-text)",
    "text_muted": "palette(light)",
    "text_faint": "palette(placeholder-text)",
    "text_disabled": "rgba(148, 163, 184, 0.55)",
    "link_color": "palette(bright-text)",
    "link_hover_text": "palette(link)",
    "link_hover_bg": "rgba(148, 163, 184, 0.14)",
    "link_pressed_bg": "rgba(148, 163, 184, 0.22)",
    "danger": "#DC2626",
    "primary": "palette(highlight)",
    "primary_hover": "palette(link)",
    "primary_pressed": "palette(link-visited)",
    "primary_soft_bg": "palette(button)",
    "primary_soft_hover": "rgba(148, 163, 184, 0.12)",
    "primary_soft_pressed": "rgba(148, 163, 184, 0.22)",
    "primary_soft_border": "rgba(148, 163, 184, 0.40)",
    "primary_soft2_bg": "palette(button)",
    "primary_soft3_bg": "rgba(148, 163, 184, 0.10)",
    "primary_soft4_bg": "rgba(148, 163, 184, 0.24)",
    "badge_bg": "palette(button)",
    "badge_hover_text": "#FFFFFF",
    "selection_bg": "rgba(148, 163, 184, 0.30)",
    "selection_text": "palette(text)",
    "combo_sel_bg": "palette(button)",
    "combo_sel_text": "palette(text)",
    "input_focus_bg": "palette(alternate-base)",
    "tab_track": "palette(midlight)",
    "tab_text": "palette(light)",
    "tab_hover_text": "palette(link)",
    "tab_hover_bg": "rgba(148, 163, 184, 0.16)",
    "tab_active_bg": "palette(alternate-base)",
    "tab_active_text": "palette(link)",
    "progress_track": "palette(midlight)",
    "grad_from": "palette(highlight)",
    "grad_to": "palette(link)",
    "grad_hover_from": "palette(link)",
    "grad_hover_to": "palette(highlight)",
    "grad_pressed": "palette(link-visited)",
    "grad_disabled": "rgba(148, 163, 184, 0.42)",
    "grad_disabled_text": "rgba(255, 255, 255, 0.88)",
    "progress_grad_from": "palette(highlight)",
    "progress_grad_to": "palette(link)",
    "checkbox_bg": "palette(base)",
    "checkbox_border": "palette(dark)",
    "checkbox_checked": "palette(highlight)",
    "checkbox_checked_disabled": "rgba(148, 163, 184, 0.45)",
    "checkbox_disabled_border": "palette(midlight)",
    "section_bar": "palette(highlight)",
    "section_title": "palette(link)",
    "scroll_handle": "palette(shadow)",
    "scroll_handle_hover": "palette(dark)",
    "log_bg": "#0F172A",
    "log_text": "#D7E0EE",
    "log_border": "#1E293B",
    "log_sel_bg": "#334155",
    "log_sel_text": "#F8FAFC",
    "tooltip_bg": "#0B1220",
    "tooltip_text": "#E2E8F0",
    "tooltip_border": "#334155",
    "template_bar_bg": "palette(button)",
    "template_bar_border": "rgba(148, 163, 184, 0.30)",
    "template_combo_bg": "palette(alternate-base)",
    "template_combo_border": "rgba(148, 163, 184, 0.40)",
    "badge_builtin_bg": "palette(midlight)",
    "badge_builtin_text": "palette(light)",
    "badge_user_bg": "rgba(148, 163, 184, 0.18)",
    "badge_user_text": "palette(highlight)",
    "nav_selected_bg": "palette(midlight)",
    "nav_hover_bg": "rgba(148, 163, 184, 0.14)",
    "arrow_down": (ASSETS_DIR / "arrow_down.png").as_posix(),
    "check": (ASSETS_DIR / "check.png").as_posix(),
}

_STYLESHEET_CACHE: Dict[str, str] = {}
_PALETTE_CACHE: Dict[str, QPalette] = {}

# 主题解析：theme id（如 light_snow / dark_ink）与旧的 light / dark 别名都接受。
# 新增主题只需在 theme_presets.THEME_SPECS 里追加一条配置，无需改 UI 或样式代码。


def normalize_theme_id(theme: str | None) -> str:
    raw = str(theme or "").strip().lower()
    raw = THEME_ALIASES.get(raw, raw)
    return raw if raw in THEMES else DEFAULT_LIGHT_ID


def theme_spec(theme: str | None) -> Dict[str, str]:
    return THEME_SPEC_BY_ID[normalize_theme_id(theme)]


def theme_mode(theme: str | None) -> str:
    """Return ``"light"`` or ``"dark"`` for a theme id (or legacy mode alias)."""
    return str(theme_spec(theme).get("mode", "light"))


def normalize_theme_mode(mode: str | None) -> str:
    """Legacy helper: accept a theme id or light/dark mode, return the mode."""
    raw = str(mode or "").strip().lower()
    if raw in ("light", "dark"):
        return raw
    if raw in THEME_ALIASES:
        return theme_mode(THEME_ALIASES[raw])
    if raw in THEMES:
        return theme_mode(raw)
    return "light"


def theme_display_name(theme: str | None) -> str:
    spec = theme_spec(theme)
    return tr(f'{spec.get("name", "")} {spec.get("name_en", "")}'.strip())


def tokens_for(theme: str | None = "light") -> Dict[str, str]:
    return THEMES[normalize_theme_id(theme)]


def build_stylesheet(theme: str = "light") -> str:
    """Return the shared stylesheet (colors resolve through QPalette roles)."""
    cached = _STYLESHEET_CACHE.get("common")
    if cached is not None:
        return cached

    def replace(match: re.Match) -> str:
        key = match.group(1)
        if key not in _QSS_TOKEN_MAP:
            raise KeyError(f"Unknown theme token: @{key}")
        return _QSS_TOKEN_MAP[key]

    stylesheet = _TOKEN_RE.sub(replace, _QSS_TEMPLATE)
    _STYLESHEET_CACHE["common"] = stylesheet
    return stylesheet


def build_palette(theme: str = "light") -> QPalette:
    theme_id = normalize_theme_id(theme)
    cached = _PALETTE_CACHE.get(theme_id)
    if cached is not None:
        return QPalette(cached)
    t = tokens_for(theme_id)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(t["app_bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(t["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(t["surface_alt"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(t["surface"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(t["text_strong"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(t["primary_soft_bg"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(t["text_button"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(t["text_label"]))
    palette.setColor(QPalette.ColorRole.Light, QColor(t["text_muted"]))
    palette.setColor(QPalette.ColorRole.Midlight, QColor(t["border_soft"]))
    palette.setColor(QPalette.ColorRole.Dark, QColor(t["border_input_hover"]))
    palette.setColor(QPalette.ColorRole.Mid, QColor(t["border"]))
    palette.setColor(QPalette.ColorRole.Shadow, QColor(t["border_input"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(t["primary"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Link, QColor(t["primary_hover"]))
    palette.setColor(QPalette.ColorRole.LinkVisited, QColor(t["primary_pressed"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(t["tooltip_bg"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(t["tooltip_text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(t["text_faint"]))
    _PALETTE_CACHE[theme_id] = QPalette(palette)
    return palette


def _is_popup_like(window: QWidget) -> bool:
    kind = window.windowFlags() & Qt.WindowType.WindowType_Mask
    return kind in (
        Qt.WindowType.Popup,
        Qt.WindowType.ToolTip,
        Qt.WindowType.Desktop,
        Qt.WindowType.SplashScreen,
    )


_OBJC_LIB = None


def _objc_bindings():
    global _OBJC_LIB
    if _OBJC_LIB is None:
        import ctypes
        import ctypes.util

        lib_path = ctypes.util.find_library("objc") or "/usr/lib/libobjc.A.dylib"
        lib = ctypes.cdll.LoadLibrary(lib_path)
        lib.sel_registerName.restype = ctypes.c_void_p
        lib.sel_registerName.argtypes = [ctypes.c_char_p]
        lib.objc_getClass.restype = ctypes.c_void_p
        lib.objc_getClass.argtypes = [ctypes.c_char_p]
        _OBJC_LIB = lib
    return _OBJC_LIB


def _objc_send(obj, selector: str, *args, restype=None):
    import ctypes

    lib = _objc_bindings()
    sel = lib.sel_registerName(selector.encode("ascii"))
    msg = lib.objc_msgSend
    msg.restype = ctypes.c_void_p if restype is None else restype
    # Python int 参数按 Objective-C 对象/指针传递（ctypes 会把裸 int 当成 32 位 c_int，
    # 在 64 位进程里会截断指针导致调用抛错）。
    converted = [
        ctypes.c_void_p(arg) if isinstance(arg, int) and not isinstance(arg, bool) else arg
        for arg in args
    ]
    msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [type(a) for a in converted]
    return msg(ctypes.c_void_p(int(obj)), sel, *converted)


def _ns_color(hex_color: str):
    import ctypes

    lib = _objc_bindings()
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0
    ns_color_cls = lib.objc_getClass(b"NSColor")
    color = _objc_send(
        ns_color_cls,
        "colorWithSRGBRed:green:blue:alpha:",
        ctypes.c_double(r),
        ctypes.c_double(g),
        ctypes.c_double(b),
        ctypes.c_double(1.0),
    )
    return color


def _apply_macos_titlebar(window: QWidget, bg_hex: str, mode: str = "light") -> None:
    """Make the macOS native titlebar blend with the in-app header color."""
    try:
        import ctypes

        view = int(window.winId())
        if not view:
            return
        ns_window = _objc_send(view, "window")
        if not ns_window:
            return
        lib = _objc_bindings()

        # 标题栏外观跟随主题：深色主题下原生标题文字与控件自动使用浅色样式
        try:
            appearance_name = (
                b"NSAppearanceNameDarkAqua"
                if normalize_theme_mode(mode) == "dark"
                else b"NSAppearanceNameAqua"
            )
            ns_string = _objc_send(
                lib.objc_getClass(b"NSString"),
                "stringWithUTF8String:",
                ctypes.c_char_p(appearance_name),
            )
            appearance = _objc_send(
                lib.objc_getClass(b"NSAppearance"),
                "appearanceNamed:",
                ns_string,
            )
            if appearance:
                _objc_send(ns_window, "setAppearance:", appearance)
        except Exception:
            pass

        # 透明标题栏 + 窗口背景色 = 标题栏与顶部栏同色
        _objc_send(ns_window, "setTitlebarAppearsTransparent:", ctypes.c_bool(True))
        _objc_send(ns_window, "setBackgroundColor:", _ns_color(bg_hex))
        sep_sel = lib.sel_registerName(b"setTitlebarSeparatorStyle:")
        if _objc_send(
            ns_window,
            "respondsToSelector:",
            ctypes.c_void_p(sep_sel),
            restype=ctypes.c_bool,
        ):
            # NSTitlebarSeparatorStyleNone：去掉标题栏与内容之间的分隔线
            _objc_send(ns_window, "setTitlebarSeparatorStyle:", ctypes.c_long(0), restype=ctypes.c_void_p)
        if window.property("wfpTitlebarUnified"):
            # 一体化标题栏：隐藏标题文字，内容延伸到标题栏区域，
            # 保留系统原生红黄绿按钮（原生 hover 符号、按压与菜单行为）
            _objc_send(ns_window, "setTitleVisibility:", ctypes.c_long(1))
            style = _objc_send(ns_window, "styleMask", restype=ctypes.c_ulong) or 0
            full_size_content = 1 << 15  # NSWindowStyleMaskFullSizeContentView
            if not (int(style) & full_size_content):
                _objc_send(
                    ns_window,
                    "setStyleMask:",
                    ctypes.c_ulong(int(style) | full_size_content),
                )
            _install_macos_style_guard(ns_window)
            _install_macos_transparency_guard(ns_window)
            _align_macos_traffic_lights(ns_window)
        _objc_send(ns_window, "invalidateShadow", restype=ctypes.c_void_p)
    except Exception:
        pass


# 原生红黄绿按钮在窗口坐标（左上角原点）中的目标位置：
# 水平与 WorkBuddy 顶栏一致（第一颗按钮留白 27pt，与侧边栏开关间距 52pt），
# 垂直居中到 44pt 顶栏内 32pt 按钮的垂直中心（y=21pt）。
_MACOS_TRAFFIC_LIGHT_X = 27.0
_MACOS_TRAFFIC_LIGHT_CENTER_Y = 21.0


def _align_macos_traffic_lights(
    ns_window,
    *,
    x: float = _MACOS_TRAFFIC_LIGHT_X,
    center_y: float = _MACOS_TRAFFIC_LIGHT_CENTER_Y,
) -> None:
    """把原生红黄绿按钮对齐到自绘顶栏的垂直中心与 WorkBuddy 的水平起点。

    系统默认把按钮放在标题栏左上角（y≈14）且紧贴左边（x≈7），与自绘顶栏
    的按钮不同行也不同列；AppKit 在窗口缩放、切换样式或进出全屏后会重置
    按钮位置，因此每次布局变化后都需要重新调用。全屏（无标题栏）时跳过。
    """
    if _native_platform() != "cocoa" or not ns_window:
        return
    try:
        import ctypes
        import platform

        lib = _objc_bindings()
        sel = lib.sel_registerName
        sel.restype = ctypes.c_void_p
        sel.argtypes = [ctypes.c_char_p]

        style = _objc_send(ns_window, "styleMask", restype=ctypes.c_ulong) or 0
        if int(style) & _NS_FULL_SCREEN_STYLE_MASK:
            return

        class _NSRect(ctypes.Structure):
            _fields_ = [
                ("x", ctypes.c_double),
                ("y", ctypes.c_double),
                ("w", ctypes.c_double),
                ("h", ctypes.c_double),
            ]

        class _NSPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        use_stret = platform.machine() == "x86_64" and hasattr(
            lib, "objc_msgSend_stret"
        )

        def rect0(obj, selector: bytes) -> _NSRect:
            out = _NSRect()
            if use_stret:
                fn = ctypes.CFUNCTYPE(
                    None,
                    ctypes.POINTER(_NSRect),
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                )(("objc_msgSend_stret", lib))
                fn(ctypes.byref(out), ctypes.c_void_p(int(obj)), sel(selector))
            else:
                fn = ctypes.CFUNCTYPE(
                    _NSRect, ctypes.c_void_p, ctypes.c_void_p
                )(("objc_msgSend", lib))
                out = fn(ctypes.c_void_p(int(obj)), sel(selector))
            return out

        def rect_in_window(obj) -> _NSRect:
            bounds = rect0(obj, b"bounds")
            out = _NSRect()
            if use_stret:
                fn = ctypes.CFUNCTYPE(
                    None,
                    ctypes.POINTER(_NSRect),
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    _NSRect,
                    ctypes.c_void_p,
                )(("objc_msgSend_stret", lib))
                fn(
                    ctypes.byref(out),
                    ctypes.c_void_p(int(obj)),
                    sel(b"convertRect:toView:"),
                    bounds,
                    None,
                )
            else:
                fn = ctypes.CFUNCTYPE(
                    _NSRect, ctypes.c_void_p, ctypes.c_void_p, _NSRect, ctypes.c_void_p
                )(("objc_msgSend", lib))
                out = fn(
                    ctypes.c_void_p(int(obj)), sel(b"convertRect:toView:"), bounds, None
                )
            return out

        standard_button = ctypes.CFUNCTYPE(
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long
        )(("objc_msgSend", lib))
        buttons = []
        for index in range(3):
            found = standard_button(
                ctypes.c_void_p(int(ns_window)), sel(b"standardWindowButton:"), index
            )
            if not found:
                return
            buttons.append(found)

        window_rect = rect0(ns_window, b"frame")
        if window_rect.h <= 0:
            return
        close_rect = rect_in_window(buttons[0])
        current_center_y = (
            window_rect.h - close_rect.y - close_rect.h + close_rect.h / 2.0
        )
        dx = x - close_rect.x
        dy = center_y - current_center_y
        if abs(dx) < 0.01 and abs(dy) < 0.01:
            return

        superview_fn = ctypes.CFUNCTYPE(
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
        )(("objc_msgSend", lib))
        flipped_fn = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(
            ("objc_msgSend", lib)
        )
        set_origin = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, _NSPoint)(
            ("objc_msgSend", lib)
        )
        for button in buttons:
            frame = rect0(button, b"frame")
            superview = superview_fn(
                ctypes.c_void_p(int(button)), sel(b"superview")
            )
            if not superview:
                continue
            flipped = flipped_fn(ctypes.c_void_p(int(superview)), sel(b"isFlipped"))
            # 非翻转坐标系（原点在左下）中向下移动需要减小 y
            new_y = frame.y + (dy if flipped else -dy)
            set_origin(
                ctypes.c_void_p(int(button)),
                sel(b"setFrameOrigin:"),
                _NSPoint(frame.x + dx, new_y),
            )
    except Exception:
        pass


def macos_titlebar_needs_refresh(window: QWidget) -> bool:
    """macOS：一体化标题栏的透明属性被系统重置。

    退出原生全屏后 AppKit/Qt 会把 ``titlebarAppearsTransparent`` 重置为 NO
    （styleMask 由 _install_macos_style_guard 保住了 fullSizeContentView，
    所以只看样式位发现不了）；此时系统用默认不透明标题栏盖住窗口顶部
    28pt，自绘顶栏的侧边栏开关与右侧按钮被挡住，只露出底部一条边。
    """
    if _native_platform() != "cocoa" or not window.property("wfpTitlebarUnified"):
        return False
    try:
        import ctypes

        view = int(window.winId())
        if not view:
            return False
        ns_window = _objc_send(view, "window")
        if not ns_window:
            return False
        style = _objc_send(ns_window, "styleMask", restype=ctypes.c_ulong) or 0
        if int(style) & _NS_FULL_SCREEN_STYLE_MASK:
            return False
        return not bool(
            _objc_send(ns_window, "titlebarAppearsTransparent", restype=ctypes.c_bool)
        )
    except Exception:
        return False


def refresh_macos_titlebar(window: QWidget, theme: str = "light") -> None:
    """只重设一体化标题栏的原生属性（不改样式表），恢复透明标题栏与按钮对齐。"""
    if _native_platform() != "cocoa" or not window.property("wfpTitlebarUnified"):
        return
    try:
        theme_id = normalize_theme_id(theme)
        mode = normalize_theme_mode(theme_id)
        bg_hex, _fg = _titlebar_colors(window, theme_id)
        _apply_macos_titlebar(window, bg_hex, mode)
    except Exception:
        pass


def align_macos_traffic_lights(window: QWidget) -> bool:
    """重新对齐一体化标题栏主窗口的原生红黄绿按钮；全屏或非 macOS 时跳过。"""
    if _native_platform() != "cocoa" or not window.property("wfpTitlebarUnified"):
        return False
    try:
        view = int(window.winId())
        if not view:
            return False
        ns_window = _objc_send(view, "window")
        if not ns_window:
            return False
        _align_macos_traffic_lights(ns_window)
        return True
    except Exception:
        return False


def macos_unified_titlebar_lost(window: QWidget) -> bool:
    """macOS：窗口需要一体化标题栏但 styleMask 丢失了 fullSizeContentView。

    退出全屏 / 缩放后系统或 Qt 会重置窗口 styleMask，丢掉我们加的
    fullSizeContentView 标志；发现丢失时由调用方重新套用主题恢复。
    """
    if _native_platform() != "cocoa" or not window.property("wfpTitlebarUnified"):
        return False
    try:
        import ctypes

        view = int(window.winId())
        if not view:
            return False
        ns_window = _objc_send(view, "window")
        if not ns_window:
            return False
        style = _objc_send(ns_window, "styleMask", restype=ctypes.c_ulong) or 0
        return not (int(style) & (1 << 15))
    except Exception:
        return False


def macos_window_is_fullscreen(window: QWidget) -> bool:
    """macOS：窗口是否处于原生全屏（styleMask 含 fullscreen 位）。

    ``QWidget.isFullScreen()`` 在系统原生全屏切换过程中会滞后于窗口实际
    样式；记录 / 恢复普通窗口几何时需同时参考原生样式位，避免把全屏尺寸
    误当成普通窗口尺寸保存。
    """
    if _native_platform() != "cocoa":
        return False
    try:
        import ctypes

        view = int(window.winId())
        if not view:
            return False
        ns_window = _objc_send(view, "window")
        if not ns_window:
            return False
        style = _objc_send(ns_window, "styleMask", restype=ctypes.c_ulong) or 0
        return bool(int(style) & (1 << 14))
    except Exception:
        return False


_NS_FULL_SCREEN_STYLE_MASK = 1 << 14
_NS_FULL_SIZE_CONTENT_STYLE_MASK = 1 << 15
_STYLE_GUARD = {"installed": False, "target": None, "orig": None, "callback": None}


def _install_macos_style_guard(ns_window) -> None:
    """让主窗口在非全屏状态下始终保持 fullSizeContentView 样式掩码。

    Qt / AppKit 在退出全屏以及随后的窗口状态恢复中会把 window 的 styleMask
    重置成普通样式，导致原生红黄绿按钮短暂回到独立的系统标题栏、再被
    我们重新补回一体化标题栏，视觉上红绿灯会闪动、窗口高度也会抖动。
    这里仅对目标 NSWindow 的 setStyleMask: 做一次透传加固：新掩码不含
    全屏位时自动补上 fullSizeContentView，退出全屏全过程保持一体化标题栏；
    其他窗口（对话框等）原样透传不受影响。
    """
    if _native_platform() != "cocoa":
        return
    try:
        import ctypes

        lib = _objc_bindings()
        lib.class_getInstanceMethod.restype = ctypes.c_void_p
        lib.class_getInstanceMethod.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.method_getImplementation.restype = ctypes.c_void_p
        lib.method_getImplementation.argtypes = [ctypes.c_void_p]
        lib.method_setImplementation.restype = ctypes.c_void_p
        lib.method_setImplementation.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.object_getClass.restype = ctypes.c_void_p
        lib.object_getClass.argtypes = [ctypes.c_void_p]

        guard = _STYLE_GUARD
        guard["target"] = int(ns_window)
        if guard["installed"]:
            return
        cls = lib.object_getClass(ctypes.c_void_p(int(ns_window)))
        selector = lib.sel_registerName(b"setStyleMask:")
        method = lib.class_getInstanceMethod(cls, selector)
        if not method:
            return
        old_imp = lib.method_getImplementation(method)
        imp_type = ctypes.CFUNCTYPE(
            None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong
        )

        def hook(self_ptr, sel_ptr, mask):
            value = int(mask)
            if int(self_ptr) == guard["target"] and not (
                value & _NS_FULL_SCREEN_STYLE_MASK
            ):
                value |= _NS_FULL_SIZE_CONTENT_STYLE_MASK
            guard["orig"](self_ptr, sel_ptr, value)

        callback = imp_type(hook)
        guard["orig"] = imp_type(old_imp)
        guard["callback"] = callback
        lib.method_setImplementation(method, ctypes.cast(callback, ctypes.c_void_p))
        guard["installed"] = True
    except Exception:
        pass


_TRANSPARENCY_GUARD = {"installed": False, "target": None, "orig": None, "callback": None}


def _install_macos_transparency_guard(ns_window) -> None:
    """让主窗口始终保持透明标题栏（titlebarAppearsTransparent = YES）。

    退出原生全屏后 AppKit / Qt 会把主窗口的 titlebarAppearsTransparent 重置为 NO，
    系统随即用默认不透明标题栏盖住窗口顶部 28pt，自绘顶栏的侧边栏开关与
    右侧按钮被挡住（只露出底部一条边）。这里对目标 NSWindow 的
    ``setTitlebarAppearsTransparent:`` 做透传加固：目标窗口恒为 YES，
    其他窗口（对话框等）原样透传。
    """
    if _native_platform() != "cocoa":
        return
    try:
        import ctypes

        lib = _objc_bindings()
        lib.class_getInstanceMethod.restype = ctypes.c_void_p
        lib.class_getInstanceMethod.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.method_getImplementation.restype = ctypes.c_void_p
        lib.method_getImplementation.argtypes = [ctypes.c_void_p]
        lib.method_setImplementation.restype = ctypes.c_void_p
        lib.method_setImplementation.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.object_getClass.restype = ctypes.c_void_p
        lib.object_getClass.argtypes = [ctypes.c_void_p]

        guard = _TRANSPARENCY_GUARD
        guard["target"] = int(ns_window)
        if guard["installed"]:
            return
        cls = lib.object_getClass(ctypes.c_void_p(int(ns_window)))
        selector = lib.sel_registerName(b"setTitlebarAppearsTransparent:")
        method = lib.class_getInstanceMethod(cls, selector)
        if not method:
            return
        old_imp = lib.method_getImplementation(method)
        imp_type = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool)

        def hook(self_ptr, sel_ptr, flag):
            if int(self_ptr) == guard["target"]:
                flag = True
            guard["orig"](self_ptr, sel_ptr, flag)

        callback = imp_type(hook)
        guard["orig"] = imp_type(old_imp)
        guard["callback"] = callback
        lib.method_setImplementation(method, ctypes.cast(callback, ctypes.c_void_p))
        guard["installed"] = True
    except Exception:
        pass


def _apply_windows_titlebar(window: QWidget, mode: str, bg_hex: str, fg_hex: str) -> None:
    try:  # pragma: no cover - Windows only
        import ctypes

        hwnd = ctypes.c_void_p(int(window.winId()))
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1 if mode == "dark" else 0)
        for attribute in (20, 19):
            if dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(dark), ctypes.sizeof(dark)) == 0:
                break

        def colorref(hex_color: str) -> int:
            r = int(hex_color[1:3], 16)
            g = int(hex_color[3:5], 16)
            b = int(hex_color[5:7], 16)
            return r | (g << 8) | (b << 16)

        # DWMWA_CAPTION_COLOR = 35, DWMWA_TEXT_COLOR = 36 (Windows 11+)
        for attribute, value in (
            (35, ctypes.c_uint(colorref(bg_hex))),
            (36, ctypes.c_uint(colorref(fg_hex))),
        ):
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def _titlebar_colors(window: QWidget, theme: str):
    tokens = tokens_for(theme)
    token_name = window.property("wfpTitlebarBg")
    if not token_name:
        # 弹框（QDialog / QMessageBox / QInputDialog / 非原生 QFileDialog）的
        # QSS 背景统一为 @surface；未显式指定时标题栏跟随对话框内容底色。
        token_name = "surface" if isinstance(window, QDialog) else "app_bg"
    bg = tokens.get(str(token_name), tokens["app_bg"])
    return bg, tokens["text_strong"]


def _native_platform() -> str:
    app = QApplication.instance()
    platform = app.platformName() if app is not None else ""
    return platform


def _apply_native_titlebar(window: QWidget, theme: str) -> None:
    """Match the native window frame color to the in-app theme background."""
    if not window.isWindow():
        return
    # 无边框自绘标题栏窗口（主窗口）没有系统标题栏，无需着色
    if window.windowFlags() & Qt.WindowType.FramelessWindowHint:
        return
    platform = _native_platform()
    if platform not in ("cocoa", "windows"):
        return
    mode = normalize_theme_mode(theme)
    bg_hex, fg_hex = _titlebar_colors(window, theme)
    if platform == "cocoa":
        _apply_macos_titlebar(window, bg_hex, mode)
    elif platform == "windows":  # pragma: no cover - Windows only
        _apply_windows_titlebar(window, mode, bg_hex, fg_hex)


class _TitlebarSync(QObject):
    """Applies the theme-matched titlebar when any top-level window is shown."""

    def eventFilter(self, obj, event):  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            if not _is_popup_like(obj):
                _apply_native_titlebar(obj, current_theme_id())
        return False


def _install_titlebar_sync(app) -> None:
    if getattr(app, "_wfp_titlebar_sync", None) is None:
        sync = _TitlebarSync(app)
        setattr(app, "_wfp_titlebar_sync", sync)
        app.installEventFilter(sync)
        app.setProperty("_wfpTitlebarSyncInstalled", True)


def set_titlebar_sync_enabled(app, enabled: bool) -> None:
    """Attach/detach the app-level titlebar sync filter.

    Qt WebEngine crashes when a Python-level application event filter is
    installed while its renderer starts, so the preview dialog detaches this
    filter for the lifetime of its web view (and applies its own titlebar).
    """
    sync = getattr(app, "_wfp_titlebar_sync", None)
    if sync is None:
        if enabled:
            _install_titlebar_sync(app)
        return
    if enabled:
        if app.property("_wfpTitlebarSyncInstalled"):
            return
        app.installEventFilter(sync)
        app.setProperty("_wfpTitlebarSyncInstalled", True)
    elif app.property("_wfpTitlebarSyncInstalled"):
        app.removeEventFilter(sync)
        app.setProperty("_wfpTitlebarSyncInstalled", False)


def apply_window_theme(window: QWidget, theme: str = "light") -> None:
    """Apply the stylesheet (once) and titlebar chrome for ``theme`` to a top window.

    子窗口（如挂在主窗口下的设置对话框）直接继承父窗口样式表，无需重复设置。
    """
    theme_id = normalize_theme_id(theme)
    parent = window.parentWidget()
    inherits = parent is not None and bool(parent.styleSheet())
    if not inherits:
        stylesheet = build_stylesheet(theme_id)
        if window.styleSheet() != stylesheet:
            window.setStyleSheet(stylesheet)
    _apply_native_titlebar(window, theme_id)


def current_theme_id(app: Optional[QApplication] = None) -> str:
    target = app or QApplication.instance()
    if target is None:
        return DEFAULT_LIGHT_ID
    raw = target.property("wfpThemeId") or target.property("wfpTheme")
    return normalize_theme_id(raw)


def current_theme_mode(app: Optional[QApplication] = None) -> str:
    """Return ``"light"`` or ``"dark"`` for the active theme."""
    return theme_mode(current_theme_id(app))


def _polish_windows(app: QApplication) -> None:
    """Re-evaluate palette-based QSS rules after swapping the app palette."""
    widgets: Dict[int, QWidget] = {}
    for top in app.topLevelWidgets():
        if not isinstance(top, QWidget) or _is_popup_like(top):
            continue
        widgets[id(top)] = top
        for child in top.findChildren(QWidget):
            widgets[id(child)] = child
    for widget in widgets.values():
        widget.style().polish(widget)


def apply_theme(app, theme: str = "light") -> str:
    """Apply a built-in theme (theme id, or legacy ``light`` / ``dark``).

    The stylesheet is shared; switching themes swaps the application QPalette
    (window / surface / text / border / primary roles) and re-polishes widgets,
    which is markedly faster than re-parsing a stylesheet for every theme.
    Returns the normalized theme id.
    """
    theme_id = normalize_theme_id(theme)
    mode = theme_mode(theme_id)
    try:
        scheme = Qt.ColorScheme.Dark if mode == "dark" else Qt.ColorScheme.Light
        app.styleHints().setColorScheme(scheme)
    except Exception:
        pass
    app.setPalette(build_palette(theme_id))
    app.setProperty("wfpTheme", mode)
    app.setProperty("wfpThemeId", theme_id)
    if app.styleSheet() != _TOOLTIP_STYLESHEET:
        app.setStyleSheet(_TOOLTIP_STYLESHEET)
    _install_titlebar_sync(app)
    for widget in app.topLevelWidgets():
        if not isinstance(widget, QWidget) or _is_popup_like(widget):
            continue
        apply_window_theme(widget, theme_id)
    _polish_windows(app)
    return theme_id


def asset_path(name: str) -> str:
    return (ASSETS_DIR / name).as_posix()


def _render_svg_pixmap(
    renderer: QSvgRenderer,
    width: int,
    height: int,
    dpr: float = 1.0,
    color: Optional[str] = None,
) -> QPixmap:
    ratio = max(1.0, float(dpr or 1.0))
    pixmap = QPixmap(max(1, int(round(width * ratio))), max(1, int(round(height * ratio))))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0, 0, pixmap.width(), pixmap.height()))
    if color:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), QColor(color))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def render_svg_pixmap(
    name: str,
    width: int,
    height: int,
    dpr: float = 1.0,
    color: Optional[str] = None,
) -> QPixmap:
    """Render a bundled SVG asset to a crisp pixmap at the given device pixel ratio.

    When ``color`` is provided the rendered alpha mask is tinted with that color,
    so a single monochrome SVG can follow light/dark theme token colors.
    """
    return _render_svg_pixmap(QSvgRenderer(asset_path(name)), width, height, dpr, color)


def render_svg_pixmap_colored(
    name: str,
    width: int,
    height: int,
    dpr: float = 1.0,
    color_map: Optional[Dict[str, str]] = None,
) -> QPixmap:
    """Render an SVG after substituting placeholder colors (theme-tinted multi-color assets)."""
    svg_text = (ASSETS_DIR / name).read_text(encoding="utf-8")
    for placeholder, actual in (color_map or {}).items():
        svg_text = svg_text.replace(placeholder, actual)
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    return _render_svg_pixmap(renderer, width, height, dpr)


def app_logo_color_map(theme: Optional[str] = None) -> Dict[str, str]:
    """Placeholder color substitutions for ``app_logo.svg`` under the active theme."""
    tokens = tokens_for(normalize_theme_id(theme or current_theme_id()))
    primary = tokens.get("primary", "#2563EB")
    return {
        "#111111": primary,
        "#222222": tokens.get("primary_hover", primary),
        "#333333": tokens.get("primary_soft_border", primary),
    }


def render_app_logo(size: int, dpr: float = 1.0, theme: Optional[str] = None) -> QPixmap:
    """Render the UI application logo tinted with the active theme's accent colors."""
    return render_svg_pixmap_colored(
        "app_logo.svg", size, size, dpr, color_map=app_logo_color_map(theme)
    )

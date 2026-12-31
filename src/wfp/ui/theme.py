"""Qt stylesheet, palettes and asset helpers (light + dark themes)."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

LIGHT_TOKENS: Dict[str, str] = {
    "app_bg": "#F2F5FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "surface_muted": "#F1F5F9",
    "disabled_bg": "#F1F4F9",
    "disabled_border": "#E4E9F1",
    "border": "#E3E9F2",
    "border_soft": "#E8EDF5",
    "border_list": "#E2E8F1",
    "border_input": "#DCE3ED",
    "border_input_hover": "#B9C8DD",
    "border_button": "#D8E0EC",
    "border_button_disabled": "#E3E8F0",
    "text": "#1E293B",
    "text_strong": "#0F172A",
    "text_body": "#334155",
    "text_label": "#475569",
    "text_button": "#274060",
    "text_muted": "#64748B",
    "text_faint": "#94A3B8",
    "text_disabled": "#9AA8BD",
    "link_color": "#475569",
    "link_hover_text": "#1D4ED8",
    "link_hover_bg": "#EEF4FF",
    "link_pressed_bg": "#E0EAFF",
    "danger": "#DC2626",
    "primary": "#2563EB",
    "primary_hover": "#1D4ED8",
    "primary_pressed": "#1E40AF",
    "primary_soft_bg": "#EAF1FF",
    "primary_soft_hover": "#EEF4FF",
    "primary_soft_pressed": "#E0EAFF",
    "primary_soft_border": "#A9C2F5",
    "primary_soft2_bg": "#E3EDFF",
    "primary_soft3_bg": "#F3F7FF",
    "primary_soft4_bg": "#E7EFFF",
    "badge_bg": "#EAF2FF",
    "badge_hover_text": "#FFFFFF",
    "selection_bg": "#C7DBFF",
    "selection_text": "#0F172A",
    "combo_sel_bg": "#E8F0FF",
    "combo_sel_text": "#0F172A",
    "input_focus_bg": "#FFFFFF",
    "tab_track": "#E7ECF4",
    "tab_text": "#64748B",
    "tab_hover_text": "#1D4ED8",
    "tab_hover_bg": "rgba(255, 255, 255, 0.55)",
    "tab_active_bg": "#FFFFFF",
    "tab_active_text": "#1D4ED8",
    "progress_track": "#E5EBF4",
    "grad_from": "#2457E0",
    "grad_to": "#3B82F6",
    "grad_hover_from": "#1E48C7",
    "grad_hover_to": "#2F74ED",
    "grad_pressed": "#1B3FB2",
    "grad_disabled": "#A9C0F3",
    "grad_disabled_text": "#F4F8FF",
    "progress_grad_from": "#2457E0",
    "progress_grad_to": "#22C3A6",
    "checkbox_bg": "#FFFFFF",
    "checkbox_border": "#C3CEDD",
    "checkbox_checked": "#2B5CE6",
    "checkbox_checked_disabled": "#B9C9F2",
    "checkbox_disabled_border": "#DFE5EE",
    "section_bar": "#3B82F6",
    "section_title": "#1E3A8A",
    "scroll_handle": "#C8D2E0",
    "scroll_handle_hover": "#9FB0C6",
    "log_bg": "#0F172A",
    "log_text": "#D7E0EE",
    "log_border": "#1E293B",
    "log_sel_bg": "#334155",
    "log_sel_text": "#F8FAFC",
    "tooltip_bg": "#0F172A",
    "tooltip_text": "#F8FAFC",
    "tooltip_border": "#1E293B",
    "template_bar_bg": "#F4F7FF",
    "template_bar_border": "#D9E5FF",
    "template_combo_bg": "#FFFFFF",
    "template_combo_border": "#C9D8F5",
    "badge_builtin_bg": "#EEF2F7",
    "badge_builtin_text": "#64748B",
    "badge_user_bg": "#EAF1FF",
    "badge_user_text": "#2563EB",
    "nav_selected_bg": "#E4EAF3",
    "nav_hover_bg": "#EDF1F7",
}

DARK_TOKENS: Dict[str, str] = {
    "app_bg": "#0E1524",
    "surface": "#172133",
    "surface_alt": "#111A2B",
    "surface_muted": "#1E2A41",
    "disabled_bg": "#121A2B",
    "disabled_border": "#243149",
    "border": "#26344D",
    "border_soft": "#22304A",
    "border_list": "#24324B",
    "border_input": "#2C3B56",
    "border_input_hover": "#41567A",
    "border_button": "#2C3B56",
    "border_button_disabled": "#243149",
    "text": "#DCE4F0",
    "text_strong": "#F1F5F9",
    "text_body": "#CBD5E1",
    "text_label": "#A8B6CC",
    "text_button": "#D4DEEE",
    "text_muted": "#8FA2BF",
    "text_faint": "#6F829E",
    "text_disabled": "#5A6B84",
    "link_color": "#A8B6CC",
    "link_hover_text": "#8FB4FF",
    "link_hover_bg": "#223A66",
    "link_pressed_bg": "#1D3157",
    "danger": "#F87171",
    "primary": "#4F8EF7",
    "primary_hover": "#6BA1FA",
    "primary_pressed": "#3B82F6",
    "primary_soft_bg": "#1D3157",
    "primary_soft_hover": "#223A66",
    "primary_soft_pressed": "#1B2C4E",
    "primary_soft_border": "#3B5C97",
    "primary_soft2_bg": "#223A66",
    "primary_soft3_bg": "#1C2C49",
    "primary_soft4_bg": "#243A63",
    "badge_bg": "#1D3157",
    "badge_hover_text": "#FFFFFF",
    "selection_bg": "#2B4E8C",
    "selection_text": "#F1F5F9",
    "combo_sel_bg": "#223A66",
    "combo_sel_text": "#F1F5F9",
    "input_focus_bg": "#172133",
    "tab_track": "#111A2B",
    "tab_text": "#8FA2BF",
    "tab_hover_text": "#8FB4FF",
    "tab_hover_bg": "rgba(255, 255, 255, 0.06)",
    "tab_active_bg": "#22304A",
    "tab_active_text": "#8FB4FF",
    "progress_track": "#22304A",
    "grad_from": "#2563EB",
    "grad_to": "#4F8EF7",
    "grad_hover_from": "#1D4ED8",
    "grad_hover_to": "#3B82F6",
    "grad_pressed": "#1E40AF",
    "grad_disabled": "#2B4E8C",
    "grad_disabled_text": "#AFC4E6",
    "progress_grad_from": "#2563EB",
    "progress_grad_to": "#22C3A6",
    "checkbox_bg": "#111A2B",
    "checkbox_border": "#43546F",
    "checkbox_checked": "#3B82F6",
    "checkbox_checked_disabled": "#2B4E8C",
    "checkbox_disabled_border": "#2C3B56",
    "section_bar": "#4F8EF7",
    "section_title": "#8FB4FF",
    "scroll_handle": "#33445F",
    "scroll_handle_hover": "#4A5F80",
    "log_bg": "#0A101D",
    "log_text": "#D7E0EE",
    "log_border": "#1B2740",
    "log_sel_bg": "#334155",
    "log_sel_text": "#F8FAFC",
    "tooltip_bg": "#0B1220",
    "tooltip_text": "#E2E8F0",
    "tooltip_border": "#334155",
    "template_bar_bg": "#14213A",
    "template_bar_border": "#243B63",
    "template_combo_bg": "#111A2B",
    "template_combo_border": "#2C4370",
    "badge_builtin_bg": "#243149",
    "badge_builtin_text": "#9CB0CE",
    "badge_user_bg": "#1D3157",
    "badge_user_text": "#8FB4FF",
    "nav_selected_bg": "#24324B",
    "nav_hover_bg": "#1B2942",
}

THEMES = {"light": LIGHT_TOKENS, "dark": DARK_TOKENS}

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
QLabel#AppTitle {
    font-size: 17px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#VersionChip {
    background: @primary_soft_bg;
    color: @primary;
    border-radius: 10px;
    padding: 0px 9px;
    font-size: 11px;
    font-weight: 600;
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
    border-radius: 9px;
    padding: 2px 9px;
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
    color: @text_disabled;
    background: @surface_alt;
    border-color: @border_button_disabled;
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
QComboBox::down-arrow {
    image: url("@arrow_down");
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
QPlainTextEdit#LogView {
    background-color: @log_bg;
    color: @log_text;
    border: 1px solid @log_border;
    border-radius: 10px;
    padding: 9px 10px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: 12px;
    selection-background-color: @log_sel_bg;
    selection-color: @log_sel_text;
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
QFrame#DetailPanel {
    background: @surface_alt;
    border: 1px solid @border_list;
    border-radius: 10px;
}
QLabel#DetailName {
    font-size: 15px;
    font-weight: 700;
    color: @text_strong;
}
QLabel#DetailBadge {
    background: @badge_user_bg;
    color: @badge_user_text;
    border-radius: 9px;
    padding: 0px 9px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#DetailKey {
    color: @text_muted;
    font-size: 12px;
}
QLabel#DetailValue {
    color: @text;
    font-size: 12.5px;
    font-weight: 500;
}
QLabel#DetailHint {
    color: @text_faint;
    font-size: 11px;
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
QWidget#ReleaseRow, QWidget#ReleaseHeader, QLabel#ReleaseDate, QLabel#ReleaseNotes {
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
QLabel#ReleaseNotes {
    color: @text_body;
    font-size: 12.5px;
    padding: 0px 16px 12px 16px;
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
QMessageBox QLabel {
    color: @text;
    font-size: 13px;
}
QMessageBox QPushButton {
    min-width: 78px;
    padding: 6px 14px;
}
QToolTip {
    background: @tooltip_bg;
    color: @tooltip_text;
    border: 1px solid @tooltip_border;
    padding: 6px 8px;
    border-radius: 6px;
    font-size: 12px;
}
"""

_TOKEN_RE = re.compile(r"@([a-z_][a-z0-9_]*)")

# The QSS below is written once and references colors through palette roles
# (palette(...)) or theme-neutral translucent overlays. Theme switching then
# only swaps the application QPalette, which repaints instantly instead of
# re-polishing hundreds of widgets with a new stylesheet.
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
    "link_hover_bg": "rgba(59, 130, 246, 0.10)",
    "link_pressed_bg": "rgba(59, 130, 246, 0.18)",
    "danger": "#DC2626",
    "primary": "palette(highlight)",
    "primary_hover": "palette(link)",
    "primary_pressed": "palette(link-visited)",
    "primary_soft_bg": "rgba(59, 130, 246, 0.12)",
    "primary_soft_hover": "rgba(59, 130, 246, 0.10)",
    "primary_soft_pressed": "rgba(59, 130, 246, 0.18)",
    "primary_soft_border": "rgba(59, 130, 246, 0.38)",
    "primary_soft2_bg": "rgba(59, 130, 246, 0.16)",
    "primary_soft3_bg": "rgba(59, 130, 246, 0.10)",
    "primary_soft4_bg": "rgba(59, 130, 246, 0.20)",
    "badge_bg": "rgba(59, 130, 246, 0.12)",
    "badge_hover_text": "#FFFFFF",
    "selection_bg": "rgba(59, 130, 246, 0.25)",
    "selection_text": "palette(text)",
    "combo_sel_bg": "rgba(59, 130, 246, 0.18)",
    "combo_sel_text": "palette(text)",
    "input_focus_bg": "palette(alternate-base)",
    "tab_track": "palette(midlight)",
    "tab_text": "palette(light)",
    "tab_hover_text": "palette(link)",
    "tab_hover_bg": "rgba(148, 163, 184, 0.16)",
    "tab_active_bg": "palette(alternate-base)",
    "tab_active_text": "palette(link)",
    "progress_track": "palette(midlight)",
    "grad_from": "#2457E0",
    "grad_to": "#3B82F6",
    "grad_hover_from": "#1E48C7",
    "grad_hover_to": "#2F74ED",
    "grad_pressed": "#1B3FB2",
    "grad_disabled": "rgba(59, 130, 246, 0.42)",
    "grad_disabled_text": "rgba(255, 255, 255, 0.88)",
    "progress_grad_from": "#2457E0",
    "progress_grad_to": "#22C3A6",
    "checkbox_bg": "palette(base)",
    "checkbox_border": "palette(dark)",
    "checkbox_checked": "palette(highlight)",
    "checkbox_checked_disabled": "rgba(59, 130, 246, 0.35)",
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
    "template_bar_bg": "rgba(59, 130, 246, 0.07)",
    "template_bar_border": "rgba(59, 130, 246, 0.26)",
    "template_combo_bg": "palette(alternate-base)",
    "template_combo_border": "rgba(59, 130, 246, 0.38)",
    "badge_builtin_bg": "palette(midlight)",
    "badge_builtin_text": "palette(light)",
    "badge_user_bg": "rgba(59, 130, 246, 0.12)",
    "badge_user_text": "palette(highlight)",
    "nav_selected_bg": "palette(midlight)",
    "nav_hover_bg": "rgba(148, 163, 184, 0.14)",
    "arrow_down": (ASSETS_DIR / "arrow_down.png").as_posix(),
    "check": (ASSETS_DIR / "check.png").as_posix(),
}

_STYLESHEET_CACHE: Dict[str, str] = {}
_PALETTE_CACHE: Dict[str, QPalette] = {}


def normalize_theme_mode(mode: str | None) -> str:
    return "dark" if str(mode or "").strip().lower() == "dark" else "light"


def tokens_for(mode: str | None = "light") -> Dict[str, str]:
    return THEMES[normalize_theme_mode(mode)]


def build_stylesheet(mode: str = "light") -> str:
    """Return the mode-independent stylesheet (colors resolve via QPalette roles)."""
    normalized = normalize_theme_mode(mode)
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
    _STYLESHEET_CACHE[normalized] = stylesheet
    return stylesheet


def build_palette(mode: str = "light") -> QPalette:
    normalized = normalize_theme_mode(mode)
    cached = _PALETTE_CACHE.get(normalized)
    if cached is not None:
        return QPalette(cached)
    t = tokens_for(normalized)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(t["app_bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(t["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(t["surface_alt"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(t["surface"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(t["text_strong"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(t["surface"]))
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
    _PALETTE_CACHE[normalized] = QPalette(palette)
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
        _objc_send(ns_window, "invalidateShadow", restype=ctypes.c_void_p)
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


def _titlebar_colors(window: QWidget, mode: str):
    tokens = tokens_for(mode)
    token_name = window.property("wfpTitlebarBg")
    bg = tokens.get(str(token_name), tokens["app_bg"]) if token_name else tokens["app_bg"]
    return bg, tokens["text_strong"]


def _native_platform() -> str:
    app = QApplication.instance()
    platform = app.platformName() if app is not None else ""
    return platform


def _apply_native_titlebar(window: QWidget, mode: str) -> None:
    """Match the native window frame color to the in-app theme background."""
    if not window.isWindow():
        return
    # 无边框自绘标题栏窗口（主窗口）没有系统标题栏，无需着色
    if window.windowFlags() & Qt.WindowType.FramelessWindowHint:
        return
    platform = _native_platform()
    if platform not in ("cocoa", "windows"):
        return
    bg_hex, fg_hex = _titlebar_colors(window, mode)
    if platform == "cocoa":
        _apply_macos_titlebar(window, bg_hex, mode)
    elif platform == "windows":  # pragma: no cover - Windows only
        _apply_windows_titlebar(window, mode, bg_hex, fg_hex)


class _TitlebarSync(QObject):
    """Applies the theme-matched titlebar when any top-level window is shown."""

    def eventFilter(self, obj, event):  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            if not _is_popup_like(obj):
                _apply_native_titlebar(obj, current_theme_mode())
        return False


def _install_titlebar_sync(app) -> None:
    if getattr(app, "_wfp_titlebar_sync", None) is None:
        sync = _TitlebarSync(app)
        app.installEventFilter(sync)
        setattr(app, "_wfp_titlebar_sync", sync)


def apply_window_theme(window: QWidget, mode: str = "light") -> None:
    """Apply the theme stylesheet to a top-level window (children inherit it)."""
    normalized = normalize_theme_mode(mode)
    stylesheet = build_stylesheet(normalized)
    if window.styleSheet() != stylesheet:
        window.setStyleSheet(stylesheet)
    _apply_native_titlebar(window, normalized)


def current_theme_mode(app: Optional[QApplication] = None) -> str:
    target = app or QApplication.instance()
    return normalize_theme_mode(target.property("wfpTheme") if target is not None else "light")


def _polish_windows(app: QApplication) -> None:
    """Re-evaluate palette-based QSS rules after swapping the app palette.

    The stylesheet itself is mode-independent, so no widget needs a new style
    sheet; a light polish is enough to refresh palette(...) color roles.
    """
    widgets: Dict[int, QWidget] = {}
    for top in app.topLevelWidgets():
        if not isinstance(top, QWidget) or _is_popup_like(top):
            continue
        widgets[id(top)] = top
        for child in top.findChildren(QWidget):
            widgets[id(child)] = child
    for widget in widgets.values():
        widget.style().polish(widget)


def apply_theme(app, mode: str = "light") -> str:
    """Apply palette + native titlebar appearance and refresh palette-based QSS.

    The stylesheet itself is shared between light/dark and colors are resolved
    through QPalette roles, so switching themes only swaps the palette and
    re-polishes widgets instead of re-applying a huge stylesheet.
    """
    normalized = normalize_theme_mode(mode)
    try:
        scheme = Qt.ColorScheme.Dark if normalized == "dark" else Qt.ColorScheme.Light
        app.styleHints().setColorScheme(scheme)
    except Exception:
        pass
    app.setPalette(build_palette(normalized))
    app.setProperty("wfpTheme", normalized)
    _install_titlebar_sync(app)
    for widget in app.topLevelWidgets():
        if not isinstance(widget, QWidget):
            continue
        if widget.parentWidget() is None and not _is_popup_like(widget):
            apply_window_theme(widget, normalized)
        elif not _is_popup_like(widget):
            _apply_native_titlebar(widget, normalized)
    _polish_windows(app)
    return normalized


def asset_path(name: str) -> str:
    return (ASSETS_DIR / name).as_posix()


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
    renderer = QSvgRenderer(asset_path(name))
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

"""界面语言实时切换：把现有控件/动作上的上一语言文本就地替换为新语言文本。

应用自身文案以简体中文为源语言，通过 ``tr()`` 在创建控件时翻译。切换语言时
仅替换 Qt 翻译文件不会改变已经设置到控件上的文字，因此这里遍历当前存活的
控件与动作，把显示的文本按上一语言目录反查回源文案，再翻译为新语言。
无法匹配的文本（用户数据、文件路径、字体名等）保持原样。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

__all__ = ["retranslate_application", "retranslate_text"]

# language -> (exact: display_text -> [source_key, ...], templates: [(regex, key, template)])
_INDEX_CACHE: Dict[str, Tuple[Dict[str, List[str]], List[Tuple[re.Pattern, str, str]]]] = {}


def _source_keys() -> List[str]:
    from ..i18n import _load_catalog

    return list(_load_catalog("en").keys())


def _compile_template(template: str) -> re.Pattern:
    parts = template.split("{}")
    pattern = "(.*?)".join(re.escape(part) for part in parts)
    return re.compile(pattern, re.DOTALL)


def _index(language: str):
    cached = _INDEX_CACHE.get(language)
    if cached is not None:
        return cached
    from ..i18n import _load_catalog

    keys = _source_keys()
    exact: Dict[str, List[str]] = {}
    templates: List[Tuple[re.Pattern, str, str]] = []
    if language == "zh_CN":
        for key in keys:
            exact.setdefault(key, []).append(key)
            if "{}" in key:
                templates.append((_compile_template(key), key, key))
    else:
        catalog = _load_catalog(language)
        for key in keys:
            value = catalog.get(key, key)
            exact.setdefault(value, []).append(key)
            if "{}" in key:
                templates.append((_compile_template(value), key, value))
    # 字面部分更长的模板优先匹配，避免过短的 "{} - {}" 抢走更具体的模板
    templates.sort(key=lambda item: len(item[2].replace("{}", "")), reverse=True)
    cached = (exact, templates)
    _INDEX_CACHE[language] = cached
    return cached


def _in_settings_dialog(obj) -> bool:
    try:
        widget = obj if hasattr(obj, "parentWidget") else None
        while widget is not None:
            if widget.objectName() == "SettingsDialog":
                return True
            widget = widget.parentWidget()
    except Exception:  # noqa: BLE001 - 仅用于启发式消歧
        pass
    return False


def _disambiguate(value: str, keys: List[str], obj) -> str:
    """同一译文对应多个源文案时，按控件上下文选择最合适的源文案。"""
    names = set(keys)
    cls_name = type(obj).__name__ if obj is not None else ""
    if "主题" in names and "主题外观" in names:
        if cls_name in ("QMenu", "MenuButton"):
            return "主题"
        if cls_name == "QLabel":
            return "主题外观"
        return "主题"
    if "移除文件" in names and "移除" in names:
        if cls_name == "QPushButton" and obj is not None:
            if obj.objectName() == "LinkButton":
                return "移除"
            return "移除文件"
        return "移除"
    if "清空列表" in names and "清空" in names:
        if _in_settings_dialog(obj):
            return "清空"
        return "清空列表"
    if "预览" in names and "预览配置" in names:
        if cls_name in ("QPushButton", "QToolButton"):
            return "预览"
        if cls_name == "QLabel":
            return "预览配置"
        return "预览"
    if "已完成" in names and "完成" in names:
        if cls_name in ("QDialog", "QMessageBox"):
            return "完成"
        return "已完成"
    if "处理中…" in names and "正在处理…" in names:
        return "处理中…"
    if "处理中，请稍候..." in names and "正在处理中，请稍候..." in names:
        if cls_name == "QPushButton":
            return "处理中，请稍候..."
        return "正在处理中，请稍候..."
    if "已套用配置模板：“{}”" in names and "已应用配置模板：“{}”" in names:
        return "已套用配置模板：“{}”"
    return keys[0]


def _resolve_display(text: str, language: str, obj=None) -> Optional[Tuple[str, Tuple[str, ...]]]:
    exact, templates = _index(language)
    keys = exact.get(text)
    if keys:
        return _disambiguate(text, keys, obj), ()
    for regex, key, _template in templates:
        match = regex.fullmatch(text)
        if match:
            return key, match.groups()
    return None


def retranslate_text(text: str, previous_language: str, language: str, obj=None) -> str:
    """把一段上一语言文本翻译为新语言；无法识别时原样返回。"""
    if not text or previous_language == language:
        return text
    from ..i18n import translate

    resolved = _resolve_display(text, previous_language, obj)
    if resolved is None:
        return text
    key, args = resolved
    template = translate(key, language)
    if not args:
        return template
    try:
        return template.format(*args)
    except (IndexError, KeyError, ValueError):
        return template


def _retranslate_value(text: str, previous: str, language: str, obj=None) -> str:
    return retranslate_text(text, previous, language, obj)


def _apply_prop(obj, getter, setter, previous: str, language: str) -> None:
    try:
        old = getter()
    except Exception:  # noqa: BLE001
        return
    if not old or not isinstance(old, str):
        return
    new = _retranslate_value(old, previous, language, obj)
    if new != old:
        try:
            setter(new)
        except Exception:  # noqa: BLE001
            pass


def _retranslate_widget(widget, previous: str, language: str) -> None:
    from PySide6.QtWidgets import (
        QAbstractButton,
        QComboBox,
        QGroupBox,
        QLabel,
        QLineEdit,
        QListWidget,
        QMenu,
        QPlainTextEdit,
        QTableWidget,
        QTabWidget,
        QTextEdit,
    )

    from .widgets import ElidedLabel

    _apply_prop(widget, widget.windowTitle, widget.setWindowTitle, previous, language)
    _apply_prop(widget, widget.accessibleName, widget.setAccessibleName, previous, language)
    _apply_prop(
        widget,
        widget.accessibleDescription,
        widget.setAccessibleDescription,
        previous,
        language,
    )
    _apply_prop(widget, widget.whatsThis, widget.setWhatsThis, previous, language)
    _apply_prop(widget, widget.statusTip, widget.setStatusTip, previous, language)

    is_elided = isinstance(widget, ElidedLabel)
    if not is_elided:
        _apply_prop(widget, widget.toolTip, widget.setToolTip, previous, language)

    if is_elided:
        old_full = widget.fullText()
        new_full = _retranslate_value(old_full, previous, language, widget)
        if new_full != old_full:
            widget.setFullText(new_full)
    elif isinstance(widget, QLabel):
        text = widget.text()
        if text:
            new = _retranslate_value(text, previous, language, widget)
            if new != text:
                widget.setText(new)

    if isinstance(widget, QAbstractButton):
        text = widget.text()
        if text:
            new = _retranslate_value(text, previous, language, widget)
            if new != text:
                widget.setText(new)

    if isinstance(widget, QGroupBox):
        title = widget.title()
        if title:
            new = _retranslate_value(title, previous, language, widget)
            if new != title:
                widget.setTitle(new)

    if isinstance(widget, QLineEdit):
        placeholder = widget.placeholderText()
        if placeholder:
            new = _retranslate_value(placeholder, previous, language, widget)
            if new != placeholder:
                widget.setPlaceholderText(new)

    if isinstance(widget, (QPlainTextEdit, QTextEdit)):
        placeholder = widget.placeholderText()
        if placeholder:
            new = _retranslate_value(placeholder, previous, language, widget)
            if new != placeholder:
                widget.setPlaceholderText(new)

    if isinstance(widget, QComboBox) and not widget.property("wfpSkipI18nItems"):
        old_current = widget.currentText()
        old_index = widget.currentIndex()
        block = widget.blockSignals(True)
        try:
            for i in range(widget.count()):
                text = widget.itemText(i)
                if not text:
                    continue
                new = _retranslate_value(text, previous, language, widget)
                if new != text:
                    widget.setItemText(i, new)
            new_current = _retranslate_value(old_current, previous, language, widget)
            if new_current != old_current and widget.isEditable():
                widget.setEditText(new_current)
                if widget.currentIndex() != old_index:
                    widget.setCurrentIndex(old_index)
        finally:
            widget.blockSignals(block)

    if isinstance(widget, QListWidget) and not widget.property("wfpSkipI18nItems"):
        for i in range(widget.count()):
            item = widget.item(i)
            if item is None:
                continue
            text = item.text()
            if not text:
                continue
            new = _retranslate_value(text, previous, language, item)
            if new != text:
                item.setText(new)

    if isinstance(widget, QTableWidget):
        for col in range(widget.columnCount()):
            item = widget.horizontalHeaderItem(col)
            if item is None:
                continue
            text = item.text()
            if not text:
                continue
            new = _retranslate_value(text, previous, language, item)
            if new != text:
                item.setText(new)

    if isinstance(widget, QTabWidget):
        for i in range(widget.count()):
            text = widget.tabText(i)
            if text:
                new = _retranslate_value(text, previous, language, widget)
                if new != text:
                    widget.setTabText(i, new)
            tip = widget.tabToolTip(i)
            if tip:
                new_tip = _retranslate_value(tip, previous, language, widget)
                if new_tip != tip:
                    widget.setTabToolTip(i, new_tip)

    if isinstance(widget, QMenu):
        title = widget.title()
        if title:
            new = _retranslate_value(title, previous, language, widget)
            if new != title:
                widget.setTitle(new)


def _retranslate_action(action, previous: str, language: str) -> None:
    _apply_prop(action, action.text, action.setText, previous, language)
    _apply_prop(action, action.toolTip, action.setToolTip, previous, language)
    _apply_prop(action, action.statusTip, action.setStatusTip, previous, language)
    _apply_prop(action, action.whatsThis, action.setWhatsThis, previous, language)


def retranslate_application(app, previous_language: str, language: str) -> int:
    """就地刷新应用中所有控件的界面文案，返回处理的控件数量。"""
    from PySide6.QtGui import QAction

    from ..i18n import normalize_language

    previous = normalize_language(previous_language)
    current = normalize_language(language)
    if previous == current:
        return 0
    widgets = app.allWidgets()
    for widget in widgets:
        try:
            _retranslate_widget(widget, previous, current)
        except Exception:  # noqa: BLE001 - 单个控件失败不影响整体切换
            continue

    actions: List[QAction] = []
    seen: set = set()

    def _collect(act) -> None:
        if act is None or id(act) in seen:
            return
        seen.add(id(act))
        actions.append(act)
        try:
            submenu = act.menu()
        except Exception:  # noqa: BLE001
            submenu = None
        if submenu is not None:
            for child in submenu.actions():
                _collect(child)

    for widget in widgets:
        try:
            widget_actions = widget.actions()
        except Exception:  # noqa: BLE001
            widget_actions = []
        for act in widget_actions:
            _collect(act)
    for act in actions:
        try:
            _retranslate_action(act, previous, current)
        except Exception:  # noqa: BLE001
            continue

    # 自定义控件的动态文案（分区标题、侧栏入口、模板按钮、设置页动态标签等）
    for widget in app.allWidgets():
        hook = getattr(widget, "retranslate_ui", None)
        if callable(hook):
            try:
                hook(previous, current)
            except Exception:  # noqa: BLE001
                continue

    # 文案长度变化后重新计算换行标签的布局高度（例如英文说明比中文长）
    widgets_with_layout = [w for w in app.allWidgets() if w.layout() is not None]
    for widget in reversed(widgets_with_layout):
        widget.layout().invalidate()
    for widget in widgets_with_layout:
        widget.layout().activate()
    return len(widgets)

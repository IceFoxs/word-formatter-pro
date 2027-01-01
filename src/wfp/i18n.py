"""界面语言元数据与 Qt 内置翻译切换。

语言选择保存在 ``ui.json`` 的 ``language`` 字段，默认简体中文；目前支持
English / 简体中文 / 繁體中文。切换语言时同步安装/移除 Qt 自带的翻译
（标准对话框按钮、macOS 系统菜单标准项等）；应用自身文案的多语言目录
后续可按语言分批接入。
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

DEFAULT_LANGUAGE = "zh_CN"

# (语言代码, 选择器显示名)，顺序即分段控件中的显示顺序
LANGUAGES: Tuple[Tuple[str, str], ...] = (
    ("en", "English"),
    ("zh_CN", "简体中文"),
    ("zh_TW", "繁體中文"),
)
SUPPORTED_LANGUAGES: Tuple[str, ...] = tuple(code for code, _ in LANGUAGES)
_LABELS: Dict[str, str] = dict(LANGUAGES)

# 各语言对应的 Qt 翻译文件（英文为源语言，不加载翻译）
_QT_TRANSLATION_NAMES: Dict[str, str] = {
    "zh_CN": "qtbase_zh_CN",
    "zh_TW": "qtbase_zh_TW",
}


def normalize_language(value: object) -> str:
    """把任意输入规范为受支持的语言代码，未知值回退到默认语言。"""
    code = str(value or "").strip()
    return code if code in _LABELS else DEFAULT_LANGUAGE


def language_label(code: object) -> str:
    """返回语言在选择器中的显示名。"""
    return _LABELS[normalize_language(code)]


def qt_translation_name(language: object) -> Optional[str]:
    """返回该语言需要加载的 Qt 翻译文件名；英文等源语言返回 None。"""
    return _QT_TRANSLATION_NAMES.get(normalize_language(language))


def _translation_dirs() -> list:
    from pathlib import Path

    from PySide6.QtCore import QLibraryInfo

    directories = [QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)]
    try:
        import PySide6

        directories.append(str(Path(PySide6.__file__).resolve().parent / "Qt" / "translations"))
    except Exception:  # pragma: no cover - 容错
        pass
    return [d for d in directories if d]


def apply_qt_language(app, language: object):
    """按界面语言安装或移除 Qt 自带翻译，返回新安装的 QTranslator（无则 None）。"""
    from PySide6.QtCore import QTranslator

    previous = getattr(app, "_wfp_qt_translator", None)
    if previous is not None:
        app.removeTranslator(previous)
        app._wfp_qt_translator = None
    name = qt_translation_name(language)
    if not name:
        return None
    translator = QTranslator(app)
    for directory in _translation_dirs():
        if translator.load(name, directory):
            app.installTranslator(translator)
            app._wfp_qt_translator = translator
            return translator
    return None

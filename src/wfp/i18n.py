"""界面语言元数据、文案目录与 Qt 内置翻译切换。

语言选择保存在 ``ui.json`` 的 ``language`` 字段，默认简体中文；目前支持
English / 简体中文 / 繁體中文。应用自身文案以简体中文为源语言，通过
``tr()`` 查询 ``locales/<lang>.json`` 目录（缺项回退原文）；切换语言时
同步安装/移除 Qt 自带的翻译（标准对话框按钮、macOS 系统菜单标准项等）。
"""

from __future__ import annotations

import json
from pathlib import Path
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

LOCALES_DIR = Path(__file__).resolve().parent / "locales"

_LANGUAGE_CACHE: Optional[str] = None
_CATALOG_CACHE: Dict[str, Dict[str, str]] = {}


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


def current_language() -> str:
    """当前生效的界面语言（首次访问时从 ui.json 读取，之后走缓存）。"""
    global _LANGUAGE_CACHE
    if _LANGUAGE_CACHE is None:
        from .platform import config_store

        _LANGUAGE_CACHE = config_store.load_language()
    return _LANGUAGE_CACHE


def set_active_language(language: object) -> str:
    """更新当前语言缓存并返回规范化后的语言代码。"""
    global _LANGUAGE_CACHE
    _LANGUAGE_CACHE = normalize_language(language)
    return _LANGUAGE_CACHE


def reset_language_cache() -> None:
    """清空语言缓存（测试或外部修改 ui.json 后使用）。"""
    global _LANGUAGE_CACHE
    _LANGUAGE_CACHE = None


def _load_catalog(language: str) -> Dict[str, str]:
    if language == DEFAULT_LANGUAGE:
        return {}
    cached = _CATALOG_CACHE.get(language)
    if cached is not None:
        return cached
    catalog: Dict[str, str] = {}
    path = LOCALES_DIR / f"{language}.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            catalog = {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}
    except (OSError, ValueError):
        catalog = {}
    _CATALOG_CACHE[language] = catalog
    return catalog


def tr(text: str) -> str:
    """按当前界面语言翻译源文案；无译文或源语言时原样返回。"""
    if not text:
        return text
    language = current_language()
    if language == DEFAULT_LANGUAGE:
        return text
    return _load_catalog(language).get(text, text)


def translate(text: str, language: object) -> str:
    """按指定语言翻译源文案（不依赖当前语言缓存，便于测试与预览）。"""
    code = normalize_language(language)
    if code == DEFAULT_LANGUAGE or not text:
        return text
    return _load_catalog(code).get(text, text)


def _translation_dirs() -> list:
    from PySide6.QtCore import QLibraryInfo

    directories = [QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)]
    try:
        import PySide6

        directories.append(str(Path(PySide6.__file__).resolve().parent / "Qt" / "translations"))
    except Exception:  # pragma: no cover - 容错
        pass
    return [d for d in directories if d]


def apply_qt_language(app, language: object):
    """按界面语言安装或移除 Qt 自带翻译，并同步当前语言缓存。"""
    from PySide6.QtCore import QTranslator

    set_active_language(language)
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

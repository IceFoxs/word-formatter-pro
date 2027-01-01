"""Configuration storage with legacy migration (platform-aware)."""

from __future__ import annotations

from ..i18n import tr

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Optional, Tuple

from platformdirs import user_config_dir as _user_config_dir

from ..config import (
    BOOLEAN_KEYS,
    DEFAULT_CONFIG,
    SHIPPED_DEFAULT_CONFIG,
)
from ..engine.core import WordProcessor
from ..version import APP_ID

CONFIG_FILENAME = "config.json"
UI_PREFS_FILENAME = "ui.json"
LEGACY_CONFIG_FILENAME = "default_config.json"
APP_HOME_DIR_NAME = ".icewords"
LEGACY_APP_HOME_DIR_NAME = "hs-words"
TEMPLATE_DIR_NAME = "template"


def _home_from_env(environ: dict, is_windows: bool) -> Optional[Path]:
    """Resolve the user's home directory from environment variables."""
    if is_windows:
        profile = (environ.get("USERPROFILE") or "").strip()
        if profile:
            return Path(profile)
        drive = (environ.get("HOMEDRIVE") or "").strip()
        tail = (environ.get("HOMEPATH") or "").strip()
        if drive and tail:
            return Path(drive + tail)
        home = (environ.get("HOME") or "").strip()
        return Path(home) if home else None
    home = (environ.get("HOME") or "").strip()
    return Path(home) if home else None


def user_home_dir() -> Path:
    """User home directory on both Windows (%USERPROFILE%) and macOS/Linux ($HOME)."""
    resolved = _home_from_env(dict(os.environ), os.name == "nt")
    if resolved is not None:
        return resolved
    try:
        return Path.home()
    except Exception:
        return Path(os.path.expanduser("~"))


def app_home_dir() -> Path:
    """Fixed configuration home under the user's home directory (<home>/.icewords)."""
    return user_home_dir() / APP_HOME_DIR_NAME


def legacy_app_home_dir() -> Path:
    """Previous configuration home (``hs-words`` next to the current app home)."""
    return app_home_dir().parent / LEGACY_APP_HOME_DIR_NAME


def migrate_legacy_app_home() -> bool:
    """Copy config / ui prefs / templates from ``hs-words`` to ``.icewords`` once.

    Copies file by file without overwriting anything that already exists and
    leaves the old directory untouched. Returns True when at least one file was
    copied.
    """
    dest = app_home_dir()
    source = legacy_app_home_dir()
    try:
        if not source.is_dir() or source.resolve() == dest.resolve():
            return False
    except OSError:
        return False
    migrated = False
    try:
        for item in source.iterdir():
            if item.is_file():
                target = dest / item.name
                if target.exists():
                    continue
                try:
                    dest.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)
                    migrated = True
                except OSError:
                    continue
            elif item.is_dir() and item.name == TEMPLATE_DIR_NAME:
                for tpl in item.glob("*.json"):
                    target = dest / TEMPLATE_DIR_NAME / tpl.name
                    if target.exists():
                        continue
                    try:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(tpl, target)
                        migrated = True
                    except OSError:
                        continue
    except OSError:
        return migrated
    return migrated


def user_config_dir() -> Path:
    return app_home_dir()


def user_config_path() -> Path:
    return user_config_dir() / CONFIG_FILENAME


def ui_prefs_path() -> Path:
    return user_config_dir() / UI_PREFS_FILENAME


def load_ui_preferences() -> dict:
    path = ui_prefs_path()
    if not path.is_file():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def save_ui_preferences(prefs: dict) -> Path:
    path = ui_prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {str(k): v for k, v in dict(prefs).items()}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=4)
    return path


def load_theme_id() -> str:
    """当前主题 id（如 ``light_snow``）；旧的 ``light`` / ``dark`` 值原样返回，由 UI 层兼容解析。"""
    value = str(load_ui_preferences().get("theme", "") or "").strip().lower()
    return value or "light"


def save_theme_id(theme_id: str) -> Path:
    prefs = load_ui_preferences()
    prefs["theme"] = str(theme_id or "").strip().lower() or "light"
    return save_ui_preferences(prefs)


def load_theme_for_mode(mode: str) -> str:
    """返回某模式（light/dark）上次使用的主题 id；未记录时回退为该模式别名。"""
    normalized = "dark" if str(mode or "").strip().lower() == "dark" else "light"
    by_mode = load_ui_preferences().get("theme_by_mode")
    if isinstance(by_mode, dict):
        value = str(by_mode.get(normalized, "") or "").strip().lower()
        if value:
            return value
    return normalized


def save_theme_for_mode(theme_id: str) -> Path:
    """保存当前主题，并记住该模式（浅/深）最近使用的主题，供顶栏按钮来回切换。"""
    raw = str(theme_id or "").strip().lower() or "light"
    mode = "dark" if raw == "dark" or raw.startswith("dark") else "light"
    prefs = load_ui_preferences()
    by_mode = prefs.get("theme_by_mode")
    by_mode = dict(by_mode) if isinstance(by_mode, dict) else {}
    by_mode[mode] = raw
    prefs["theme_by_mode"] = by_mode
    prefs["theme"] = raw
    return save_ui_preferences(prefs)


def load_theme_mode() -> str:
    """兼容旧接口：当前主题属于浅色还是深色。"""
    raw = load_theme_id()
    return "dark" if raw == "dark" or raw.startswith("dark") else "light"


def save_theme_mode(mode: str) -> Path:
    """兼容旧接口：按模式保存默认主题（light / dark）。"""
    normalized = "dark" if str(mode or "").strip().lower() == "dark" else "light"
    return save_theme_for_mode(normalized)


def load_nav_collapsed(default: bool = False) -> bool:
    """主界面左侧导航栏是否处于收起状态。"""
    value = load_ui_preferences().get("nav_collapsed", default)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def save_nav_collapsed(collapsed: bool) -> Path:
    prefs = load_ui_preferences()
    prefs["nav_collapsed"] = bool(collapsed)
    return save_ui_preferences(prefs)


def load_auto_check_updates(default: bool = True) -> bool:
    value = load_ui_preferences().get("auto_check_updates", default)
    if isinstance(value, bool):
        return value
    return bool(default)


def save_auto_check_updates(enabled: bool) -> Path:
    prefs = load_ui_preferences()
    prefs["auto_check_updates"] = bool(enabled)
    return save_ui_preferences(prefs)


def load_auto_download_updates(default: bool = False) -> bool:
    value = load_ui_preferences().get("auto_download_updates", default)
    if isinstance(value, bool):
        return value
    return bool(default)


def save_auto_download_updates(enabled: bool) -> Path:
    prefs = load_ui_preferences()
    prefs["auto_download_updates"] = bool(enabled)
    return save_ui_preferences(prefs)


def load_template_dir_setting() -> Optional[str]:
    value = load_ui_preferences().get("template_dir")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def save_template_dir_setting(path: Optional[str]) -> Path:
    prefs = load_ui_preferences()
    if path and str(path).strip():
        prefs["template_dir"] = str(Path(path).expanduser())
    else:
        prefs.pop("template_dir", None)
    return save_ui_preferences(prefs)


def _windows_downloads_dir() -> Optional[Path]:
    """Resolve the Windows Downloads known folder (handles redirected/localized paths)."""
    try:  # pragma: no cover - Windows only
        import ctypes
        from ctypes import wintypes

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        folder_id = _GUID(
            0x374DE290,
            0x123F,
            0x4565,
            (ctypes.c_ubyte * 8)(
                0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B
            ),
        )
        path_ptr = ctypes.c_void_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        result = shell32.SHGetKnownFolderPath(
            ctypes.byref(folder_id), 0, None, ctypes.byref(path_ptr)
        )
        if result == 0 and path_ptr.value:
            try:
                value = ctypes.wstring_at(path_ptr.value)
            finally:
                ole32 = ctypes.windll.ole32
                ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
                ole32.CoTaskMemFree(path_ptr)
            if value and value.strip():
                return Path(value)
    except Exception:
        pass
    return None


def _xdg_downloads_dir(home: Path) -> Optional[Path]:
    """Resolve the XDG Downloads directory on Linux (not applicable on Windows)."""
    if os.name == "nt":
        return None
    try:
        env_dir = (os.environ.get("XDG_DOWNLOAD_DIR") or "").strip()
        if env_dir:
            if env_dir.startswith("$HOME"):
                env_dir = str(home) + env_dir[len("$HOME"):]
            if env_dir.startswith("/"):
                return Path(env_dir)
        config_home = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
        config_dir = Path(config_home) if config_home else home / ".config"
        user_dirs = config_dir / "user-dirs.dirs"
        if user_dirs.is_file():
            for line in user_dirs.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = line.strip()
                if not stripped.startswith("XDG_DOWNLOAD_DIR="):
                    continue
                raw = stripped.split("=", 1)[1].strip().strip('"')
                if raw.startswith("$HOME"):
                    raw = str(home) + raw[len("$HOME"):]
                elif raw.startswith("~"):
                    raw = str(home) + raw[1:]
                if raw.startswith("/"):
                    return Path(raw)
    except Exception:
        pass
    return None


def user_downloads_dir() -> Path:
    """Platform Downloads directory used as the default output location."""
    home = user_home_dir()
    if os.name == "nt":
        resolved = _windows_downloads_dir()
        return resolved if resolved is not None else home / "Downloads"
    if sys.platform == "darwin":
        return home / "Downloads"
    resolved = _xdg_downloads_dir(home)
    return resolved if resolved is not None else home / "Downloads"


def default_output_dir() -> Path:
    """Default directory for formatted output files (platform Downloads folder)."""
    return user_downloads_dir()


def load_output_dir_setting() -> Optional[str]:
    value = load_ui_preferences().get("output_dir")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def save_output_dir_setting(path: Optional[str]) -> Path:
    prefs = load_ui_preferences()
    if path and str(path).strip():
        prefs["output_dir"] = str(Path(path).expanduser())
    else:
        prefs.pop("output_dir", None)
    return save_ui_preferences(prefs)


def load_preview_enabled() -> bool:
    """文档预览是否开启（设置 → 预览配置）；默认关闭，开启后列表才显示「预览」按钮。"""
    value = load_ui_preferences().get("preview_enabled", False)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def save_preview_enabled(enabled: bool) -> Path:
    prefs = load_ui_preferences()
    prefs["preview_enabled"] = bool(enabled)
    return save_ui_preferences(prefs)


def load_preview_browser() -> str:
    """预览使用的浏览器 id（"default" 表示系统默认浏览器）。"""
    value = load_ui_preferences().get("preview_browser")
    if isinstance(value, str) and value.strip():
        return value.strip().lower()
    return "default"


def save_preview_browser(browser_id: Optional[str]) -> Path:
    prefs = load_ui_preferences()
    normalized = str(browser_id or "").strip().lower()
    if not normalized or normalized == "default":
        prefs.pop("preview_browser", None)
    else:
        prefs["preview_browser"] = normalized
    return save_ui_preferences(prefs)


def load_language() -> str:
    """界面语言代码（设置 → 常规 → 语言）；默认简体中文。"""
    from ..i18n import normalize_language

    return normalize_language(load_ui_preferences().get("language"))


def save_language(language: str) -> Path:
    from ..i18n import normalize_language

    prefs = load_ui_preferences()
    prefs["language"] = normalize_language(language)
    return save_ui_preferences(prefs)


def resolved_output_dir() -> Path:
    """Effective output directory: saved setting if present, else the default."""
    setting = load_output_dir_setting()
    if setting:
        return Path(setting).expanduser()
    return default_output_dir()


def legacy_platform_config_path() -> Path:
    """Previous platformdirs location, read-only migration source."""
    return Path(_user_config_dir(APP_ID)) / CONFIG_FILENAME


def _legacy_config_candidates() -> list[Path]:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / LEGACY_CONFIG_FILENAME)
    candidates.append(Path.cwd() / LEGACY_CONFIG_FILENAME)
    package_root = Path(__file__).resolve().parents[2]
    candidates.append(package_root / LEGACY_CONFIG_FILENAME)
    unique: list[Path] = []
    for path in candidates:
        if path not in unique:
            unique.append(path)
    return unique


def normalize_loaded_config(loaded: Optional[dict], base: Optional[dict] = None) -> dict:
    """Normalize legacy keys and merge with defaults (mirrors original _apply_config rules)."""
    merged_base = dict(base or DEFAULT_CONFIG)
    if not loaded:
        return merged_base
    loaded = dict(loaded)
    if "use_custom_english_font" not in loaded and loaded.get("use_times_new_roman"):
        loaded["use_custom_english_font"] = True
        loaded.setdefault("english_font", "Times New Roman")
    if "blank_line_mode" not in loaded:
        loaded["blank_line_mode"] = WordProcessor._normalize_blank_line_mode(
            None, remove_blank_lines=loaded.get("remove_blank_lines", True)
        )
    else:
        loaded["blank_line_mode"] = WordProcessor._normalize_blank_line_mode(
            loaded.get("blank_line_mode"),
            remove_blank_lines=loaded.get("remove_blank_lines", True),
        )
    result = {**merged_base, **loaded}
    # Legacy-only keys are consumed above and dropped from the normalized schema.
    result.pop("use_times_new_roman", None)
    result.pop("remove_blank_lines", None)
    for key, default_value in merged_base.items():
        value = result.get(key)
        if value is None:
            result[key] = default_value
        elif isinstance(value, str) and not value.strip():
            result[key] = default_value
    return result


def load_initial_config() -> Tuple[dict, str]:
    """Load user config, else a legacy default_config.json, else shipped defaults.

    Returns (config, human readable source description).
    """
    user_path = user_config_path()
    if user_path.exists():
        try:
            with open(user_path, "r", encoding="utf-8") as f:
                return normalize_loaded_config(json.load(f)), tr("用户配置: {}").format(user_path)
        except Exception as exc:  # corrupted user config -> fall back
            return dict(SHIPPED_DEFAULT_CONFIG), tr("用户配置读取失败({})，使用随附默认配置").format(exc)
    legacy_path = legacy_platform_config_path()
    if legacy_path.is_file():
        try:
            with open(legacy_path, "r", encoding="utf-8") as f:
                return normalize_loaded_config(json.load(f)), tr("已迁移旧版用户配置: {}").format(legacy_path)
        except Exception:
            pass
    for candidate in _legacy_config_candidates():
        if candidate.is_file():
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    return normalize_loaded_config(json.load(f)), tr("已迁移旧版默认配置: {}").format(candidate)
            except Exception:
                continue
    return dict(SHIPPED_DEFAULT_CONFIG), tr("使用内置随附默认配置")


def save_user_config(config: dict) -> Path:
    path = user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {key: config[key] for key in DEFAULT_CONFIG if key in config}
    for key in BOOLEAN_KEYS:
        if key in config and key not in ordered:
            ordered[key] = config[key]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=4)
    return path


def save_config_file(config: dict, path: str | os.PathLike) -> None:
    ordered = {key: config[key] for key in DEFAULT_CONFIG if key in config}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=4)

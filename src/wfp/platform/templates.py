r"""Formatting templates stored as individual JSON files.

Location: ${user.home}/.icewords/template/<name>.json
(e.g. macOS /Users/<name>/.icewords/template, Windows C:\Users\<name>\.icewords\template).
"""

from __future__ import annotations

from ..i18n import tr

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..config import DEFAULT_CONFIG
from . import config_store
from .config_store import normalize_loaded_config

TEMPLATE_SUFFIX = ".json"
MAX_TEMPLATE_NAME_LEN = 40

RE_INVALID_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def default_template_dir() -> Path:
    return config_store.app_home_dir() / config_store.TEMPLATE_DIR_NAME


def template_dir() -> Path:
    """Current template directory (custom setting, else <home>/.icewords/template)."""
    custom = config_store.load_template_dir_setting()
    if custom:
        return Path(custom).expanduser()
    return default_template_dir()


def is_default_template_dir() -> bool:
    return config_store.load_template_dir_setting() is None


def set_template_dir(path: Optional[str]) -> Path:
    """Set a custom template directory; pass None/empty to restore the default."""
    if path and str(path).strip():
        config_store.save_template_dir_setting(str(Path(path).expanduser().resolve()))
    else:
        config_store.save_template_dir_setting(None)
    return template_dir()


def validate_template_name(name: Optional[str]) -> Tuple[bool, str]:
    cleaned = (name or "").strip()
    if not cleaned:
        return False, tr("模板名称不能为空。")
    if len(cleaned) > MAX_TEMPLATE_NAME_LEN:
        return False, tr("模板名称不能超过 {} 个字符。").format(MAX_TEMPLATE_NAME_LEN)
    if cleaned in (".", "..") or cleaned.endswith(".") or RE_INVALID_NAME_CHARS.search(cleaned):
        return False, tr('模板名称不能包含 < > : " / \\ | ? * 等字符，也不能以点结尾。')
    stem = cleaned.split(".")[0].upper()
    if stem in _WINDOWS_RESERVED:
        return False, tr("该名称是系统保留名称，请换一个名称。")
    return True, ""


def template_path(name: str) -> Path:
    return template_dir() / f"{name.strip()}{TEMPLATE_SUFFIX}"


def _ordered_config(config: dict) -> dict:
    return {key: config[key] for key in DEFAULT_CONFIG if key in config}


def list_templates() -> List[dict]:
    """Return all valid template files sorted by display name."""
    directory = template_dir()
    if not directory.is_dir():
        return []
    entries: List[dict] = []
    for path in sorted(directory.glob(f"*{TEMPLATE_SUFFIX}"), key=lambda p: p.name.lower()):
        if not path.is_file():
            continue
        name = path.stem
        ok, _ = validate_template_name(name)
        if not ok:
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        entries.append({"name": name, "config": normalize_loaded_config(raw), "path": path})
    return entries


def template_exists(name: str) -> bool:
    ok, _ = validate_template_name(name)
    return ok and template_path(name).is_file()


def load_template(name: str) -> Optional[dict]:
    ok, _ = validate_template_name(name)
    if not ok:
        return None
    path = template_path(name)
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    return normalize_loaded_config(raw)


def save_template(name: str, config: dict) -> Path:
    ok, message = validate_template_name(name)
    if not ok:
        raise ValueError(message)
    directory = template_dir()
    directory.mkdir(parents=True, exist_ok=True)
    middle = template_path(name)
    tmp_path = middle.with_name(middle.name + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(_ordered_config(config), handle, ensure_ascii=False, indent=4)
    os.replace(tmp_path, middle)
    return middle


def delete_template(name: str) -> bool:
    ok, _ = validate_template_name(name)
    if not ok:
        return False
    path = template_path(name)
    if not path.is_file():
        return False
    path.unlink()
    return True


def rename_template(old_name: str, new_name: str) -> bool:
    ok_old, _ = validate_template_name(old_name)
    if not ok_old:
        return False
    old_clean, new_clean = old_name.strip(), (new_name or "").strip()
    if old_clean == new_clean:
        return template_exists(old_clean)
    ok_new, message = validate_template_name(new_clean)
    if not ok_new:
        raise ValueError(message)
    old_path = template_path(old_clean)
    if not old_path.is_file():
        return False
    new_path = template_path(new_clean)
    if new_path.exists():
        raise FileExistsError(tr("已存在同名模板。"))
    old_path.rename(new_path)
    return True


def unique_template_name(base: str) -> str:
    existing = {entry["name"] for entry in list_templates()}
    candidate = base.strip() or tr("我的模板")
    if candidate not in existing:
        return candidate
    index = 2
    while f"{candidate} {index}" in existing:
        index += 1
    return f"{candidate} {index}"


def migrate_templates(source_dir: Path, destination_dir: Path, move: bool = False) -> Tuple[int, int]:
    """Copy/move valid template JSON files from one directory to another.

    Returns (migrated_count, skipped_count). Existing files in the destination
    are never overwritten.
    """
    import shutil

    source = Path(source_dir)
    destination = Path(destination_dir)
    if source.resolve() == destination.resolve() or not source.is_dir():
        return 0, 0
    destination.mkdir(parents=True, exist_ok=True)
    migrated = 0
    skipped = 0
    for path in sorted(source.glob(f"*{TEMPLATE_SUFFIX}")):
        if not path.is_file():
            continue
        ok, _ = validate_template_name(path.stem)
        if not ok:
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception:
            skipped += 1
            continue
        if not isinstance(raw, dict):
            skipped += 1
            continue
        target = destination / path.name
        if target.exists():
            skipped += 1
            continue
        if move:
            shutil.move(str(path), str(target))
        else:
            shutil.copy2(path, target)
        migrated += 1
    return migrated, skipped


def migrate_legacy_configuration() -> Dict[str, object]:
    """Migrate configuration from the previous storage locations into ~/.icewords.

    Sources:
      * previous ~/hs-words directory (config.json / ui.json / template/*.json)
      * legacy platformdirs config.json  -> <home>/.icewords/config.json (if absent)
      * legacy platformdirs templates.json -> current template directory (per entry)
      * templates in the default template directory when a custom one is active
    Existing files are never overwritten.
    """
    report: Dict[str, object] = {
        "home_migrated": False,
        "config_migrated": False,
        "templates_migrated": 0,
        "details": [],
    }
    details = report["details"]

    # 旧版配置目录 ~/hs-words -> ~/.icewords（逐文件复制，不覆盖已有文件）
    legacy_home = config_store.legacy_app_home_dir()
    if config_store.migrate_legacy_app_home():
        report["home_migrated"] = True
        details.append(tr("已从旧配置目录迁移: {} → {}").format(legacy_home, config_store.app_home_dir()))

    legacy_config = config_store.legacy_platform_config_path()
    new_config = config_store.user_config_path()
    if legacy_config.is_file() and not new_config.exists():
        try:
            new_config.parent.mkdir(parents=True, exist_ok=True)
            raw = json.loads(legacy_config.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                with open(new_config, "w", encoding="utf-8") as handle:
                    json.dump(_ordered_config(raw), handle, ensure_ascii=False, indent=4)
                report["config_migrated"] = True
                details.append(tr("已迁移旧配置: {} → {}").format(legacy_config, new_config))
        except Exception as exc:  # noqa: BLE001
            details.append(tr("旧配置迁移失败: {}").format(exc))

    # Old single-file template bundle (templates.json beside legacy config.json)
    legacy_bundle = legacy_config.with_name("templates.json")
    target_dir = template_dir()
    migrated_templates = 0
    if legacy_bundle.is_file():
        try:
            bundle = json.loads(legacy_bundle.read_text(encoding="utf-8"))
            items = bundle.get("templates") if isinstance(bundle, dict) else None
            if isinstance(items, dict):
                for name, config in items.items():
                    ok, _ = validate_template_name(str(name))
                    if not ok or not isinstance(config, dict):
                        continue
                    if template_exists(str(name)) or (target_dir / f"{str(name).strip()}{TEMPLATE_SUFFIX}").exists():
                        continue
                    save_template(str(name), normalize_loaded_config(config))
                    migrated_templates += 1
                    details.append(tr("已迁移模板: {}").format(name))
        except Exception as exc:  # noqa: BLE001
            details.append(tr("旧模板迁移失败: {}").format(exc))

    # Templates left in the default directory while a custom directory is active
    default_dir = default_template_dir()
    if target_dir.resolve() != default_dir.resolve():
        copied, skipped = migrate_templates(default_dir, target_dir, move=False)
        migrated_templates += copied
        if copied:
            details.append(tr("已从默认模板目录复制 {} 个模板到当前目录").format(copied))
        if skipped:
            details.append(tr("跳过 {} 个同名或无效模板").format(skipped))

    report["templates_migrated"] = migrated_templates
    return report

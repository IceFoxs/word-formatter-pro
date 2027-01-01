"""Single source of truth for application identity, version and about info."""

import json
import platform
import sys
from pathlib import Path
from typing import List

from .i18n import tr

__version__ = "1.0.3"

APP_NAME = "Word Formatter Pro"
APP_TITLE = "Word文档智能排版工具"
APP_BINARY_BASENAME = "WordFormatterPro"
APP_ID = "WordFormatterPro"
PROJECT_URL = "https://github.com/IceFoxs/word-formatter-pro"

SUBTITLE = "Windows / macOS / Linux 跨平台 Word 文档自动排版工具"
LICENSE_NAME = "MIT License"
LICENSE_SUMMARY = "本项目以 MIT 许可证开源，可自由使用、修改和分发；完整条款见仓库根目录 LICENSE 文件。"

# 打包构建时由打包脚本写入 {"commit": "...", "date": "YYYY-MM-DD"}；源码直接运行时不存在。
ASSETS_DIR = Path(__file__).resolve().parent / "ui" / "assets"


def platform_label() -> str:
    """当前运行平台，例如 ``macOS · arm64``、``Windows · x86-64``。"""
    machine = (platform.machine() or "").strip().lower()
    if machine in ("arm64", "aarch64"):
        arch = "arm64"
    elif machine in ("x86_64", "amd64", "x64"):
        arch = "x86-64"
    elif machine in ("i386", "i686", "x86"):
        arch = "x86"
    else:
        arch = machine or "unknown"
    if sys.platform == "darwin":
        os_name = "macOS"
    elif sys.platform.startswith("win"):
        os_name = "Windows"
    elif sys.platform.startswith("linux"):
        os_name = "Linux"
    else:
        os_name = platform.system() or sys.platform
    return f"{os_name} · {arch}"


def runtime_label() -> str:
    """运行时版本，例如 ``Python 3.12.10 · Qt 6.8.3``。"""
    label = f"Python {platform.python_version()}"
    try:  # 延迟导入，避免命令行 --version 时加载 Qt
        import PySide6

        label += f" · Qt {PySide6.__version__}"
    except Exception:  # noqa: BLE001 - Qt 不可用时只显示 Python 版本
        pass
    return label


def build_info() -> str:
    """打包构建信息（commit · 日期）；源码直接运行时返回“源码运行”。"""
    try:
        data = json.loads((ASSETS_DIR / "build_info.json").read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001 - 开发环境没有构建信息文件
        return tr("源码运行")
    commit = str(data.get("commit") or "").strip()
    date = str(data.get("date") or "").strip()
    parts = [part for part in (commit, date) if part]
    return " · ".join(parts) if parts else tr("源码运行")


def about_info_items() -> List[tuple]:
    """关于页“版本信息”卡片的（标题, 值）列表。"""
    return [
        (tr("版本"), f"v{__version__}"),
        (tr("运行平台"), platform_label()),
        (tr("构建"), build_info()),
        (tr("运行时"), runtime_label()),
    ]


def about_info_text() -> str:
    """“复制版本信息”按钮复制的多行文本。"""
    lines = [f"{APP_NAME} v{__version__}"]
    lines.extend(f"{caption}：{value}" for caption, value in about_info_items())
    return "\n".join(lines)


__all__ = [
    "__version__",
    "APP_NAME",
    "APP_TITLE",
    "APP_BINARY_BASENAME",
    "APP_ID",
    "PROJECT_URL",
    "SUBTITLE",
    "LICENSE_NAME",
    "LICENSE_SUMMARY",
    "platform_label",
    "runtime_label",
    "build_info",
    "about_info_items",
    "about_info_text",
]

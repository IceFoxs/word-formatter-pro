"""High-fidelity DOCX preview rendered offline by docx-preview in the system browser.

Why not embed Qt WebEngine: QtWebEngineCore bundles Chromium (~286 MB binary +
~44 MB locales + QtQuick/QtQml dependencies), which grew the app bundle from
~110 MB to ~600 MB and spawns a separate renderer process per preview. Instead
we generate a self-contained local HTML page (docx-preview + jszip are bundled in
`assets/preview`) and open it in the user's default browser: same rendering
quality, zero extra package size and no additional memory in the app process.
"""

from __future__ import annotations

import base64
import html
import json
import os
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from ..platform.browsers import (
    browser_display_name,
    detect_browsers,
    find_browser,
    launch_browser,
)
from ..i18n import tr
from .theme import ASSETS_DIR

PREVIEW_ASSETS_DIR = ASSETS_DIR / "preview"
PREVIEW_HTML_PATH = PREVIEW_ASSETS_DIR / "preview.html"
_PREVIEW_JS = ("jszip.min.js", "docx-preview.min.js")
# 固定缓存目录：每次预览覆盖同一个 preview.html，避免临时文件越积越多
PREVIEW_CACHE_DIR = Path(tempfile.gettempdir()) / "wfp-preview"

_BOOTSTRAP_SCRIPT = """<script>
(function () {
  var b64 = window.__wfpDocxBase64 || "";
  if (!window.wfpPreview || !b64) { return; }
  var binary = atob(b64);
  var bytes = new Uint8Array(binary.length);
  for (var i = 0; i < binary.length; i++) { bytes[i] = binary.charCodeAt(i); }
  window.__wfpDocxBase64 = "";
  window.wfpPreview.renderBuffer(bytes.buffer);
})();
</script>"""


@dataclass(frozen=True)
class PreviewSupport:
    """Result of the system-capability probe for browser-based preview."""

    supported: bool
    reason: str = ""


def _has_default_browser() -> bool:
    """Platform-specific check that a program able to open a local HTML file exists."""
    if sys.platform == "darwin":
        return os.path.exists("/usr/bin/open")
    if sys.platform.startswith("win"):
        # 默认浏览器通过 http 协议处理器注册；缺失时 ShellExecute 无法打开页面
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"http\shell\open\command") as key:
                winreg.QueryValue(key, None)
            return True
        except OSError:
            return False
    # Linux / BSD：需要图形会话，并且存在 xdg-open / gio / sensible-browser / $BROWSER 之一
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    return bool(
        shutil.which("xdg-open")
        or shutil.which("gio")
        or shutil.which("sensible-browser")
        or os.environ.get("BROWSER")
    )


def detect_preview_support() -> PreviewSupport:
    """Probe whether this machine can render + open the offline preview page."""
    for required in (PREVIEW_HTML_PATH, *(PREVIEW_ASSETS_DIR / n for n in _PREVIEW_JS)):
        if not required.is_file():
            return PreviewSupport(False, tr("缺少预览渲染资源"))
    temp_root = Path(tempfile.gettempdir())
    if not temp_root.is_dir() or not os.access(temp_root, os.W_OK):
        return PreviewSupport(False, tr("临时目录不可写，无法生成预览页"))
    if not _has_default_browser() and not detect_browsers():
        if sys.platform == "darwin":
            return PreviewSupport(False, tr("系统未找到文件打开程序"))
        if sys.platform.startswith("win"):
            return PreviewSupport(False, tr("系统未检测到默认浏览器，也未找到已安装的浏览器"))
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return PreviewSupport(False, tr("当前无图形桌面环境"))
        return PreviewSupport(False, tr("系统未检测到可用浏览器"))
    return PreviewSupport(True)


@lru_cache(maxsize=1)
def preview_support() -> PreviewSupport:
    """Cached capability result for UI enable/disable decisions."""
    return detect_preview_support()


def is_previewable_docx(path: str) -> bool:
    """Only .docx files can be previewed (legacy .doc/.wps need conversion first)."""
    return str(path).lower().endswith(".docx") and Path(path).is_file()


def preview_file_url(path: str) -> str:
    return QUrl.fromLocalFile(os.path.abspath(str(path))).toString()


def preview_html_url() -> QUrl:
    return QUrl.fromLocalFile(str(PREVIEW_HTML_PATH))


def _js_string(value: str) -> str:
    # 避免文件名中的 </script> 提前闭合内联脚本
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def build_preview_html(path: str) -> str:
    """Return a self-contained preview page with the docx embedded as base64.

    Browsers block `fetch(file://...)` from a `file://` page (opaque origin), so the
    document is inlined instead of referenced — no local HTTP server is needed.
    """
    docx_path = Path(path)
    if not PREVIEW_HTML_PATH.is_file():
        raise RuntimeError(tr("缺少预览渲染资源（preview.html），请重新安装软件"))
    template = PREVIEW_HTML_PATH.read_text(encoding="utf-8")
    name = docx_path.name
    encoded = base64.b64encode(docx_path.read_bytes()).decode("ascii")
    injected = (
        f'<script>window.__wfpDocxBase64 = "{encoded}"; '
        f"window.__wfpDocxName = {_js_string(name)}; "
        f"document.title = {_js_string(tr('{} - 文档预览').format(name))};</script>\n"
        + _BOOTSTRAP_SCRIPT
    )
    page = template.replace(
        "<title>文档预览</title>", f"<title>{html.escape(name)}</title>", 1
    )
    marker = "</body>"
    index = page.rfind(marker)
    if index == -1:
        return page + injected
    return page[:index] + injected + "\n" + page[index:]


def write_preview_page(path: str) -> Path:
    """Write the preview page (and copy JS libs once) into the preview cache dir."""
    cache = Path(PREVIEW_CACHE_DIR)
    cache.mkdir(parents=True, exist_ok=True)
    for name in _PREVIEW_JS:
        src = PREVIEW_ASSETS_DIR / name
        dst = cache / name
        try:
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                shutil.copyfile(src, dst)
        except OSError:
            if not dst.exists():
                raise
    target = cache / "preview.html"
    tmp = cache / f"preview.{os.getpid()}.tmp"
    tmp.write_text(build_preview_html(path), encoding="utf-8")
    os.replace(tmp, target)
    return target


def open_docx_preview(path: str, browser_id: Optional[str] = None) -> Path:
    """Generate the offline preview page and open it in the chosen browser.

    ``browser_id`` selects a specific installed browser (see
    :mod:`wfp.platform.browsers`); empty/"default" uses the system default
    browser via the OS opener.
    """
    support = preview_support()
    if not support.supported:
        raise RuntimeError(tr(support.reason) if support.reason else tr("当前系统不支持文档预览"))
    page = write_preview_page(path)
    url = QUrl.fromLocalFile(str(page))
    # 加版本参数，避免浏览器复用旧 preview.html 的缓存
    url.setQuery(f"v={time.time_ns()}")
    browser = find_browser(browser_id)
    if browser is not None:
        if not launch_browser(browser, url.toString()):
            raise RuntimeError(tr("无法使用 {} 打开预览页").format(browser.name))
        return page
    if not QDesktopServices.openUrl(url):
        raise RuntimeError(tr("无法调用系统默认浏览器打开预览页"))
    return page


def preview_browser_label(browser_id: Optional[str]) -> str:
    """Display label for the chosen preview browser (used in tooltips/logs)."""
    return browser_display_name(browser_id)

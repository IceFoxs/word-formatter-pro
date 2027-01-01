"""DOCX 高保真预览（docx-preview 离线生成页面 + 系统浏览器打开）测试。"""

from __future__ import annotations

import base64
from pathlib import Path

from wfp.ui import preview_dialog as pd
from wfp.ui.theme import build_stylesheet


class TestPreviewAssets:
    def test_preview_shell_and_libraries_are_bundled(self):
        assert pd.PREVIEW_HTML_PATH.is_file()
        for name in (
            "docx-preview.min.js",
            "jszip.min.js",
            "LICENSE-docx-preview.txt",
            "LICENSE-jszip.txt",
        ):
            assert (pd.PREVIEW_ASSETS_DIR / name).is_file(), name
        assert (pd.PREVIEW_ASSETS_DIR / "docx-preview.min.js").stat().st_size > 20_000
        assert (pd.PREVIEW_ASSETS_DIR / "jszip.min.js").stat().st_size > 20_000

    def test_preview_shell_exposes_render_zoom_theme_and_font_fallback(self):
        html = pd.PREVIEW_HTML_PATH.read_text(encoding="utf-8")
        assert "jszip.min.js" in html
        assert "docx-preview.min.js" in html
        assert "docx.renderAsync" in html
        assert "FONT_FALLBACK_RULES" in html
        assert "enhanceFonts" in html
        assert "applyTheme" in html
        assert "fitWidth" in html
        assert "zoomStep" in html
        # 浏览器预览入口：接收内存中的 ArrayBuffer 渲染
        assert "function renderBuffer(" in html
        assert "renderBuffer: renderBuffer" in html
        # 长节按页高自动分页（含跨页表格按行拆分），分页指标可查询
        assert "function paginateContainer(" in html
        assert "function paginateSection(" in html
        assert "function placeTable(" in html
        assert "MAX_PAGES_PER_SECTION" in html
        assert "getPaginateMs" in html
        assert "window.wfpPreview = {" in html
        # 不访问网络：预览页只加载本地脚本，图片以 base64 或无外部 URL 处理
        assert "http://" not in html and "https://" not in html

    def test_preview_module_has_no_webengine_dependency(self):
        # 不再引入 Qt WebEngine（Chromium 核心会让安装包膨胀到 ~600MB）
        assert not hasattr(pd, "QWebEngineView")
        assert not hasattr(pd, "DocxPreviewDialog")
        source = Path(pd.__file__).read_text(encoding="utf-8")
        assert "from PySide6.QtWebEngine" not in source

    def test_preview_styles_are_themed(self):
        qss = build_stylesheet("light_snow")
        assert "QDialog#DocxPreviewDialog {\n    background: palette(alternate-base);" in qss
        assert "QFrame#PreviewFrame {\n    background: palette(window);" in qss
        assert "QLabel#PreviewTitle" in qss and "QLabel#PreviewStatus" in qss


class TestPreviewHelpers:
    def test_only_existing_docx_is_previewable(self, tmp_path):
        docx = tmp_path / "demo.docx"
        docx.write_bytes(b"x")
        upper = tmp_path / "DEMO.DOCX"
        upper.write_bytes(b"x")
        legacy = tmp_path / "demo.doc"
        legacy.write_bytes(b"x")
        wps = tmp_path / "demo.wps"
        wps.write_bytes(b"x")
        txt = tmp_path / "demo.txt"
        txt.write_text("x", encoding="utf-8")
        folder = tmp_path / "folder.docx"
        folder.mkdir()

        assert pd.is_previewable_docx(str(docx)) is True
        assert pd.is_previewable_docx(str(upper)) is True
        assert pd.is_previewable_docx(str(legacy)) is False
        assert pd.is_previewable_docx(str(wps)) is False
        assert pd.is_previewable_docx(str(txt)) is False
        assert pd.is_previewable_docx(str(folder)) is False
        assert pd.is_previewable_docx(str(tmp_path / "missing.docx")) is False

    def test_file_url_is_local_and_handles_unicode_names(self, tmp_path):
        target = tmp_path / "示例 文档.docx"
        target.write_bytes(b"x")
        url = pd.preview_file_url(str(target))
        assert url.startswith("file://")
        assert url.endswith(".docx")
        html_url = pd.preview_html_url()
        assert html_url.isLocalFile()
        assert html_url.toLocalFile().endswith("preview.html")


class TestPreviewPageBuilder:
    def test_build_preview_html_embeds_document_and_title(self, tmp_path):
        target = tmp_path / "示例 & 文档.docx"
        payload = b"fake-docx-payload"
        target.write_bytes(payload)
        page = pd.build_preview_html(str(target))
        encoded = base64.b64encode(payload).decode("ascii")
        assert f'window.__wfpDocxBase64 = "{encoded}"' in page
        assert "renderBuffer(bytes.buffer)" in page
        assert "<title>示例 &amp; 文档.docx</title>" in page
        assert 'window.__wfpDocxName = "示例 & 文档.docx"' in page
        # 注入内容位于 </body> 之前，确保 wfpPreview 已定义后再启动渲染
        assert page.rfind("renderBuffer(bytes.buffer)") < page.rfind("</body>")

    def test_js_string_escapes_script_breakouts(self):
        # 文件名可能包含引号或 </script>，必须安全嵌入内联脚本
        escaped = pd._js_string('a"b</script>.docx')
        assert escaped.startswith('"') and escaped.endswith('"')
        assert '\\"' in escaped
        assert "</script>" not in escaped
        assert "<\\/script>" in escaped

    def test_build_preview_html_reports_missing_assets(self, tmp_path, monkeypatch):
        target = tmp_path / "demo.docx"
        target.write_bytes(b"x")
        monkeypatch.setattr(pd, "PREVIEW_HTML_PATH", tmp_path / "missing.html")
        try:
            pd.build_preview_html(str(target))
        except RuntimeError as exc:
            assert "缺少预览渲染资源" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("expected RuntimeError")

    def test_write_preview_page_reuses_cache_dir(self, tmp_path, monkeypatch):
        cache = tmp_path / "cache"
        monkeypatch.setattr(pd, "PREVIEW_CACHE_DIR", cache)
        target = tmp_path / "demo.docx"
        target.write_bytes(b"docx-bytes")
        page = pd.write_preview_page(str(target))
        assert page == cache / "preview.html"
        assert page.is_file()
        assert base64.b64encode(b"docx-bytes").decode("ascii") in page.read_text(encoding="utf-8")
        for name in pd._PREVIEW_JS:
            assert (cache / name).is_file()
        # 再次写入同一路径，文件被覆盖且不残留临时文件
        target.write_bytes(b"second")
        page2 = pd.write_preview_page(str(target))
        assert page2 == page
        assert base64.b64encode(b"second").decode("ascii") in page.read_text(encoding="utf-8")
        assert not list(cache.glob("*.tmp"))


class TestPreviewCapability:
    def test_supported_when_assets_exist_and_browser_available(self, monkeypatch):
        monkeypatch.setattr(pd, "_has_default_browser", lambda: True)
        support = pd.detect_preview_support()
        assert support.supported is True
        assert support.reason == ""

    def test_supported_when_only_installed_browser_is_detected(self, monkeypatch):
        from wfp.platform.browsers import Browser

        monkeypatch.setattr(pd, "_has_default_browser", lambda: False)
        monkeypatch.setattr(
            pd, "detect_browsers", lambda: [Browser("chrome", "Google Chrome", "/x/chrome")]
        )
        support = pd.detect_preview_support()
        assert support.supported is True

    def test_unsupported_when_assets_missing(self, tmp_path, monkeypatch):
        monkeypatch.setattr(pd, "PREVIEW_HTML_PATH", tmp_path / "missing.html")
        support = pd.detect_preview_support()
        assert support.supported is False
        assert "资源" in support.reason

    def test_unsupported_without_browser_on_graphical_linux(self, monkeypatch):
        monkeypatch.setattr(pd, "_has_default_browser", lambda: False)
        monkeypatch.setattr(pd, "detect_browsers", lambda: [])
        monkeypatch.setattr(pd.sys, "platform", "linux")
        monkeypatch.setenv("DISPLAY", ":0")
        support = pd.detect_preview_support()
        assert support.supported is False
        assert "浏览器" in support.reason

    def test_unsupported_in_headless_linux(self, monkeypatch):
        monkeypatch.setattr(pd, "_has_default_browser", lambda: False)
        monkeypatch.setattr(pd, "detect_browsers", lambda: [])
        monkeypatch.setattr(pd.sys, "platform", "linux")
        monkeypatch.delenv("DISPLAY", raising=False)
        monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
        support = pd.detect_preview_support()
        assert support.supported is False
        assert "桌面环境" in support.reason

    def test_linux_browser_probe_checks_launchers(self, monkeypatch):
        monkeypatch.setattr(pd.sys, "platform", "linux")
        monkeypatch.setenv("DISPLAY", ":0")
        monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
        monkeypatch.delenv("BROWSER", raising=False)
        monkeypatch.setattr(pd.shutil, "which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)
        assert pd._has_default_browser() is True
        monkeypatch.setattr(pd.shutil, "which", lambda name: None)
        assert pd._has_default_browser() is False
        monkeypatch.setenv("BROWSER", "firefox")
        assert pd._has_default_browser() is True

    def test_open_docx_preview_refuses_when_unsupported(self, tmp_path, monkeypatch):
        target = tmp_path / "demo.docx"
        target.write_bytes(b"x")
        monkeypatch.setattr(pd, "preview_support", lambda: pd.PreviewSupport(False, "无可用浏览器"))
        try:
            pd.open_docx_preview(str(target))
        except RuntimeError as exc:
            assert "无可用浏览器" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("expected RuntimeError")


class TestPreviewBrowserLaunch:
    def _prepare(self, tmp_path, monkeypatch):
        target = tmp_path / "demo.docx"
        target.write_bytes(b"docx")
        cache = tmp_path / "cache"
        monkeypatch.setattr(pd, "preview_support", lambda: pd.PreviewSupport(True))
        monkeypatch.setattr(pd, "write_preview_page", lambda path: cache / "preview.html")
        return target

    def test_open_uses_selected_browser_when_installed(self, tmp_path, monkeypatch):
        from wfp.platform.browsers import Browser

        target = self._prepare(tmp_path, monkeypatch)
        chrome = Browser("chrome", "Google Chrome", "/Applications/Google Chrome.app")
        launched = []
        monkeypatch.setattr(pd, "find_browser", lambda bid: chrome if bid == "chrome" else None)
        monkeypatch.setattr(
            pd, "launch_browser", lambda browser, url: launched.append((browser, url)) or True
        )
        opened = []
        monkeypatch.setattr(
            pd.QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url) or True)
        )

        page = pd.open_docx_preview(str(target), browser_id="chrome")
        assert page == tmp_path / "cache" / "preview.html"
        assert len(launched) == 1
        browser, url = launched[0]
        assert browser is chrome
        assert url.startswith("file://") and "preview.html" in url and "?v=" in url
        assert opened == []

    def test_open_falls_back_to_system_default(self, tmp_path, monkeypatch):
        target = self._prepare(tmp_path, monkeypatch)
        monkeypatch.setattr(pd, "find_browser", lambda bid: None)
        launched = []
        monkeypatch.setattr(
            pd, "launch_browser", lambda browser, url: launched.append(url) or True
        )
        opened = []
        monkeypatch.setattr(
            pd.QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url) or True)
        )
        pd.open_docx_preview(str(target), browser_id="default")
        assert launched == []
        assert len(opened) == 1 and "preview.html" in opened[0].toString()

    def test_open_reports_error_when_selected_browser_fails(self, tmp_path, monkeypatch):
        from wfp.platform.browsers import Browser

        target = self._prepare(tmp_path, monkeypatch)
        chrome = Browser("chrome", "Google Chrome", "/Applications/Google Chrome.app")
        monkeypatch.setattr(pd, "find_browser", lambda bid: chrome)
        monkeypatch.setattr(pd, "launch_browser", lambda browser, url: False)
        try:
            pd.open_docx_preview(str(target), browser_id="chrome")
        except RuntimeError as exc:
            assert "Google Chrome" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("expected RuntimeError")

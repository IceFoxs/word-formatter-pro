"""DOCX 高保真预览（docx-preview + WebEngine）的非 GUI 资源与辅助函数测试。"""

from __future__ import annotations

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
        # 长节按页高自动分页（含跨页表格按行拆分），分页指标可查询
        assert "function paginateContainer(" in html
        assert "function paginateSection(" in html
        assert "function placeTable(" in html
        assert "MAX_PAGES_PER_SECTION" in html
        assert "getPaginateMs" in html
        assert "window.wfpPreview = {" in html
        # 不访问网络：预览页只加载本地脚本，图片以 base64 或无外部 URL 处理
        assert "http://" not in html and "https://" not in html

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

    def test_webengine_availability_is_reported_explicitly(self):
        # 该变量要么是 None（可用），要么是导入错误说明（不支持时优雅降级）
        assert pd.WEBENGINE_IMPORT_ERROR is None or isinstance(pd.WEBENGINE_IMPORT_ERROR, str)

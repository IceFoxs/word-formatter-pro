"""应用内 Markdown 展示（mistune 转 HTML + Qt 富文本渲染）测试。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QColor, QTextTable
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from wfp.ui.app import create_app
from wfp.ui.markdown_view import (
    MarkdownView,
    build_markdown_stylesheet,
    linkify_bare_urls,
    render_markdown_html,
)
from wfp.ui.theme import apply_theme, tokens_for


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = create_app([])
    return app


class TestMarkdownPipeline:
    def test_linkify_bare_urls_handles_cjk_punctuation_and_existing_links(self):
        text = "**完整更新**：https://example.test/a。（见 [文档](https://example.test/b)）"
        assert (
            linkify_bare_urls(text)
            == "**完整更新**：<https://example.test/a>。（见 [文档](https://example.test/b)）"
        )
        assert linkify_bare_urls("<https://example.test/a>") == "<https://example.test/a>"

    def test_linkify_skips_code_fences_and_inline_code(self):
        fenced = "```\nhttps://example.test/a\n```"
        assert linkify_bare_urls(fenced) == fenced
        inline = "运行 `curl https://example.test/a` 查看"
        assert linkify_bare_urls(inline) == inline

    def test_render_markdown_html_supports_gfm_blocks(self):
        html = render_markdown_html(
            "## 标题\n\n- 列表 **粗体** `code` [链接](https://example.test/doc) ~~旧~~\n\n"
            "```python\nprint(1)\n```\n\n"
            "| 列A | 列B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "> 引用\n"
        )
        assert "<h2>标题</h2>" in html
        assert "<strong>粗体</strong>" in html
        assert "<code>code</code>" in html
        assert '<a href="https://example.test/doc">链接</a>' in html
        assert "<del>旧</del>" in html
        assert '<pre><code class="language-python">' in html
        assert "<table>" in html and "<th>列A</th>" in html and "<td>1</td>" in html
        assert "<blockquote>" in html

    def test_render_escapes_raw_html(self):
        html = render_markdown_html("<script>alert(1)</script>\n\n**说明**")
        assert "<script>" not in html
        assert "&lt;script&gt;" in html
        assert "<strong>说明</strong>" in html

    def test_stylesheet_follows_theme_tokens(self):
        light = tokens_for("light_snow")
        css = build_markdown_stylesheet("light_snow")
        assert light["text_body"] in css
        assert light["primary"] in css
        assert light["surface_muted"] in css
        dark = tokens_for("dark")
        dark_css = build_markdown_stylesheet("dark")
        assert dark["primary"] in dark_css
        assert dark["text_body"] in dark_css
        assert light["primary"] not in dark_css


class TestMarkdownView:
    @pytest.fixture(autouse=True)
    def _reset_theme(self, qapp):
        apply_theme(qapp, "light_snow")
        yield
        apply_theme(qapp, "light_snow")

    def _show_view(self, qapp, text: str, width: int = 520) -> MarkdownView:
        view = MarkdownView()
        view.resize(width, 120)
        view.show()
        view.setMarkdown(text)
        qapp.processEvents()
        return view

    def test_table_after_code_block_has_no_extra_empty_cell(self, qapp):
        # 回归：Qt 自带 Markdown 导入器在代码块后接表格时，会在首格多出一个空段落
        view = self._show_view(
            qapp,
            "```\nx\n```\n\n| 功能 | 状态 |\n| --- | --- |\n| 标题 | 已支持 |",
        )
        doc = view.document()
        tables = [f for f in doc.rootFrame().childFrames() if isinstance(f, QTextTable)]
        assert len(tables) == 1
        table = tables[0]
        cell = table.cellAt(0, 0)
        blocks = []
        block = doc.findBlock(cell.firstPosition())
        while block.isValid() and block.position() < cell.lastPosition():
            blocks.append(block.text())
            block = block.next()
        assert blocks == ["功能"]
        assert table.cellAt(0, 1).firstCursorPosition().block().text() == "状态"
        view.close()
        view.deleteLater()

    def test_text_and_markdown_accessors(self, qapp):
        source = "## 标题\n\n- **要点**"
        view = self._show_view(qapp, source)
        assert view.markdown() == source
        assert view.text() == "标题\n要点"
        view.close()
        view.deleteLater()

    def test_links_use_theme_primary_and_recolor_on_theme_switch(self, qapp):
        view = self._show_view(
            qapp, "查看 [文档](https://example.test/doc) 与 https://example.test/bare"
        )

        def anchors():
            found = []
            block = view.document().begin()
            while block.isValid():
                iterator = block.begin()
                while not iterator.atEnd():
                    fragment = iterator.fragment()
                    if fragment.isValid() and fragment.charFormat().isAnchor():
                        found.append(
                            (
                                fragment.text(),
                                fragment.charFormat().anchorHref(),
                                fragment.charFormat().foreground().color().name().lower(),
                            )
                        )
                    iterator += 1
                block = block.next()
            return found

        links = anchors()
        assert [(text, href) for text, href, _ in links] == [
            ("文档", "https://example.test/doc"),
            ("https://example.test/bare", "https://example.test/bare"),
        ]
        light_primary = QColor(tokens_for("light_snow")["primary"]).name().lower()
        assert all(color == light_primary for _, _, color in links)

        apply_theme(qapp, "dark")
        qapp.processEvents()
        dark_primary = QColor(tokens_for("dark")["primary"]).name().lower()
        assert all(color == dark_primary for _, _, color in anchors())
        view.close()
        view.deleteLater()

    def test_height_fits_content_and_grows_when_narrower(self, qapp):
        import math

        sentence = "这是一条比较长的更新说明文字，用来验证按宽度自动换行后高度会随之变化"
        text = "\n".join(f"- 第 {i} 条：{sentence} **加粗** `代码`" for i in range(12))
        view = self._show_view(qapp, text, width=560)
        margins = view.viewportMargins()
        doc_height = view.document().documentLayout().documentSize().height()
        assert view.height() == pytest.approx(
            math.ceil(doc_height) + margins.top() + margins.bottom(), abs=1
        )
        assert view.verticalScrollBar().maximum() == 0
        wide_height = view.height()

        view.resize(340, view.height())
        QTest.qWait(30)
        assert view.height() > wide_height
        assert view.verticalScrollBar().maximum() == 0
        view.close()
        view.deleteLater()

    def test_clear_resets_content(self, qapp):
        view = self._show_view(qapp, "**粗体**")
        view.clear()
        assert view.markdown() == ""
        assert view.text() == ""
        view.close()
        view.deleteLater()

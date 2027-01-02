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
        assert light["text_muted"] in css
        assert light["text_strong"] in css
        assert light["primary"] in css
        assert light["surface_muted"] in css
        dark = tokens_for("dark")
        dark_css = build_markdown_stylesheet("dark")
        assert dark["primary"] in dark_css
        assert dark["text_muted"] in dark_css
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

        view.resize(300, view.height())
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


class TestMarkdownStyle:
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

    def test_single_newline_renders_as_line_break(self, qapp):
        # 回归：GitHub Release 说明里 ``* 条目`` 下一行直接写 ``**Full Changelog**: ...``
        # 不再被并到同一行，而是按源码换行显示
        source = "* **优化示例**\n**Full Changelog**: https://example.test/compare/v1.0.0...v1.0.1"
        html = render_markdown_html(source)
        assert "<br />" in html
        view = self._show_view(qapp, source)
        block = view.document().begin()
        text = block.text()
        assert text.startswith("•")
        # 块内换行在 QTextBlock 里是 U+2028 行分隔符，并强制从该处分出新的 QTextLine。
        # 不直接断言总行数：不同平台字体宽度会让长 URL 自动折行，行数随环境变化。
        marker = text.find("Full Changelog")
        assert marker > 0
        assert text[marker - 1] == "\u2028"
        layout = block.layout()
        line_starts = {layout.lineAt(i).textStart() for i in range(layout.lineCount())}
        assert marker in line_starts
        assert "优化示例" in view.text()
        assert "Full Changelog" in view.text()
        view.close()
        view.deleteLater()

    def test_list_items_use_custom_small_bullet_and_hanging_indent(self, qapp):
        from PySide6.QtGui import QTextListFormat

        view = self._show_view(qapp, "- **要点**\n- 第二项")
        doc = view.document()
        blocks = []
        block = doc.begin()
        while block.isValid():
            blocks.append(block)
            block = block.next()
        assert len(blocks) == 2
        for block in blocks:
            text_list = block.textList()
            assert text_list is not None
            assert text_list.format().style() == QTextListFormat.Style.ListStyleUndefined
            assert block.blockFormat().textIndent() < 0
            assert block.text().startswith("•")
        assert view.text() == "要点\n第二项"
        view.close()
        view.deleteLater()

    def test_ordered_list_keeps_numbering_and_text_accessor_strips_markers(self, qapp):
        view = self._show_view(qapp, "1. 第一步\n2. 第二步")
        blocks = []
        block = view.document().begin()
        while block.isValid():
            blocks.append(block)
            block = block.next()
        assert blocks[0].text().startswith("1.")
        assert blocks[1].text().startswith("2.")
        assert view.text() == "第一步\n第二步"
        view.close()
        view.deleteLater()

    def test_list_marker_color_follows_theme_body_color(self, qapp):
        view = self._show_view(qapp, "- 要点")
        block = view.document().begin()
        iterator = block.begin()
        fragment = iterator.fragment()
        expected = QColor(tokens_for("light_snow")["text_muted"]).name().lower()
        assert fragment.charFormat().foreground().color().name().lower() == expected
        view.close()
        view.deleteLater()

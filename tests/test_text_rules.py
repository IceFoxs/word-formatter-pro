"""Tests for text normalization: punctuation, markdown, blank lines."""

from __future__ import annotations

import pytest

from wfp.engine.core import (
    BLANK_LINE_MODE_DELETE_SINGLE,
    BLANK_LINE_MODE_KEEP_SINGLE,
    BLANK_LINE_MODE_PRESERVE,
    WordProcessor,
)


class TestSymbolNormalization:
    def test_keeps_decimal_numbers(self):
        assert WordProcessor._normalize_symbols_in_text("你好,世界.") == "你好，世界。"
        assert WordProcessor._normalize_symbols_in_text("3.14 是 pi") == "3.14 是 pi"

    def test_ellipsis_and_quotes(self):
        assert WordProcessor._normalize_symbols_in_text('他说"你好"...') == "他说“你好”……"
        assert WordProcessor._normalize_symbols_in_text("version 1.2") == "version 1.2"

    def test_non_chinese_text_untouched(self):
        text = "hello,world. 1,000 items"
        assert WordProcessor._normalize_symbols_in_text(text) == text

    def test_latin_protected_punctuation(self):
        # comma / period directly after ASCII digit or letter must stay half-width
        assert WordProcessor._normalize_symbols_in_text("值为 1,000 元") == "值为 1,000 元"
        assert WordProcessor._normalize_symbols_in_text("调用 hello, 世界") == "调用 hello, 世界"

    def test_bracket_normalization(self):
        assert WordProcessor._normalize_symbols_in_text("这是(测试)内容") == "这是（测试）内容"
        assert WordProcessor._normalize_symbols_in_text("这是[测试]内容") == "这是［测试］内容"
        # content without Chinese is left alone
        assert WordProcessor._normalize_symbols_in_text("见(3)项") == "见(3)项"
        # followed/preceded by latin char is left alone
        assert WordProcessor._normalize_symbols_in_text("abc(中文)") == "abc(中文)"
        assert WordProcessor._normalize_symbols_in_text("(中文)abc") == "(中文)abc"

    def test_single_quotes_skip_inner_latin(self):
        # don't / it's inside latin context should not be paired
        assert WordProcessor._normalize_symbols_in_text("don't 修改") == "don't 修改"

    def test_ellipsis_run_kept_after_digits(self):
        assert WordProcessor._normalize_symbols_in_text("编号 12...") == "编号 12..."
        assert WordProcessor._normalize_symbols_in_text("等等...") == "等等……"


class TestMarkdownCleaning:
    def test_markdown_cleaning(self):
        raw = "# 标题\n**粗体** 和 [链接](https://example.com)\n![图片](a.png)\n> 引用"
        cleaned = WordProcessor._clean_markdown(raw)
        assert cleaned == "标题\n粗体 和 链接\n图片\n引用"

    def test_preserves_source_numeric_numbering(self):
        raw = (
            "一、登录\n\n1. 打开软件\n2. 完成登录\n\n（一）首页搜索\n\n"
            "1. 输入关键词\n2. 点击院校\n1.2.3 小节号保持原样"
        )
        assert WordProcessor._clean_markdown(raw) == raw

    def test_cleans_bold_lists_code_and_rules(self):
        raw = "- **项目一**\n---\n`code` 和 __粗体__"
        cleaned = WordProcessor._clean_markdown(raw)
        assert "**" not in cleaned
        assert "`" not in cleaned
        assert "__" not in cleaned
        assert "项目一" in cleaned
        assert cleaned.split("\n")[1] == ""


class TestBlankLines:
    def test_delete_single_blank_line_and_compress_multiple(self):
        text = "a\n\nb\n\n\nc"
        assert WordProcessor._remove_blank_lines_from_text(text) == "a\nb\n\nc"

    def test_keep_single_blank_line_and_compress_multiple(self):
        text = "a\n\nb\n\n\nc"
        assert WordProcessor._remove_blank_lines_from_text(text, keep_single_blank_lines=True) == "a\n\nb\n\nc"

    def test_blank_line_mode_aliases(self):
        assert WordProcessor._normalize_blank_line_mode("preserve") == BLANK_LINE_MODE_PRESERVE
        assert WordProcessor._normalize_blank_line_mode("delete_single") == BLANK_LINE_MODE_DELETE_SINGLE
        assert WordProcessor._normalize_blank_line_mode("keep_single") == BLANK_LINE_MODE_KEEP_SINGLE
        assert WordProcessor._normalize_blank_line_mode("remove_single") == BLANK_LINE_MODE_DELETE_SINGLE
        assert WordProcessor._normalize_blank_line_mode("compress") == BLANK_LINE_MODE_KEEP_SINGLE
        assert WordProcessor._normalize_blank_line_mode("none") == BLANK_LINE_MODE_PRESERVE

    def test_edge_blank_lines(self):
        # leading / trailing blank runs
        assert WordProcessor._remove_blank_lines_from_text("\n\n\na\n\n") == "\na\n"
        assert WordProcessor._remove_blank_lines_from_text("\n\n\na\n\n", True) == "\na\n"
        assert WordProcessor._remove_blank_lines_from_text("a") == "a"
        assert WordProcessor._remove_blank_lines_from_text("") == ""

    def test_processor_preserve_mode_leaves_text_unchanged(self):
        processor = WordProcessor({"blank_line_mode": BLANK_LINE_MODE_PRESERVE})
        text = "a\n\nb\n\n\nc"
        assert processor._normalize_text_blank_lines(text) == text

    @pytest.mark.parametrize(
        "mode,expected",
        [
            (BLANK_LINE_MODE_DELETE_SINGLE, "a\nb\n\nc"),
            (BLANK_LINE_MODE_KEEP_SINGLE, "a\n\nb\n\nc"),
            (BLANK_LINE_MODE_PRESERVE, "a\n\nb\n\n\nc"),
        ],
    )
    def test_processor_modes(self, mode, expected):
        processor = WordProcessor({"blank_line_mode": mode})
        assert processor._normalize_text_blank_lines("a\n\nb\n\n\nc") == expected

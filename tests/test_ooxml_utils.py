"""OOXML helpers, table helper statics, temp files, legacy conversion, config store."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement

from helpers import make_simple_docx, sha256
from wfp import platform as wfp_platform
from wfp.config import (
    BLANK_LINE_MODE_KEEP_SINGLE,
    DEFAULT_CONFIG,
    SHIPPED_DEFAULT_CONFIG,
)
from wfp.engine.core import (
    LegacyConversionUnavailable,
    WordProcessor,
)
from wfp.platform import config_store


class TestOoxmlProtection:
    def test_ooxml_element_detection(self):
        doc = Document()
        para = doc.add_paragraph()
        run = para.add_run()
        run._r.append(OxmlElement("w:drawing"))
        assert WordProcessor._has_drawing_or_pict(para) is True
        assert WordProcessor._has_field_codes(para) is False
        para_field = doc.add_paragraph()
        field_run = para_field.add_run()
        field_run._r.append(OxmlElement("w:fldChar"))
        assert WordProcessor._has_field_codes(para_field) is True

    def test_strip_leading_whitespace_removes_plain_blank_run(self):
        doc = Document()
        para = doc.add_paragraph()
        para.add_run("   ")
        para.add_run("正文")
        WordProcessor({})._strip_leading_whitespace(para)
        assert para.text == "正文"

    def test_strip_leading_whitespace_preserves_special_run(self):
        doc = Document()
        para = doc.add_paragraph()
        special_run = para.add_run()
        special_run._r.append(OxmlElement("w:fldChar"))
        para.add_run("正文")
        WordProcessor({})._strip_leading_whitespace(para)
        assert WordProcessor._has_field_codes(para) is True
        assert len(para.runs) == 2
        assert para.text == "正文"

    def test_strip_leading_whitespace_trims_first_text_run(self):
        doc = Document()
        para = doc.add_paragraph("    前导空格正文")
        WordProcessor({})._strip_leading_whitespace(para)
        assert para.text == "前导空格正文"


class TestTableHelpers:
    def test_numeric_table_text(self):
        assert WordProcessor._is_numeric_table_text("1,234.56") is True
        assert WordProcessor._is_numeric_table_text("¥100元") is True
        assert WordProcessor._is_numeric_table_text("12.5%") is True
        assert WordProcessor._is_numeric_table_text("abc") is False
        assert WordProcessor._is_numeric_table_text("-3.5万元") is True
        assert WordProcessor._is_numeric_table_text("") is False

    def test_short_table_text(self):
        assert WordProcessor._is_short_table_text("合计", max_len=4) is True
        assert WordProcessor._is_short_table_text("较长文本内容", max_len=4) is False
        assert WordProcessor._is_short_table_text("", max_len=4) is False

    def test_table_percentage_normalization(self):
        pcts = WordProcessor._normalize_table_pcts([1, 9], 20, 80)
        assert sum(pcts) == pytest.approx(100.0)
        assert pcts == pytest.approx([20.0, 80.0])

    def test_table_text_weight(self):
        assert WordProcessor._table_text_weight("abc") == pytest.approx(1.5)
        assert WordProcessor._table_text_weight("中文") == pytest.approx(2.0)


class TestTempAndConversion:
    def test_temp_docx_path_uses_system_temp_and_safe_name(self):
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        temp_path = processor._make_temp_docx_path("copy", 'bad<name>:"?')
        try:
            assert os.path.normcase(os.path.abspath(os.path.dirname(temp_path))) == os.path.normcase(
                os.path.abspath(tempfile.gettempdir())
            )
            import re

            assert re.match(r"^~temp_copy_bad_name_[0-9]+_[0-9a-f]{8}\.docx$", os.path.basename(temp_path))
            assert temp_path in processor.temp_files
        finally:
            processor._cleanup_temp_files()
        assert not os.path.exists(temp_path)

    def test_txt_conversion_uses_blank_line_mode_and_cleans_temp_file(self, tmp_path):
        source = tmp_path / "sample.txt"
        source.write_text("标题\n\n正文一\n\n\n正文二", encoding="utf-8")
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        temp_docx, is_from_txt = processor.convert_to_docx(str(source))
        try:
            assert is_from_txt is True
            assert os.path.exists(temp_docx)
            assert os.path.normcase(os.path.abspath(os.path.dirname(temp_docx))) == os.path.normcase(
                os.path.abspath(tempfile.gettempdir())
            )
            assert not list(tmp_path.glob("~temp_*.docx"))
            converted = Document(temp_docx)
            assert [p.text for p in converted.paragraphs] == ["标题", "正文一", "", "正文二"]
        finally:
            processor._cleanup_temp_files()
        assert not os.path.exists(temp_docx)

    def test_gbk_text_file_is_decoded(self, tmp_path):
        source = tmp_path / "gbk.txt"
        source.write_bytes("中文编码测试\n正文".encode("gbk"))
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        temp_docx, is_from_txt = processor.convert_to_docx(str(source))
        try:
            assert is_from_txt is True
            assert [p.text for p in Document(temp_docx).paragraphs] == ["中文编码测试", "正文"]
        finally:
            processor._cleanup_temp_files()

    def test_legacy_skipped_without_wps_com(self, tmp_path, monkeypatch):
        monkeypatch.setattr(WordProcessor, "_com_available", staticmethod(lambda: False))
        source = tmp_path / "legacy.wps"
        source.write_bytes(b"not a real wps file")
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        with pytest.raises(LegacyConversionUnavailable):
            processor.format_document(str(source), str(tmp_path / "legacy_formatted.docx"))

    def test_legacy_doc_com_failure_is_skipped(self, tmp_path, monkeypatch):
        monkeypatch.setattr(WordProcessor, "_com_available", staticmethod(lambda: True))

        def boom(self, input_path, temp_docx_path):
            raise RuntimeError("模拟 WPS 启动失败")

        monkeypatch.setattr(WordProcessor, "_convert_legacy_with_com", boom)
        source = tmp_path / "legacy.doc"
        source.write_bytes(b"not a real doc file")
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        with pytest.raises(LegacyConversionUnavailable):
            processor.convert_to_docx(str(source))

    def test_unsupported_extension_raises_value_error(self, tmp_path):
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        with pytest.raises(ValueError, match="不支持的文件格式"):
            processor.convert_to_docx(str(tmp_path / "data.pdf"))

    def test_docx_preprocessing_does_not_use_com(self, tmp_path, monkeypatch):
        monkeypatch.setattr(WordProcessor, "_com_available", staticmethod(lambda: True))
        called = []
        monkeypatch.setattr(
            WordProcessor, "_convert_legacy_with_com", lambda *a, **k: called.append(a)
        )

        def fail_get_app(self):
            raise AssertionError("docx must not launch Word/WPS")

        monkeypatch.setattr(WordProcessor, "_get_wps_app", fail_get_app)
        source = make_simple_docx(tmp_path / "plain.docx", ["标题", "正文"])
        output = tmp_path / "out.docx"
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        processor.format_document(str(source), str(output))
        processor._cleanup_temp_files()
        assert output.exists()
        assert not called

    def test_docx_source_is_not_modified(self, tmp_path):
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        source = make_simple_docx(
            tmp_path / "source.docx", [{"text": "标题", "align": WD_ALIGN_PARAGRAPH.CENTER}, "正文"]
        )
        before = sha256(source)
        output = tmp_path / "out.docx"
        processor = WordProcessor(DEFAULT_CONFIG.copy())
        processor.format_document(str(source), str(output))
        processor._cleanup_temp_files()
        assert sha256(source) == before
        assert output.exists()


class TestConfigStore:
    def test_normalize_legacy_keys(self):
        loaded = {
            "use_times_new_roman": True,
            "remove_blank_lines": False,
            "margin_top": 2.0,
            "title_font": "",
        }
        cfg = config_store.normalize_loaded_config(loaded)
        assert cfg["use_custom_english_font"] is True
        assert cfg["english_font"] == "Times New Roman"
        assert cfg["blank_line_mode"] == BLANK_LINE_MODE_KEEP_SINGLE
        assert cfg["margin_top"] == 2.0
        assert cfg["title_font"] == DEFAULT_CONFIG["title_font"]
        assert len(cfg) == len(DEFAULT_CONFIG)

    def test_normalize_blank_line_alias(self):
        cfg = config_store.normalize_loaded_config({"blank_line_mode": "preserve"})
        assert cfg["blank_line_mode"] == "不改动任何空行"

    def test_normalize_none_returns_defaults(self):
        assert config_store.normalize_loaded_config(None) == DEFAULT_CONFIG

    def test_save_and_load_user_config(self, tmp_path, monkeypatch):
        target = tmp_path / "config.json"
        monkeypatch.setattr(config_store, "user_config_path", lambda: target)
        monkeypatch.setattr(config_store, "legacy_platform_config_path", lambda: tmp_path / "absent_platform.json")
        monkeypatch.setattr(config_store, "_legacy_config_candidates", lambda: [])

        cfg = dict(DEFAULT_CONFIG)
        cfg["margin_top"] = 1.25
        cfg["normalize_punctuation"] = True
        saved = config_store.save_user_config(cfg)
        assert saved == target and target.exists()
        data = json.loads(target.read_text(encoding="utf-8"))
        assert data["margin_top"] == 1.25
        assert data["normalize_punctuation"] is True

        loaded, source = config_store.load_initial_config()
        assert "用户配置" in source
        assert loaded["margin_top"] == 1.25
        assert loaded["normalize_punctuation"] is True

    def test_legacy_file_migration(self, tmp_path, monkeypatch):
        target = tmp_path / "no_user" / "config.json"
        legacy = tmp_path / "default_config.json"
        legacy.write_text(json.dumps({"h1_font": "自定义黑体", "use_custom_english_font": True}), encoding="utf-8")
        monkeypatch.setattr(config_store, "user_config_path", lambda: target)
        monkeypatch.setattr(config_store, "legacy_platform_config_path", lambda: tmp_path / "absent_platform.json")
        monkeypatch.setattr(config_store, "_legacy_config_candidates", lambda: [legacy])
        loaded, source = config_store.load_initial_config()
        assert "迁移" in source
        assert loaded["h1_font"] == "自定义黑体"
        assert loaded["use_custom_english_font"] is True
        assert loaded["body_font"] == DEFAULT_CONFIG["body_font"]

    def test_first_run_uses_shipped_defaults(self, tmp_path, monkeypatch):
        target = tmp_path / "absent.json"
        monkeypatch.setattr(config_store, "user_config_path", lambda: target)
        monkeypatch.setattr(config_store, "legacy_platform_config_path", lambda: tmp_path / "absent_platform.json")
        monkeypatch.setattr(config_store, "_legacy_config_candidates", lambda: [])
        loaded, source = config_store.load_initial_config()
        assert loaded == SHIPPED_DEFAULT_CONFIG
        assert loaded["use_custom_english_font"] is True

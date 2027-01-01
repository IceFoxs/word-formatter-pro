"""End-to-end formatting tests on self-generated documents."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Pt

from helpers import (
    ascii_font,
    build_big_docx,
    east_asia_font,
    first_line_chars,
    make_simple_docx,
    outline_val,
    paragraph_color,
    sha256,
)
from wfp.config import DEFAULT_CONFIG
from wfp.engine.core import WordProcessor
from wfp.platform.fonts import FontResolver


def _run(tmp_path, source, config=None, **kwargs):
    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)
    logs = []
    processor = WordProcessor(cfg, log_callback=logs.append, **kwargs)
    output = tmp_path / f"{Path(source).stem}_formatted.docx"
    try:
        processor.format_document(str(source), str(output))
    finally:
        processor._cleanup_temp_files()
    return output, logs


class TestDocxFormatting:
    def test_big_document(self, tmp_path):
        source = tmp_path / "synthetic_report.docx"
        build_big_docx(source)
        before = sha256(source)
        output, logs = _run(
            tmp_path,
            source,
            {
                "force_a4": True,
                "enable_table_formatting": True,
                "table_smart_align": True,
            },
        )
        assert output.exists()
        assert sha256(source) == before  # source untouched

        doc = Document(output)
        paras = doc.paragraphs
        assert len(paras) == 19

        # ---- main title ----
        title = paras[0]
        assert title.text == "关于测试工作的通知"
        assert title.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert title.paragraph_format.line_spacing is not None
        assert title.paragraph_format.line_spacing.pt == pytest.approx(33)
        for run in title.runs:
            assert east_asia_font(run) == DEFAULT_CONFIG["title_font"]
            assert run.font.size.pt == pytest.approx(22)
            assert paragraph_color(run) == "000000"
        assert outline_val(title) is None

        # ---- subtitle ----
        subtitle = paras[1]
        assert subtitle.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(subtitle.runs[0]) == DEFAULT_CONFIG["subtitle_font"]
        assert subtitle.runs[0].font.size.pt == pytest.approx(16)
        assert subtitle.paragraph_format.line_spacing.pt == pytest.approx(33)
        assert outline_val(subtitle) is None

        # ---- body: zero-indent branch ----
        body = paras[2]
        assert body.text == "各单位："
        assert body.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert first_line_chars(body) is None
        assert body.paragraph_format.line_spacing.pt == pytest.approx(28)
        assert east_asia_font(body.runs[0]) == DEFAULT_CONFIG["body_font"]
        assert body.runs[0].font.size.pt == pytest.approx(16)
        assert paragraph_color(body.runs[0]) == "000000"

        # ---- H1 ----
        h1 = paras[3]
        assert outline_val(h1) == "0"
        assert first_line_chars(h1) == "200"
        assert h1.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert east_asia_font(h1.runs[0]) == DEFAULT_CONFIG["h1_font"]
        assert h1.runs[0].font.size.pt == pytest.approx(16)

        # ---- H2 plain ----
        h2 = paras[4]
        assert outline_val(h2) == "1"
        assert east_asia_font(h2.runs[0]) == DEFAULT_CONFIG["h2_font"]
        assert h2.runs[0].font.size.pt == pytest.approx(16)
        assert first_line_chars(h2) == "200"

        # ---- H2 half-width bracket normalized ----
        h2_half = paras[5]
        assert h2_half.text == "（二）工作要求"
        assert outline_val(h2_half) == "1"

        # ---- H2 inline split ----
        split = paras[6]
        assert split.text == "（三）主要任务。这是正文内容。"
        assert outline_val(split) == "1"
        assert len(split.runs) == 2
        assert split.runs[0].text == "（三）主要任务。"
        assert split.runs[1].text == "这是正文内容。"
        assert east_asia_font(split.runs[0]) == DEFAULT_CONFIG["h2_font"]
        assert split.runs[0].font.size.pt == pytest.approx(16)
        assert east_asia_font(split.runs[1]) == DEFAULT_CONFIG["body_font"]
        assert split.runs[1].font.size.pt == pytest.approx(16)
        assert split.runs[0].italic is True and split.runs[1].italic is True
        assert first_line_chars(split) == "200"
        assert split.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY

        # ---- H3 / H4 ----
        h3 = paras[7]
        assert outline_val(h3) == "2"
        assert east_asia_font(h3.runs[0]) == DEFAULT_CONFIG["body_font"]
        assert first_line_chars(h3) == "200"
        h4 = paras[8]
        assert outline_val(h4) == "3"
        assert east_asia_font(h4.runs[0]) == DEFAULT_CONFIG["body_font"]

        # ---- body with existing indent -> standard indent ----
        indented = paras[9]
        assert indented.text == "已设置首行缩进的正文。"
        assert first_line_chars(indented) == "200"
        assert indented.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert indented.paragraph_format.left_indent is not None
        assert indented.paragraph_format.left_indent.cm == pytest.approx(0.0, abs=0.01)

        # ---- body with >5 leading spaces -> preserved ----
        spaced = paras[10]
        assert spaced.text.startswith("      ")
        assert spaced.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert first_line_chars(spaced) is None
        assert east_asia_font(spaced.runs[0]) == DEFAULT_CONFIG["body_font"]

        # ---- centered normal paragraph keeps alignment ----
        centered = paras[11]
        assert centered.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(centered.runs[0]) == DEFAULT_CONFIG["body_font"]
        assert centered.runs[0].font.size.pt == pytest.approx(16)

        # ---- table caption ----
        table_caption = paras[12]
        assert table_caption.text == "表1 测试数据表"
        assert table_caption.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(table_caption.runs[0]) == DEFAULT_CONFIG["table_caption_font"]
        assert table_caption.runs[0].font.size.pt == pytest.approx(14)

        # ---- picture paragraph + figure caption ----
        assert paras[13].text == ""
        figure_caption = paras[14]
        assert figure_caption.text == "图1 测试流程示意图"
        assert east_asia_font(figure_caption.runs[0]) == DEFAULT_CONFIG["figure_caption_font"]
        assert figure_caption.runs[0].font.size.pt == pytest.approx(14)

        # ---- attachment marker + title + subtitle ----
        marker = paras[15]
        assert marker.text == "附件1"
        assert marker.paragraph_format.page_break_before is True
        assert marker.alignment == WD_ALIGN_PARAGRAPH.LEFT
        assert first_line_chars(marker) == "0"
        assert outline_val(marker) == "0"
        assert east_asia_font(marker.runs[0]) == DEFAULT_CONFIG["attachment_font"]
        assert marker.runs[0].font.size.pt == pytest.approx(16)

        att_title = paras[16]
        assert att_title.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert outline_val(att_title) == "0"
        assert east_asia_font(att_title.runs[0]) == DEFAULT_CONFIG["title_font"]
        assert att_title.runs[0].font.size.pt == pytest.approx(22)
        assert att_title.paragraph_format.page_break_before is False

        att_subtitle = paras[17]
        assert att_subtitle.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(att_subtitle.runs[0]) == DEFAULT_CONFIG["subtitle_font"]
        assert att_subtitle.runs[0].font.size.pt == pytest.approx(16)
        assert att_subtitle.paragraph_format.line_spacing.pt == pytest.approx(33)

        after_attachment = paras[18]
        assert after_attachment.text == "附件正文内容。"
        assert east_asia_font(after_attachment.runs[0]) == DEFAULT_CONFIG["body_font"]
        assert after_attachment.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY

        # ---- page setup ----
        section = doc.sections[0]
        assert section.top_margin.cm == pytest.approx(3.7, abs=0.01)
        assert section.bottom_margin.cm == pytest.approx(3.5, abs=0.01)
        assert section.left_margin.cm == pytest.approx(2.8, abs=0.01)
        assert section.right_margin.cm == pytest.approx(2.6, abs=0.01)
        assert section.footer_distance.cm == pytest.approx(2.5, abs=0.01)
        assert section.page_width.cm == pytest.approx(21.0, abs=0.05)
        assert section.page_height.cm == pytest.approx(29.7, abs=0.05)
        assert doc.settings.odd_and_even_pages_header_footer is True

        odd_p = section.footer.paragraphs[0]
        even_p = section.even_page_footer.paragraphs[0]
        assert odd_p.alignment == WD_ALIGN_PARAGRAPH.RIGHT
        assert even_p.alignment == WD_ALIGN_PARAGRAPH.LEFT
        for footer_p in (odd_p, even_p):
            instr = footer_p._p.xpath(".//w:instrText")
            assert instr and instr[0].text == "PAGE"
            fld = footer_p._p.xpath(".//w:fldChar")
            assert len(fld) == 2
            assert footer_p.text.startswith("— ") and footer_p.text.endswith(" —")
            for run in footer_p.runs:
                if run.text.strip():
                    assert east_asia_font(run) == DEFAULT_CONFIG["page_number_font"]
                    assert run.font.size.pt == pytest.approx(14)
                    assert paragraph_color(run) == "000000"

        # ---- table formatting ----
        assert len(doc.tables) == 1
        table = doc.tables[0]
        tbl_pr = table._tbl.tblPr
        tbl_w = tbl_pr.find(qn("w:tblW"))
        assert tbl_w.get(qn("w:type")) == "pct"
        assert tbl_w.get(qn("w:w")) == "5000"
        tbl_ind = tbl_pr.find(qn("w:tblInd"))
        assert tbl_ind.get(qn("w:type")) == "dxa" and tbl_ind.get(qn("w:w")) == "0"
        cell_mar = tbl_pr.find(qn("w:tblCellMar"))
        assert cell_mar.find(qn("w:left")).get(qn("w:w")) == "28"
        assert cell_mar.find(qn("w:right")).get(qn("w:w")) == "28"
        assert cell_mar.find(qn("w:top")).get(qn("w:w")) == "0"
        borders = tbl_pr.find(qn("w:tblBorders"))
        edges = {child.tag.split("}")[1] for child in borders}
        assert edges == {"top", "left", "bottom", "right", "insideH", "insideV"}
        for edge in borders:
            assert edge.get(qn("w:val")) == "single"
            assert edge.get(qn("w:sz")) == "4"
            assert edge.get(qn("w:color")) == "000000"

        grid_cols = table._tbl.tblGrid.findall(qn("w:gridCol"))
        grid_widths = [int(gc.get(qn("w:w"))) for gc in grid_cols]
        assert grid_widths == [740, 1666, 1666, 925]
        assert sum(grid_widths) == pytest.approx(5000, abs=20)
        for col_idx, tc in enumerate(table.rows[0].cells):
            tc_w = tc._tc.tcPr.find(qn("w:tcW"))
            assert tc_w.get(qn("w:type")) == "pct"
            assert int(tc_w.get(qn("w:w"))) == grid_widths[col_idx]

        # header row
        for cell in table.rows[0].cells:
            for para in cell.paragraphs:
                assert para.alignment == WD_ALIGN_PARAGRAPH.CENTER
                for run in para.runs:
                    assert run.bold is True
                    assert east_asia_font(run) == DEFAULT_CONFIG["table_header_font"]
                    assert run.font.size.pt == pytest.approx(12)
                    assert paragraph_color(run) == "000000"
                assert para.paragraph_format.line_spacing.pt == pytest.approx(22)
                assert para.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
                assert para.paragraph_format.space_before.pt == pytest.approx(0)
                assert para.paragraph_format.space_after.pt == pytest.approx(0)

        # smart alignment priorities
        def cell_align(r, c):
            return table.rows[r].cells[c].paragraphs[0].alignment

        assert cell_align(1, 0) == WD_ALIGN_PARAGRAPH.CENTER  # serial column
        assert cell_align(1, 1) == WD_ALIGN_PARAGRAPH.LEFT    # long text
        assert cell_align(1, 2) == WD_ALIGN_PARAGRAPH.RIGHT   # numeric
        assert cell_align(1, 3) == WD_ALIGN_PARAGRAPH.RIGHT   # percentage
        assert cell_align(4, 0) == WD_ALIGN_PARAGRAPH.CENTER  # 合计
        assert cell_align(4, 2) == WD_ALIGN_PARAGRAPH.RIGHT   # numeric total cell
        assert cell_align(2, 1) == WD_ALIGN_PARAGRAPH.LEFT

        for row in table.rows:
            assert row.height.cm == pytest.approx(0.7, abs=0.01)
            assert row.height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
            for cell in row.cells:
                for para in cell.paragraphs:
                    assert para.paragraph_format.first_line_indent.pt == pytest.approx(0)
                    for run in para.runs:
                        if run.text.strip():
                            assert east_asia_font(run) == DEFAULT_CONFIG["table_font"]
                            assert run.font.size.pt == pytest.approx(12)

        # table cell borders exist
        tc_pr = table.rows[1].cells[1]._tc.tcPr
        cell_borders = tc_pr.find(qn("w:tcBorders"))
        assert cell_borders is not None
        assert {c.tag.split("}")[1] for c in cell_borders} == {"top", "left", "bottom", "right"}

        # log sanity
        joined = "\n".join(logs)
        assert "发现 表 的标题" in joined
        assert "发现 图 的标题" in joined
        assert "检测到二级标题与正文在同一段落" in joined
        assert "识别到附件标题" in joined
        assert "表格自动调整" not in joined
        assert "已将页面大小设置为 A4" in joined

    def test_default_table_formatting_is_off(self, tmp_path):
        source = tmp_path / "with_table.docx"
        doc = Document()
        doc.add_paragraph("标题")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "项目"
        table.cell(1, 0).text = "内容"
        doc.save(source)
        output, logs = _run(tmp_path, source)
        result = Document(output)
        tbl_pr = result.tables[0]._tbl.tblPr
        assert tbl_pr is None or tbl_pr.find(qn("w:tblBorders")) is None
        assert "表格自动调整未启用" in "\n".join(logs)

    def test_center_page_number_and_no_force_a4(self, tmp_path):
        source = tmp_path / "center_footer.docx"
        doc = Document()
        doc.add_paragraph("标题")
        doc.save(source)
        output, _ = _run(tmp_path, source, {"page_number_align": "居中", "force_a4": False})
        result = Document(output)
        section = result.sections[0]
        # default template is Letter; force_a4 False must not change page size
        assert section.page_width.cm != pytest.approx(21.0, abs=0.1)
        footer_p = section.footer.paragraphs[0]
        assert footer_p.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert footer_p._p.xpath(".//w:instrText")[0].text == "PAGE"
        assert result.settings.odd_and_even_pages_header_footer is False

    def test_normalize_punctuation_redistributes_runs(self, tmp_path):
        source = tmp_path / "punct.docx"
        doc = Document()
        p1 = doc.add_paragraph()
        p1.add_run("你好,")
        p1.add_run("世界.")
        p2 = doc.add_paragraph()
        p2.add_run("等等")
        p2.add_run("...")
        p3 = doc.add_paragraph()
        p3.add_run("保留,英文")
        doc.save(source)
        output, logs = _run(tmp_path, source, {"normalize_punctuation": True})
        result = Document(output)
        assert result.paragraphs[0].text == "你好，世界。"
        assert [r.text for r in result.paragraphs[0].runs] == ["你好，", "世界。"]
        assert result.paragraphs[1].text == "等等……"
        assert [r.text for r in result.paragraphs[1].runs] == ["等等……", ""]
        assert result.paragraphs[2].text == "保留，英文"
        assert "符号标准化完成" in "\n".join(logs)

    def test_font_resolver_substitutes_missing_fonts(self, tmp_path):
        available = ["Songti SC", "Heiti SC", "Kaiti SC", "STFangsong", "Times New Roman"]
        resolver = FontResolver(available)
        assert resolver.resolve("方正小标宋简体") == "Songti SC"
        assert resolver.resolve("黑体") == "Heiti SC"
        assert resolver.resolve("楷体_GB2312") == "Kaiti SC"
        assert resolver.resolve("仿宋_GB2312") == "STFangsong"
        assert resolver.resolve("宋体") == "Songti SC"
        assert resolver.resolve("Unknown Font XYZ") is None
        report = resolver.missing_report(DEFAULT_CONFIG)
        pairs = {font: repl for _, font, repl in report}
        assert pairs["方正小标宋简体"] == "Songti SC"
        assert "Times New Roman" not in pairs

        source = tmp_path / "resolved.txt"
        source.write_text("测试标题\n正文内容", encoding="utf-8")
        output, _ = _run(tmp_path, source, font_resolver=resolver.resolve)
        result = Document(output)
        assert result.paragraphs[0].text == "测试标题"
        title_run = result.paragraphs[0].runs[0]
        assert east_asia_font(title_run) == "Songti SC"
        assert ascii_font(title_run) == "Songti SC"
        body_run = result.paragraphs[1].runs[0]
        assert east_asia_font(body_run) == "STFangsong"


class TestTextSources:
    def test_txt_end_to_end(self, tmp_path):
        source = tmp_path / "sample.txt"
        source.write_text(
            "测试通知\n\n测试小组\n\n各单位：\n\n一、总体要求\n\n（一）工作目标\n\n"
            "（二）主要任务。这是正文内容。\n\n1.具体措施\n\n（1）子项\n\n正文段落。",
            encoding="utf-8",
        )
        output, _ = _run(tmp_path, source)
        assert output.exists()
        doc = Document(output)
        texts = [p.text for p in doc.paragraphs]
        assert texts == [
            "测试通知",
            "测试小组",
            "各单位：",
            "一、总体要求",
            "（一）工作目标",
            "（二）主要任务。这是正文内容。",
            "1.具体措施",
            "（1）子项",
            "正文段落。",
        ]
        # TXT: first non-empty paragraph is title
        assert doc.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(doc.paragraphs[0].runs[0]) == DEFAULT_CONFIG["title_font"]
        assert doc.paragraphs[0].runs[0].font.size.pt == pytest.approx(22)

        # TXT: body always forced indent & justify, colors untouched
        body = doc.paragraphs[1]
        assert body.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert first_line_chars(body) == "200"
        assert east_asia_font(body.runs[0]) == DEFAULT_CONFIG["body_font"]
        assert paragraph_color(body.runs[0]) is None

        # headings still recognized
        assert outline_val(doc.paragraphs[3]) == "0"
        assert outline_val(doc.paragraphs[4]) == "1"
        split = doc.paragraphs[5]
        assert len(split.runs) == 2
        assert east_asia_font(split.runs[0]) == DEFAULT_CONFIG["h2_font"]
        assert east_asia_font(split.runs[1]) == DEFAULT_CONFIG["body_font"]
        assert outline_val(doc.paragraphs[6]) == "2"
        assert outline_val(doc.paragraphs[7]) == "3"

        # TXT always A4 + page number
        section = doc.sections[0]
        assert section.page_width.cm == pytest.approx(21.0, abs=0.05)
        assert section.page_height.cm == pytest.approx(29.7, abs=0.05)
        assert section.footer.paragraphs[0]._p.xpath(".//w:instrText")[0].text == "PAGE"

    def test_txt_blank_line_modes(self, tmp_path):
        source = tmp_path / "blank.txt"
        source.write_text("标题\n\n第一段\n\n\n第二段", encoding="utf-8")
        output_keep, _ = _run(
            tmp_path, source, {"blank_line_mode": "保留单个空行，多个空行保留至1个空行"}
        )
        texts = [p.text for p in Document(output_keep).paragraphs]
        assert texts == ["标题", "", "第一段", "", "第二段"]

    def test_md_end_to_end(self, tmp_path):
        source = tmp_path / "article.md"
        source.write_text(
            "# 主标题\n\n**正文** 内容\n\n1. 步骤一\n\n- 列表项一\n\n> 引用内容",
            encoding="utf-8",
        )
        output, _ = _run(tmp_path, source)
        doc = Document(output)
        texts = [p.text for p in doc.paragraphs]
        assert texts == ["主标题", "正文 内容", "1. 步骤一", "- 列表项一", "引用内容"]
        assert doc.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(doc.paragraphs[0].runs[0]) == DEFAULT_CONFIG["title_font"]
        assert outline_val(doc.paragraphs[2]) == "2"
        assert doc.paragraphs[1].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert first_line_chars(doc.paragraphs[1]) == "200"
        assert paragraph_color(doc.paragraphs[1].runs[0]) is None

    def test_txt_attachment_without_centered_title(self, tmp_path):
        source = tmp_path / "attach.txt"
        source.write_text("主标题\n正文\n附件1\n附件标题行\n更多正文", encoding="utf-8")
        output, logs = _run(tmp_path, source)
        doc = Document(output)
        marker = doc.paragraphs[2]
        assert marker.text == "附件1"
        assert marker.paragraph_format.page_break_before is True
        assert outline_val(marker) == "0"
        att_title = doc.paragraphs[3]
        assert att_title.text == "附件标题行"
        assert att_title.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert east_asia_font(att_title.runs[0]) == DEFAULT_CONFIG["title_font"]
        assert "识别到附件标题" in "\n".join(logs)

    def test_disable_attachment_formatting(self, tmp_path):
        source = tmp_path / "no_attach.txt"
        source.write_text("主标题\n附件1\n正文", encoding="utf-8")
        output, _ = _run(tmp_path, source, {"enable_attachment_formatting": False})
        doc = Document(output)
        marker = doc.paragraphs[1]
        assert marker.paragraph_format.page_break_before is not True
        assert east_asia_font(marker.runs[0]) == DEFAULT_CONFIG["body_font"]

    def test_disable_outline(self, tmp_path):
        source = tmp_path / "no_outline.txt"
        source.write_text("主标题\n一、总体要求\n正文", encoding="utf-8")
        output, _ = _run(tmp_path, source, {"set_outline": False})
        doc = Document(output)
        assert outline_val(doc.paragraphs[1]) is None


class TestCli:
    def test_cli_format_single_file(self, tmp_path, capsys):
        from wfp import cli

        source = tmp_path / "cli_input.txt"
        source.write_text("标题\n\n正文内容\n\n一、总体要求", encoding="utf-8")
        out_dir = tmp_path / "out"
        code = cli.main(["format", str(source), "-o", str(out_dir)])
        assert code == 0
        target = out_dir / "cli_input_formatted.docx"
        assert target.exists()
        doc = Document(target)
        assert doc.paragraphs[0].text == "标题"
        captured = capsys.readouterr()
        assert "成功" in captured.out or "cli_input" in captured.out

        # Running again to the same directory yields a numbered suffix file.
        first_bytes = target.read_bytes()
        code = cli.main(["format", str(source), "-o", str(out_dir)])
        assert code == 0
        assert (out_dir / "cli_input_formatted_1.docx").exists()
        assert target.read_bytes() == first_bytes

        # Feeding an already formatted output back in must not stack `_formatted`.
        code = cli.main(["format", str(out_dir / "cli_input_formatted_1.docx"), "-o", str(out_dir)])
        assert code == 0
        assert (out_dir / "cli_input_formatted_2.docx").exists()
        assert not (out_dir / "cli_input_formatted_formatted.docx").exists()

    def test_cli_version(self, capsys):
        from wfp import cli, version

        assert cli.main(["--version"]) == 0
        assert version.__version__ in capsys.readouterr().out

    def test_cli_configure_stdio_uses_utf8_for_narrow_console(self, monkeypatch):
        import io
        import sys

        from wfp import cli

        buffer = io.BytesIO()
        narrow = io.TextIOWrapper(buffer, encoding="cp1252")
        monkeypatch.setattr(sys, "stdout", narrow)
        monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
        cli._configure_stdio()
        assert sys.stdout.encoding.lower() == "utf-8"
        sys.stdout.write("正在清理临时文件")
        sys.stdout.flush()
        assert buffer.getvalue().decode("utf-8") == "正在清理临时文件"

    def test_cli_unsupported_file_returns_nonzero(self, tmp_path):
        from wfp import cli

        source = tmp_path / "bad.pdf"
        source.write_bytes(b"%PDF-1.4 fake")
        code = cli.main(["format", str(source), "-o", str(tmp_path)])
        assert code != 0

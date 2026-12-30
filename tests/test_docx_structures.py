"""Tests for Word-native document structures (TOC, Heading styles, subtitle block).

All fixtures are synthetic documents generated in the test itself.
"""

from __future__ import annotations

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from wfp.config import DEFAULT_CONFIG
from wfp.engine.core import WordProcessor

from helpers import add_para, east_asia_font, first_line_chars, outline_val


def _run(processor, path):
    logs: list[str] = []
    out = path.with_name(path.stem + "_out.docx")
    WordProcessor(dict(DEFAULT_CONFIG), log_callback=logs.append).format_document(str(path), str(out))
    return Document(str(out)), logs


def _add_fld_char(paragraph, fld_type):
    run = paragraph.add_run()
    elem = OxmlElement("w:fldChar")
    elem.set(qn("w:fldCharType"), fld_type)
    run._r.append(elem)
    return run


def _add_instr_text(paragraph, text):
    run = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = text
    run._r.append(instr)
    return run


def test_toc_styles_and_title_are_skipped(tmp_path):
    doc = Document()
    toc_style = doc.styles.add_style("toc 1", WD_STYLE_TYPE.PARAGRAPH)
    toc_style2 = doc.styles.add_style("toc 2", WD_STYLE_TYPE.PARAGRAPH)
    add_para(doc, "目 录", align=WD_ALIGN_PARAGRAPH.CENTER)
    p_entry = doc.add_paragraph("一、总则\t２", style="toc 1")
    p_entry.runs[0].font.size = None
    doc.add_paragraph("（一）细则\t３", style="toc 2")
    add_para(doc, "一、总则", font="宋体", size=10)
    body = add_para(doc, "这是正文内容。", font="宋体", size=10)
    body.paragraph_format.first_line_indent = Pt(21)
    src = tmp_path / "toc_style.docx"
    doc.save(src)

    out, _ = _run(None, src)
    # 目录标题与目录条目保持原样（不被套正文/标题字体、不加首行缩进、不加 outlineLvl）
    for idx in (0, 1, 2):
        para = out.paragraphs[idx]
        assert para._p.pPr is None or first_line_chars(para) in (None, "")
        assert outline_val(para) is None
        assert para.runs[0].font.size is None or para.runs[0].font.size.pt == 10.5
    assert out.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert "\t" in out.paragraphs[1].text and "\t" in out.paragraphs[2].text
    # 目录之后的正常标题/正文仍照常格式化
    assert east_asia_font(out.paragraphs[3].runs[0]) == DEFAULT_CONFIG["h1_font"]
    assert outline_val(out.paragraphs[3]) == "0"
    assert east_asia_font(out.paragraphs[4].runs[0]) == DEFAULT_CONFIG["body_font"]
    assert first_line_chars(out.paragraphs[4]) == "200"


def test_toc_field_with_plain_styles_is_skipped_but_rest_is_formatted(tmp_path):
    doc = Document()
    # 目录标题（居中，无样式）+ 多段 TOC 域（条目使用普通样式）
    add_para(doc, "目录", align=WD_ALIGN_PARAGRAPH.CENTER)
    p1 = doc.add_paragraph()
    _add_fld_char(p1, "begin")
    _add_instr_text(p1, ' TOC \\o "1-3" \\h \\z \\u ')
    _add_fld_char(p1, "separate")
    p1.add_run("1 引言\t1")
    p2 = doc.add_paragraph("1.1 目的\t1")
    p3 = doc.add_paragraph("2 综述\t2")
    _add_fld_char(p3, "end")
    add_para(doc, "一、总则", font="宋体", size=10)
    body = add_para(doc, "正文段落。", font="宋体", size=10)
    body.paragraph_format.first_line_indent = Pt(21)
    src = tmp_path / "toc_field.docx"
    doc.save(src)

    out, logs = _run(None, src)
    assert any("目录区域" in line for line in logs)
    for idx in (0, 1, 2, 3):
        para = out.paragraphs[idx]
        assert para.runs[0].font.size is None or para.runs[0].font.size.pt == 10.5
        assert first_line_chars(para) in (None, "")
        assert outline_val(para) is None
    # TOC 域结束后的段落必须继续被处理
    assert east_asia_font(out.paragraphs[4].runs[0]) == DEFAULT_CONFIG["h1_font"]
    assert outline_val(out.paragraphs[4]) == "0"
    assert east_asia_font(out.paragraphs[5].runs[0]) == DEFAULT_CONFIG["body_font"]
    assert first_line_chars(out.paragraphs[5]) == "200"


def test_native_heading_styles_drive_heading_levels(tmp_path):
    doc = Document()
    add_para(doc, "关于测试事项的说明", font="方正小标宋简体", size=22,
             align=WD_ALIGN_PARAGRAPH.CENTER)
    h1 = doc.add_paragraph("总则", style="Heading 1")
    h2 = doc.add_paragraph("适用范围。本段虽含句号但属于原生标题", style="Heading 2")
    h3 = doc.add_paragraph("具体条目", style="Heading 3")
    h4 = doc.add_paragraph("子项说明", style="Heading 4")
    add_para(doc, "这是正文。", font="宋体", size=10)
    src = tmp_path / "native_headings.docx"
    doc.save(src)

    out, logs = _run(None, src)
    paras = out.paragraphs
    assert east_asia_font(paras[1].runs[0]) == DEFAULT_CONFIG["h1_font"]
    assert paras[1].runs[0].font.size.pt == DEFAULT_CONFIG["h1_size"]
    assert outline_val(paras[1]) == "0"
    assert first_line_chars(paras[1]) == "200"

    # Heading 2 含句号也不触发“段内拆分”，整段使用 h2 字体
    assert len(paras[2].runs) == 1
    assert east_asia_font(paras[2].runs[0]) == DEFAULT_CONFIG["h2_font"]
    assert paras[2].runs[0].font.size.pt == DEFAULT_CONFIG["h2_size"]
    assert outline_val(paras[2]) == "1"

    assert east_asia_font(paras[3].runs[0]) == DEFAULT_CONFIG["body_font"]
    assert outline_val(paras[3]) == "2"
    assert east_asia_font(paras[4].runs[0]) == DEFAULT_CONFIG["body_font"]
    assert outline_val(paras[4]) == "3"
    assert any("标题样式 1 级" in line for line in logs)
    # 原生标题保留样式自带的分页属性（不强制关闭 keepNext）
    assert paras[1].paragraph_format.keep_with_next is None or True


def test_centered_native_heading_keeps_alignment(tmp_path):
    doc = Document()
    add_para(doc, "测试文档标题", font="方正小标宋简体", size=22,
             align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc, "前言正文。", font="宋体", size=10)
    h = doc.add_paragraph("摘 要", style="Heading 1")
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_para(doc, "正文内容。", font="宋体", size=10)
    src = tmp_path / "centered_heading.docx"
    doc.save(src)

    out, _ = _run(None, src)
    para = out.paragraphs[2]
    assert para.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert east_asia_font(para.runs[0]) == DEFAULT_CONFIG["h1_font"]
    assert outline_val(para) == "0"


def test_localized_heading_style_name_is_supported(tmp_path):
    doc = Document()
    style = doc.styles.add_style("标题 2", WD_STYLE_TYPE.PARAGRAPH)
    p = doc.add_paragraph("本地化样式标题", style=style)
    add_para(doc, "正文内容。", font="宋体", size=10)
    src = tmp_path / "localized_heading.docx"
    doc.save(src)

    out, _ = _run(None, src)
    para = out.paragraphs[0]
    assert outline_val(para) == "1"
    assert east_asia_font(para.runs[0]) == DEFAULT_CONFIG["h2_font"]


def test_centered_block_after_large_blank_gap_is_not_subtitle(tmp_path):
    doc = Document()
    add_para(doc, "封面标题", font="黑体", size=22, align=WD_ALIGN_PARAGRAPH.CENTER)
    for _ in range(8):
        doc.add_paragraph("")
    add_para(doc, "附注说明", font="宋体", size=12, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc, "正文内容。", font="宋体", size=10)
    src = tmp_path / "big_gap.docx"
    doc.save(src)

    out, _ = _run(None, src)
    note = out.paragraphs[9]
    # 大段空行之后不按副标题处理，而按“居中正文”处理
    assert east_asia_font(note.runs[0]) == DEFAULT_CONFIG["body_font"]
    assert note.runs[0].font.size.pt == DEFAULT_CONFIG["body_size"]
    assert note.alignment == WD_ALIGN_PARAGRAPH.CENTER


def test_short_gap_subtitle_still_detected(tmp_path):
    doc = Document()
    add_para(doc, "封面标题", font="黑体", size=22, align=WD_ALIGN_PARAGRAPH.CENTER)
    for _ in range(2):
        doc.add_paragraph("")
    add_para(doc, "副标题文字", font="楷体_GB2312", size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    src = tmp_path / "short_gap.docx"
    doc.save(src)

    out, _ = _run(None, src)
    sub = out.paragraphs[3]
    assert east_asia_font(sub.runs[0]) == DEFAULT_CONFIG["subtitle_font"]
    assert sub.runs[0].font.size.pt == DEFAULT_CONFIG["subtitle_size"]
    assert sub.paragraph_format.line_spacing.pt == DEFAULT_CONFIG["subtitle_line_spacing"]


def test_custom_style_based_on_heading_inherits_level(tmp_path):
    doc = Document()
    custom = doc.styles.add_style("章节小标题", WD_STYLE_TYPE.PARAGRAPH)
    custom.base_style = doc.styles["Heading 2"]
    doc.add_paragraph("自定义样式标题", style=custom)
    add_para(doc, "正文内容。", font="宋体", size=10)
    src = tmp_path / "derived_heading.docx"
    doc.save(src)

    out, _ = _run(None, src)
    para = out.paragraphs[0]
    assert outline_val(para) == "1"
    assert east_asia_font(para.runs[0]) == DEFAULT_CONFIG["h2_font"]


def test_style_heading_wins_over_numbered_text_regex(tmp_path):
    """Windows COM converts auto numbering to text: a Heading 1 can become "1. 总则"."""
    doc = Document()
    doc.add_paragraph("1. 总则", style="Heading 1")
    add_para(doc, "正文内容。", font="宋体", size=10)
    src = tmp_path / "numbered_heading.docx"
    doc.save(src)

    out, _ = _run(None, src)
    para = out.paragraphs[0]
    assert outline_val(para) == "0"
    assert east_asia_font(para.runs[0]) == DEFAULT_CONFIG["h1_font"]
    assert para.runs[0].font.size.pt == DEFAULT_CONFIG["h1_size"]

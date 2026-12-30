"""Helpers for building synthetic test documents (all data is fabricated)."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


def sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def add_para(doc, text="", *, font=None, size=None, align=None, bold=False, italic=False):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    if text != "":
        run = p.add_run(text)
        if font:
            run.font.name = font
        if size:
            run.font.size = Pt(size)
        run.bold = bold
        run.italic = italic
    return p


def make_simple_docx(path, paragraphs):
    """paragraphs: list of dicts(text, font, size, align, bold, italic)."""
    doc = Document()
    for spec in paragraphs:
        if isinstance(spec, str):
            add_para(doc, spec)
        else:
            add_para(doc, **spec)
    doc.save(path)
    return path


def build_big_docx(path) -> Path:
    """Build a synthetic DOCX exercising title/subtitle/headings/table/caption/attachment."""
    doc = Document()

    # Main title + subtitle (centered, same font within title, different font for subtitle)
    add_para(doc, "关于测试工作的通知", font="方正小标宋简体", size=22,
             align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc, "测试工作组", font="楷体_GB2312", size=16,
             align=WD_ALIGN_PARAGRAPH.CENTER)

    # Body, default (no indent, no leading spaces) -> keep zero indent
    add_para(doc, "各单位：")

    # Headings
    add_para(doc, "一、总体要求")
    add_para(doc, "（一）工作目标")
    add_para(doc, "(二)工作要求")
    split_para = add_para(doc, "（三）主要任务。这是正文内容。")
    split_para.runs[0].italic = True
    add_para(doc, "1.具体措施")
    add_para(doc, "（1）子项")

    # Body with explicit first-line indent -> standard indent branch
    p_indented = add_para(doc, "已设置首行缩进的正文。")
    p_indented.paragraph_format.first_line_indent = Pt(24)

    # Body with leading spaces (>5) -> keep leading whitespace branch
    add_para(doc, "      保留前导空格的正文。")

    # Centered normal paragraph (not a caption) -> preserve alignment
    add_para(doc, "居中的普通说明文字", font="宋体", size=12,
             align=WD_ALIGN_PARAGRAPH.CENTER)

    # Table caption above the table
    add_para(doc, "表1 测试数据表", align=WD_ALIGN_PARAGRAPH.CENTER, font="宋体", size=12)

    table = doc.add_table(rows=5, cols=4)
    data = [
        ["序号", "名称", "金额", "数量"],
        ["1", "测试项目A", "1,234.56", "12.5%"],
        ["2", "测试项目B", "¥2,000元", "3"],
        ["3", "测试项目C", "300", "8%"],
        ["合计", "", "1,234.56", ""],
    ]
    for r, row_data in enumerate(data):
        for c, value in enumerate(row_data):
            table.cell(r, c).text = value

    # Picture paragraph (drawing element placeholder) followed by figure caption
    pic_para = doc.add_paragraph()
    pic_run = pic_para.add_run()
    pic_run._r.append(OxmlElement("w:drawing"))
    add_para(doc, "图1 测试流程示意图", align=WD_ALIGN_PARAGRAPH.CENTER, font="宋体", size=12)

    # Attachment marker + its own centered title & subtitle
    add_para(doc, "附件1")
    add_para(doc, "附件1：测试实施方案", font="宋体", size=20,
             align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc, "制定部门：测试组", font="楷体", size=14,
             align=WD_ALIGN_PARAGRAPH.CENTER)
    add_para(doc, "附件正文内容。")

    doc.save(path)
    return Path(path)


def east_asia_font(run):
    r_pr = run._r.rPr
    if r_pr is None or r_pr.rFonts is None:
        return None
    return r_pr.rFonts.get(qn("w:eastAsia"))


def ascii_font(run):
    r_pr = run._r.rPr
    if r_pr is None or r_pr.rFonts is None:
        return None
    return r_pr.rFonts.get(qn("w:ascii"))


def outline_val(para):
    p_pr = para._p.pPr
    if p_pr is None:
        return None
    node = p_pr.find(qn("w:outlineLvl"))
    if node is None:
        return None
    return node.get(qn("w:val"))


def first_line_chars(para):
    p_pr = para._p.pPr
    if p_pr is None or p_pr.ind is None:
        return None
    return p_pr.ind.get(qn("w:firstLineChars"))


def paragraph_color(run):
    color = run.font.color
    if color is None or color.rgb is None:
        return None
    return str(color.rgb)


def read_docx_xml(path, part="word/document.xml") -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(part).decode("utf-8")

"""Tests for pure-Python OOXML preprocessing (revisions + auto numbering)."""

from __future__ import annotations

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

from wfp.engine.docx_preprocess import (
    accept_revisions,
    convert_numbering_to_text,
    format_number,
    preprocess_docx,
)


def _ns(tag: str, attrs: str = "", body: str = "") -> str:
    if body:
        return f"<{tag} {nsdecls('w')} {attrs}>{body}</{tag}>"
    return f"<{tag} {nsdecls('w')} {attrs}/>"


def _add_numbering(doc, abstract_id=90, num_id=90, levels: str = "") -> None:
    numbering = doc.part.numbering_part.element
    abstract = parse_xml(
        _ns("w:abstractNum", f'w:abstractNumId="{abstract_id}"', levels)
    )
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract)
    else:
        numbering.append(abstract)
    numbering.append(
        parse_xml(
            _ns(
                "w:num",
                f'w:numId="{num_id}"',
                _ns("w:abstractNumId", f'w:val="{abstract_id}"'),
            )
        )
    )


def _set_num(para, num_id: int, ilvl: int = 0) -> None:
    p_pr = para._p.get_or_add_pPr()
    num_pr = OxmlElement("w:numPr")
    ilvl_el = OxmlElement("w:ilvl")
    ilvl_el.set(qn("w:val"), str(ilvl))
    num_id_el = OxmlElement("w:numId")
    num_id_el.set(qn("w:val"), str(num_id))
    num_pr.append(ilvl_el)
    num_pr.append(num_id_el)
    p_pr.append(num_pr)


def _lvl(ilvl, fmt, text, suff="tab", start=1):
    return (
        f'<w:lvl w:ilvl="{ilvl}">'
        f'<w:start w:val="{start}"/>'
        f'<w:numFmt w:val="{fmt}"/>'
        f'<w:lvlText w:val="{text}"/>'
        f'<w:suff w:val="{suff}"/>'
        "</w:lvl>"
    )


# --------------------------------------------------------------------------- revisions


class TestAcceptRevisions:
    def test_inserted_content_kept_deleted_removed(self, tmp_path):
        doc = Document()
        para = doc.add_paragraph()
        para._p.append(
            parse_xml(
                _ns(
                    "w:ins",
                    'w:id="1" w:author="A"',
                    "<w:r><w:t>保留插入</w:t></w:r>",
                )
            )
        )
        para._p.append(
            parse_xml(
                _ns(
                    "w:del",
                    'w:id="2" w:author="A"',
                    "<w:r><w:delText>删除内容</w:delText></w:r>",
                )
            )
        )
        para._p.append(
            parse_xml(_ns("w:r", "", "<w:t>正文</w:t>"))
        )
        path = tmp_path / "rev.docx"
        doc.save(str(path))

        stats = preprocess_docx(path)
        assert stats.revisions >= 2

        result = Document(str(path))
        p = result.paragraphs[0]
        assert p.text == "保留插入正文"
        assert p._p.xpath(".//w:ins") == []
        assert p._p.xpath(".//w:del") == []
        assert "删除内容" not in p._p.xml

    def test_format_changes_are_dropped(self, tmp_path):
        doc = Document()
        para = doc.add_paragraph("正文")
        p_pr = para._p.get_or_add_pPr()
        p_pr.append(
            parse_xml(
                _ns(
                    "w:pPrChange",
                    'w:id="3" w:author="A"',
                    "<w:pPr/>",
                )
            )
        )
        run = para.runs[0]
        run._r.get_or_add_rPr().append(
            parse_xml(
                _ns(
                    "w:rPrChange",
                    'w:id="4" w:author="A"',
                    "<w:rPr/>",
                )
            )
        )
        path = tmp_path / "fmt.docx"
        doc.save(str(path))

        stats = preprocess_docx(path)
        assert stats.revisions >= 2
        result = Document(str(path))
        assert result.paragraphs[0]._p.xpath(".//w:pPrChange") == []
        assert result.paragraphs[0]._p.xpath(".//w:rPrChange") == []
        assert result.paragraphs[0].text == "正文"

    def test_deleted_paragraph_mark_merges_paragraphs(self, tmp_path):
        doc = Document()
        p1 = doc.add_paragraph("第一段")
        p2 = doc.add_paragraph("第二段")
        p_pr = p1._p.get_or_add_pPr()
        r_pr = OxmlElement("w:rPr")
        del_mark = OxmlElement("w:del")
        del_mark.set(qn("w:id"), "5")
        del_mark.set(qn("w:author"), "A")
        r_pr.append(del_mark)
        p_pr.append(r_pr)
        path = tmp_path / "merge.docx"
        doc.save(str(path))

        stats = preprocess_docx(path)
        assert stats.revisions >= 1
        result = Document(str(path))
        assert len(result.paragraphs) == 1
        assert result.paragraphs[0].text == "第一段第二段"

    def test_deleted_table_row_removed(self, tmp_path):
        doc = Document()
        table = doc.add_table(rows=2, cols=1)
        table.cell(0, 0).text = "保留行"
        table.cell(1, 0).text = "删除行"
        tr_pr = table.rows[1]._tr.get_or_add_trPr()
        del_mark = OxmlElement("w:del")
        del_mark.set(qn("w:id"), "6")
        del_mark.set(qn("w:author"), "A")
        tr_pr.append(del_mark)
        path = tmp_path / "rows.docx"
        doc.save(str(path))

        preprocess_docx(path)
        result = Document(str(path))
        assert len(result.tables[0].rows) == 1
        assert result.tables[0].cell(0, 0).text == "保留行"

    def test_plain_docx_is_unchanged(self, tmp_path):
        doc = Document()
        doc.add_paragraph("标题")
        doc.add_paragraph("正文")
        path = tmp_path / "plain.docx"
        doc.save(str(path))
        stats = preprocess_docx(path)
        assert stats.revisions == 0
        assert stats.numbered == 0


# --------------------------------------------------------------------------- numbering


class TestConvertNumberingToText:
    def test_multilevel_numbering_becomes_text_and_counters_reset(self, tmp_path):
        doc = Document()
        levels = (
            _lvl(0, "chineseCounting", "%1、", suff="nothing")
            + _lvl(1, "decimal", "%2.", suff="space")
        )
        _add_numbering(doc, levels=levels)
        p1 = doc.add_paragraph("总则")
        _set_num(p1, 90, 0)
        p2 = doc.add_paragraph("适用范围")
        _set_num(p2, 90, 1)
        p3 = doc.add_paragraph("术语")
        _set_num(p3, 90, 1)
        p4 = doc.add_paragraph("附则")
        _set_num(p4, 90, 0)
        p5 = doc.add_paragraph("生效")
        _set_num(p5, 90, 1)
        path = tmp_path / "num.docx"
        doc.save(str(path))

        stats = preprocess_docx(path)
        assert stats.numbered == 5

        result = Document(str(path))
        texts = [p.text for p in result.paragraphs]
        assert texts == ["一、总则", "1. 适用范围", "2. 术语", "二、附则", "1. 生效"]
        for p in result.paragraphs:
            assert p._p.xpath(".//w:numPr") == []

    def test_tab_suffix_and_full_level_pattern(self, tmp_path):
        doc = Document()
        levels = (
            _lvl(0, "decimal", "%1", suff="nothing")
            + _lvl(1, "decimal", "%1.%2", suff="tab")
        )
        _add_numbering(doc, levels=levels)
        p1 = doc.add_paragraph("一级")
        _set_num(p1, 90, 0)
        p2 = doc.add_paragraph("二级")
        _set_num(p2, 90, 1)
        path = tmp_path / "lvl.docx"
        doc.save(str(path))

        preprocess_docx(path)
        result = Document(str(path))
        assert result.paragraphs[0].text == "1一级"
        assert result.paragraphs[1].text == "1.1\t二级"

    def test_bullet_symbol_is_mapped(self, tmp_path):
        doc = Document()
        levels = _lvl(0, "bullet", "\uf0b7", suff="space")
        _add_numbering(doc, levels=levels)
        p1 = doc.add_paragraph("条目")
        _set_num(p1, 90, 0)
        path = tmp_path / "bullet.docx"
        doc.save(str(path))

        preprocess_docx(path)
        result = Document(str(path))
        assert result.paragraphs[0].text == "• 条目"

    def test_start_override_is_respected(self, tmp_path):
        doc = Document()
        levels = _lvl(0, "decimal", "%1.", suff="space", start=1)
        _add_numbering(doc, levels=levels)
        numbering = doc.part.numbering_part.element
        # attach a startOverride to num 90: restart at 5
        num_el = numbering.findall(qn("w:num"))[-1]
        num_el.append(
            parse_xml(
                _ns(
                    "w:lvlOverride",
                    'w:ilvl="0"',
                    _ns("w:startOverride", 'w:val="5"'),
                )
            )
        )
        p1 = doc.add_paragraph("甲")
        _set_num(p1, 90, 0)
        p2 = doc.add_paragraph("乙")
        _set_num(p2, 90, 0)
        path = tmp_path / "override.docx"
        doc.save(str(path))

        preprocess_docx(path)
        result = Document(str(path))
        assert [p.text for p in result.paragraphs] == ["5. 甲", "6. 乙"]

    def test_style_based_numbering(self, tmp_path):
        doc = Document()
        _add_numbering(doc, levels=_lvl(0, "chineseCounting", "%1、", suff="nothing"))
        doc.styles.element.append(
            parse_xml(
                _ns(
                    "w:style",
                    'w:type="paragraph" w:styleId="MyList"',
                    '<w:name w:val="MyList"/><w:pPr><w:numPr>'
                    '<w:ilvl w:val="0"/><w:numId w:val="90"/>'
                    "</w:numPr></w:pPr>",
                )
            )
        )
        p1 = doc.add_paragraph("甲")
        p_pr = p1._p.get_or_add_pPr()
        style_el = OxmlElement("w:pStyle")
        style_el.set(qn("w:val"), "MyList")
        p_pr.insert(0, style_el)
        path = tmp_path / "style.docx"
        doc.save(str(path))

        stats = preprocess_docx(path)
        assert stats.numbered == 1
        result = Document(str(path))
        para = result.paragraphs[0]
        assert para.text == "一、甲"
        num_id = para._p.xpath("./w:pPr/w:numPr/w:numId/@w:val")
        assert num_id == ["0"]

    def test_direct_num_id_zero_disables_numbering(self, tmp_path):
        doc = Document()
        _add_numbering(doc, levels=_lvl(0, "decimal", "%1."))
        p1 = doc.add_paragraph("无编号")
        _set_num(p1, 0, 0)
        path = tmp_path / "zero.docx"
        doc.save(str(path))
        stats = preprocess_docx(path)
        assert stats.numbered == 0
        result = Document(str(path))
        assert result.paragraphs[0].text == "无编号"

    def test_numbering_format_numbering_helpers(self):
        assert format_number(1, "chineseCounting") == "一"
        assert format_number(10, "chineseCounting") == "十"
        assert format_number(11, "chineseCounting") == "十一"
        assert format_number(20, "chineseCounting") == "二十"
        assert format_number(101, "chineseCounting") == "一百零一"
        assert format_number(110, "chineseCounting") == "一百一十"
        assert format_number(12, "chineseLegalSimplified") == "拾贰"
        assert format_number(3, "upperRoman") == "III"
        assert format_number(4, "lowerRoman") == "iv"
        assert format_number(1, "lowerLetter") == "a"
        assert format_number(27, "upperLetter") == "AA"
        assert format_number(1, "decimalEnclosedCircle") == "①"
        assert format_number(2, "decimalEnclosedParen") == "⑵"
        assert format_number(3, "decimalFullWidth") == "３"
        assert format_number(2, "decimalZero") == "02"
        assert format_number(2, "ideographTraditional") == "乙"
        assert format_number(2, "none") == ""
        assert format_number(2, "somethingUnknown") == "2"

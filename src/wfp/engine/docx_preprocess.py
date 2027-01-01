"""Pure-Python OOXML preprocessing.

Handles two jobs that used to require Word/WPS COM:
1. Accept all tracked revisions (revisions accepted, deleted content removed).
2. Convert automatic numbering (list/numbering fields) into literal text
   prepended to each paragraph, so later text-based heading detection can
   see numbers like "一、" / "1.".

Everything here works on the ``.docx`` package directly through
python-docx/lxml and never launches Word, WPS or LibreOffice.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

# Revisions that only record formatting changes: drop them when accepting.
_FORMAT_CHANGE_TAGS = (
    "w:rPrChange",
    "w:pPrChange",
    "w:tblPrChange",
    "w:trPrChange",
    "w:tcPrChange",
    "w:sectPrChange",
    "w:numPrChange",
    "w:tblGridChange",
)

# Parents that hold revision marks rather than document content: the mark is
# simply removed instead of unwrapping its children.
_MARK_ONLY_PARENTS = {
    qn("w:rPr"),
    qn("w:pPr"),
    qn("w:trPr"),
    qn("w:tcPr"),
    qn("w:tblPr"),
    qn("w:sectPr"),
}

# Siblings that may sit between two paragraphs without breaking a merge.
_MERGE_IGNORABLE = {
    qn("w:bookmarkStart"),
    qn("w:bookmarkEnd"),
    qn("w:commentRangeStart"),
    qn("w:commentRangeEnd"),
    qn("w:proofErr"),
    qn("w:permStart"),
    qn("w:permEnd"),
}

# Symbol/Wingdings private-use bullets mapped to readable Unicode.
_BULLET_SYMBOLS = {
    "\uf0b7": "•",
    "\uf0a7": "▪",
    "\uf06f": "○",
    "\uf0d8": "➢",
    "\uf0fc": "✓",
    "\uf076": "❖",
    "\uf0a8": "□",
    "\uf0d7": "•",
    "\uf09f": "•",
    "\uf06e": "■",
    "\uf071": "❑",
}

_CN_DIGITS = "零一二三四五六七八九"
_CN_LEGAL_DIGITS = "零壹贰叁肆伍陆柒捌玖"
_ROMAN_TABLE = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)


@dataclass
class PreprocessStats:
    revisions: int = 0
    numbered: int = 0


@dataclass(frozen=True)
class LevelDef:
    start: int = 1
    num_fmt: str = "decimal"
    lvl_text: str = ""
    suff: str = "tab"
    is_lgl: bool = False


# --------------------------------------------------------------------------- public entry


def preprocess_docx(path: str | Path) -> PreprocessStats:
    """Accept revisions and turn automatic numbering into text, in place."""
    doc = Document(str(path))
    stats = PreprocessStats()
    stats.revisions = accept_revisions(doc)
    stats.numbered = convert_numbering_to_text(doc)
    if stats.revisions or stats.numbered:
        doc.save(str(path))
    return stats


# --------------------------------------------------------------------------- revisions


def accept_revisions(doc) -> int:
    """Accept all tracked revisions in the document body. Returns # revisions."""
    body = doc.element.body
    count = 0
    count += _drop_deleted_table_rows(body)
    count += _merge_paragraphs_with_deleted_mark(body)
    count += _remove_deleted_content(body)
    count += _unwrap_inserted_content(body)
    count += _drop_format_changes(body)
    return count


def _drop_deleted_table_rows(root) -> int:
    count = 0
    for row in list(root.iter(qn("w:tr"))):
        tr_pr = row.find(qn("w:trPr"))
        if tr_pr is None:
            continue
        if tr_pr.find(qn("w:del")) is not None:
            parent = row.getparent()
            if parent is not None:
                parent.remove(row)
                count += 1
    return count


def _merge_paragraphs_with_deleted_mark(root) -> int:
    """A deleted paragraph mark means this paragraph merges into the next one."""
    count = 0
    for para in list(root.iter(qn("w:p"))):
        if para.getparent() is None:
            continue
        p_pr = para.find(qn("w:pPr"))
        if p_pr is None:
            continue
        r_pr = p_pr.find(qn("w:rPr"))
        if r_pr is None:
            continue
        mark_del = r_pr.find(qn("w:del"))
        if mark_del is None:
            continue
        r_pr.remove(mark_del)
        count += 1
        nxt = para.getnext()
        while nxt is not None and nxt.tag in _MERGE_IGNORABLE:
            nxt = nxt.getnext()
        if nxt is None or nxt.tag != qn("w:p"):
            continue
        next_p_pr = nxt.find(qn("w:pPr"))
        anchor = next_p_pr
        moved_any = False
        for child in list(para):
            if child is p_pr:
                continue
            if anchor is None:
                nxt.insert(0, child)
            else:
                anchor.addnext(child)
            anchor = child
            moved_any = True
        if moved_any or next_p_pr is not None:
            parent = para.getparent()
            if parent is not None:
                parent.remove(para)
    return count


def _remove_deleted_content(root) -> int:
    count = 0
    for tag in ("w:del", "w:moveFrom"):
        for elem in list(root.iter(qn(tag))):
            parent = elem.getparent()
            if parent is None:
                continue
            if parent.tag == qn("w:trPr"):
                # handled by row drop; remove the mark if it survived
                parent.remove(elem)
            else:
                parent.remove(elem)
            count += 1
    return count


def _unwrap_inserted_content(root) -> int:
    count = 0
    for tag in ("w:ins", "w:moveTo"):
        for elem in list(root.iter(qn(tag))):
            parent = elem.getparent()
            if parent is None:
                continue
            if parent.tag in _MARK_ONLY_PARENTS:
                parent.remove(elem)
            else:
                for child in list(elem):
                    elem.addprevious(child)
                parent.remove(elem)
            count += 1
    return count


def _drop_format_changes(root) -> int:
    count = 0
    for tag in _FORMAT_CHANGE_TAGS:
        for elem in list(root.iter(qn(tag))):
            parent = elem.getparent()
            if parent is not None:
                parent.remove(elem)
                count += 1
    return count


# --------------------------------------------------------------------------- numbering


def convert_numbering_to_text(doc) -> int:
    """Replace automatic numbering with literal text; returns # paragraphs."""
    try:
        numbering_el = doc.part.numbering_part.element
    except Exception:
        return 0
    levels_by_num = _parse_numbering(numbering_el)
    if not levels_by_num:
        return 0
    style_numbering = _parse_style_numbering(doc)
    counters: Dict[int, Dict[int, int]] = {}
    converted = 0
    for para in doc.element.body.iter(qn("w:p")):
        resolved = _resolve_paragraph_numbering(para, style_numbering)
        if resolved is None:
            continue
        num_id, ilvl = resolved
        levels = levels_by_num.get(num_id)
        if not levels:
            continue
        level = levels.get(ilvl) or levels.get(0)
        if level is None or level.num_fmt == "none":
            continue
        text = _next_number_text(num_id, ilvl, levels, counters)
        if not text:
            continue
        suffix = {"tab": "\t", "space": " "}.get(level.suff, "")
        _prepend_number_text(para, text + suffix)
        _clear_paragraph_numbering(para, style_numbering)
        converted += 1
    return converted


def _parse_numbering(numbering_el) -> Dict[int, Dict[int, LevelDef]]:
    abstracts: Dict[str, Dict[int, LevelDef]] = {}
    nums: Dict[str, Tuple[Optional[str], Dict[int, Tuple[object, object]]]] = {}
    for elem in numbering_el:
        if elem.tag == qn("w:abstractNum"):
            abstract_id = elem.get(qn("w:abstractNumId"))
            if abstract_id is None:
                continue
            levels: Dict[int, LevelDef] = {}
            for lvl in elem.findall(qn("w:lvl")):
                try:
                    ilvl = int(lvl.get(qn("w:ilvl")) or 0)
                except (TypeError, ValueError):
                    ilvl = 0
                levels[ilvl] = _parse_lvl(lvl)
            abstracts[abstract_id] = levels
        elif elem.tag == qn("w:num"):
            num_id = elem.get(qn("w:numId"))
            if num_id is None:
                continue
            abstract_ref = elem.find(qn("w:abstractNumId"))
            abstract_id = (
                abstract_ref.get(qn("w:val")) if abstract_ref is not None else None
            )
            overrides: Dict[int, Tuple[object, object]] = {}
            for override in elem.findall(qn("w:lvlOverride")):
                try:
                    ilvl = int(override.get(qn("w:ilvl")) or 0)
                except (TypeError, ValueError):
                    ilvl = 0
                overrides[ilvl] = (
                    override.find(qn("w:lvl")),
                    override.find(qn("w:startOverride")),
                )
            nums[num_id] = (abstract_id, overrides)

    result: Dict[int, Dict[int, LevelDef]] = {}
    for num_id, (abstract_id, overrides) in nums.items():
        levels = dict(abstracts.get(abstract_id or "", {}))
        for ilvl, (lvl_el, start_el) in overrides.items():
            if lvl_el is not None:
                levels[ilvl] = _parse_lvl(lvl_el)
            if start_el is not None and ilvl in levels:
                try:
                    start = int(start_el.get(qn("w:val")) or 0)
                except (TypeError, ValueError):
                    start = levels[ilvl].start
                levels[ilvl] = replace(levels[ilvl], start=start)
        try:
            result[int(num_id)] = levels
        except (TypeError, ValueError):
            continue
    return result


def _parse_lvl(lvl_el) -> LevelDef:
    start = 1
    start_el = lvl_el.find(qn("w:start"))
    if start_el is not None:
        try:
            start = int(start_el.get(qn("w:val")) or 1)
        except (TypeError, ValueError):
            start = 1
    try:
        start = int(start)
    except (TypeError, ValueError):
        start = 1
    fmt_el = lvl_el.find(qn("w:numFmt"))
    num_fmt = (fmt_el.get(qn("w:val")) if fmt_el is not None else None) or "decimal"
    text_el = lvl_el.find(qn("w:lvlText"))
    lvl_text = (text_el.get(qn("w:val")) if text_el is not None else None) or ""
    suff_el = lvl_el.find(qn("w:suff"))
    suff = (suff_el.get(qn("w:val")) if suff_el is not None else None) or "tab"
    lgl_el = lvl_el.find(qn("w:isLgl"))
    is_lgl = False
    if lgl_el is not None:
        val = (lgl_el.get(qn("w:val")) or "1").strip().lower()
        is_lgl = val not in ("0", "false", "off")
    return LevelDef(start=start, num_fmt=num_fmt, lvl_text=lvl_text, suff=suff, is_lgl=is_lgl)


def _parse_style_numbering(doc) -> Dict[str, Optional[Tuple[int, int]]]:
    """Map paragraph style ID -> (numId, ilvl) inherited via basedOn."""
    try:
        styles_el = doc.styles.element
    except Exception:
        return {}
    raw: Dict[str, Tuple[Optional[Tuple[int, int]], Optional[str]]] = {}
    for style in styles_el.findall(qn("w:style")):
        style_id = style.get(qn("w:styleId"))
        if not style_id:
            continue
        style_type = style.get(qn("w:type"))
        if style_type not in (None, "paragraph"):
            continue
        based_el = style.find(qn("w:basedOn"))
        based_on = based_el.get(qn("w:val")) if based_el is not None else None
        numbering = None
        p_pr = style.find(qn("w:pPr"))
        if p_pr is not None:
            num_pr = p_pr.find(qn("w:numPr"))
            if num_pr is not None:
                num_id_val = _num_pr_value(num_pr, "w:numId")
                if num_id_val is not None:
                    try:
                        num_id = int(num_id_val)
                    except (TypeError, ValueError):
                        num_id = None
                    if num_id is not None:
                        ilvl = _num_pr_value(num_pr, "w:ilvl")
                        try:
                            ilvl_int = int(ilvl) if ilvl is not None else 0
                        except (TypeError, ValueError):
                            ilvl_int = 0
                        numbering = (num_id, ilvl_int)
        raw[style_id] = (numbering, based_on)

    resolved: Dict[str, Optional[Tuple[int, int]]] = {}

    def resolve(style_id: str, seen: frozenset) -> Optional[Tuple[int, int]]:
        if style_id in resolved:
            return resolved[style_id]
        if style_id in seen or style_id not in raw:
            return None
        numbering, based_on = raw[style_id]
        result = numbering
        if result is None and based_on:
            result = resolve(based_on, seen | {style_id})
        resolved[style_id] = result
        return result

    for style_id in raw:
        resolve(style_id, frozenset())
    return resolved


def _num_pr_value(num_pr, tag: str) -> Optional[str]:
    child = num_pr.find(qn(tag))
    if child is None:
        return None
    return child.get(qn("w:val"))


def _resolve_paragraph_numbering(
    para, style_numbering: Dict[str, Optional[Tuple[int, int]]]
) -> Optional[Tuple[int, int]]:
    p_pr = para.find(qn("w:pPr"))
    if p_pr is None:
        return None
    num_pr = p_pr.find(qn("w:numPr"))
    if num_pr is not None:
        num_id_val = _num_pr_value(num_pr, "w:numId")
        if num_id_val is not None:
            try:
                num_id = int(num_id_val)
            except (TypeError, ValueError):
                return None
            if num_id == 0:
                return None
            ilvl_val = _num_pr_value(num_pr, "w:ilvl")
            try:
                ilvl = int(ilvl_val) if ilvl_val is not None else 0
            except (TypeError, ValueError):
                ilvl = 0
            return num_id, ilvl
    style_el = p_pr.find(qn("w:pStyle"))
    if style_el is not None:
        style_id = style_el.get(qn("w:val"))
        if style_id:
            numbering = style_numbering.get(style_id)
            if numbering and numbering[0] != 0:
                return numbering
    return None


def _next_number_text(
    num_id: int,
    ilvl: int,
    levels: Dict[int, LevelDef],
    counters: Dict[int, Dict[int, int]],
) -> str:
    state = counters.setdefault(num_id, {})
    for deeper in [k for k in state if k > ilvl]:
        del state[deeper]
    level = levels.get(ilvl) or levels.get(0)
    if level is None:
        return ""
    if ilvl in state:
        state[ilvl] += 1
    else:
        state[ilvl] = level.start

    def current(level_index: int) -> int:
        if level_index in state:
            return state[level_index]
        defn = levels.get(level_index)
        return defn.start if defn is not None else 0

    if level.num_fmt == "bullet":
        return _bullet_text(level.lvl_text)

    def render(match: re.Match) -> str:
        index = int(match.group(1)) - 1
        defn = levels.get(index)
        if defn is None:
            return ""
        fmt = "decimal" if level.is_lgl else defn.num_fmt
        return format_number(current(index), fmt)

    return re.sub(r"%([1-9])", render, level.lvl_text or "")


def _bullet_text(text: str) -> str:
    if not text:
        return "•"
    mapped = "".join(_BULLET_SYMBOLS.get(ch, ch) for ch in text)
    if not mapped.strip():
        return "•"
    return mapped


def format_number(value: int, num_fmt: str) -> str:
    """Render an integer using an OOXML ``w:numFmt`` value."""
    fmt = num_fmt or "decimal"
    try:
        n = int(value)
    except (TypeError, ValueError):
        return str(value)
    if fmt == "none":
        return ""
    if fmt == "decimal":
        return str(n)
    if fmt == "decimalZero":
        return f"{n:02d}" if 0 <= n < 10 else str(n)
    if fmt in (
        "chineseCounting",
        "chineseCountingThousand",
        "chineseLegalSimplified",
        "ideographDigital",
        "japaneseCounting",
        "taiwaneseCounting",
        "taiwaneseCountingThousand",
    ):
        if fmt == "chineseLegalSimplified":
            return _chinese_numeral(n, _CN_LEGAL_DIGITS)
        return _chinese_numeral(n)
    if fmt == "ideographTraditional":
        chars = "甲乙丙丁戊己庚辛壬癸"
        return chars[n - 1] if 1 <= n <= 10 else str(n)
    if fmt == "ideographEnclosedCircle":
        return chr(0x3280 + n - 1) if 1 <= n <= 10 else str(n)
    if fmt == "decimalEnclosedCircle":
        return chr(0x2460 + n - 1) if 1 <= n <= 20 else str(n)
    if fmt == "decimalEnclosedCircleChinese":
        return chr(0x2460 + n - 1) if 1 <= n <= 20 else str(n)
    if fmt == "decimalEnclosedParen":
        return chr(0x2474 + n - 1) if 1 <= n <= 20 else str(n)
    if fmt == "decimalEnclosedFullstop":
        return chr(0x2488 + n - 1) if 1 <= n <= 20 else str(n)
    if fmt == "decimalFullWidth":
        digits = str(abs(n))
        body = "".join(chr(0xFF10 + int(ch)) for ch in digits)
        return ("-" + body) if n < 0 else body
    if fmt in ("lowerLetter", "upperLetter"):
        letters = _alpha_sequence(n)
        return letters.lower() if fmt == "lowerLetter" else letters.upper()
    if fmt in ("lowerRoman", "upperRoman"):
        roman = _roman_numeral(n)
        return roman.lower() if fmt == "lowerRoman" else roman
    if fmt == "ordinal":
        if 10 <= n % 100 <= 20:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suffix}"
    if fmt == "ordinalText":
        words = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}
        return words.get(n, str(n))
    return str(n)


def _chinese_numeral(n: int, digits: str = _CN_DIGITS) -> str:
    if n <= 0:
        return str(n)
    if n >= 10000:
        return str(n)
    if n < 10:
        return digits[n]
    units = ((1000, "千"), (100, "百"), (10, "十"), (1, ""))
    if digits is _CN_LEGAL_DIGITS:
        units = ((1000, "仟"), (100, "佰"), (10, "拾"), (1, ""))
    parts: List[str] = []
    pending_zero = False
    remain = n
    for unit, name in units:
        digit = remain // unit
        remain %= unit
        if digit:
            if pending_zero and parts:
                parts.append("零")
            if not (digit == 1 and unit == 10 and not parts):
                parts.append(digits[digit] + name)
            else:
                parts.append(name)
            pending_zero = False
        elif parts:
            pending_zero = True
    return "".join(parts)


def _alpha_sequence(n: int) -> str:
    if n <= 0:
        return str(n)
    letters: List[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(reversed(letters))


def _roman_numeral(n: int) -> str:
    if n <= 0 or n > 3999:
        return str(n)
    out: List[str] = []
    remain = n
    for value, symbol in _ROMAN_TABLE:
        while remain >= value:
            out.append(symbol)
            remain -= value
    return "".join(out)


def _prepend_number_text(para, text: str) -> None:
    p_pr = para.find(qn("w:pPr"))
    r_pr = None
    if p_pr is not None:
        paragraph_mark_r_pr = p_pr.find(qn("w:rPr"))
        if paragraph_mark_r_pr is not None:
            r_pr = copy.deepcopy(paragraph_mark_r_pr)
            for tag in ("w:ins", "w:del", "w:rPrChange"):
                for child in r_pr.findall(qn(tag)):
                    r_pr.remove(child)
    if r_pr is None:
        first_run = para.find(qn("w:r"))
        if first_run is not None:
            source = first_run.find(qn("w:rPr"))
            if source is not None:
                r_pr = copy.deepcopy(source)
    run = OxmlElement("w:r")
    if r_pr is not None:
        run.append(r_pr)
    text_el = OxmlElement("w:t")
    text_el.set(XML_SPACE, "preserve")
    text_el.text = text
    run.append(text_el)
    inserted = False
    for child in para:
        if child is not p_pr:
            child.addprevious(run)
            inserted = True
            break
    if not inserted:
        para.append(run)


def _clear_paragraph_numbering(
    para, style_numbering: Dict[str, Optional[Tuple[int, int]]]
) -> None:
    p_pr = para.find(qn("w:pPr"))
    style_has_numbering = False
    if p_pr is not None:
        style_el = p_pr.find(qn("w:pStyle"))
        if style_el is not None:
            style_id = style_el.get(qn("w:val"))
            if style_id and style_numbering.get(style_id):
                style_has_numbering = True
        num_pr = p_pr.find(qn("w:numPr"))
        if num_pr is not None:
            p_pr.remove(num_pr)
    if not style_has_numbering:
        return
    if p_pr is None:
        p_pr = OxmlElement("w:pPr")
        para.insert(0, p_pr)
    new_num_pr = OxmlElement("w:numPr")
    num_id = OxmlElement("w:numId")
    num_id.set(qn("w:val"), "0")
    new_num_pr.append(num_id)
    p_pr.append(new_num_pr)

"""Core document formatting engine for Word Formatter Pro.

This module is intentionally independent from any GUI framework so the GUI,
CLI and tests can reuse the same formatter implementation.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Sequence, Tuple

from docx import Document
from docx.document import Document as _Document
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph

from ..config import (
    BLANK_LINE_MODE_DELETE_SINGLE,
    BLANK_LINE_MODE_KEEP_SINGLE,
    BLANK_LINE_MODE_OPTIONS,
    BLANK_LINE_MODE_PRESERVE,
    DEFAULT_BLANK_LINE_MODE,
)
from .legacy import (
    IS_WINDOWS,
    LegacyConversionUnavailable,
    SofficeConverter,
    WPSAppManager,
    com_available,
    initialize_com_for_thread,
    uninitialize_com_for_thread,
)

logger = logging.getLogger(__name__)

LARGE_FOLDER_FILE_CONFIRM_THRESHOLD = 1000
SUPPORTED_FILE_EXTENSIONS = (".docx", ".doc", ".wps", ".txt", ".md")

RE_SAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
RE_HAS_CHINESE = re.compile(r"[\u4e00-\u9fff]")

# Markdown cleanup rules
RE_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
RE_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
RE_MD_HTML_TAG = re.compile(r"<[^>]+>")
RE_MD_INLINE_CODE = re.compile(r"`([^`]+)`")
RE_MD_BOLD_ASTERISK = re.compile(r"\*\*(.*?)\*\*")
RE_MD_BOLD_UNDERSCORE = re.compile(r"__(.*?)__")
RE_MD_HEADER = re.compile(r"^\s*#+\s+(.*)")
RE_MD_BLOCKQUOTE = re.compile(r"^\s*>\s?(.*)")
RE_MD_HORIZONTAL_RULE = re.compile(r"^\s*[-*_]{3,}\s*$")
RE_MD_UNORDERED_LIST_BLOCK = re.compile(r"^\s*[*+-]\s+")
RE_MD_UNORDERED_LIST = re.compile(r"^\s*[*+-]\s")
RE_MD_BULLET_WITH_CONTENT = re.compile(r"^(\s*[*+-]\s)(.*)")
RE_MD_EMPHASIS_ASTERISK = re.compile(r"(?<!\\)\*([^\s*][^*]*?)(?<!\\)\*")

# Table helpers
RE_CURRENCY_PREFIX = re.compile(r"^[¥￥$]")
RE_CURRENCY_SUFFIX = re.compile(r"(元|万元|亿元)$")
RE_NUMERIC_TABLE_TEXT = re.compile(r"^[-+]?(?:\d+(?:\.\d+)?|\.\d+)%?$")

# Heading / element rules
CHINESE_NUM_PATTERN = "[一二三四五六七八九十百千万零]+"
RE_TITLE_H1 = re.compile("^" + CHINESE_NUM_PATTERN + r"\s*、")
RE_TITLE_H2 = re.compile("^[（\\(]" + CHINESE_NUM_PATTERN + "[）\\)]")
RE_HEADING_H1 = re.compile(r"^[一二三四五六七八九十百千万零]+\s*、")
RE_HEADING_H2 = re.compile(r"^[（\(][一二三四五六七八九十百千万零]+[）\)]")
RE_HEADING_H3 = re.compile(r"^\d+\s*[\.．]")
RE_HEADING_H4 = re.compile(r"^[（\(]\d+[）\)]")
RE_ATTACHMENT = re.compile(r"^附件\s*(\d+|[一二三四五六七八九十百千万零]+)?\s*[:：]?$")
RE_H2_INLINE_TITLE = re.compile(r"^[（\(](.+?)[）\)](.*)", re.DOTALL)

# Word-native structure rules (styles / TOC fields). Localized names are matched too
# because WPS and Chinese Word editions can store Chinese style names.
RE_STYLE_HEADING = re.compile(r"^(?:heading|标题)\s*([1-9])$", re.IGNORECASE)
RE_TOC_STYLE = re.compile(r"^(?:toc|目录)\s*\d+", re.IGNORECASE)
RE_TOC_FIELD_INSTR = re.compile(r"^TOC\b", re.IGNORECASE)
RE_TOC_TITLE = re.compile(r"^目\s*录$")
# A subtitle belongs to the title block on the same page; a large run of empty
# paragraphs means the next block is a new section/page, not a subtitle.
MAX_SUBTITLE_GAP_PARAGRAPHS = 5

_FONT_THEME_ATTRS = (
    "w:eastAsiaTheme",
    "w:asciiTheme",
    "w:hAnsiTheme",
    "w:cstheme",
    "w:csTheme",
)


class WordProcessor:
    """Formats .docx/.doc/.wps/.txt/.md into a styled .docx."""

    def __init__(
        self,
        config: dict,
        log_callback: Optional[Callable[[str], None]] = None,
        remove_blank_lines: bool = True,
        blank_line_mode: Optional[str] = None,
        com_manager: Optional[WPSAppManager] = None,
        soffice_path: Optional[str] = None,
        soffice_timeout: int = 120,
        font_resolver: Optional[Callable[[str], Optional[str]]] = None,
    ):
        self.config = config if config is not None else {}
        self.temp_files: List[str] = []
        self.sys_temp_dir = tempfile.gettempdir()
        self.log_callback = log_callback
        self.com_manager = com_manager or WPSAppManager(log_callback)
        self._owns_com_manager = com_manager is None
        self.soffice_path = soffice_path
        self.soffice_timeout = soffice_timeout
        self.soffice_converter = None
        self.font_resolver = font_resolver
        self.blank_line_mode = self._normalize_blank_line_mode(
            blank_line_mode or self.config.get("blank_line_mode"),
            remove_blank_lines=remove_blank_lines,
        )
        self.remove_blank_lines = self.blank_line_mode == BLANK_LINE_MODE_DELETE_SINGLE

    # ------------------------------------------------------------------ logging
    def _log(self, message: str) -> None:
        if self.log_callback:
            self.log_callback(message)

    # ------------------------------------------------------------------ COM helpers
    @staticmethod
    def _com_available() -> bool:
        return WPSAppManager._com_available()

    @staticmethod
    def _com_unavailable_message(file_ext: Optional[str] = None) -> str:
        return WPSAppManager._com_unavailable_message(file_ext)

    # ------------------------------------------------------------------ OOXML probes
    @staticmethod
    def _paragraph_has_ooxml(para: Paragraph, tag_name: str) -> bool:
        return para._p.find(".//" + qn(tag_name)) is not None

    @classmethod
    def _has_field_codes(cls, para: Paragraph) -> bool:
        return cls._paragraph_has_ooxml(para, "w:fldChar") or cls._paragraph_has_ooxml(
            para, "w:instrText"
        )

    @classmethod
    def _has_drawing_or_pict(cls, para: Paragraph) -> bool:
        return cls._paragraph_has_ooxml(para, "w:drawing") or cls._paragraph_has_ooxml(
            para, "w:pict"
        )

    @classmethod
    def _has_embedded_object(cls, para: Paragraph) -> bool:
        return cls._paragraph_has_ooxml(para, "w:object")

    # ------------------------------------------------------------------ Word-native structure probes
    @staticmethod
    def _style_name(para: Paragraph) -> str:
        try:
            style = para.style
        except Exception:
            return ""
        if style is None:
            return ""
        try:
            return (style.name or "").strip()
        except Exception:
            return ""

    @classmethod
    def _get_style_heading_level(cls, para: Paragraph) -> Optional[int]:
        """Return 1..9 when the paragraph style resolves to a heading level.

        Follows the ``based-on`` chain so custom styles derived from Heading N
        (common in Word/WPS templates) inherit the level, and accepts styles
        that declare an outline level directly.
        """
        try:
            style = para.style
        except Exception:
            return None
        seen = set()
        while style is not None:
            element = getattr(style, "element", None)
            key = id(element) if element is not None else id(style)
            if key in seen:
                break
            seen.add(key)
            try:
                name = (style.name or "").strip()
            except Exception:
                name = ""
            match = RE_STYLE_HEADING.match(name)
            if match:
                return int(match.group(1))
            if element is not None:
                p_pr = element.find(qn("w:pPr"))
                if p_pr is not None:
                    outline = p_pr.find(qn("w:outlineLvl"))
                    if outline is not None:
                        try:
                            value = int(outline.get(qn("w:val")))
                        except (TypeError, ValueError):
                            value = 9
                        if 0 <= value <= 8:
                            return value + 1
            try:
                style = style.base_style
            except Exception:
                style = None
        return None

    @classmethod
    def _is_toc_style_paragraph(cls, para: Paragraph) -> bool:
        return RE_TOC_STYLE.match(cls._style_name(para)) is not None

    @classmethod
    def _is_toc_title_paragraph(cls, para: Paragraph) -> bool:
        text = para.text.strip()
        if not RE_TOC_TITLE.match(text):
            return False
        return (
            cls._get_style_heading_level(para) is not None
            or cls._get_paragraph_alignment(para) == WD_ALIGN_PARAGRAPH.CENTER
        )

    @classmethod
    def _collect_toc_block_indices(cls, blocks: Sequence[object]) -> set:
        """Collect block indices that belong to a table of contents.

        Covers three real-world shapes: paragraphs using toc styles, the
        "目 录"/"目录" title, and multi-paragraph TOC fields (w:fldChar +
        ``TOC`` instruction) whose entries use plain styles.
        """
        indices = set()
        in_toc_field = False
        depth = 0
        for idx, block in enumerate(blocks):
            if not isinstance(block, Paragraph):
                if in_toc_field:
                    in_toc_field = False
                    depth = 0
                continue
            para = block
            has_toc_instr = False
            for elem in para._p.iter():
                if elem.tag == qn("w:fldChar"):
                    fld_type = elem.get(qn("w:fldCharType"))
                    if fld_type == "begin":
                        depth += 1
                    elif fld_type == "end":
                        depth = max(0, depth - 1)
                elif elem.tag == qn("w:instrText"):
                    if RE_TOC_FIELD_INSTR.match((elem.text or "").strip()):
                        has_toc_instr = True
            if has_toc_instr:
                in_toc_field = True
            if (
                in_toc_field
                or cls._is_toc_style_paragraph(para)
                or cls._is_toc_title_paragraph(para)
            ):
                indices.add(idx)
            if in_toc_field and depth <= 0:
                in_toc_field = False
        return indices

    # ------------------------------------------------------------------ blank line modes
    @staticmethod
    def _normalize_blank_line_mode(mode, remove_blank_lines: bool = True) -> str:
        if mode in BLANK_LINE_MODE_OPTIONS:
            return mode
        if mode in ("preserve", "none"):
            return BLANK_LINE_MODE_PRESERVE
        if mode in ("delete_single", "remove_single"):
            return BLANK_LINE_MODE_DELETE_SINGLE
        if mode in ("keep_single", "compress"):
            return BLANK_LINE_MODE_KEEP_SINGLE
        if isinstance(mode, bool):
            return BLANK_LINE_MODE_DELETE_SINGLE if mode else BLANK_LINE_MODE_KEEP_SINGLE
        if remove_blank_lines:
            return BLANK_LINE_MODE_DELETE_SINGLE
        return BLANK_LINE_MODE_KEEP_SINGLE

    # ------------------------------------------------------------------ temp files
    def _cleanup_temp_files(self) -> None:
        if not self.temp_files:
            return
        self._log("正在清理本轮临时文件...")
        for path in self.temp_files:
            try:
                if os.path.exists(path):
                    os.remove(path)
                    self._log(f"  > 临时文件 {os.path.basename(path)} 已删除")
            except OSError as exc:
                self._log(f"  > 警告：删除临时文件 {path} 失败: {exc}")
        self.temp_files.clear()

    def _make_temp_docx_path(self, prefix: str, base_name: str) -> str:
        safe_base_name = RE_SAFE_FILENAME_CHARS.sub("_", base_name).strip(" ._")
        safe_base_name = (safe_base_name or "document")[:80]
        temp_name = f"~temp_{prefix}_{safe_base_name}_{os.getpid()}_{uuid.uuid4().hex[:8]}.docx"
        temp_path = os.path.join(self.sys_temp_dir, temp_name)
        self.temp_files.append(temp_path)
        return temp_path

    # ------------------------------------------------------------------ legacy conversion
    def _get_wps_app(self):
        return self.com_manager.get_app()

    def _get_soffice_converter(self) -> SofficeConverter:
        if self.soffice_converter is None:
            self.soffice_converter = SofficeConverter(self.soffice_path, self.soffice_timeout)
        return self.soffice_converter

    def _convert_legacy_with_com(self, input_path: str, temp_docx_path: str) -> None:
        app = self._get_wps_app()
        doc_com = None
        try:
            doc_com = app.Documents.Open(os.path.abspath(input_path), ReadOnly=1)
            doc_com.SaveAs2(os.path.abspath(temp_docx_path), FileFormat=12)
        finally:
            if doc_com is not None:
                doc_com.Close()
        self._log("文件格式转换完成。")

    def _convert_legacy_with_soffice(self, input_path: str, temp_docx_path: str) -> None:
        converter = self._get_soffice_converter()
        if not converter.available:
            raise LegacyConversionUnavailable(
                f"{self._com_unavailable_message(os.path.splitext(input_path)[1].lower())} "
                "已跳过该旧格式文件，继续处理其他可支持文件。"
            )
        converted_path, work_dir = converter.convert_to_docx(input_path, self._log)
        try:
            shutil.copy2(converted_path, temp_docx_path)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        self._log("LibreOffice 文件格式转换完成。")

    def quit_com_app(self) -> None:
        if self._owns_com_manager:
            self.com_manager.quit()

    # ------------------------------------------------------------------ symbol normalization helpers
    @staticmethod
    def _has_chinese(text: Optional[str]) -> bool:
        return bool(RE_HAS_CHINESE.search(text or ""))

    @staticmethod
    def _is_digit_or_latin(ch: str) -> bool:
        if not ch:
            return False
        code = ord(ch)
        return (
            ch.isdigit()
            or "A" <= ch <= "Z"
            or "a" <= ch <= "z"
            or 65296 <= code <= 65305
            or 65313 <= code <= 65338
            or 65345 <= code <= 65370
        )

    @staticmethod
    def _prev_non_space(text: str, index: int) -> str:
        i = index - 1
        while i >= 0 and text[i].isspace():
            i -= 1
        return text[i] if i >= 0 else ""

    @staticmethod
    def _next_non_space(text: str, index: int) -> str:
        i = index + 1
        n = len(text)
        while i < n and text[i].isspace():
            i += 1
        return text[i] if i < n else ""

    @classmethod
    def _is_after_digit_or_latin(cls, text: str, index: int) -> bool:
        return cls._is_digit_or_latin(cls._prev_non_space(text, index))

    @classmethod
    def _is_before_digit_or_latin(cls, text: str, index: int) -> bool:
        return cls._is_digit_or_latin(cls._next_non_space(text, index))

    @classmethod
    def _normalize_ellipsis(cls, text: str) -> str:
        dot_chars = {".", "．", "。"}
        chars: List[str] = []
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch not in dot_chars:
                chars.append(ch)
                i += 1
                continue
            j = i + 1
            while j < n and text[j] in dot_chars:
                j += 1
            if j - i >= 3 and not cls._is_after_digit_or_latin(text, i):
                chars.append("……")
            else:
                chars.append(text[i:j])
            i = j
        return "".join(chars)

    @classmethod
    def _normalize_simple_punctuation(cls, text: str) -> str:
        replacements = {
            ",": "，",
            ".": "。",
            "．": "。",
            ";": "；",
            ":": "：",
            "?": "？",
            "!": "！",
        }
        dot_chars = {".", "．", "。"}
        chars = list(text)
        for i, ch in enumerate(chars):
            if ch not in replacements:
                continue
            if ch in dot_chars:
                prev_is_dot = i > 0 and text[i - 1] in dot_chars
                next_is_dot = i + 1 < len(text) and text[i + 1] in dot_chars
                if prev_is_dot or next_is_dot:
                    continue
            if cls._is_after_digit_or_latin(text, i):
                continue
            chars[i] = replacements[ch]
        return "".join(chars)

    @classmethod
    def _normalize_bracket_pairs(cls, text: str) -> str:
        pair_sets = [
            ({"(": "（", "（": "（"}, {")": "）", "）": "）"}),
            ({"[": "［", "［": "［"}, {"]": "］", "］": "］"}),
        ]
        result = text
        for open_chars, close_chars in pair_sets:
            source = result
            chars = list(result)
            stack: List[int] = []
            for i, ch in enumerate(chars):
                if ch in open_chars:
                    stack.append(i)
                elif ch in close_chars and stack:
                    open_index = stack.pop()
                    content = "".join(chars[open_index + 1 : i])
                    if (
                        cls._has_chinese(content)
                        and not cls._is_after_digit_or_latin(source, open_index)
                        and not cls._is_before_digit_or_latin(source, i)
                    ):
                        chars[open_index] = open_chars[chars[open_index]]
                        chars[i] = close_chars[ch]
            result = "".join(chars)
        return result

    @classmethod
    def _normalize_quote_pairs(
        cls,
        text: str,
        quote_chars,
        left_quote: str,
        right_quote: str,
        skip_inner_latin: bool = False,
    ) -> str:
        chars = list(text)
        open_index: Optional[int] = None
        for i, ch in enumerate(chars):
            if ch not in quote_chars:
                continue
            prev_is_latin = cls._is_after_digit_or_latin(text, i)
            next_is_latin = cls._is_before_digit_or_latin(text, i)
            if skip_inner_latin and prev_is_latin and next_is_latin:
                continue
            if open_index is None:
                if prev_is_latin:
                    continue
                open_index = i
            else:
                content = "".join(chars[open_index + 1 : i])
                should_normalize = (
                    cls._has_chinese(content)
                    and not cls._is_after_digit_or_latin(text, open_index)
                    and not cls._is_before_digit_or_latin(text, i)
                )
                if should_normalize:
                    chars[open_index] = left_quote
                    chars[i] = right_quote
                open_index = None
        return "".join(chars)

    @classmethod
    def _normalize_symbols_in_text(cls, text: str) -> str:
        if not text or not cls._has_chinese(text):
            return text
        result = cls._normalize_bracket_pairs(text)
        result = cls._normalize_ellipsis(result)
        result = cls._normalize_quote_pairs(
            result, {'"', "“", "”", "„", "‟", "「", "」"}, "“", "”"
        )
        result = cls._normalize_quote_pairs(
            result,
            {"'", "‘", "’", "‚", "‛"},
            "‘",
            "’",
            skip_inner_latin=True,
        )
        result = cls._normalize_simple_punctuation(result)
        return result

    @staticmethod
    def _redistribute_text_to_runs(runs, new_full_text: str) -> None:
        if not runs:
            return
        run_lengths = [len(run.text) for run in runs]
        if len(new_full_text) == sum(run_lengths):
            pos = 0
            for run, length in zip(runs, run_lengths):
                run.text = new_full_text[pos : pos + length]
                pos += length
            return
        runs[0].text = new_full_text
        for run in runs[1:]:
            run.text = ""

    def _normalize_paragraph_symbols(self, para: Paragraph) -> bool:
        text = para.text
        if not text.strip() or not para.runs:
            return False
        if self._has_field_codes(para):
            return False
        normalized = self._normalize_symbols_in_text(text)
        if normalized == text:
            return False
        self._redistribute_text_to_runs(para.runs, normalized)
        return True

    def _normalize_document_symbols(self, doc) -> int:
        changes = 0
        for para in doc.paragraphs:
            if self._normalize_paragraph_symbols(para):
                changes += 1
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        if self._normalize_paragraph_symbols(para):
                            changes += 1
        return changes

    # ------------------------------------------------------------------ markdown / blank lines / text reading
    @staticmethod
    def _clean_markdown(text: str) -> str:
        """Clean Markdown content to plain text while keeping numbering."""
        if not text:
            return ""
        text = RE_MD_IMAGE.sub(r"\1", text)
        text = RE_MD_LINK.sub(r"\1", text)
        text = RE_MD_HTML_TAG.sub("", text)
        text = RE_MD_INLINE_CODE.sub(r"\1", text)
        text = RE_MD_BOLD_ASTERISK.sub(r"\1", text)
        text = RE_MD_BOLD_UNDERSCORE.sub(r"\1", text)
        new_lines: List[str] = []
        for line in text.split("\n"):
            cleaned_line = line
            header_match = RE_MD_HEADER.match(cleaned_line)
            if header_match:
                cleaned_line = header_match.group(1)
            else:
                blockquote_match = RE_MD_BLOCKQUOTE.match(cleaned_line)
                if blockquote_match:
                    cleaned_line = blockquote_match.group(1)
                if RE_MD_HORIZONTAL_RULE.match(cleaned_line):
                    cleaned_line = ""
                is_bullet = RE_MD_UNORDERED_LIST.match(cleaned_line)

                def _remove_stars(m):
                    return m.group(1)

                if is_bullet:
                    bullet_match = RE_MD_BULLET_WITH_CONTENT.match(cleaned_line)
                    if bullet_match:
                        marker = bullet_match.group(1)
                        content = bullet_match.group(2)
                        content = RE_MD_EMPHASIS_ASTERISK.sub(_remove_stars, content)
                        cleaned_line = marker + content
                else:
                    cleaned_line = RE_MD_EMPHASIS_ASTERISK.sub(_remove_stars, cleaned_line)
            new_lines.append(cleaned_line)
        return "\n".join(new_lines)

    @staticmethod
    def _remove_blank_lines_from_text(text: str, keep_single_blank_lines: bool = False) -> str:
        """Merge runs of 2+ blank lines into one; optionally keep single blank lines."""
        if not text:
            return text
        result: List[str] = []
        blank_count = 0
        for line in text.split("\n"):
            if line.strip() == "":
                blank_count += 1
                continue
            if blank_count >= 2 or (blank_count == 1 and keep_single_blank_lines):
                result.append("")
            result.append(line)
            blank_count = 0
        if blank_count >= 2 or (blank_count == 1 and keep_single_blank_lines):
            result.append("")
        return "\n".join(result)

    def _normalize_text_blank_lines(self, text: str) -> str:
        if self.blank_line_mode == BLANK_LINE_MODE_PRESERVE:
            return text
        return self._remove_blank_lines_from_text(
            text, keep_single_blank_lines=(self.blank_line_mode == BLANK_LINE_MODE_KEEP_SINGLE)
        )

    def _log_blank_line_mode(self, source_name: str) -> None:
        if self.blank_line_mode == BLANK_LINE_MODE_PRESERVE:
            self._log(f"  > 未改动 {source_name} 中的空行。")
        elif self.blank_line_mode == BLANK_LINE_MODE_KEEP_SINGLE:
            self._log(f"  > 已保留 {source_name} 中的单个空行，并将多个空行合并为 1 个。")
        else:
            self._log(f"  > 已删除 {source_name} 中的单个空行，并将多个空行合并为 1 个。")

    @staticmethod
    def _read_text_file(path: str) -> str:
        for enc in ("utf-8", "utf-8-sig", "gbk", "gb18030"):
            try:
                with open(path, "r", encoding=enc) as f:
                    return f.read()
            except UnicodeDecodeError:
                continue
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    # ------------------------------------------------------------------ source conversion
    def convert_to_docx(self, input_path: str) -> Tuple[str, bool]:
        file_ext = os.path.splitext(input_path)[1].lower()
        is_from_txt = file_ext in (".txt", ".md")
        base_name = os.path.splitext(os.path.basename(input_path))[0]
        if file_ext == ".docx":
            self._log("检测到 .docx 文件，正在创建安全的处理副本...")
            temp_docx_path = self._make_temp_docx_path("copy", base_name)
            shutil.copy2(input_path, temp_docx_path)
            self._log(f"  > 副本创建成功: {os.path.basename(temp_docx_path)}")
            return temp_docx_path, False
        temp_docx_path = self._make_temp_docx_path("converted", base_name)
        if file_ext == ".txt":
            self._log("检测到 .txt 文件，正在创建 .docx...")
            text_content = self._read_text_file(input_path)
            text_content = self._normalize_text_blank_lines(text_content)
            self._log_blank_line_mode("TXT")
            doc = Document()
            for line in text_content.split("\n"):
                doc.add_paragraph(line.strip())
            doc.save(temp_docx_path)
            self._log("TXT转换完成。")
            return temp_docx_path, is_from_txt
        if file_ext == ".md":
            self._log("检测到 .md 文件，正在清理 Markdown 标记并创建 .docx...")
            raw_text = self._read_text_file(input_path)
            cleaned_text = self._clean_markdown(raw_text)
            cleaned_text = self._normalize_text_blank_lines(cleaned_text)
            self._log_blank_line_mode("Markdown 文本")
            doc = Document()
            for line in cleaned_text.split("\n"):
                doc.add_paragraph(line.strip())
            doc.save(temp_docx_path)
            self._log("Markdown 转换完成。")
            return temp_docx_path, is_from_txt
        if file_ext in (".wps", ".doc"):
            self._log(f"正在转换 {file_ext} 文件为 .docx...")
            if self._com_available():
                try:
                    self._convert_legacy_with_com(input_path, temp_docx_path)
                    return temp_docx_path, is_from_txt
                except Exception as exc:
                    self._log(f"  > WPS/Word 转换失败，尝试使用 LibreOffice 兜底: {exc}")
            else:
                self._log(f"  > {self._com_unavailable_message(file_ext)}")
            self._convert_legacy_with_soffice(input_path, temp_docx_path)
            return temp_docx_path, is_from_txt
        raise ValueError(f"不支持的文件格式: {file_ext}")

    def _preprocess_com_tasks(self, docx_path: str) -> None:
        if not self._com_available():
            self._log(f"  > {self._com_unavailable_message()}")
            return
        self._log("正在对副本执行预处理（接受所有修订、转换自动编号）...")
        doc_com = None
        try:
            try:
                app = self._get_wps_app()
                doc_com = app.Documents.Open(os.path.abspath(docx_path))
                doc_com.TrackRevisions = False
                self._log("  > 已关闭修订追踪。")
                if doc_com.Revisions.Count > 0:
                    doc_com.AcceptAllRevisions()
                    self._log("  > 已接受文档副本中的所有修订。")
                doc_com.Content.ListFormat.ConvertNumbersToText()
                self._log("  > 已将副本中的自动编号转换为文本。")
                if doc_com.Revisions.Count > 0:
                    doc_com.AcceptAllRevisions()
                    self._log("  > 已接受编号转换产生的修订。")
                doc_com.TrackRevisions = False
                doc_com.Save()
                self._log("预处理完成。")
            except Exception as exc:
                self._log(f"警告：执行预处理任务时出错: {exc}")
        finally:
            if doc_com is not None:
                try:
                    doc_com.Close()
                except Exception as exc:
                    self._log(f"  > 警告：关闭预处理文档时发生异常: {exc}")

    # ------------------------------------------------------------------ page number & page setup
    def _create_page_number(self, paragraph: Paragraph, text: str) -> None:
        font_name = self.config["page_number_font"]
        font_size = self.config["page_number_size"]
        self._set_run_font(paragraph.add_run("— "), font_name, font_size, set_color=True)
        run_field = paragraph.add_run()
        self._set_run_font(run_field, font_name, font_size, set_color=True)
        fld_char1 = OxmlElement("w:fldChar")
        fld_char1.set(qn("w:fldCharType"), "begin")
        instr_text = OxmlElement("w:instrText")
        instr_text.set(qn("xml:space"), "preserve")
        instr_text.text = text
        fld_char2 = OxmlElement("w:fldChar")
        fld_char2.set(qn("w:fldCharType"), "end")
        run_field._r.extend([fld_char1, instr_text, fld_char2])
        self._set_run_font(paragraph.add_run(" —"), font_name, font_size, set_color=True)

    def _apply_page_setup(self, doc, is_from_txt: bool = False) -> None:
        self._log("正在应用页面边距和页码设置...")
        should_set_a4 = is_from_txt or self.config.get("force_a4", False)
        for section in doc.sections:
            section.top_margin = Cm(self.config["margin_top"])
            section.bottom_margin = Cm(self.config["margin_bottom"])
            section.left_margin = Cm(self.config["margin_left"])
            section.right_margin = Cm(self.config["margin_right"])
            section.footer_distance = Cm(self.config["footer_distance"])
            if should_set_a4:
                section.page_width = Cm(21)
                section.page_height = Cm(29.7)
            align = self.config["page_number_align"]
            if align == "居中":
                footer = section.footer
                p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
                p.clear()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                self._create_page_number(p, "PAGE")
            elif align == "奇偶分页":
                doc.settings.odd_and_even_pages_header_footer = True
                footer_odd = section.footer
                p_odd = footer_odd.paragraphs[0] if footer_odd.paragraphs else footer_odd.add_paragraph()
                p_odd.clear()
                p_odd.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                self._create_page_number(p_odd, "PAGE")
                footer_even = section.even_page_footer
                p_even = footer_even.paragraphs[0] if footer_even.paragraphs else footer_even.add_paragraph()
                p_even.clear()
                p_even.alignment = WD_ALIGN_PARAGRAPH.LEFT
                self._create_page_number(p_even, "PAGE")
        if should_set_a4:
            self._log("  > 已将页面大小设置为 A4。")

    # ------------------------------------------------------------------ run / paragraph formatting
    def _resolve_font(self, font_name: Optional[str]) -> Optional[str]:
        if not font_name or self.font_resolver is None:
            return font_name
        try:
            resolved = self.font_resolver(font_name)
        except Exception:
            return font_name
        return resolved or font_name

    def _set_run_font(self, run, font_name: str, size_pt: float, set_color: bool = False) -> None:
        run.font.size = Pt(size_pt)
        if set_color:
            run.font.color.rgb = RGBColor(0, 0, 0)
        r_pr = run._r.get_or_add_rPr()
        r_fonts = r_pr.get_or_add_rFonts()
        for theme_attr in _FONT_THEME_ATTRS:
            r_fonts.attrib.pop(qn(theme_attr), None)
        resolved_name = self._resolve_font(font_name)
        r_fonts.set(qn("w:eastAsia"), resolved_name)
        if self.config.get("use_custom_english_font", False):
            en_font = self.config.get("english_font") or resolved_name
        else:
            en_font = resolved_name
        en_font = self._resolve_font(en_font)
        run.font.name = en_font
        r_fonts.set(qn("w:ascii"), en_font)
        r_fonts.set(qn("w:hAnsi"), en_font)

    def _apply_font_to_runs(
        self, para: Paragraph, font_name: str, size_pt: float, set_color: bool = False
    ) -> None:
        for run in para.runs:
            self._set_run_font(run, font_name, size_pt, set_color=set_color)

    def _get_paragraph_font_info(self, para: Paragraph):
        """Return (font name, size pt) of the first run with visible text."""
        for run in para.runs:
            if run.text.strip():
                font_name = run.font.name
                font_size = run.font.size.pt if run.font.size else None
                return font_name, font_size
        return None, None

    @staticmethod
    def _get_paragraph_alignment(para: Paragraph):
        try:
            alignment = para.alignment
        except ValueError:
            alignment = None
        if alignment is not None:
            return alignment
        p_pr = para._p.pPr
        jc_val = None
        if p_pr is not None:
            jc = p_pr.find(qn("w:jc"))
            if jc is not None:
                jc_val = jc.get(qn("w:val"))
        if not jc_val:
            return None
        mapping = {
            "start": WD_ALIGN_PARAGRAPH.LEFT,
            "left": WD_ALIGN_PARAGRAPH.LEFT,
            "end": WD_ALIGN_PARAGRAPH.RIGHT,
            "right": WD_ALIGN_PARAGRAPH.RIGHT,
            "center": WD_ALIGN_PARAGRAPH.CENTER,
            "both": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "distribute": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "mediumkashida": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "highkashida": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "lowkashida": WD_ALIGN_PARAGRAPH.JUSTIFY,
            "thaidistribute": WD_ALIGN_PARAGRAPH.JUSTIFY,
        }
        return mapping.get(str(jc_val).lower())

    def _strip_leading_whitespace(self, para: Paragraph):
        if not para.runs:
            return None
        while para.runs:
            first_run = para.runs[0]
            r_elem = first_run._r
            children = [child for child in r_elem if child.tag != qn("w:rPr")]
            only_text = all(child.tag == qn("w:t") for child in children)
            if only_text:
                if first_run.text.strip():
                    break
                para._p.remove(r_elem)
            else:
                break
        if not para.runs:
            return None
        first_run = para.runs[0]
        original_text = first_run.text
        stripped_text = original_text.lstrip()
        if original_text != stripped_text:
            first_run.text = stripped_text
            self._log("  > 已移除段落前的多余空格。")
        return para.runs

    def _reset_pagination_properties(self, para: Paragraph) -> None:
        para.paragraph_format.widow_control = False
        para.paragraph_format.keep_with_next = False
        para.paragraph_format.keep_lines_together = False
        para.paragraph_format.page_break_before = False
        para.paragraph_format.keep_together = False

    def _get_outline_level(self, para: Paragraph) -> Optional[int]:
        p_pr = para._p.get_or_add_pPr()
        outline_lvl = p_pr.find(qn("w:outlineLvl"))
        if outline_lvl is not None:
            val = outline_lvl.get(qn("w:val"))
            if val is not None:
                return int(val)
        return None

    def _set_outline_level(self, para: Paragraph, level: int) -> Optional[int]:
        if level < 1 or level > 9:
            self._log(f"  > 警告：大纲级别 {level} 超出范围 (1-9)，已跳过设置")
            return None
        original_level = self._get_outline_level(para)
        p_pr = para._p.get_or_add_pPr()
        outline_lvl = p_pr.find(qn("w:outlineLvl"))
        if outline_lvl is None:
            outline_lvl = OxmlElement("w:outlineLvl")
            p_pr.append(outline_lvl)
        outline_lvl.set(qn("w:val"), str(level - 1))
        return original_level

    def _format_heading(self, para: Paragraph, level: int) -> None:
        if not self.config.get("set_outline", True):
            self._log("  > 大纲级别设置已禁用，跳过")
            return
        text_preview = para.text.strip()[:30].replace("\n", " ")
        original_level = self._set_outline_level(para, level)
        if original_level is not None:
            self._log(
                f'  > 大纲级别: Lv{original_level + 1} → Lv{level} (覆盖) - "{text_preview}..."'
            )
        else:
            self._log(f'  > 大纲级别: 无 → Lv{level} (新设) - "{text_preview}..."')

    def _format_styled_heading(self, para: Paragraph, level: int, apply_color: bool) -> None:
        """Format a paragraph that uses Word's built-in Heading N style.

        Native headings do not carry literal "一、"/"（一）" prefixes, so text
        regexes cannot see them; the style is the authoritative level. Keep a
        centered heading centered and keep the style's pagination flags so
        headings are not orphaned at the bottom of a page.
        """
        self._strip_leading_whitespace(para)
        if level == 1:
            font_key, size_key = "h1_font", "h1_size"
        elif level == 2:
            font_key, size_key = "h2_font", "h2_size"
        else:
            font_key, size_key = "body_font", "body_size"
        self._format_heading(para, level)
        self._apply_font_to_runs(
            para, self.config[font_key], self.config[size_key], set_color=apply_color
        )
        if self._get_paragraph_alignment(para) == WD_ALIGN_PARAGRAPH.CENTER:
            para.paragraph_format.first_line_indent = None
            ind = para._p.get_or_add_pPr().get_or_add_ind()
            for attr in ("w:firstLine", "w:firstLineChars", "w:hanging", "w:hangingChars"):
                ind.attrib.pop(qn(attr), None)
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            self._apply_text_indent_and_align(para)

    def _apply_text_indent_and_align(self, para: Paragraph) -> None:
        pf = para.paragraph_format
        pf.first_line_indent = None
        pf.left_indent = Cm(self.config["left_indent_cm"])
        pf.right_indent = Cm(self.config["right_indent_cm"])
        ind = para._p.get_or_add_pPr().get_or_add_ind()
        for attr in ("w:leftChars", "w:hanging", "w:hangingChars", "w:firstLine"):
            ind.attrib.pop(qn(attr), None)
        ind.set(qn("w:firstLineChars"), "200")
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    # ------------------------------------------------------------------ block iteration
    @staticmethod
    def _iter_block_items(parent) -> Iterator[object]:
        parent_elm = parent.element.body if isinstance(parent, _Document) else parent._tc
        for child in parent_elm.iterchildren():
            if isinstance(child, CT_P):
                yield Paragraph(child, parent)
            elif isinstance(child, CT_Tbl):
                yield Table(child, parent)

    # ------------------------------------------------------------------ table helpers
    @staticmethod
    def _get_or_add_table_pr(table: Table):
        tbl = table._tbl
        tbl_pr = tbl.tblPr
        if tbl_pr is None:
            tbl_pr = OxmlElement("w:tblPr")
            tbl.insert(0, tbl_pr)
        return tbl_pr

    def _set_table_borders(self, table: Table, size_pt: float = 0.5, color: str = "000000") -> None:
        size = max(1, int(float(size_pt) * 8))
        tbl_pr = self._get_or_add_table_pr(table)
        borders = tbl_pr.find(qn("w:tblBorders"))
        if borders is None:
            borders = OxmlElement("w:tblBorders")
            tbl_pr.append(borders)
        else:
            for child in list(borders):
                borders.remove(child)
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            elem = OxmlElement(f"w:{edge}")
            elem.set(qn("w:val"), "single")
            elem.set(qn("w:sz"), str(size))
            elem.set(qn("w:space"), "0")
            elem.set(qn("w:color"), color)
            borders.append(elem)

    def _set_cell_borders(self, cell, size_pt: float = 0.5, color: str = "000000") -> None:
        size = max(1, int(float(size_pt) * 8))
        tc = cell._tc
        tc_pr = tc.tcPr
        if tc_pr is None:
            tc_pr = OxmlElement("w:tcPr")
            tc.insert(0, tc_pr)
        borders = tc_pr.find(qn("w:tcBorders"))
        if borders is None:
            borders = OxmlElement("w:tcBorders")
            tc_pr.append(borders)
        else:
            for child in list(borders):
                borders.remove(child)
        for edge in ("top", "left", "bottom", "right"):
            elem = OxmlElement(f"w:{edge}")
            elem.set(qn("w:val"), "single")
            elem.set(qn("w:sz"), str(size))
            elem.set(qn("w:space"), "0")
            elem.set(qn("w:color"), color)
            borders.append(elem)

    def _set_table_cell_margins(
        self,
        table: Table,
        top_cm: float = 0.0,
        bottom_cm: float = 0.0,
        left_cm: float = 0.05,
        right_cm: float = 0.05,
    ) -> None:
        tbl_pr = self._get_or_add_table_pr(table)
        cell_mar = tbl_pr.find(qn("w:tblCellMar"))
        if cell_mar is None:
            cell_mar = OxmlElement("w:tblCellMar")
            tbl_pr.append(cell_mar)

        def set_side(tag: str, cm_value: float) -> None:
            node = cell_mar.find(qn(f"w:{tag}"))
            if node is None:
                node = OxmlElement(f"w:{tag}")
                cell_mar.append(node)
            node.set(qn("w:type"), "dxa")
            node.set(qn("w:w"), str(int(Cm(float(cm_value)).twips)))

        set_side("top", top_cm)
        set_side("bottom", bottom_cm)
        set_side("left", left_cm)
        set_side("right", right_cm)

    def _set_table_width_percent(self, table: Table, percent: float = 100) -> None:
        percent = max(1, min(100, int(float(percent))))
        tbl_pr = self._get_or_add_table_pr(table)
        tbl_w = tbl_pr.find(qn("w:tblW"))
        if tbl_w is None:
            tbl_w = OxmlElement("w:tblW")
            tbl_pr.append(tbl_w)
        tbl_w.set(qn("w:type"), "pct")
        tbl_w.set(qn("w:w"), str(percent * 50))

    def _set_table_indent(self, table: Table, indent_twips: float = 0) -> None:
        tbl_pr = self._get_or_add_table_pr(table)
        tbl_ind = tbl_pr.find(qn("w:tblInd"))
        if tbl_ind is None:
            tbl_ind = OxmlElement("w:tblInd")
            tbl_pr.append(tbl_ind)
        tbl_ind.set(qn("w:type"), "dxa")
        tbl_ind.set(qn("w:w"), str(int(indent_twips)))

    @staticmethod
    def _table_text_weight(text: str) -> float:
        weight = 0.0
        for ch in text:
            weight += 0.5 if ord(ch) < 128 else 1.0
        return weight

    @staticmethod
    def _normalize_table_pcts(weights: Sequence[float], min_pct: float, max_pct: float) -> List[float]:
        total = sum(weights) or 1.0
        pcts = [w / total * 100 for w in weights]
        pcts = [min(max(value, min_pct), max_pct) for value in pcts]
        total = sum(pcts) or 1.0
        return [value / total * 100 for value in pcts]

    def _set_table_col_widths_by_content(
        self, table: Table, min_pct: float = 8, max_pct: float = 45
    ) -> None:
        if not table.rows:
            return
        col_count = max(len(row.cells) for row in table.rows)
        if col_count == 0:
            return
        min_pct = max(1.0, float(min_pct))
        max_pct = max(min_pct, float(max_pct))
        max_weights = [1.0] * col_count
        for row in table.rows:
            for col_idx, cell in enumerate(row.cells):
                if col_idx >= col_count:
                    continue
                text = "".join(p.text for p in cell.paragraphs).strip()
                if text:
                    max_weights[col_idx] = max(max_weights[col_idx], self._table_text_weight(text))
        pcts = self._normalize_table_pcts(max_weights, min_pct, max_pct)
        tbl = table._tbl
        tbl_grid = tbl.tblGrid
        if tbl_grid is None:
            tbl_grid = OxmlElement("w:tblGrid")
            tbl.insert(0, tbl_grid)
        for child in list(tbl_grid):
            tbl_grid.remove(child)
        for pct in pcts:
            grid_col = OxmlElement("w:gridCol")
            grid_col.set(qn("w:w"), str(int(pct * 50)))
            tbl_grid.append(grid_col)
        for row in table.rows:
            for col_idx, cell in enumerate(row.cells):
                if col_idx >= len(pcts):
                    continue
                tc = cell._tc
                tc_pr = tc.tcPr
                if tc_pr is None:
                    tc_pr = OxmlElement("w:tcPr")
                    tc.insert(0, tc_pr)
                tc_w = tc_pr.find(qn("w:tcW"))
                if tc_w is None:
                    tc_w = OxmlElement("w:tcW")
                    tc_pr.append(tc_w)
                tc_w.set(qn("w:type"), "pct")
                tc_w.set(qn("w:w"), str(int(pcts[col_idx] * 50)))

    @staticmethod
    def _is_numeric_table_text(text: str) -> bool:
        text = (text or "").strip()
        if not text:
            return False
        text = text.replace(",", "").replace("，", "").replace("％", "%")
        text = RE_CURRENCY_PREFIX.sub("", text)
        text = RE_CURRENCY_SUFFIX.sub("", text)
        return RE_NUMERIC_TABLE_TEXT.match(text) is not None

    @staticmethod
    def _is_short_table_text(text: str, max_len: float = 4) -> bool:
        text = (text or "").strip()
        return 0 < len(text) <= int(max_len)

    @staticmethod
    def _config_float(config: dict, key: str, default):
        value = config.get(key, default)
        try:
            if value == "":
                return float(default)
            return float(value)
        except (TypeError, ValueError):
            try:
                return float(default)
            except (TypeError, ValueError):
                return 0.0

    def _format_tables(self, doc, apply_color: bool = True) -> None:
        if not self.config.get("enable_table_formatting", False):
            self._log("表格自动调整未启用，跳过表格内容格式化。")
            return
        tables = list(doc.tables)
        if not tables:
            self._log("未发现表格，跳过表格内容格式化。")
            return
        table_font = self.config.get("table_font", self.config.get("body_font", "仿宋_GB2312"))
        table_header_font = self.config.get("table_header_font", table_font)
        table_size = self._config_float(self.config, "table_size", self.config.get("body_size", 12))
        table_line_spacing = self._config_float(self.config, "table_line_spacing", 22)
        row_height_cm = self._config_float(self.config, "table_row_height_cm", 0.7)
        border_size_pt = self._config_float(self.config, "table_border_size_pt", 0.5)
        width_percent = self._config_float(self.config, "table_width_percent", 100)
        col_min_pct = self._config_float(self.config, "table_col_min_pct", 8)
        col_max_pct = self._config_float(self.config, "table_col_max_pct", 45)
        short_text_len = self._config_float(self.config, "table_short_text_len", 4)
        auto_col_width = self.config.get("table_auto_col_width", True)
        header_bold = self.config.get("table_header_bold", True)
        smart_align = self.config.get("table_smart_align", False)
        unified_borders = self.config.get("table_unified_borders", True)
        self._log(f"开始格式化表格内容（共 {len(tables)} 个）...")
        for table_idx, table in enumerate(tables, start=1):
            self._log(f"  > 表格 {table_idx}: 调整宽度、行高、字体和单元格格式")
            table.autofit = not auto_col_width
            self._set_table_width_percent(table, width_percent)
            self._set_table_indent(table, 0)
            self._set_table_cell_margins(table)
            if unified_borders:
                self._set_table_borders(table, size_pt=border_size_pt)
            if auto_col_width:
                self._set_table_col_widths_by_content(table, min_pct=col_min_pct, max_pct=col_max_pct)
            serial_col_idx = None
            if table.rows:
                for col_idx, cell in enumerate(table.rows[0].cells):
                    head_text = "".join(p.text for p in cell.paragraphs).strip()
                    if "序号" in head_text or head_text == "序":
                        serial_col_idx = col_idx
                        break
            for row_idx, row in enumerate(table.rows):
                if row_height_cm > 0:
                    row.height = Cm(row_height_cm)
                    row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
                for col_idx, cell in enumerate(row.cells):
                    if unified_borders:
                        self._set_cell_borders(cell, size_pt=border_size_pt)
                    cell_text = "".join(p.text for p in cell.paragraphs).strip()
                    for para in cell.paragraphs:
                        if para.text.strip():
                            for run in para.runs:
                                font_name = table_header_font if row_idx == 0 else table_font
                                self._set_run_font(run, font_name, table_size, set_color=apply_color)
                                if row_idx == 0 and header_bold:
                                    run.font.bold = True
                        para.paragraph_format.first_line_indent = Pt(0)
                        para.paragraph_format.space_before = Pt(0)
                        para.paragraph_format.space_after = Pt(0)
                        if table_line_spacing > 0:
                            para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                            para.paragraph_format.line_spacing = Pt(table_line_spacing)
                        else:
                            para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
                        if smart_align:
                            if row_idx == 0:
                                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            elif "合计" in cell_text or "总计" in cell_text:
                                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            elif serial_col_idx is not None and col_idx == serial_col_idx:
                                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            elif self._is_numeric_table_text(cell_text):
                                para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                            elif self._is_short_table_text(cell_text, short_text_len):
                                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            else:
                                para.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # ------------------------------------------------------------------ title / subtitle analysis
    def _find_title_and_subtitle_paragraphs(
        self,
        doc,
        is_from_txt: bool,
        start_index: int = 0,
        skip_indices: Optional[Sequence[int]] = None,
    ) -> Tuple[List[int], List[int]]:
        """Find main-title and subtitle block indices."""
        skip = set(skip_indices or ())
        all_blocks = list(self._iter_block_items(doc))
        first_title_idx = -1
        if is_from_txt:
            self._log("文档源自 TXT，采用智能规则查找题目...")
            for idx in range(start_index, len(all_blocks)):
                if idx in skip:
                    continue
                block = all_blocks[idx]
                if isinstance(block, Paragraph) and block.text.strip():
                    text_to_check = block.text.strip()
                    if RE_TITLE_H1.match(text_to_check) or RE_TITLE_H2.match(text_to_check):
                        self._log(f"  > 首个非空行 (块 {idx + 1}) 符合标题格式，认定本文档无独立题目。")
                        return [], []
                    self._log(f"  > 在块 {idx + 1} 发现首个非空段落，认定为题目首行。")
                    first_title_idx = idx
                    break
        else:
            self._log("正在预扫描以确定居中题目位置...")
            for idx in range(start_index, len(all_blocks)):
                if idx in skip:
                    continue
                block = all_blocks[idx]
                if not isinstance(block, Paragraph):
                    continue
                if not block.text.strip():
                    continue
                para = block
                text_to_check = para.text.lstrip()
                if RE_TITLE_H1.match(text_to_check) or RE_TITLE_H2.match(text_to_check):
                    self._log("  > 发现一级/二级标题，在此之前未找到居中题目。")
                    return [], []
                if self._get_paragraph_alignment(para) == WD_ALIGN_PARAGRAPH.CENTER:
                    self._log(f"  > 在块 {idx + 1} 发现潜在题目首行。")
                    first_title_idx = idx
                    break
        if first_title_idx == -1:
            self._log("  > 扫描结束，未能找到题目。")
            return [], []

        first_title_para = all_blocks[first_title_idx]
        title_font, title_size = self._get_paragraph_font_info(first_title_para)
        title_indices = [first_title_idx]
        idx = first_title_idx + 1
        while idx < len(all_blocks):
            block = all_blocks[idx]
            if not isinstance(block, Paragraph):
                break
            para = block
            text = para.text.strip()
            if not text:
                self._log(f"  > 在块 {idx + 1} 遇到空行，标题识别结束。")
                break
            if self._get_paragraph_alignment(para) != WD_ALIGN_PARAGRAPH.CENTER:
                break
            para_font, para_size = self._get_paragraph_font_info(para)
            if para_font == title_font and para_size == title_size:
                self._log(f"  > 块 {idx + 1} 也是标题行（居中且字体字号相同）。")
                title_indices.append(idx)
                idx += 1
            else:
                break
        self._log(f"  > 共识别到 {len(title_indices)} 行标题。")

        subtitle_indices: List[int] = []
        subtitle_start_idx = idx
        empty_gap = 0
        gap_exceeded = False
        while subtitle_start_idx < len(all_blocks):
            block = all_blocks[subtitle_start_idx]
            if isinstance(block, Paragraph):
                if subtitle_start_idx in skip:
                    gap_exceeded = True
                    break
                if block.text.strip():
                    break
                p_pr = block._p.pPr
                if p_pr is not None and p_pr.find(qn("w:sectPr")) is not None:
                    gap_exceeded = True
                    break
                empty_gap += 1
                if empty_gap > MAX_SUBTITLE_GAP_PARAGRAPHS:
                    gap_exceeded = True
                    break
                subtitle_start_idx += 1
            else:
                break
        if not gap_exceeded and subtitle_start_idx < len(all_blocks):
            block = all_blocks[subtitle_start_idx]
            if isinstance(block, Paragraph):
                para = block
                text = para.text.strip()
                if (
                    text
                    and self._get_paragraph_alignment(para) == WD_ALIGN_PARAGRAPH.CENTER
                ):
                    para_font, para_size = self._get_paragraph_font_info(para)
                    if para_font != title_font or para_size != title_size:
                        self._log(
                            f"  > 在块 {subtitle_start_idx + 1} 发现副标题首行（居中且字体字号与标题不同）。"
                        )
                        subtitle_indices.append(subtitle_start_idx)
                        subtitle_font, subtitle_size = para_font, para_size
                        idx = subtitle_start_idx + 1
                        while idx < len(all_blocks):
                            block = all_blocks[idx]
                            if not isinstance(block, Paragraph):
                                break
                            para = block
                            text = para.text.strip()
                            if not text:
                                self._log(f"  > 在块 {idx + 1} 遇到空行，副标题识别结束。")
                                break
                            if self._get_paragraph_alignment(para) != WD_ALIGN_PARAGRAPH.CENTER:
                                break
                            para_font, para_size = self._get_paragraph_font_info(para)
                            if para_font == subtitle_font and para_size == subtitle_size:
                                self._log(f"  > 块 {idx + 1} 也是副标题行（居中且字体字号相同）。")
                                subtitle_indices.append(idx)
                                idx += 1
                            else:
                                break
                        self._log(f"  > 共识别到 {len(subtitle_indices)} 行副标题。")
        return title_indices, subtitle_indices

    # ------------------------------------------------------------------ title formatting helpers
    def _format_title_like(
        self,
        para: Paragraph,
        font_key: str,
        size_key: str,
        line_spacing_key: str,
        apply_color: bool,
        heading_level: Optional[int] = None,
    ) -> None:
        self._strip_leading_whitespace(para)
        self._apply_font_to_runs(
            para, self.config[font_key], self.config[size_key], set_color=apply_color
        )
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.first_line_indent = None
        spacing = para._p.get_or_add_pPr().get_or_add_spacing()
        spacing.set(qn("w:beforeAutospacing"), "0")
        spacing.set(qn("w:afterAutospacing"), "0")
        para.paragraph_format.space_before = Pt(0)
        para.paragraph_format.space_after = Pt(0)
        para.paragraph_format.line_spacing = Pt(self.config[line_spacing_key])
        self._reset_pagination_properties(para)
        if heading_level:
            self._format_heading(para, heading_level)

    # ------------------------------------------------------------------ main document formatter
    def format_document(self, input_path: str, output_path: str) -> None:
        processing_path, is_from_txt = self.convert_to_docx(input_path)
        if not is_from_txt:
            self._preprocess_com_tasks(processing_path)
        doc = Document(processing_path)
        if self.config.get("normalize_punctuation", False):
            symbol_changes = self._normalize_document_symbols(doc)
            self._log(f"符号标准化完成，共修复 {symbol_changes} 个段落/表格单元格。")
        all_blocks = list(self._iter_block_items(doc))
        processed_indices = set()
        apply_color = not is_from_txt
        toc_indices = self._collect_toc_block_indices(all_blocks)

        # ---- Figure / table caption scan (DOCX sources only) ----
        if not is_from_txt:
            self._log("正在扫描图表标题...")
            for idx, block in enumerate(all_blocks):
                if idx in toc_indices:
                    continue
                is_pic_para = isinstance(block, Paragraph) and self._has_drawing_or_pict(block)
                is_table = isinstance(block, Table)
                if not (is_pic_para or is_table):
                    continue
                for direction in (-1, 1):
                    caption_found = False
                    if direction == -1:
                        rng = range(idx - 1, -1, -1)
                    else:
                        rng = range(idx + 1, len(all_blocks), 1)
                    for i in rng:
                        if i in processed_indices:
                            continue
                        potential_caption = all_blocks[i]
                        if not isinstance(potential_caption, Paragraph):
                            break
                        text = potential_caption.text.strip()
                        if not text:
                            continue
                        if self._get_paragraph_alignment(
                            potential_caption
                        ) == WD_ALIGN_PARAGRAPH.CENTER and (
                            text.startswith("图") or text.startswith("表")
                        ):
                            detected_type = "图" if text.startswith("图") else "表"
                            self._log(
                                f'  > 发现 {detected_type} 的标题: "{text[:30]}..." (在段落 {i + 1})'
                            )
                            prefix = "figure" if detected_type == "图" else "table"
                            config_font = self.config[f"{prefix}_caption_font"]
                            config_size = self.config[f"{prefix}_caption_size"]
                            self._apply_font_to_runs(
                                potential_caption, config_font, config_size, set_color=apply_color
                            )
                            processed_indices.add(i)
                            caption_found = True
                            break
                        break
                    if caption_found:
                        break

        title_indices, subtitle_indices = self._find_title_and_subtitle_paragraphs(
            doc, is_from_txt, skip_indices=toc_indices
        )
        processed_indices.update(title_indices)
        processed_indices.update(subtitle_indices)
        if toc_indices:
            self._log(f"检测到目录区域（{len(toc_indices)} 个块），保持原格式跳过。")
        self._log("预扫描完成，开始逐段格式化...")
        if self.config.get("set_outline", True):
            self._log("【大纲级别设置已启用】")
        else:
            self._log("【大纲级别设置已禁用】")

        # ---- Main title ----
        if title_indices:
            self._log(f"\n开始格式化主标题（共 {len(title_indices)} 行）...")
            for idx in title_indices:
                para = all_blocks[idx]
                self._log(f'段落 {idx + 1}: 主标题行 - "{para.text[:30]}..."')
                self._format_title_like(
                    para, "title_font", "title_size", "title_line_spacing", apply_color
                )

        # ---- Subtitle ----
        if subtitle_indices:
            self._log(f"\n开始格式化副标题（共 {len(subtitle_indices)} 行）...")
            for idx in subtitle_indices:
                para = all_blocks[idx]
                self._log(f'段落 {idx + 1}: 副标题行 - "{para.text[:30]}..."')
                self._format_title_like(
                    para, "subtitle_font", "subtitle_size", "subtitle_line_spacing", apply_color
                )

        # ---- Body block loop ----
        block_idx = 0
        while block_idx < len(all_blocks):
            block = all_blocks[block_idx]
            if block_idx in toc_indices:
                self._log(f"块 {block_idx + 1}: 目录 - 跳过")
                block_idx += 1
                continue
            if block_idx in processed_indices:
                if block_idx not in title_indices and block_idx not in subtitle_indices:
                    self._log(f"块 {block_idx + 1}: 已作为图表/附件标题处理 - 跳过")
                block_idx += 1
                continue
            current_block_num = block_idx + 1
            if isinstance(block, Table):
                self._log(f"块 {current_block_num}: 表格 - 跳过")
                block_idx += 1
                continue
            para = block
            if not para.text.strip():
                self._log(f"段落 {current_block_num}: 空白 - 跳过")
                block_idx += 1
                continue
            is_pic = self._has_drawing_or_pict(para)
            is_embedded_obj = self._has_embedded_object(para)
            if is_pic or is_embedded_obj:
                log_msg = "图片" if is_pic else "嵌入对象"
                self._log(f"段落 {current_block_num}: {log_msg} - 仅格式化文字")
                text_to_check = para.text.lstrip()
                para_text_preview = text_to_check[:30].replace("\n", " ")
                if RE_HEADING_H1.match(text_to_check):
                    self._log(f'  > 文字识别为一级标题: "{para_text_preview}..."')
                    self._apply_font_to_runs(
                        para, self.config["h1_font"], self.config["h1_size"], set_color=apply_color
                    )
                elif RE_HEADING_H2.match(text_to_check):
                    self._log(f'  > 文字识别为二级标题: "{para_text_preview}..."')
                    self._apply_font_to_runs(
                        para, self.config["h2_font"], self.config["h2_size"], set_color=apply_color
                    )
                elif RE_HEADING_H3.match(text_to_check):
                    self._log(f'  > 文字识别为三级标题: "{para_text_preview}..."')
                    self._apply_font_to_runs(
                        para,
                        self.config["body_font"],
                        self.config["body_size"],
                        set_color=apply_color,
                    )
                elif RE_HEADING_H4.match(text_to_check):
                    self._log(f'  > 文字识别为四级标题: "{para_text_preview}..."')
                    self._apply_font_to_runs(
                        para,
                        self.config["body_font"],
                        self.config["body_size"],
                        set_color=apply_color,
                    )
                elif text_to_check:
                    self._log(f'  > 文字识别为正文: "{para_text_preview}..."')
                    self._apply_font_to_runs(
                        para,
                        self.config["body_font"],
                        self.config["body_size"],
                        set_color=apply_color,
                    )
                block_idx += 1
                continue

            original_text = para.text
            text_to_check = original_text.lstrip()
            text_to_check_stripped = para.text.strip()
            leading_space_count = len(original_text) - len(text_to_check)
            para_text_preview = text_to_check[:30].replace("\n", " ")

            # Common paragraph spacing applied to every normal body block
            spacing = para._p.get_or_add_pPr().get_or_add_spacing()
            spacing.set(qn("w:beforeAutospacing"), "0")
            spacing.set(qn("w:afterAutospacing"), "0")
            para.paragraph_format.space_before = Pt(0)
            para.paragraph_format.space_after = Pt(0)
            para.paragraph_format.line_spacing = Pt(self.config["line_spacing"])

            # ---- Attachment marker detection / handling ----
            is_attachment_enabled = self.config.get("enable_attachment_formatting", False)
            is_attachment_candidate = False
            if is_from_txt:
                if RE_ATTACHMENT.match(text_to_check_stripped):
                    is_attachment_candidate = True
            else:
                if (
                    self._get_paragraph_alignment(para)
                    in (WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.JUSTIFY, None)
                    and RE_ATTACHMENT.match(text_to_check_stripped)
                ):
                    is_attachment_candidate = True
            if is_attachment_enabled and is_attachment_candidate:
                self._log(f'段落 {current_block_num}: 附件标识 - "{para_text_preview}..."')
                self._strip_leading_whitespace(para)
                self._apply_font_to_runs(
                    para,
                    self.config["attachment_font"],
                    self.config["attachment_size"],
                    set_color=apply_color,
                )
                self._reset_pagination_properties(para)
                para.paragraph_format.page_break_before = True
                para.paragraph_format.left_indent = Pt(0)
                para.paragraph_format.first_line_indent = None
                ind = para._p.get_or_add_pPr().get_or_add_ind()
                ind.set(qn("w:firstLineChars"), "0")
                para.alignment = WD_ALIGN_PARAGRAPH.LEFT
                self._format_heading(para, 1)
                search_idx = block_idx + 1
                att_title_indices, att_subtitle_indices = self._find_title_and_subtitle_paragraphs(
                    doc, is_from_txt, search_idx, skip_indices=toc_indices
                )
                processed_indices.update(att_title_indices)
                processed_indices.update(att_subtitle_indices)
                if att_title_indices:
                    self._log(f"  > 识别到附件标题（共 {len(att_title_indices)} 行）")
                    for idx in att_title_indices:
                        para_title = all_blocks[idx]
                        self._log(
                            f'    段落 {idx + 1}: 附件标题行 - "{para_title.text.strip()[:30]}..."'
                        )
                        self._format_title_like(
                            para_title,
                            "title_font",
                            "title_size",
                            "title_line_spacing",
                            apply_color,
                            heading_level=1,
                        )
                if att_subtitle_indices:
                    self._log(f"  > 识别到附件副标题（共 {len(att_subtitle_indices)} 行）")
                    for idx in att_subtitle_indices:
                        para_subtitle = all_blocks[idx]
                        self._log(
                            f'    段落 {idx + 1}: 附件副标题行 - "{para_subtitle.text.strip()[:30]}..."'
                        )
                        self._format_title_like(
                            para_subtitle,
                            "subtitle_font",
                            "subtitle_size",
                            "subtitle_line_spacing",
                            apply_color,
                        )
                block_idx += 1
                continue

            # ---- Heading / body dispatch ----
            style_heading_level = self._get_style_heading_level(para)
            if style_heading_level is not None:
                self._log(
                    f'段落 {current_block_num}: 标题样式 {style_heading_level} 级 '
                    f'- "{para_text_preview}..."'
                )
                self._format_styled_heading(para, style_heading_level, apply_color)
            elif RE_HEADING_H1.match(text_to_check):
                self._log(f'段落 {current_block_num}: 一级标题 - "{para_text_preview}..."')
                self._strip_leading_whitespace(para)
                self._format_heading(para, 1)
                self._apply_font_to_runs(
                    para, self.config["h1_font"], self.config["h1_size"], set_color=apply_color
                )
                self._apply_text_indent_and_align(para)
                self._reset_pagination_properties(para)
            elif RE_HEADING_H2.match(text_to_check):
                self._log(f'段落 {current_block_num}: 二级标题 - "{para_text_preview}..."')
                self._strip_leading_whitespace(para)
                parts = para.text.split("。", 1)
                if len(parts) == 2 and parts[1].strip():
                    self._log("  > 检测到二级标题与正文在同一段落，执行段内格式拆分。")
                    title_len = len(parts[0]) + 1
                    original_runs = []
                    for r in para.runs:
                        try:
                            font_color = r.font.color.rgb
                        except Exception:
                            font_color = None
                        original_runs.append(
                            {
                                "text": r.text,
                                "bold": r.bold,
                                "italic": r.italic,
                                "underline": r.underline,
                                "font_color": font_color,
                            }
                        )
                    para.clear()
                    char_count = 0
                    for run_info in original_runs:
                        run_text = run_info["text"]
                        run_end_pos = char_count + len(run_text)
                        title_run = body_run = new_run = None
                        if run_end_pos <= title_len:
                            new_run = para.add_run(run_text)
                            self._set_run_font(
                                new_run,
                                self.config["h2_font"],
                                self.config["h2_size"],
                                set_color=apply_color,
                            )
                        elif char_count >= title_len:
                            new_run = para.add_run(run_text)
                            self._set_run_font(
                                new_run,
                                self.config["body_font"],
                                self.config["body_size"],
                                set_color=apply_color,
                            )
                        else:
                            split_index = title_len - char_count
                            title_part = run_text[:split_index]
                            body_part = run_text[split_index:]
                            if title_part:
                                title_run = para.add_run(title_part)
                                self._set_run_font(
                                    title_run,
                                    self.config["h2_font"],
                                    self.config["h2_size"],
                                    set_color=apply_color,
                                )
                            if body_part:
                                body_run = para.add_run(body_part)
                                self._set_run_font(
                                    body_run,
                                    self.config["body_font"],
                                    self.config["body_size"],
                                    set_color=apply_color,
                                )
                        runs_to_format = (
                            [r for r in (title_run, body_run) if r]
                            if (title_run or body_run)
                            else ([new_run] if new_run else [])
                        )
                        for r in runs_to_format:
                            r.bold = run_info["bold"]
                            r.italic = run_info["italic"]
                            r.underline = run_info["underline"]
                            if run_info["font_color"]:
                                r.font.color.rgb = run_info["font_color"]
                        char_count = run_end_pos
                    self._format_heading(para, 2)
                    self._apply_text_indent_and_align(para)
                    self._reset_pagination_properties(para)
                else:
                    match = RE_H2_INLINE_TITLE.match(text_to_check)
                    if match and not (
                        text_to_check.startswith("（") and text_to_check.strip().endswith("）")
                    ):
                        self._log("  > 已将二级标题的括号统一为中文括号。")
                        for r in para.runs:
                            r.text = r.text.replace("(", "（", 1).replace(")", "）", 1)
                    self._format_heading(para, 2)
                    self._apply_font_to_runs(
                        para, self.config["h2_font"], self.config["h2_size"], set_color=apply_color
                    )
                    self._apply_text_indent_and_align(para)
                    self._reset_pagination_properties(para)
            elif RE_HEADING_H3.match(text_to_check):
                self._log(f'段落 {current_block_num}: 三级标题 - "{para_text_preview}..."')
                self._strip_leading_whitespace(para)
                self._format_heading(para, 3)
                self._apply_font_to_runs(
                    para, self.config["body_font"], self.config["body_size"], set_color=apply_color
                )
                self._apply_text_indent_and_align(para)
                self._reset_pagination_properties(para)
            elif RE_HEADING_H4.match(text_to_check):
                self._log(f'段落 {current_block_num}: 四级标题 - "{para_text_preview}..."')
                self._strip_leading_whitespace(para)
                self._format_heading(para, 4)
                self._apply_font_to_runs(
                    para, self.config["body_font"], self.config["body_size"], set_color=apply_color
                )
                self._apply_text_indent_and_align(para)
                self._reset_pagination_properties(para)
            elif is_from_txt:
                self._log(f'段落 {current_block_num}: 正文 (源自TXT，强制缩进) - "{para_text_preview}..."')
                self._strip_leading_whitespace(para)
                self._apply_font_to_runs(
                    para, self.config["body_font"], self.config["body_size"], set_color=apply_color
                )
                self._apply_text_indent_and_align(para)
                self._reset_pagination_properties(para)
            else:
                para_alignment = self._get_paragraph_alignment(para)
                if para_alignment in (WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT):
                    align_text = "居中" if para_alignment == WD_ALIGN_PARAGRAPH.CENTER else "右对齐"
                    self._log(f"段落 {current_block_num}: {align_text}正文 - 保留原对齐")
                    self._apply_font_to_runs(
                        para,
                        self.config["body_font"],
                        self.config["body_size"],
                        set_color=apply_color,
                    )
                    self._reset_pagination_properties(para)
                elif leading_space_count > 5:
                    self._log(
                        f'段落 {current_block_num}: 正文 (保留前导空格) - "{para_text_preview}..."'
                    )
                    self._apply_font_to_runs(
                        para,
                        self.config["body_font"],
                        self.config["body_size"],
                        set_color=apply_color,
                    )
                    para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                    self._reset_pagination_properties(para)
                else:
                    first_line_indent = para.paragraph_format.first_line_indent
                    if (
                        (first_line_indent is None or first_line_indent.pt == 0)
                        and leading_space_count == 0
                    ):
                        self._log(
                            f'段落 {current_block_num}: 正文 (保留0缩进) - "{para_text_preview}..."'
                        )
                        self._apply_font_to_runs(
                            para,
                            self.config["body_font"],
                            self.config["body_size"],
                            set_color=apply_color,
                        )
                        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                        self._reset_pagination_properties(para)
                    else:
                        self._log(
                            f'段落 {current_block_num}: 正文 (应用标准缩进) - "{para_text_preview}..."'
                        )
                        self._strip_leading_whitespace(para)
                        self._apply_font_to_runs(
                            para,
                            self.config["body_font"],
                            self.config["body_size"],
                            set_color=apply_color,
                        )
                        self._apply_text_indent_and_align(para)
                        self._reset_pagination_properties(para)
            block_idx += 1

        self._format_tables(doc, apply_color=apply_color)
        self._apply_page_setup(doc, is_from_txt=is_from_txt)
        self._log("正在保存最终文档...")
        doc.save(output_path)

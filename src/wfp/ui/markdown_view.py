"""应用内 Markdown 展示组件。

渲染管线：``mistune``（GitHub 风格的 Markdown 解析器，纯 Python、无编译依赖、
跨平台）把 Markdown 转成 HTML，再交给 Qt 原生的 ``QTextDocument``（富文本
子集）展示，不引入 WebEngine。按当前主题生成 CSS 着色，高度随内容自适应，
不出现内部滚动条，适合嵌入可展开的卡片或说明区域。
"""

from __future__ import annotations

import html as html_lib
import math
import re
import sys
from typing import Optional

import mistune
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QTextCharFormat,
    QTextCursor,
    QTextListFormat,
)
from PySide6.QtWidgets import QFrame, QSizePolicy, QTextBrowser, QWidget

from .theme import current_theme_id, tokens_for

# 行内裸 URL（GitHub Release 说明里常见的 ``**Full Changelog**: https://...``）
_BARE_URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#@!$&'*+,;=%]+")
_TRAILING_PUNCTUATION = ".,;:!?，。；：！？、）】》」』"
_INLINE_CODE_RE = re.compile(r"(`+)([^`]*?)\1")

# GFM 常用扩展：表格、删除线、任务列表；原始 HTML 一律转义（离线、安全）。
# 裸 URL 由下面的 linkify_bare_urls 统一处理（mistune 自带的 url 插件会把
# 中文全角标点后的 URL 一起吞进链接，这里不用它）。
# hard_wrap：源码里的单个换行渲染为真正的换行（GitHub Release 说明常把
# ``**Full Changelog**: ...`` 直接写在列表项下一行，不换行会被并成同一行）。
_MARKDOWN = mistune.create_markdown(
    escape=True,
    hard_wrap=True,
    plugins=["table", "strikethrough", "task_lists"],
)

_MONO_CANDIDATES = (
    "Menlo",
    "Consolas",
    "DejaVu Sans Mono",
    "Liberation Mono",
    "Courier New",
)


def _linkify_segment(segment: str) -> str:
    if "http" not in segment:
        return segment
    parts: list[str] = []
    last = 0
    for match in _BARE_URL_RE.finditer(segment):
        start = match.start()
        url = match.group(0)
        while url and url[-1] in _TRAILING_PUNCTUATION:
            url = url[:-1]
        if not url or start < last:
            continue
        end = start + len(url)
        prev = segment[start - 1] if start > 0 else ""
        if prev in "(<":
            # 已经在 Markdown 链接目标 [text](url) 或自动链接 <url> 里
            parts.append(segment[last:end])
        else:
            parts.append(segment[last:start])
            parts.append(f"<{url}>")
        last = end
    if not parts:
        return segment
    parts.append(segment[last:])
    return "".join(parts)


def _linkify_line(line: str) -> str:
    if "http" not in line:
        return line
    if "`" not in line:
        return _linkify_segment(line)
    parts: list[str] = []
    last = 0
    for match in _INLINE_CODE_RE.finditer(line):
        parts.append(_linkify_segment(line[last:match.start()]))
        parts.append(match.group(0))  # 行内代码保持原样
        last = match.end()
    parts.append(_linkify_segment(line[last:]))
    return "".join(parts)


def linkify_bare_urls(text: str) -> str:
    """把不在 Markdown 链接语法里的裸 URL 包成 ``<url>`` 自动链接。

    mistune 的 url 插件与 Qt 自带解析器都会把中文全角标点后的 URL 连同标点
    一起吞掉，这里统一预处理；围栏代码块与行内代码里的内容保持原样。
    """
    if "http" not in text:
        return text
    out: list[str] = []
    in_fence = False
    for line in text.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            out.append(line)
            continue
        out.append(line if in_fence else _linkify_line(line))
    return "\n".join(out)


def render_markdown_html(markdown: str) -> str:
    """Markdown 文本 → HTML 片段。"""
    source = linkify_bare_urls(str(markdown or ""))
    try:
        return _MARKDOWN(source).strip()
    except Exception:  # noqa: BLE001 - 解析失败时退化为纯文本，保证界面可读
        return html_lib.escape(str(markdown or "")).replace("\n", "<br />")


_MONO_FAMILIES = None


def monospace_family() -> str:
    """当前系统可用的等宽字体族（只返回已安装的字体名，避免 Qt 查找别名耗时）。"""
    global _MONO_FAMILIES
    if _MONO_FAMILIES is None:
        available = set()
        try:
            from PySide6.QtGui import QGuiApplication

            if QGuiApplication.instance() is not None:
                available = set(QFontDatabase.families())
        except Exception:  # noqa: BLE001 - 无 GUI 环境时退回平台默认
            available = set()
        chosen = next((name for name in _MONO_CANDIDATES if name in available), None)
        if chosen is None:
            chosen = "Menlo" if sys.platform == "darwin" else (
                "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"
            )
        _MONO_FAMILIES = chosen
    return _MONO_FAMILIES


# 列表样式：Qt 原生列表标记大小/位置不可控，这里隐藏原生标记后自绘小圆点，
# 段落悬挂缩进与圆点间距按更新日志参考样式（正文 15px、圆点与标题左对齐、正文缩进约 27px）。
_LIST_INDENT_PX = 27.0
_LIST_MARKER_PX = 11
_LIST_SPACER_PX = 15
_ORDERED_LIST_STYLES = frozenset(
    {
        QTextListFormat.Style.ListDecimal,
        QTextListFormat.Style.ListLowerAlpha,
        QTextListFormat.Style.ListLowerRoman,
        QTextListFormat.Style.ListUpperAlpha,
        QTextListFormat.Style.ListUpperRoman,
    }
)
_LIST_MARKER_TEXT_RE = re.compile("^(?:[•●▪◦]|\\d+\\.)[ \u00a0]+", re.M)


def build_markdown_stylesheet(theme_id: Optional[str] = None) -> str:
    """按当前主题色生成 QTextDocument 支持的内联样式表（CSS 2.1 子集）。"""
    tokens = tokens_for(theme_id or current_theme_id())
    body = tokens.get("text_muted", "#666D7A")
    strong = tokens.get("text_strong", "#17202E")
    muted = tokens.get("text_muted", "#666D7A")
    primary = tokens.get("primary", "#2563EB")
    code_bg = tokens.get("surface_muted", "#F4F6FB")
    border = tokens.get("border", "#DBDFE5")
    return f"""
    body {{ color: {body}; font-size: 15px; }}
    h1, h2, h3, h4, h5, h6 {{ color: {strong}; font-weight: 700; }}
    h1 {{ font-size: 21px; margin-top: 26px; margin-bottom: 10px; }}
    h2 {{ font-size: 18px; margin-top: 24px; margin-bottom: 10px; }}
    h3 {{ font-size: 16px; margin-top: 20px; margin-bottom: 8px; }}
    h4 {{ font-size: 15px; margin-top: 16px; margin-bottom: 6px; }}
    h5, h6 {{ font-size: 14px; margin-top: 14px; margin-bottom: 6px; }}
    p {{ margin-top: 0px; margin-bottom: 10px; line-height: 160%; }}
    a {{ color: {primary}; }}
    strong {{ color: {strong}; font-weight: 700; }}
    del {{ color: {muted}; }}
    code {{ font-family: '{monospace_family()}'; font-size: 13px; }}
    pre {{ background-color: {code_bg}; color: {body};
        margin-top: 8px; margin-bottom: 10px; margin-left: 0px; margin-right: 0px; }}
    blockquote {{ color: {muted}; margin-left: 12px;
        margin-top: 6px; margin-bottom: 10px; }}
    ul, ol {{ margin-top: 0px; margin-bottom: 12px; margin-left: -14px; }}
    li {{ margin-top: 0px; margin-bottom: 6px; line-height: 160%; }}
    table {{ border-collapse: collapse; margin-top: 8px; margin-bottom: 10px; }}
    th, td {{ border: 1px solid {border}; padding: 5px 9px; }}
    th {{ color: {strong}; font-weight: 700; background-color: {code_bg}; }}
    hr {{ color: {border}; }}
    """


def style_list_document(doc, bullet_color: str) -> None:
    """把文档里的 Qt 原生列表标记替换为小圆点/序号，并应用悬挂缩进。"""
    base_font = doc.defaultFont()
    marker_font = QFont(base_font)
    marker_font.setPixelSize(_LIST_MARKER_PX)
    spacer_font = QFont(base_font)
    spacer_font.setPixelSize(_LIST_SPACER_PX)
    marker_metrics = QFontMetricsF(marker_font)
    space_width = QFontMetricsF(spacer_font).horizontalAdvance("\u00a0") or 4.0

    entries = []
    block = doc.begin()
    while block.isValid():
        text_list = block.textList()
        if text_list is not None:
            fmt = text_list.format()
            ordered = fmt.style() in _ORDERED_LIST_STYLES
            marker = f"{text_list.itemNumber(block) + 1}." if ordered else "•"
            # 依据实际字体度量算空格数，保证首行正文与折行后正文对齐
            marker_width = marker_metrics.horizontalAdvance(marker)
            spaces = max(1, int(round((_LIST_INDENT_PX - marker_width) / space_width)))
            indent = -(marker_width + spaces * space_width)
            entries.append((block.position(), marker, spaces, indent))
        block = block.next()
    if not entries:
        return
    indent_by_position = {position: indent for position, _, _, indent in entries}

    color = QColor(bullet_color)
    marker_format = QTextCharFormat()
    marker_format.setForeground(color)
    marker_format.setFont(marker_font)
    spacer_format = QTextCharFormat()
    spacer_format.setForeground(color)
    spacer_format.setFont(spacer_font)

    # 合并为一次编辑块，避免每个列表项插入/改格式都触发整篇文档重排
    edit = QTextCursor(doc)
    edit.beginEditBlock()
    try:
        # 隐藏原生标记并设置首行悬挂缩进（Qt 富文本 CSS 的 text-indent 对列表项不生效）
        block = doc.begin()
        while block.isValid():
            text_list = block.textList()
            if text_list is not None:
                fmt = text_list.format()
                fmt.setStyle(QTextListFormat.Style.ListStyleUndefined)
                text_list.setFormat(fmt)
                cursor = QTextCursor(block)
                block_fmt = block.blockFormat()
                block_fmt.setTextIndent(indent_by_position.get(block.position(), -_LIST_INDENT_PX))
                cursor.setBlockFormat(block_fmt)
            block = block.next()

        # 从后往前插入标记，避免前面的插入改变后续块的文本位置
        for position, marker, spaces, _indent in reversed(entries):
            cursor = QTextCursor(doc)
            cursor.setPosition(position)
            cursor.insertText(marker, marker_format)
            cursor.insertText("\u00a0" * spaces, spacer_format)
    finally:
        edit.endEditBlock()


class MarkdownView(QTextBrowser):
    """按当前主题渲染 Markdown 的只读视图；高度随内容自适应。"""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._raw_markdown = ""
        self._html = ""
        self._syncing_height = False
        self._rendering = False
        self._restyle_pending = False
        self._last_layout_width = -1
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.setInterval(0)
        self._update_timer.timeout.connect(self._flush_updates)

        self.setReadOnly(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setOpenExternalLinks(True)
        self.setOpenLinks(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("background: transparent; border: none;")
        self.viewport().setAutoFillBackground(False)
        # 与旧 QLabel#ReleaseNotes 的 padding: 0 16px 12px 16px 对齐
        self.setViewportMargins(16, 0, 16, 12)
        self.document().setDocumentMargin(0)

    # ------------------------------------------------------------------ content
    def text(self) -> str:
        """纯文本内容（与 QLabel.text() 语义对齐，便于调用方读取）。"""
        return _LIST_MARKER_TEXT_RE.sub("", self.toPlainText().rstrip())

    def markdown(self) -> str:
        """原始 Markdown 文本。"""
        return self._raw_markdown

    def setMarkdown(self, markdown: str) -> None:  # noqa: N802 (Qt naming)
        self._raw_markdown = str(markdown or "")
        self._html = render_markdown_html(self._raw_markdown)
        self._render_html()
        if self.isVisible():
            self._sync_height()
        else:
            # 隐藏时宽度未定，立即算高度会按默认窄宽度换行得到虚高值；
            # 等真正显示、布局给出实际宽度后再同步。
            self._update_timer.start()

    def clear(self) -> None:
        self._raw_markdown = ""
        self._html = ""
        super().clear()

    def _flush_updates(self) -> None:
        if self._restyle_pending:
            self._restyle_pending = False
            self._render_html()
        self._sync_height()

    def _render_html(self) -> None:
        if self._rendering:
            return
        self._rendering = True
        try:
            doc = self.document()
            doc.setDefaultStyleSheet(build_markdown_stylesheet())
            doc.setHtml(self._html)
            tokens = tokens_for(current_theme_id())
            style_list_document(doc, tokens.get("text_muted", "#666D7A"))
        finally:
            self._rendering = False

    # ------------------------------------------------------------------ layout
    def _sync_height(self) -> None:
        if self._syncing_height:
            return
        self._syncing_height = True
        try:
            width = self.viewport().width()
            if width <= 0:
                return
            doc = self.document()
            if abs(doc.textWidth() - width) > 0.5:
                doc.setTextWidth(width)
            margins = self.viewportMargins()
            content = doc.documentLayout().documentSize().height() if not doc.isEmpty() else 0.0
            height = max(1, math.ceil(content) + margins.top() + margins.bottom())
            if self.height() != height:
                self.setFixedHeight(height)
        finally:
            self._syncing_height = False

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._update_timer.start()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        width = self.width()
        if self.isVisible() and abs(width - self._last_layout_width) > 0.5:
            self._last_layout_width = width
            self._update_timer.start()

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            if self._raw_markdown and not self._rendering:
                # 主题切换：复用已解析好的 HTML，只替换配色样式表；
                # 一次切换可能连发多个 PaletteChange/StyleChange，合并到下一轮事件循环。
                self._restyle_pending = True
                self._update_timer.start()

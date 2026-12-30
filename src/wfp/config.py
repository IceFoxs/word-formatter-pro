"""Configuration schema, defaults and preset font lists."""

from __future__ import annotations

BLANK_LINE_MODE_PRESERVE = "不改动任何空行"
BLANK_LINE_MODE_DELETE_SINGLE = "删除单个空行，多个空行保留至1个空行"
BLANK_LINE_MODE_KEEP_SINGLE = "保留单个空行，多个空行保留至1个空行"
BLANK_LINE_MODE_OPTIONS = [
    BLANK_LINE_MODE_PRESERVE,
    BLANK_LINE_MODE_DELETE_SINGLE,
    BLANK_LINE_MODE_KEEP_SINGLE,
]
DEFAULT_BLANK_LINE_MODE = BLANK_LINE_MODE_DELETE_SINGLE

FONT_SIZE_MAP = {
    "一号 (26pt)": 26,
    "小一 (24pt)": 24,
    "二号 (22pt)": 22,
    "小二 (18pt)": 18,
    "三号 (16pt)": 16,
    "小三 (15pt)": 15,
    "四号 (14pt)": 14,
    "小四 (12pt)": 12,
    "五号 (10.5pt)": 10.5,
    "小五 (9pt)": 9,
}

# Built-in defaults (mirror of original DEFAULT_CONFIG, 48 keys).
DEFAULT_CONFIG = {
    "page_number_align": "奇偶分页",
    "footer_distance": 2.5,
    "line_spacing": 28,
    "margin_top": 3.7,
    "margin_bottom": 3.5,
    "margin_left": 2.8,
    "margin_right": 2.6,
    "title_font": "方正小标宋简体",
    "h1_font": "黑体",
    "h2_font": "楷体_GB2312",
    "body_font": "仿宋_GB2312",
    "page_number_font": "宋体",
    "table_caption_font": "黑体",
    "figure_caption_font": "黑体",
    "attachment_font": "黑体",
    "subtitle_font": "楷体_GB2312",
    "title_size": 22,
    "h1_size": 16,
    "h2_size": 16,
    "body_size": 16,
    "page_number_size": 14,
    "table_caption_size": 14,
    "figure_caption_size": 14,
    "attachment_size": 16,
    "subtitle_size": 16,
    "title_line_spacing": 33,
    "subtitle_line_spacing": 33,
    "left_indent_cm": 0.0,
    "right_indent_cm": 0.0,
    "set_outline": True,
    "enable_attachment_formatting": True,
    "force_a4": False,
    "use_custom_english_font": False,
    "english_font": "Times New Roman",
    "blank_line_mode": DEFAULT_BLANK_LINE_MODE,
    "normalize_punctuation": False,
    "enable_table_formatting": False,
    "table_header_font": "仿宋_GB2312",
    "table_font": "仿宋_GB2312",
    "table_size": 12,
    "table_line_spacing": 22,
    "table_row_height_cm": 0.7,
    "table_auto_col_width": True,
    "table_width_percent": 100,
    "table_header_bold": True,
    "table_smart_align": False,
    "table_unified_borders": True,
    "table_border_size_pt": 0.5,
}

# Hidden knobs read by the engine but not exposed in the GUI schema.
HIDDEN_TABLE_DEFAULTS = {
    "table_col_min_pct": 8,
    "table_col_max_pct": 45,
    "table_short_text_len": 4,
}

# The JSON shipped alongside the legacy executable differs from built-in defaults
# only by use_custom_english_font=True. First-run behaviour mirrors that.
SHIPPED_DEFAULT_CONFIG = {**DEFAULT_CONFIG, "use_custom_english_font": True}

BOOLEAN_KEYS = [
    "set_outline",
    "enable_attachment_formatting",
    "force_a4",
    "use_custom_english_font",
    "normalize_punctuation",
    "enable_table_formatting",
    "table_auto_col_width",
    "table_header_bold",
    "table_smart_align",
    "table_unified_borders",
]

PRESET_FONT_OPTIONS = {
    "title": ["方正小标宋简体", "方正小标宋_GBK", "华文中宋"],
    "h1": ["黑体", "方正黑体_GBK", "方正黑体简体", "华文黑体"],
    "h2": ["楷体_GB2312", "方正楷体_GBK", "楷体", "方正楷体简体", "华文楷体"],
    "body": ["仿宋_GB2312", "方正仿宋_GBK", "仿宋", "方正仿宋简体", "华文仿宋"],
    "page_number": ["宋体", "Times New Roman"],
    "table_caption": ["黑体", "宋体", "仿宋_GB2312"],
    "figure_caption": ["黑体", "宋体", "仿宋_GB2312"],
    "attachment": ["黑体", "宋体", "仿宋_GB2312"],
    "subtitle": ["楷体_GB2312", "方正楷体_GBK", "楷体", "方正楷体简体", "华文楷体"],
    "table": ["仿宋_GB2312", "宋体", "黑体", "楷体_GB2312", "方正仿宋_GBK", "仿宋"],
    "english": ["Times New Roman"],
}


def normalize_config(values: dict | None, base: dict | None = None) -> dict:
    """Merge arbitrary input config onto defaults and coerce obvious types."""
    merged = dict(base or DEFAULT_CONFIG)
    if not values:
        return merged
    for key, value in dict(values).items():
        if key in merged and isinstance(value, str) and not value.strip():
            continue
        merged[key] = value
    return merged

"""Font availability probing and cross-platform fallback mapping."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# Logical configured font name -> ordered fallback candidates.
# Business/CJK office fonts are often missing on macOS; never bundle commercial fonts.
FONT_FALLBACKS: Dict[str, List[str]] = {
    # Title fonts (小标宋)
    "方正小标宋简体": [
        "方正小标宋简体",
        "方正小标宋_GBK",
        "华文中宋",
        "STZhongsong",
        "宋体-简",
        "Songti SC",
        "STSong",
        "宋体",
        "SimSun",
    ],
    "方正小标宋_GBK": [
        "方正小标宋_GBK",
        "方正小标宋简体",
        "华文中宋",
        "STZhongsong",
        "宋体-简",
        "Songti SC",
        "宋体",
        "SimSun",
    ],
    "华文中宋": ["华文中宋", "STZhongsong", "宋体-简", "Songti SC", "宋体", "SimSun"],
    # Heading fonts (黑体)
    "黑体": [
        "黑体",
        "SimHei",
        "黑体-简",
        "Heiti SC",
        "STHeiti",
        "苹方-简",
        "PingFang SC",
        "Microsoft YaHei",
        "Arial",
    ],
    "方正黑体_GBK": ["方正黑体_GBK", "方正黑体简体", "黑体", "Heiti SC", "SimHei", "PingFang SC"],
    "方正黑体简体": ["方正黑体简体", "黑体", "Heiti SC", "SimHei", "PingFang SC"],
    "华文黑体": ["华文黑体", "STHeiti", "黑体", "Heiti SC", "PingFang SC"],
    # Kai fonts
    "楷体_GB2312": [
        "楷体_GB2312",
        "楷体",
        "楷体-简",
        "Kaiti SC",
        "STKaiti",
        "KaiTi",
        "BiauKai",
        "Songti SC",
    ],
    "方正楷体_GBK": ["方正楷体_GBK", "楷体_GB2312", "楷体", "Kaiti SC", "STKaiti"],
    "方正楷体简体": ["方正楷体简体", "楷体", "Kaiti SC", "STKaiti"],
    "楷体": ["楷体", "楷体-简", "Kaiti SC", "STKaiti", "KaiTi", "BiauKai", "Songti SC"],
    "华文楷体": ["华文楷体", "STKaiti", "楷体", "Kaiti SC", "Songti SC"],
    # FangSong fonts
    "仿宋_GB2312": [
        "仿宋_GB2312",
        "仿宋",
        "仿宋-简",
        "STFangsong",
        "FangSong",
        "FangSong_GB2312",
        "宋体-简",
        "Songti SC",
    ],
    "方正仿宋_GBK": ["方正仿宋_GBK", "仿宋_GB2312", "仿宋", "STFangsong", "FangSong"],
    "方正仿宋简体": ["方正仿宋简体", "仿宋", "STFangsong", "FangSong"],
    "仿宋": ["仿宋", "仿宋-简", "STFangsong", "FangSong", "FangSong_GB2312", "Songti SC"],
    "华文仿宋": ["华文仿宋", "STFangsong", "仿宋", "FangSong", "Songti SC"],
    # Song fonts
    "宋体": ["宋体", "宋体-简", "Songti SC", "STSong", "SimSun", "Songti TC"],
    # Latin fonts
    "Times New Roman": ["Times New Roman", "Times", "Liberation Serif", "Georgia"],
}

# Roles shown in the UI / config, used for the startup availability report.
CONFIG_FONT_KEYS = (
    "title_font",
    "subtitle_font",
    "h1_font",
    "h2_font",
    "body_font",
    "page_number_font",
    "table_header_font",
    "table_font",
    "table_caption_font",
    "figure_caption_font",
    "attachment_font",
    "english_font",
)

ROLE_LABELS = {
    "title_font": "题目",
    "subtitle_font": "副标题",
    "h1_font": "一级标题",
    "h2_font": "二级标题",
    "body_font": "正文",
    "page_number_font": "页码",
    "table_header_font": "表头",
    "table_font": "表格内容",
    "table_caption_font": "表格标题",
    "figure_caption_font": "图形标题",
    "attachment_font": "附件标识",
    "english_font": "数字和字母",
}


class FontResolver:
    """Resolves configured font names to fonts actually installed on this system."""

    def __init__(self, available_families: Iterable[str]):
        self._available = [f for f in available_families if f and not f.startswith("@")]
        self._available_set = set(self._available)
        self._lower_map = {f.lower(): f for f in self._available}
        self._cache: Dict[str, Optional[str]] = {}

    def resolve(self, font_name: Optional[str]) -> Optional[str]:
        if not font_name:
            return font_name
        if font_name in self._cache:
            return self._cache[font_name]
        result = self._resolve_uncached(font_name)
        self._cache[font_name] = result
        return result

    def _resolve_uncached(self, font_name: str) -> Optional[str]:
        if font_name in self._available_set:
            return font_name
        lower = font_name.lower()
        if lower in self._lower_map:
            return self._lower_map[lower]
        candidates = FONT_FALLBACKS.get(font_name)
        if not candidates:
            # case-insensitive lookup in mapping keys
            for key, values in FONT_FALLBACKS.items():
                if key.lower() == lower:
                    candidates = values
                    break
        for candidate in candidates or []:
            if candidate in self._available_set:
                return candidate
            if candidate.lower() in self._lower_map:
                return self._lower_map[candidate.lower()]
        return None

    def replacement(self, font_name: str) -> Optional[str]:
        resolved = self.resolve(font_name)
        if resolved and resolved != font_name:
            return resolved
        return None

    def missing_report(self, config: dict) -> List[Tuple[str, str, Optional[str]]]:
        """Return (label, configured_font, replacement_or_None) for missing fonts."""
        report = []
        seen = set()
        for key in CONFIG_FONT_KEYS:
            font = config.get(key)
            if not font or not isinstance(font, str):
                continue
            if font in seen:
                continue
            resolved = self.resolve(font)
            if resolved == font:
                continue
            seen.add(font)
            report.append((ROLE_LABELS.get(key, key), font, resolved))
        return report

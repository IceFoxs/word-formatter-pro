"""Built-in color themes: 7 light + 7 dark presets generated from small seeds.

Every theme is derived from 4 seed colors (app background, card surface, ink text
and primary accent) so the full 86-token palette stays internally consistent
(contrast, borders, tinted selection states, gradients) without hand-picking
hundreds of hex values.

Theme ids are stable keys persisted in ``ui.json``; ``"light"`` / ``"dark"`` are
accepted as legacy aliases for the default light / dark themes.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

DEFAULT_LIGHT_ID = "light_snow"
DEFAULT_DARK_ID = "dark_ink"

# (theme_id, 中文名, English name, mode, {app_bg, surface, ink, primary})
THEME_SPECS: Tuple[Dict[str, str], ...] = (
    # ------------------------------------------------------------ 浅色主题
    {
        "id": "light_xuan", "name": "宣纸", "name_en": "Xuan Paper", "mode": "light",
        "app_bg": "#F3EFE6", "surface": "#FFFDF8", "ink": "#3A362E", "primary": "#2E8B7A",
    },
    {
        "id": "light_snow", "name": "素雪", "name_en": "Snow", "mode": "light",
        "app_bg": "#F2F5FA", "surface": "#FFFFFF", "ink": "#1E293B", "primary": "#2563EB",
    },
    {
        "id": "light_mist", "name": "青岚", "name_en": "Mist", "mode": "light",
        "app_bg": "#EEF2F7", "surface": "#FCFDFF", "ink": "#27374B", "primary": "#4F7FD6",
    },
    {
        "id": "light_lilac", "name": "丁香", "name_en": "Lilac", "mode": "light",
        "app_bg": "#F2F0F8", "surface": "#FDFCFF", "ink": "#33304A", "primary": "#7A6CD6",
    },
    {
        "id": "light_rouge", "name": "胭脂", "name_en": "Rouge", "mode": "light",
        "app_bg": "#FBEEF0", "surface": "#FFFBFB", "ink": "#46313A", "primary": "#D2556E",
    },
    {
        "id": "light_celadon", "name": "豆青", "name_en": "Celadon", "mode": "light",
        "app_bg": "#EDF3EE", "surface": "#FAFDFA", "ink": "#2E3D33", "primary": "#4E8F6B",
    },
    {
        "id": "light_letter", "name": "素笺", "name_en": "Letter", "mode": "light",
        "app_bg": "#F6F0E4", "surface": "#FFFCF4", "ink": "#443B2C", "primary": "#B07B3E",
    },
    # ------------------------------------------------------------ 深色主题
    {
        "id": "dark_ink", "name": "墨夜", "name_en": "Ink Night", "mode": "dark",
        "app_bg": "#0E1524", "surface": "#172133", "ink": "#DCE4F0", "primary": "#4F8EF7",
    },
    {
        "id": "dark_sea", "name": "沧海", "name_en": "Deep Sea", "mode": "dark",
        "app_bg": "#071B2B", "surface": "#0E273B", "ink": "#D9EDF8", "primary": "#35B4D6",
    },
    {
        "id": "dark_rime", "name": "雾凇", "name_en": "Rime", "mode": "dark",
        "app_bg": "#121A24", "surface": "#1B2735", "ink": "#E4EDF5", "primary": "#7FB3D6",
    },
    {
        "id": "dark_dusk", "name": "暮山", "name_en": "Dusk", "mode": "dark",
        "app_bg": "#1A1424", "surface": "#261D33", "ink": "#EDE6F6", "primary": "#A58BF0",
    },
    {
        "id": "dark_pine", "name": "松烟", "name_en": "Pine", "mode": "dark",
        "app_bg": "#0C1613", "surface": "#15231E", "ink": "#E0EEE7", "primary": "#5CBF8E",
    },
    {
        "id": "dark_lacquer", "name": "玄漆", "name_en": "Lacquer", "mode": "dark",
        "app_bg": "#0D0C0D", "surface": "#19181B", "ink": "#F0ECEA", "primary": "#E06248",
    },
    {
        "id": "dark_lamplight", "name": "灯下", "name_en": "Lamplight", "mode": "dark",
        "app_bg": "#17120E", "surface": "#231B14", "ink": "#F2E8DA", "primary": "#E2AE62",
    },
)

SPEC_BY_ID: Dict[str, Dict[str, str]] = {spec["id"]: spec for spec in THEME_SPECS}


# ---------------------------------------------------------------- color helpers
def _rgb(color: str) -> Tuple[int, int, int]:
    text = color.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(round(c)))) for c in rgb))


def _mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return _hex((ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t))


def _darken(color: str, t: float) -> str:
    return _mix(color, "#000000", t)


def _lighten(color: str, t: float) -> str:
    return _mix(color, "#FFFFFF", t)


def _rgba(color: str, alpha: float) -> str:
    r, g, b = _rgb(color)
    return f"rgba({r}, {g}, {b}, {alpha:g})"


# ------------------------------------------------------------------ generators
def _light_tokens(seed: Dict[str, str]) -> Dict[str, str]:
    bg = seed["app_bg"]
    surface = seed["surface"]
    ink = seed["ink"]
    primary = seed["primary"]

    primary_hover = _darken(primary, 0.10)
    primary_pressed = _darken(primary, 0.22)
    text_strong = _darken(ink, 0.22)
    text_label = _mix(ink, surface, 0.18)
    text_muted = _mix(ink, surface, 0.32)

    t: Dict[str, str] = {
        "app_bg": bg,
        "surface": surface,
        "surface_alt": _mix(surface, bg, 0.5),
        "surface_muted": _mix(surface, bg, 0.85),
        "disabled_bg": _mix(surface, bg, 0.7),
        "disabled_border": _mix(bg, ink, 0.09),
        "border": _mix(bg, ink, 0.11),
        "border_soft": _mix(bg, ink, 0.08),
        "border_list": _mix(bg, ink, 0.11),
        "border_input": _mix(bg, ink, 0.14),
        "border_input_hover": _mix(bg, ink, 0.30),
        "border_button": _mix(bg, ink, 0.14),
        "border_button_disabled": _mix(bg, ink, 0.08),
        "text": ink,
        "text_strong": text_strong,
        "text_body": _mix(ink, surface, 0.10),
        "text_label": text_label,
        "text_button": _mix(ink, primary, 0.20),
        "text_muted": text_muted,
        "text_faint": _mix(ink, surface, 0.52),
        "text_disabled": _mix(ink, surface, 0.55),
        "link_color": text_label,
        "link_hover_text": primary_hover,
        "link_hover_bg": _mix(surface, primary, 0.10),
        "link_pressed_bg": _mix(surface, primary, 0.18),
        "danger": "#DC2626",
        "primary": primary,
        "primary_hover": primary_hover,
        "primary_pressed": primary_pressed,
        "primary_soft_bg": _mix(surface, primary, 0.10),
        "primary_soft_hover": _mix(surface, primary, 0.08),
        "primary_soft_pressed": _mix(surface, primary, 0.17),
        "primary_soft_border": _mix(surface, primary, 0.42),
        "primary_soft2_bg": _mix(surface, primary, 0.16),
        "primary_soft3_bg": _mix(surface, primary, 0.06),
        "primary_soft4_bg": _mix(surface, primary, 0.14),
        "badge_bg": _mix(surface, primary, 0.12),
        "badge_hover_text": "#FFFFFF",
        "selection_bg": _mix(surface, primary, 0.35),
        "selection_text": text_strong,
        "combo_sel_bg": _mix(surface, primary, 0.15),
        "combo_sel_text": text_strong,
        "input_focus_bg": surface,
        "tab_track": _mix(bg, ink, 0.06),
        "tab_text": text_muted,
        "tab_hover_text": primary_hover,
        "tab_hover_bg": _rgba(surface, 0.55),
        "tab_active_bg": surface,
        "tab_active_text": primary_hover,
        "progress_track": _mix(bg, ink, 0.07),
        "grad_from": primary_hover,
        "grad_to": _lighten(primary, 0.16),
        "grad_hover_from": _darken(primary, 0.16),
        "grad_hover_to": _lighten(primary, 0.05),
        "grad_pressed": _darken(primary, 0.30),
        "grad_disabled": _mix(primary, surface, 0.45),
        "grad_disabled_text": "#F4F8FF",
        "progress_grad_from": primary_hover,
        "progress_grad_to": _lighten(primary, 0.34),
        "checkbox_bg": surface,
        "checkbox_border": _mix(ink, surface, 0.70),
        "checkbox_checked": primary,
        "checkbox_checked_disabled": _mix(primary, surface, 0.45),
        "checkbox_disabled_border": _mix(bg, ink, 0.10),
        "section_bar": _lighten(primary, 0.12),
        "section_title": _darken(primary, 0.30),
        "scroll_handle": _mix(bg, ink, 0.16),
        "scroll_handle_hover": _mix(bg, ink, 0.30),
        "log_bg": "#0F172A",
        "log_text": "#D7E0EE",
        "log_border": "#1E293B",
        "log_sel_bg": "#334155",
        "log_sel_text": "#F8FAFC",
        # tooltip 跟随主题：浅色主题用该主题墨色派生的深色气泡 + 亮字（参考「深色圆角气泡」风格）
        "tooltip_bg": _darken(ink, 0.28),
        "tooltip_text": _mix(surface, ink, 0.12),
        "tooltip_border": _darken(ink, 0.12),
        "template_bar_bg": _mix(surface, primary, 0.07),
        "template_bar_border": _mix(surface, primary, 0.28),
        "template_combo_bg": surface,
        "template_combo_border": _mix(surface, primary, 0.38),
        "badge_builtin_bg": _mix(surface, bg, 0.9),
        "badge_builtin_text": text_muted,
        "badge_user_bg": _mix(surface, primary, 0.12),
        "badge_user_text": primary,
        "nav_selected_bg": _mix(bg, ink, 0.13),
        "nav_hover_bg": _mix(bg, ink, 0.06),
    }
    return t


def _dark_tokens(seed: Dict[str, str]) -> Dict[str, str]:
    bg = seed["app_bg"]
    surface = seed["surface"]
    ink = seed["ink"]
    primary = seed["primary"]

    primary_hover = _lighten(primary, 0.18)
    primary_pressed = _darken(primary, 0.12)
    text_strong = _lighten(ink, 0.55)
    text_label = _mix(ink, bg, 0.30)
    link_hover = _lighten(primary, 0.26)
    surface_alt = _mix(bg, surface, 0.35)
    surface_muted = _mix(surface, ink, 0.07)

    t: Dict[str, str] = {
        "app_bg": bg,
        "surface": surface,
        "surface_alt": surface_alt,
        "surface_muted": surface_muted,
        "disabled_bg": _mix(bg, surface, 0.25),
        "disabled_border": _mix(surface, ink, 0.08),
        "border": _mix(surface, ink, 0.11),
        "border_soft": _mix(surface, ink, 0.055),
        "border_list": _mix(surface, ink, 0.07),
        "border_input": _mix(surface, ink, 0.11),
        "border_input_hover": _mix(surface, ink, 0.24),
        "border_button": _mix(surface, ink, 0.11),
        "border_button_disabled": _mix(surface, ink, 0.08),
        "text": ink,
        "text_strong": text_strong,
        "text_body": _mix(ink, bg, 0.15),
        "text_label": text_label,
        "text_button": _mix(ink, "#FFFFFF", 0.20),
        "text_muted": _mix(ink, bg, 0.42),
        "text_faint": _mix(ink, bg, 0.55),
        "text_disabled": _mix(ink, bg, 0.62),
        "link_color": text_label,
        "link_hover_text": link_hover,
        "link_hover_bg": _mix(bg, primary, 0.22),
        "link_pressed_bg": _mix(bg, primary, 0.17),
        "danger": "#F87171",
        "primary": primary,
        "primary_hover": primary_hover,
        "primary_pressed": primary_pressed,
        "primary_soft_bg": _mix(bg, primary, 0.22),
        "primary_soft_hover": _mix(bg, primary, 0.27),
        "primary_soft_pressed": _mix(bg, primary, 0.19),
        "primary_soft_border": _mix(bg, primary, 0.48),
        "primary_soft2_bg": _mix(bg, primary, 0.27),
        "primary_soft3_bg": _mix(bg, primary, 0.20),
        "primary_soft4_bg": _mix(bg, primary, 0.29),
        "badge_bg": _mix(bg, primary, 0.22),
        "badge_hover_text": "#FFFFFF",
        "selection_bg": _mix(bg, primary, 0.42),
        "selection_text": text_strong,
        "combo_sel_bg": _mix(bg, primary, 0.27),
        "combo_sel_text": text_strong,
        "input_focus_bg": surface,
        "tab_track": surface_alt,
        "tab_text": _mix(ink, bg, 0.42),
        "tab_hover_text": link_hover,
        "tab_hover_bg": "rgba(255, 255, 255, 0.06)",
        "tab_active_bg": surface_muted,
        "tab_active_text": link_hover,
        "progress_track": surface_muted,
        "grad_from": _darken(primary, 0.08),
        "grad_to": primary,
        "grad_hover_from": _darken(primary, 0.18),
        "grad_hover_to": _darken(primary, 0.04),
        "grad_pressed": _darken(primary, 0.30),
        "grad_disabled": _mix(bg, primary, 0.38),
        "grad_disabled_text": _mix(ink, bg, 0.28),
        "progress_grad_from": _darken(primary, 0.05),
        "progress_grad_to": _mix(primary, "#22C3A6", 0.65),
        "checkbox_bg": surface_alt,
        "checkbox_border": _mix(surface, ink, 0.30),
        "checkbox_checked": _darken(primary, 0.10),
        "checkbox_checked_disabled": _mix(bg, primary, 0.42),
        "checkbox_disabled_border": _mix(surface, ink, 0.11),
        "section_bar": primary,
        "section_title": link_hover,
        "scroll_handle": _mix(surface, ink, 0.20),
        "scroll_handle_hover": _mix(surface, ink, 0.35),
        "log_bg": _darken(bg, 0.30),
        "log_text": "#D7E0EE",
        "log_border": _mix(surface, ink, 0.05),
        "log_sel_bg": "#334155",
        "log_sel_text": "#F8FAFC",
        # tooltip 跟随主题：比卡片略亮的深色浮层 + 浅字，不再是死黑块
        "tooltip_bg": _mix(surface, ink, 0.08),
        "tooltip_text": text_strong,
        "tooltip_border": _mix(surface, ink, 0.18),
        "template_bar_bg": _mix(bg, primary, 0.14),
        "template_bar_border": _mix(bg, primary, 0.30),
        "template_combo_bg": surface_alt,
        "template_combo_border": _mix(bg, primary, 0.36),
        "badge_builtin_bg": _mix(surface, ink, 0.08),
        "badge_builtin_text": _mix(ink, bg, 0.30),
        "badge_user_bg": _mix(bg, primary, 0.22),
        "badge_user_text": link_hover,
        "nav_selected_bg": _mix(surface, ink, 0.09),
        "nav_hover_bg": _mix(surface, ink, 0.045),
    }
    return t


def build_theme_tokens() -> Dict[str, Dict[str, str]]:
    """Build the full token dict for all 14 built-in themes."""
    themes: Dict[str, Dict[str, str]] = {}
    for spec in THEME_SPECS:
        tokens = _light_tokens(spec) if spec["mode"] == "light" else _dark_tokens(spec)
        themes[spec["id"]] = tokens
    return themes


THEMES: Dict[str, Dict[str, str]] = build_theme_tokens()

# Legacy aliases
ALIASES = {"light": DEFAULT_LIGHT_ID, "dark": DEFAULT_DARK_ID}

__all__ = [
    "DEFAULT_LIGHT_ID",
    "DEFAULT_DARK_ID",
    "THEME_SPECS",
    "SPEC_BY_ID",
    "THEMES",
    "ALIASES",
]

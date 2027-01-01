#!/usr/bin/env python3
"""Generate application icons and small UI assets (no external art required)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "wfp" / "ui" / "assets"
PACKAGING_ICONS = ROOT / "packaging" / "icons"
BUILD = ROOT / "build" / "icons"


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def make_app_icon(size: int = 1024) -> Image.Image:
    top = (29, 78, 216)      # #1D4ED8
    bottom = (56, 189, 248)  # #38BDF8
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for y in range(size):
        t = y / max(1, size - 1)
        color = _lerp(top, bottom, t) + (255,)
        for x in range(size):
            px[x, y] = color
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (40, 40, size - 40, size - 40), radius=int(size * 0.22), fill=255
    )
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    # document page
    left, top_y, right, bottom_y = int(size * 0.25), int(size * 0.17), int(size * 0.70), int(size * 0.80)
    d.rounded_rectangle((left, top_y, right, bottom_y), radius=int(size * 0.045),
                        fill=(255, 255, 255, 245))
    fold = int(size * 0.13)
    d.polygon(
        [(right - fold, top_y), (right, top_y + fold), (right - fold, top_y + fold)],
        fill=(191, 219, 254, 255),
    )
    line_color = (59, 130, 246, 255)
    line_x0 = left + int(size * 0.07)
    widths = [0.62, 0.78, 0.70, 0.46]
    y = top_y + int(size * 0.235)
    for i, w in enumerate(widths):
        x1 = line_x0 + int((right - line_x0 - int(size * 0.07)) * w)
        h = max(6, int(size * 0.028))
        d.rounded_rectangle((line_x0, y, x1, y + h), radius=h // 2,
                            fill=(37, 99, 235, 235) if i == 0 else line_color)
        y += int(size * 0.088)

    # accent badge with check
    cx, cy, r = int(size * 0.715), int(size * 0.735), int(size * 0.185)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(16, 185, 129, 255))
    d.ellipse((cx - r + int(size * 0.03), cy - r + int(size * 0.03),
               cx + r - int(size * 0.03), cy + r - int(size * 0.03)),
              outline=(255, 255, 255, 60), width=max(3, int(size * 0.008)))
    s = r * 0.52
    pts = [(cx - s * 0.72, cy + s * 0.02), (cx - s * 0.14, cy + s * 0.58), (cx + s * 0.78, cy - s * 0.52)]
    d.line(pts, fill=(255, 255, 255, 255), width=max(10, int(size * 0.026)), joint="curve")
    for p in (pts[0], pts[1], pts[2]):
        rr = max(5, int(size * 0.013))
        d.ellipse((p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr), fill=(255, 255, 255, 255))
    return img


def make_check_asset() -> Image.Image:
    img = Image.new("RGBA", (14, 14), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(2.8, 7.3), (5.8, 10.2), (11.2, 3.9)]
    d.line(pts, fill=(255, 255, 255, 255), width=2, joint="curve")
    for p in pts:
        d.ellipse((p[0] - 1, p[1] - 1, p[0] + 1, p[1] + 1), fill=(255, 255, 255, 255))
    return img


def make_arrow_down_asset(color=(100, 116, 139, 255)) -> Image.Image:
    img = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(2.4, 4.4), (6.0, 8.0), (9.6, 4.4)]
    d.line(pts, fill=color, width=2, joint="curve")
    for p in pts:
        d.ellipse((p[0] - 0.8, p[1] - 0.8, p[0] + 0.8, p[1] + 0.8), fill=color)
    return img


APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
  <title>Word Formatter Pro</title>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1D4ED8"/>
      <stop offset="1" stop-color="#38BDF8"/>
    </linearGradient>
  </defs>
  <rect x="40" y="40" width="944" height="944" rx="226" fill="url(#bg)"/>
  <rect x="256" y="174" width="461" height="645" rx="46" fill="#FFFFFF" fill-opacity="0.96"/>
  <path d="M584 174 L717 307 L584 307 Z" fill="#BFDDFE"/>
  <rect x="328" y="415" width="196" height="29" rx="14.5" fill="#2563EB" fill-opacity="0.92"/>
  <rect x="328" y="505" width="247" height="29" rx="14.5" fill="#3B82F6" fill-opacity="0.92"/>
  <rect x="328" y="595" width="222" height="29" rx="14.5" fill="#3B82F6" fill-opacity="0.92"/>
  <rect x="328" y="685" width="146" height="29" rx="14.5" fill="#3B82F6" fill-opacity="0.92"/>
  <circle cx="732" cy="753" r="189" fill="#10B981"/>
  <circle cx="732" cy="753" r="158" fill="none" stroke="#FFFFFF" stroke-opacity="0.24" stroke-width="8"/>
  <polyline points="661.4,755 718.3,809.8 808.4,702" fill="none" stroke="#FFFFFF" stroke-width="27" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="661.4" cy="755" r="13.5" fill="#FFFFFF"/>
  <circle cx="718.3" cy="809.8" r="13.5" fill="#FFFFFF"/>
  <circle cx="808.4" cy="702" r="13.5" fill="#FFFFFF"/>
</svg>
"""


APP_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">
  <title>Word Formatter Pro</title>
  <rect x="2" y="2" width="44" height="44" rx="12" fill="#111111"/>
  <rect x="12.6" y="8.6" width="22.8" height="30.8" rx="3.4" fill="#FFFFFF"/>
  <path d="M28.6 8.6h3.4a3.4 3.4 0 0 1 3.4 3.4v3.4z" fill="#333333"/>
  <rect x="16.4" y="17.2" width="10.4" height="2" rx="1" fill="#222222"/>
  <rect x="16.4" y="21.8" width="15.6" height="2" rx="1" fill="#222222"/>
  <rect x="16.4" y="26.4" width="12.6" height="2" rx="1" fill="#222222"/>
  <circle cx="34.6" cy="34.2" r="8.2" fill="#FFFFFF" stroke="#111111" stroke-width="1.8"/>
  <path d="M31.1 34.4l2.4 2.4 4.3-4.7" fill="none" stroke="#111111" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


GEAR_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">
  <path fill="#000000" d="M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.488.488 0 0 0-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54a.484.484 0 0 0-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z"/>
</svg>
"""


# 顶栏 GitHub 仓库入口（单色实心蒙版，运行时按主题着色）
GITHUB_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">
  <path fill="#000000" d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.56 0-.27-.01-1.17-.02-2.12-3.2.7-3.88-1.36-3.88-1.36-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.7 1.26 3.36.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.68 0-1.26.45-2.28 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.1 11.1 0 0 1 5.8 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.12 3.05.74.81 1.18 1.83 1.18 3.09 0 4.41-2.69 5.38-5.25 5.67.41.36.78 1.06.78 2.14 0 1.55-.01 2.8-.01 3.18 0 .31.21.68.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5z"/>
</svg>
"""


# 设置侧栏导航与搜索框的线性图标（单色描边，运行时按主题着色）
NAV_ICON_SVGS = {
    "search.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <circle cx="11" cy="11" r="6.5"/>
  <path d="M20 20l-4.2-4.2"/>
</svg>
""",
    "nav_general.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <path d="M4 7h16M4 12h16M4 17h16"/>
  <circle cx="9.5" cy="7" r="2.1" fill="#000000" stroke="none"/>
  <circle cx="15" cy="12" r="2.1" fill="#000000" stroke="none"/>
  <circle cx="8.5" cy="17" r="2.1" fill="#000000" stroke="none"/>
</svg>
""",
    "nav_templates.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <rect x="3.5" y="4.5" width="17" height="15" rx="2.4"/>
  <path d="M9.5 4.5v15"/>
  <path d="M12.8 9h4.4M12.8 12.5h4.4"/>
</svg>
""",
    "nav_preview.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12z"/>
  <circle cx="12" cy="12" r="2.7"/>
</svg>
""",
    "nav_storage.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <path d="M3.5 7.6a2 2 0 0 1 2-2h3.8l2 2.2h7.2a2 2 0 0 1 2 2v7.6a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>
</svg>
""",
    "nav_updates.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <path d="M20.2 12a8.2 8.2 0 1 1-2.5-5.9"/>
  <path d="M20.4 4.2v5.2h-5.2"/>
</svg>
""",
    # 参数面板「全部折叠 / 全部展开」图标
    "collapse_all.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
  <path d="M5.5 11.5L12 5l6.5 6.5"/>
  <path d="M5.5 18.5L12 12l6.5 6.5"/>
</svg>
""",
    "expand_all.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
  <path d="M5.5 5.5L12 12l6.5-6.5"/>
  <path d="M5.5 12.5L12 19l6.5-6.5"/>
</svg>
""",
    "nav_log.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <rect x="4.2" y="3.6" width="15.6" height="16.8" rx="2.4"/>
  <path d="M8 8.4h8M8 12h8M8 15.6h5"/>
</svg>
""",
    "nav_appearance.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <path d="M12 3.2a8.8 8.8 0 1 0 0 17.6c1.05 0 1.8-.8 1.8-1.78 0-.52-.2-.95-.52-1.28-.32-.35-.5-.78-.5-1.25 0-.95.78-1.72 1.73-1.72h2.05a4.25 4.25 0 0 0 4.24-4.25C20.8 6.42 16.85 3.2 12 3.2z"/>
  <circle cx="7.6" cy="11.6" r="1.05" fill="#000000" stroke="none"/>
  <circle cx="10.6" cy="7.6" r="1.05" fill="#000000" stroke="none"/>
  <circle cx="15.2" cy="8.4" r="1.05" fill="#000000" stroke="none"/>
</svg>
""",
    # 主界面左侧导航：「文档排版」模块图标与侧栏收起/展开图标
    "nav_layout.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <rect x="4.5" y="3.5" width="15" height="17" rx="2.4"/>
  <path d="M8 8.5h8M8 12h8M8 15.5h4.6"/>
</svg>
""",
    "nav_collapse.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <rect x="3.5" y="4.5" width="17" height="15" rx="2.4"/>
  <path d="M9.5 4.5v15"/>
  <path d="M17.8 9.2L14.5 12l3.3 2.8"/>
</svg>
""",
    # 顶栏侧边栏开关（面板图标，与 WorkBuddy 风格一致）
    "sidebar_toggle.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <rect x="3.5" y="4.5" width="17" height="15" rx="3.4"/>
  <path d="M9.2 4.5v15"/>
</svg>
""",
    "nav_expand.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="#000000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
  <rect x="3.5" y="4.5" width="17" height="15" rx="2.4"/>
  <path d="M9.5 4.5v15"/>
  <path d="M13.5 9.2L16.8 12l-3.3 2.8"/>
</svg>
""",
    # 顶栏主题切换按钮：单色 SVG 蒙版，运行时按主题 token（primary）染色
    "theme_sun.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">
  <circle cx="12" cy="12" r="4.6" fill="#000000"/>
  <g stroke="#000000" stroke-width="2.2" stroke-linecap="round" stroke-opacity="0.72">
    <path d="M12 3.4v2.2M12 18.4v2.2M3.4 12h2.2M18.4 12h2.2M5.9 5.9l1.6 1.6M16.5 16.5l1.6 1.6M18.1 5.9l-1.6 1.6M7.5 16.5l-1.6 1.6"/>
  </g>
</svg>
""",
    "theme_moon.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">
  <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" fill="#000000"/>
  <circle cx="17.2" cy="5.4" r="1.1" fill="#000000" fill-opacity="0.55"/>
</svg>
""",
}


def write_assets() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    PACKAGING_ICONS.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)

    icon = make_app_icon(1024)
    icon.save(ASSETS / "app_icon.png")
    (ASSETS / "app_icon.svg").write_text(APP_ICON_SVG, encoding="utf-8")
    (ASSETS / "app_logo.svg").write_text(APP_LOGO_SVG, encoding="utf-8")
    (ASSETS / "settings.svg").write_text(GEAR_ICON_SVG, encoding="utf-8")
    (ASSETS / "github.svg").write_text(GITHUB_ICON_SVG, encoding="utf-8")
    for name, svg in NAV_ICON_SVGS.items():
        (ASSETS / name).write_text(svg, encoding="utf-8")
    make_check_asset().save(ASSETS / "check.png")
    (ASSETS / "arrow_down.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" '
        'fill="none" stroke="#000000" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round">\n  <path d="M6 9.5l6 6 6-6"/>\n</svg>\n',
        encoding="utf-8",
    )
    make_arrow_down_asset().save(ASSETS / "arrow_down.png")
    make_arrow_down_asset(color=(148, 163, 184, 255)).save(ASSETS / "arrow_down_light.png")

    # Windows .ico (multi-size)
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    ico_path = PACKAGING_ICONS / "app.ico"
    icon.resize((256, 256), Image.LANCZOS).save(
        ico_path, format="ICO", sizes=[(s, s) for s in ico_sizes]
    )

    # PNG used for runtime window icon
    icon.resize((512, 512), Image.LANCZOS).save(PACKAGING_ICONS / "app_icon.png")
    icon.resize((256, 256), Image.LANCZOS).save(ASSETS / "app_icon_256.png")

    # macOS .icns via iconutil
    iconset = BUILD / "WordFormatterPro.iconset"
    if iconset.exists():
        for child in iconset.iterdir():
            child.unlink()
    iconset.mkdir(parents=True, exist_ok=True)
    for base in (16, 32, 128, 256, 512):
        icon.resize((base, base), Image.LANCZOS).save(iconset / f"icon_{base}x{base}.png")
        icon.resize((base * 2, base * 2), Image.LANCZOS).save(
            iconset / f"icon_{base}x{base}@2x.png"
        )
    icns_path = PACKAGING_ICONS / "WordFormatterPro.icns"
    if sys.platform == "darwin":
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns_path)], check=True)
        print("generated", icns_path)
    print("generated assets in", ASSETS, "and", PACKAGING_ICONS)


if __name__ == "__main__":
    write_assets()

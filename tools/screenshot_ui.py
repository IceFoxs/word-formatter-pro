#!/usr/bin/env python3
"""Render UI screenshots offscreen for quick visual checks (dev tool).

Usage: QT_QPA_PLATFORM=offscreen python tools/screenshot_ui.py [outdir]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from wfp.ui.app import create_app  # noqa: E402
from wfp.ui.main_window import MainWindow  # noqa: E402


def main() -> int:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "ui"
    outdir.mkdir(parents=True, exist_ok=True)
    app = create_app(sys.argv)
    win = MainWindow()
    win.resize(1220, 860)
    win.show()
    app.processEvents()

    # populate some generated sample rows + logs for a realistic preview
    sample_dir = outdir / "samples"
    sample_dir.mkdir(parents=True, exist_ok=True)
    samples = []
    for name in ("示例通知.txt", "工作方案.md", "会议纪要.docx", "说明文档.txt"):
        p = sample_dir / name
        if not p.exists():
            p.write_text("示例内容", encoding="utf-8")
        samples.append(str(p))
    win._add_paths(samples)
    win.append_log("已加载配置：使用内置随附默认配置")
    win.append_log("字体检查：以下配置字体在当前系统缺失，排版时将自动回退：")
    win.append_log("  · 题目字体 “方正小标宋简体” → “Songti SC”")
    win.append_log("  · 正文字体 “仿宋_GB2312” → “STFangsong”")
    win.append_log("已重置界面布局。")
    win._set_progress(42, "处理中 2/5: 示例文档.docx")
    app.processEvents()

    win.grab().save(str(outdir / "main_files.png"))

    win.tab_text_btn.setChecked(True)
    app.processEvents()
    win.text_input.setPlainText("一、总体要求\n这是示例正文内容，用于预览排版输入区域的显示效果。")
    app.processEvents()
    win.grab().save(str(outdir / "main_text.png"))
    print("saved screenshots to", outdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

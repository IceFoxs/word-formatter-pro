"""Application bootstrap for the PySide6 GUI."""

from __future__ import annotations

import os
import sys
from typing import Optional, Sequence

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from .. import i18n
from ..platform import config_store
from ..version import APP_NAME, __version__
from .tooltip import install_bubble_tooltips
from .theme import apply_theme, asset_path

_UI_FONT_CANDIDATES = (
    "PingFang SC",
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Helvetica Neue",
    "Segoe UI",
    "Arial",
)


def _pick_ui_font() -> Optional[str]:
    families = set(QFontDatabase.families())
    for name in _UI_FONT_CANDIDATES:
        if name in families:
            return name
    return None


def _setup_win_app_id() -> None:
    if sys.platform != "win32":
        return
    try:  # pragma: no cover - Windows only
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WordFormatterPro.Desktop")
    except Exception:
        pass



def _install_qt_translator(app: QApplication, language: Optional[str] = None):
    """按界面语言加载 Qt 自带翻译（中文使系统菜单标准项中文化，英文为源语言）。"""
    target = language if language is not None else config_store.load_language()
    return i18n.apply_qt_language(app, target)


def create_app(argv: Optional[Sequence[str]] = None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("WordFormatterPro")
    app.setStyle("Fusion")
    _install_qt_translator(app)

    family = _pick_ui_font()
    font = QFont(family) if family else QFont()
    # The theme stylesheet no longer sets a global font on every widget (that
    # forced a font re-resolution on each theme switch). Set it once app-wide.
    font.setPixelSize(13)
    app.setFont(font)
    app.setWindowIcon(QIcon(asset_path("app_icon.png")))
    # 旧版配置目录 ~/hs-words 首次启动时复制到 ~/.icewords（不覆盖、不改旧目录）
    config_store.migrate_legacy_app_home()
    apply_theme(app, config_store.load_theme_id())
    install_bubble_tooltips(app)
    return app


def _smoke_check(output_path: str) -> None:
    """Headless self-check used by packaging smoke tests (all data is synthetic)."""
    import tempfile
    import traceback
    from pathlib import Path

    from ..config import DEFAULT_CONFIG
    from ..engine.core import WordProcessor

    try:
        with tempfile.TemporaryDirectory(prefix="wfp_smoke_") as tmp:
            src = Path(tmp) / "smoke.txt"
            dst = Path(tmp) / "smoke_out.docx"
            src.write_text("测试通知\n\n一、总体要求\n\n正文内容。\n", encoding="utf-8")
            WordProcessor(dict(DEFAULT_CONFIG)).format_document(str(src), str(dst))
            ok = dst.exists() and dst.stat().st_size > 0
            Path(output_path).write_text("OK" if ok else "EMPTY", encoding="utf-8")
    except Exception:  # noqa: BLE001
        Path(output_path).write_text("ERROR\n" + traceback.format_exc(), encoding="utf-8")


def main(argv: Optional[Sequence[str]] = None) -> int:
    _setup_win_app_id()
    app = create_app(argv)
    from .main_window import MainWindow

    window = MainWindow()
    window.show()
    if os.environ.get("WFP_SMOKE_TEST"):
        from PySide6.QtCore import QTimer

        def _run_smoke() -> None:
            out = os.environ.get("WFP_SMOKE_OUTPUT")
            if out:
                _smoke_check(out)
            app.quit()

        QTimer.singleShot(300, _run_smoke)
    return app.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

"""In-app DOCX preview dialog (docx-preview + Qt WebEngine, fully offline)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    ASSETS_DIR,
    apply_window_theme,
    current_theme_id,
    set_titlebar_sync_enabled,
    theme_mode,
    tokens_for,
)
from .tooltip import set_bubble_tooltips_enabled
from .widgets import ElidedLabel

try:  # pragma: no cover - availability depends on how Qt is packaged
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView

    WEBENGINE_IMPORT_ERROR: Optional[str] = None
except Exception as exc:  # noqa: BLE001
    QWebEnginePage = None  # type: ignore[assignment]
    QWebEngineSettings = None  # type: ignore[assignment]
    QWebEngineView = None  # type: ignore[assignment]
    WEBENGINE_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

    class _MissingWebEnginePage:  # type: ignore[no-redef]
        pass

    QWebEnginePage = _MissingWebEnginePage  # type: ignore[assignment]
    QWebEngineSettings = _MissingWebEnginePage  # type: ignore[assignment]
    QWebEngineView = _MissingWebEnginePage  # type: ignore[assignment]

PREVIEW_ASSETS_DIR = ASSETS_DIR / "preview"
PREVIEW_HTML_PATH = PREVIEW_ASSETS_DIR / "preview.html"

_RENDER_TIMEOUT_MS = 60_000


def is_previewable_docx(path: str) -> bool:
    """Only .docx files are rendered in-app (legacy .doc/.wps need conversion first)."""
    return str(path).lower().endswith(".docx") and Path(path).is_file()


def preview_file_url(path: str) -> str:
    return QUrl.fromLocalFile(os.path.abspath(str(path))).toString()


def preview_html_url() -> QUrl:
    return QUrl.fromLocalFile(str(PREVIEW_HTML_PATH))


class _PreviewPage(QWebEnginePage):
    """Block navigation away from the local preview shell; open web links externally."""

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame) -> bool:  # noqa: N802
        if url.isLocalFile():
            try:
                if Path(url.toLocalFile()).resolve() == PREVIEW_HTML_PATH.resolve():
                    return True
            except OSError:
                return False
            return False
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
        return False


class DocxPreviewDialog(QDialog):
    """High-fidelity DOCX preview: filename header, zoom toolbar, WebEngine canvas, footer."""

    def __init__(self, parent: Optional[QWidget], *, path: str):
        super().__init__(parent)
        self.setObjectName("DocxPreviewDialog")
        # 原生标题栏与对话框内容底色的主题 token 保持一致
        self.setProperty("wfpTitlebarBg", "surface")
        self.setWindowTitle("文档预览")
        self._path = str(path)
        self.view: Optional[QWidget] = None
        self._started = False
        self._filters_suspended = False
        self._frame: Optional[QFrame] = None
        self._frame_layout: Optional[QVBoxLayout] = None
        self._placeholder: Optional[QLabel] = None
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(80)
        self._poll_timer.timeout.connect(self._poll_render_state)
        self._elapsed_ms = 0

        self.resize(980, 760)
        self.setMinimumSize(720, 520)
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = ElidedLabel(Path(self._path).name, self)
        title.setObjectName("PreviewTitle")
        title.setToolTip(self._path)
        self.status_label = QLabel("正在加载文档…", self)
        self.status_label.setObjectName("PreviewStatus")
        title_box.addWidget(title)
        title_box.addWidget(self.status_label)
        header.addLayout(title_box, 1)

        self.zoom_out_btn = self._tool_button("−")
        self.zoom_out_btn.setToolTip("缩小")
        self.zoom_out_btn.clicked.connect(lambda: self._zoom_step(-0.1))
        self.zoom_label = QLabel("100%", self)
        self.zoom_label.setObjectName("PreviewZoom")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setFixedWidth(44)
        self.zoom_in_btn = self._tool_button("+")
        self.zoom_in_btn.setToolTip("放大")
        self.zoom_in_btn.clicked.connect(lambda: self._zoom_step(0.1))
        self.fit_btn = self._tool_button("适应宽度")
        self.fit_btn.setToolTip("按当前窗口宽度缩放页面")
        self.fit_btn.clicked.connect(self._fit_width)
        self._set_zoom_enabled(False)
        for widget in (self.zoom_out_btn, self.zoom_label, self.zoom_in_btn, self.fit_btn):
            header.addWidget(widget)
        root.addLayout(header)

        frame = QFrame(self)
        frame.setObjectName("PreviewFrame")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        self._frame = frame
        self._frame_layout = frame_layout
        available = self._webengine_available()
        hint = QLabel(
            "正在加载文档…"
            if available
            else (
                "当前环境不支持内置文档预览（缺少 Qt WebEngine 组件）。\n"
                "可点击下方「用系统程序打开」查看原文件。"
            ),
            frame,
        )
        hint.setObjectName("PreviewFallback")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        hint.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        frame_layout.addWidget(hint)
        self._placeholder = hint
        root.addWidget(frame, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(10)
        hint = QLabel("高保真预览（基于 docx-preview，本地渲染，不调用外部程序）", self)
        hint.setObjectName("PreviewHint")
        footer.addWidget(hint)
        footer.addStretch(1)

        open_btn = QPushButton("用系统程序打开", self)
        open_btn.setObjectName("GhostButton")
        open_btn.setMinimumHeight(28)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.setToolTip("使用系统默认程序打开原文档")
        open_btn.clicked.connect(self._open_externally)
        footer.addWidget(open_btn)

        close_btn = QPushButton("关闭", self)
        close_btn.setMinimumWidth(84)
        close_btn.setMinimumHeight(28)
        close_btn.setAutoDefault(False)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _tool_button(self, text: str) -> QPushButton:
        button = QPushButton(text, self)
        button.setObjectName("GhostButton")
        button.setMinimumHeight(26)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    @staticmethod
    def _webengine_available() -> bool:
        return WEBENGINE_IMPORT_ERROR is None and PREVIEW_HTML_PATH.is_file()

    def _build_web_view(self) -> None:
        assert self._frame is not None and self._frame_layout is not None
        if self._placeholder is not None:
            self._placeholder.hide()
            self._frame_layout.removeWidget(self._placeholder)
            self._placeholder.deleteLater()
            self._placeholder = None
        view = QWebEngineView(self._frame)
        view.setObjectName("PreviewView")
        page = _PreviewPage(view)
        view.setPage(page)
        settings = view.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
        )
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        view.loadFinished.connect(self._on_load_finished)
        self._frame_layout.addWidget(view)
        self.view = view

    # ------------------------------------------------------------------ lifecycle
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 应用级事件过滤器已暂时摘除（与 WebEngine 冲突），标题栏颜色在此显式应用
        apply_window_theme(self, current_theme_id())
        if not self._started:
            self._started = True
            QTimer.singleShot(0, self._start_preview)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._cleanup_web_view()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._cleanup_web_view()
        super().done(result)

    def _suspend_app_filters(self) -> None:
        app = QApplication.instance()
        if app is None or self._filters_suspended:
            return
        # Qt WebEngine 与 Python 层应用事件过滤器不兼容，视图存活期间先摘除
        set_bubble_tooltips_enabled(app, False)
        set_titlebar_sync_enabled(app, False)
        self._filters_suspended = True

    def _resume_app_filters(self) -> None:
        app = QApplication.instance()
        if app is None or not self._filters_suspended:
            return
        set_bubble_tooltips_enabled(app, True)
        set_titlebar_sync_enabled(app, True)
        self._filters_suspended = False

    def _cleanup_web_view(self) -> None:
        self._poll_timer.stop()
        view = self.view
        self.view = None
        if view is not None:
            page = view.page()
            try:
                view.stop()
            except Exception:  # noqa: BLE001
                pass
            view.hide()
            view.close()
            if page is not None:
                page.deleteLater()
            view.deleteLater()
            app = QApplication.instance()
            if app is not None:
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                app.processEvents()
        self._resume_app_filters()

    def _start_preview(self) -> None:
        if not self._webengine_available():
            self._set_status("内置预览不可用", error=True)
            return
        self._suspend_app_filters()
        try:
            self._build_web_view()
        except Exception as exc:  # noqa: BLE001
            self._resume_app_filters()
            if self._placeholder is not None:
                self._placeholder.setText(f"预览组件初始化失败：{exc}")
            self._set_status("预览组件初始化失败", error=True)
            return
        if self.view is None:
            self._set_status("内置预览不可用", error=True)
            return
        self.view.load(preview_html_url())

    def _on_load_finished(self, ok: bool) -> None:
        if self.view is None:
            return
        if not ok:
            self._set_status("预览组件加载失败", error=True)
            return
        tokens = tokens_for(current_theme_id())
        dark = theme_mode(current_theme_id()) == "dark"
        shadow = "rgba(0, 0, 0, 0.45)" if dark else "rgba(15, 23, 42, 0.16)"
        theme_script = (
            "window.wfpPreview.applyTheme({canvasBg: %r, canvasFg: %r, pageShadow: %r});"
            % (tokens["app_bg"], tokens["text_muted"], shadow)
        )
        self._run_js(theme_script)
        self._set_status("正在渲染文档…")
        self._elapsed_ms = 0
        self._run_js(
            "window.wfpPreview.render(%r);" % preview_file_url(self._path)
        )
        self._poll_timer.start()

    # ------------------------------------------------------------------ JS bridge
    def _run_js(self, script: str, callback=None) -> None:
        if self.view is None:
            return
        page = self.view.page()
        if page is None:
            return
        if callback is None:
            page.runJavaScript(script)
        else:
            page.runJavaScript(script, 0, callback)

    def _poll_render_state(self) -> None:
        if self.view is None:
            self._poll_timer.stop()
            return
        self._elapsed_ms += self._poll_timer.interval()
        if self._elapsed_ms > _RENDER_TIMEOUT_MS:
            self._poll_timer.stop()
            self._set_status("渲染超时，文档可能过大，请改用系统程序打开", error=True)
            return
        self._run_js("window.__wfpState || ''", self._on_render_state)

    def _on_render_state(self, state) -> None:
        text = str(state or "")
        if text.startswith("error"):
            self._poll_timer.stop()
            message = text.split(":", 1)[1].strip() if ":" in text else ""
            self._set_status(
                f"预览失败：{message}" if message else "预览失败", error=True
            )
            return
        if text != "done":
            return
        self._poll_timer.stop()
        self._run_js("window.wfpPreview.pageCount()", self._on_pages_ready)

    def _on_pages_ready(self, pages) -> None:
        try:
            count = int(pages or 0)
        except (TypeError, ValueError):
            count = 0
        self._set_status(f"共 {count} 页" if count else "渲染完成")
        self._set_zoom_enabled(True)
        self._run_js("window.wfpPreview.fitWidth()", self._on_zoom_changed)

    def _on_zoom_changed(self, scale) -> None:
        try:
            value = float(scale)
        except (TypeError, ValueError):
            value = 1.0
        self.zoom_label.setText(f"{round(value * 100)}%")

    def _zoom_step(self, delta: float) -> None:
        if self.view is None:
            return
        self._run_js(f"window.wfpPreview.zoomStep({delta})", self._on_zoom_changed)

    def _fit_width(self) -> None:
        if self.view is None:
            return
        self._run_js("window.wfpPreview.fitWidth()", self._on_zoom_changed)

    # ------------------------------------------------------------------ helpers
    def _set_zoom_enabled(self, enabled: bool) -> None:
        for button in (self.zoom_out_btn, self.zoom_in_btn, self.fit_btn):
            button.setEnabled(enabled)

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self.status_label.setText(text)
        if error:
            tokens = tokens_for(current_theme_id())
            self.status_label.setStyleSheet(f"color: {tokens.get('danger', '#DC2626')};")
        else:
            self.status_label.setStyleSheet("")

    def _open_externally(self) -> None:
        if os.path.exists(self._path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._path))

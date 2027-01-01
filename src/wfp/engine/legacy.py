"""Windows WPS/Word COM helpers for legacy .doc/.wps conversion (GUI-free)."""

from __future__ import annotations

import sys
from typing import Callable, Optional

IS_WINDOWS = sys.platform.startswith("win")

win32com = None
pythoncom = None
if IS_WINDOWS:  # pragma: no cover - Windows only
    try:
        import win32com.client as win32com  # type: ignore
    except Exception:  # pragma: no cover
        win32com = None
    try:
        import pythoncom  # type: ignore
    except Exception:  # pragma: no cover
        pythoncom = None


class LegacyConversionUnavailable(RuntimeError):
    """Raised when an old Word/WPS file cannot be converted and must be skipped."""


def com_available() -> bool:
    try:
        return bool(IS_WINDOWS and win32com is not None)
    except Exception:
        return False


def initialize_com_for_thread(log_callback: Optional[Callable[[str], None]] = None) -> bool:
    if not IS_WINDOWS or pythoncom is None:
        return False
    try:
        pythoncom.CoInitialize()
        return True
    except Exception as exc:  # pragma: no cover - Windows only
        if log_callback:
            log_callback(f"后台线程初始化 COM 失败，将跳过旧格式转换能力：{exc}")
        return False


def uninitialize_com_for_thread(
    initialized: bool, log_callback: Optional[Callable[[str], None]] = None
) -> None:
    if not initialized or pythoncom is None:
        return
    try:
        pythoncom.CoUninitialize()
    except Exception as exc:  # pragma: no cover - Windows only
        if log_callback:
            log_callback(f"警告：后台线程释放 COM 失败：{exc}")


class WPSAppManager:
    """Lazily attaches to WPS (KWPS.Application) or Word (Word.Application) via COM.

    Only used on Windows to convert legacy binary .doc/.wps files into .docx.
    Everything else (.docx revisions/numbering, .txt/.md) is handled in pure
    Python and never launches an external application.
    """

    def __init__(self, log_callback: Optional[Callable[[str], None]] = None):
        self.log_callback = log_callback
        self.com_app = None

    def _log(self, message: str) -> None:
        if self.log_callback:
            self.log_callback(message)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.quit()
        return False

    @staticmethod
    def _com_available() -> bool:
        return com_available()

    @staticmethod
    def _com_unavailable_message(file_ext: Optional[str] = None) -> str:
        if file_ext in (".doc", ".wps"):
            return (
                f"当前环境无法调用 WPS/Word 转换 {file_ext} 文件（仅在 Windows 且已安装 WPS 或 Word 时支持）。"
                "请先将文件另存为 .docx 后再处理。"
            )
        return "当前环境无法调用 WPS/Word 自动化。"

    def get_app(self):
        if not self._com_available():
            raise RuntimeError(self._com_unavailable_message())
        if self.com_app is None:
            self._log("首次需要，正在启动WPS/Word应用（独立进程）...")
            try:
                self.com_app = win32com.client.DispatchEx("KWPS.Application")
                self._log("  > 已成功连接到WPS。")
            except Exception:
                try:
                    self.com_app = win32com.client.DispatchEx("Word.Application")
                    self._log("  > 已成功连接到Word。")
                except Exception as exc:
                    raise RuntimeError(f"未能启动WPS或Word，请确保已安装。错误: {exc}") from exc
            try:
                self.com_app.Visible = False
            except Exception:
                pass
            try:
                self.com_app.DisplayAlerts = False
            except Exception:
                pass
        return self.com_app

    def quit(self) -> None:
        if self.com_app:
            self._log("所有任务完成，正在关闭WPS/Word应用...")
            try:
                try:
                    self.com_app.Quit()
                except Exception as exc:
                    self._log(f"  > 警告：关闭应用时发生异常: {exc}")
            finally:
                self.com_app = None
                self._log("  > 应用已关闭。")

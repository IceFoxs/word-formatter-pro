"""Legacy .doc/.wps conversion and Windows COM helpers (GUI-free)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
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
    """Raised when an old Word/WPS file is intentionally skipped."""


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
            log_callback(f"后台线程初始化 COM 失败，将跳过 COM 自动化能力：{exc}")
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
    """Lazily attaches to WPS (KWPS.Application) or Word (Word.Application) via COM."""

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
                f"当前环境无法使用 WPS/Word COM 直接转换 {file_ext} 文件。"
                "程序会改用 LibreOffice soffice 转换；如 soffice 不可用，请安装 LibreOffice，"
                "或先将文件另存为 .docx 后再处理。"
            )
        return (
            "当前环境无法使用 WPS/Word COM 自动化，已跳过接受修订和自动编号转文本。"
            "在 macOS/Kylin/Linux 等非 Windows 系统上这是预期行为。"
        )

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


class SofficeConverter:
    """LibreOffice (soffice) headless wrapper for .doc/.wps -> .docx."""

    def __init__(self, soffice_path: Optional[str] = None, timeout: int = 120):
        self.soffice_path = soffice_path or self._find_soffice()
        self.timeout = int(timeout or 120)

    @property
    def available(self) -> bool:
        return bool(self.soffice_path)

    @staticmethod
    def _find_soffice() -> Optional[str]:
        for executable in ("soffice", "soffice.com", "libreoffice"):
            found = shutil.which(executable)
            if found:
                return found
        common_paths = []
        if sys.platform == "darwin":
            common_paths.extend(
                [
                    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
                    "/opt/homebrew/bin/soffice",
                    "/usr/local/bin/soffice",
                ]
            )
        elif os.name == "nt":
            for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
                if base:
                    common_paths.extend(
                        [
                            os.path.join(base, "LibreOffice", "program", "soffice.com"),
                            os.path.join(base, "LibreOffice", "program", "soffice.exe"),
                        ]
                    )
        else:
            common_paths.extend(
                [
                    "/usr/bin/soffice",
                    "/usr/local/bin/soffice",
                    "/usr/bin/libreoffice",
                    "/usr/local/bin/libreoffice",
                    "/snap/bin/libreoffice",
                    "/opt/libreoffice/program/soffice",
                    "/opt/libreoffice*/program/soffice",
                ]
            )
        for path in common_paths:
            if "*" in path:
                for candidate in sorted(Path("/").glob(path.lstrip("/"))):
                    if candidate.is_file():
                        return str(candidate)
            elif path and os.path.isfile(path):
                return path
        return None

    def convert_to_docx(
        self, input_path: str | Path, log: Optional[Callable[[str], None]] = None
    ):
        input_path = Path(input_path).expanduser().resolve()
        if not self.available:
            raise RuntimeError(
                f"LibreOffice (soffice) 不可用，无法转换 {input_path}。"
                "请安装 LibreOffice，或先将文档另存为 .docx 后再处理。"
            )
        work_dir = Path(tempfile.mkdtemp(prefix="wfp_soffice_"))
        out_dir = work_dir / "out"
        profile_dir = work_dir / "profile"
        out_dir.mkdir(parents=True, exist_ok=True)
        profile_dir.mkdir(parents=True, exist_ok=True)
        profile_uri = profile_dir.resolve().as_posix()
        if os.name == "nt":
            profile_uri = "/" + profile_uri
        cmd = [
            self.soffice_path,
            "--headless",
            "--norestore",
            f"-env:UserInstallation=file://{profile_uri}",
            "--convert-to",
            "docx",
            "--outdir",
            str(out_dir),
            str(input_path),
        ]
        if log:
            log(f"  > 正在使用 LibreOffice 转换为 .docx: {input_path.name}")
        creationflags = 0
        if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags = subprocess.CREATE_NO_WINDOW
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=self.timeout,
                creationflags=creationflags,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise RuntimeError(f"LibreOffice 转换超时 ({self.timeout}s): {input_path}") from exc
        except FileNotFoundError as exc:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise RuntimeError(f"找不到 soffice 可执行文件: {self.soffice_path}") from exc
        except Exception:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            shutil.rmtree(work_dir, ignore_errors=True)
            raise RuntimeError(
                f"LibreOffice 无法将 {input_path} 转为 .docx。请先手动转为 .docx 后再处理。详细错误: {detail}"
            )
        generated_files = sorted(out_dir.glob("*.docx"))
        if not generated_files:
            detail = (proc.stderr or proc.stdout or "").strip()
            shutil.rmtree(work_dir, ignore_errors=True)
            raise RuntimeError(
                f"LibreOffice 未生成 {input_path} 对应的 .docx。请先手动转为 .docx 后再处理。详细信息: {detail}"
            )
        if log:
            log(f"  > LibreOffice 转换完成: {generated_files[0].name}")
        return generated_files[0], work_dir

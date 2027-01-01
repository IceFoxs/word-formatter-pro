"""Background worker running the formatting engine off the UI thread."""

from __future__ import annotations

import logging
import os
import tempfile
import threading
from typing import Callable, List, Optional

from PySide6.QtCore import QObject, Signal

from ..engine.core import LegacyConversionUnavailable, WordProcessor
from ..i18n import tr
from ..platform.paths import formatted_output_stem, unique_output_path
from ..engine.legacy import (
    WPSAppManager,
    initialize_com_for_thread,
    uninitialize_com_for_thread,
)

logger = logging.getLogger(__name__)


class FormatWorker(QObject):
    """Runs batch files or direct text formatting and reports via Qt signals."""

    log = Signal(str)
    progress = Signal(float, str)
    summary = Signal(dict)
    text_done = Signal(str)
    error = Signal(str)
    finished = Signal()
    # 逐文件状态：{"index": int, "status": "running|success|skipped|failed", "output": str, "message": str}
    file_state = Signal(dict)

    def __init__(
        self,
        config: dict,
        mode: str,
        *,
        files: Optional[List[str]] = None,
        output_dir: Optional[str] = None,
        text_content: Optional[str] = None,
        output_path: Optional[str] = None,
        font_resolver: Optional[Callable[[str], Optional[str]]] = None,
        single_mode: bool = False,
    ):
        super().__init__()
        self.config = config
        self.mode = mode
        self.files = files or []
        self.output_dir = output_dir
        self.text_content = text_content or ""
        self.output_path = output_path
        self.font_resolver = font_resolver
        self.single_mode = single_mode
        self._thread: Optional[threading.Thread] = None
        self._file_log_buffer: Optional[list] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="wfp-format-worker", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ worker body
    def _log(self, message: str) -> None:
        if self._file_log_buffer is not None:
            self._file_log_buffer.append(str(message))
        self.log.emit(message)

    def _run(self) -> None:
        com_initialized = initialize_com_for_thread(self._log)
        try:
            try:
                with WPSAppManager(self._log) as com_mgr:
                    processor = WordProcessor(
                        self.config,
                        self._log,
                        com_manager=com_mgr,
                        font_resolver=self.font_resolver,
                    )
                    if self.mode == "files":
                        self._process_files(processor)
                    else:
                        self._process_text(processor)
            except Exception as exc:  # noqa: BLE001
                logger.exception("处理过程中发生严重错误")
                self.log.emit(tr("\n处理过程中发生严重错误：\n{}").format(exc))
                self.progress.emit(100.0, tr("处理失败"))
                self.error.emit(str(exc))
        finally:
            uninitialize_com_for_thread(com_initialized, self._log)
            self.finished.emit()

    def _process_files(self, processor: WordProcessor) -> None:
        success_count = fail_count = skipped_count = 0
        total = len(self.files)
        for i, input_path in enumerate(self.files, start=1):
            base_name = os.path.basename(input_path)
            index = i - 1
            self.progress.emit((i - 1) / total * 100, tr("处理中 {}/{}: {}").format(i, total, base_name))
            self._file_log_buffer = []
            self.file_state.emit({"index": index, "status": "running", "input": input_path})
            try:
                try:
                    self._log(tr("\n--- 开始处理文件 {}/{}: {} ---").format(i, total, base_name))
                    output_name = formatted_output_stem(os.path.splitext(base_name)[0])
                    output_path = unique_output_path(self.output_dir, output_name)
                    processor.format_document(input_path, str(output_path))
                    self._log(tr("✓ 文件处理成功，已保存至: {}").format(output_path))
                    success_count += 1
                    self.file_state.emit(
                        {
                            "index": index,
                            "status": "success",
                            "input": input_path,
                            "output": str(output_path),
                            "details": "\n".join(self._file_log_buffer or []),
                        }
                    )
                except LegacyConversionUnavailable as exc:
                    self._log(tr("\n已跳过旧格式文件 {}：\n{}").format(base_name, exc))
                    skipped_count += 1
                    self.file_state.emit(
                        {
                            "index": index,
                            "status": "skipped",
                            "input": input_path,
                            "message": tr("旧格式文件，当前环境无法转换（仅 Windows 支持 WPS/Word 转换）"),
                            "details": "\n".join(self._file_log_buffer or []),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.exception("处理文件失败: %s", input_path)
                    self._log(tr("\n✗ 处理文件 {} 时发生严重错误：\n{}").format(base_name, exc))
                    fail_count += 1
                    self.file_state.emit(
                        {
                            "index": index,
                            "status": "failed",
                            "input": input_path,
                            "message": str(exc).splitlines()[0][:120] if str(exc) else tr("处理失败"),
                            "details": "\n".join(self._file_log_buffer or []),
                        }
                    )
            finally:
                self._file_log_buffer = None
                processor._cleanup_temp_files()

        if self.single_mode:
            summary_message = tr(
                "单独处理完成：{}\n\n成功: {}个\n跳过: {}个\n失败: {}个"
            ).format(
                os.path.basename(self.files[0]) if self.files else "",
                success_count,
                skipped_count,
                fail_count,
            )
        else:
            summary_message = tr(
                "批量处理完成！\n\n成功: {}个\n跳过: {}个\n失败: {}个"
            ).format(success_count, skipped_count, fail_count)
        if fail_count > 0:
            summary_message += tr("\n\n失败详情请查看日志窗口。")
        self.progress.emit(
            100,
            tr("完成（成功 {} / 跳过 {} / 失败 {}）").format(success_count, skipped_count, fail_count),
        )
        self._log(f"\n{summary_message}")
        self.summary.emit(
            {
                "success": success_count,
                "skipped": skipped_count,
                "failed": fail_count,
                "message": summary_message,
            }
        )

    def _process_text(self, processor: WordProcessor) -> None:
        self.progress.emit(20, tr("处理文本..."))
        temp_file_path = None
        try:
            fd, temp_file_path = tempfile.mkstemp(suffix=".txt", text=True)
            with os.fdopen(fd, "w", encoding="utf-8") as tmp:
                tmp.write(self.text_content)
            self._log(tr("\n--- 开始处理输入的文本 ---"))
            processor.format_document(temp_file_path, self.output_path)
            self.progress.emit(100, tr("完成"))
            self._log(tr("\n排版全部完成！"))
            self.text_done.emit(self.output_path)
        finally:
            processor._cleanup_temp_files()
            if temp_file_path and os.path.exists(temp_file_path):
                try:
                    os.remove(temp_file_path)
                    self._log(tr("  > 输入文本的临时文件已删除"))
                except OSError:
                    pass

"""应用级（软件）运行日志，与「智能排版」模块的排版日志分开。

主界面的「操作日志」只记录智能排版流程本身（文件、字体检查、输出路径、处理步骤等）；
软件级事件（主题切换、检查更新、设置变更、重置布局等）写入 :data:`app_log`，
在「设置 → 软件日志」中查看。两者互不混流，避免主题切换等操作刷屏操作日志。
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Callable, Deque, List, Optional


class AppLog:
    """In-memory ring buffer of software-level events with change listeners."""

    def __init__(self, max_entries: int = 500):
        self._entries: Deque[str] = deque(maxlen=max(1, int(max_entries)))
        self._listeners: List[Callable[[], None]] = []
        self._lock = threading.RLock()

    def add(self, message: object) -> None:
        text = str(message)
        lines = text.splitlines() or [""]
        with self._lock:
            for line in lines:
                self._entries.append(line)
        self._notify()

    def entries(self) -> List[str]:
        with self._lock:
            return list(self._entries)

    def text(self) -> str:
        with self._lock:
            return "\n".join(self._entries)

    def clear(self) -> None:
        with self._lock:
            if not self._entries:
                return
            self._entries.clear()
        self._notify()

    def subscribe(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[], None]) -> None:
        with self._lock:
            try:
                self._listeners.remove(callback)
            except ValueError:
                pass

    def _notify(self) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for callback in listeners:
            try:
                callback()
            except RuntimeError:
                # Listener's Qt widget was already deleted.
                self.unsubscribe(callback)


#: Process-wide software log shared by the main window, settings and updater.
app_log = AppLog()

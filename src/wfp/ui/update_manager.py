"""Background update controller shared by the main window and settings dialog.

All network and installer work runs on daemon worker threads; results come back
to the Qt main thread through queued signals, so checking/downloading/installing
never blocks the UI event loop.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from ..i18n import current_language, normalize_language, tr
from ..platform import config_store, updater
from ..version import __version__

RELEASES_PAGE_SIZE = 20
STARTUP_CHECK_DELAY_MS = 5000
HOURLY_CHECK_INTERVAL_MS = 60 * 60 * 1000


class UpdateManager(QObject):
    """State holder + async operations for 更新管理."""

    state_changed = Signal()
    releases_changed = Signal()
    install_finished = Signal(object)

    _check_done = Signal(object)
    _download_progress = Signal(object)
    _download_done = Signal(object)
    _download_failed = Signal(str)
    _install_done = Signal(object)
    _releases_done = Signal(object)
    _releases_failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None, log_callback=None):
        super().__init__(parent)
        self._log = log_callback or (lambda message: None)

        self.result: Optional[updater.UpdateCheckResult] = None
        self.checking = False
        self.downloading = False
        self.installing = False
        self.last_error = ""
        self.download_received = 0
        self.download_total = 0
        self.downloaded_path: Optional[Path] = None
        self.downloaded_version = ""
        self.install_result: Optional[updater.UpdateInstallResult] = None
        self._auto_install_after_download = False
        self._notified_version = ""
        self._message_language = current_language()

        self.auto_check = config_store.load_auto_check_updates()
        self.auto_download = config_store.load_auto_download_updates()

        self.releases: List[updater.ReleaseInfo] = []
        self.releases_loading = False
        self.releases_error = ""
        self.releases_page = 0
        self.releases_has_more = True

        self._hourly_timer = QTimer(self)
        self._hourly_timer.setInterval(HOURLY_CHECK_INTERVAL_MS)
        self._hourly_timer.timeout.connect(self._on_timer_check)
        self._startup_timer = QTimer(self)
        self._startup_timer.setSingleShot(True)
        self._startup_timer.setInterval(STARTUP_CHECK_DELAY_MS)
        self._startup_timer.timeout.connect(self._on_timer_check)

        self._check_done.connect(self._on_check_done)
        self._download_progress.connect(self._on_download_progress)
        self._download_done.connect(self._on_download_done)
        self._download_failed.connect(self._on_download_failed)
        self._install_done.connect(self._on_install_done)
        self._releases_done.connect(self._on_releases_done)
        self._releases_failed.connect(self._on_releases_failed)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _safe_emit(signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    @property
    def has_update(self) -> bool:
        return bool(self.result and self.result.has_update)

    def retranslate_messages(self, previous: object, language: object) -> None:
        """界面语言切换后，把已缓存的提示消息同步为新语言文本。"""
        from dataclasses import replace

        from .retranslate import retranslate_text

        prev = normalize_language(previous)
        target = normalize_language(language)
        if prev == target:
            return
        if normalize_language(self._message_language) != prev:
            return

        def _translate(text: str) -> str:
            return retranslate_text(text, prev, target) if text else text

        self.last_error = _translate(self.last_error)
        self.releases_error = _translate(self.releases_error)
        if self.result is not None and self.result.message:
            self.result = replace(self.result, message=_translate(self.result.message))
        if self.install_result is not None and self.install_result.message:
            self.install_result = replace(
                self.install_result, message=_translate(self.install_result.message)
            )
        self._message_language = target

    def is_busy(self) -> bool:
        return self.checking or self.downloading or self.installing

    def is_downloaded(self) -> bool:
        return bool(
            self.downloaded_path
            and self.downloaded_path.is_file()
            and self.result
            and self.result.has_update
            and self.downloaded_version == self.result.latest_version
        )

    # ------------------------------------------------------------------ auto check
    def start_auto_check(self) -> None:
        """Called once at app startup: check 5s after launch and every hour."""
        if not self.auto_check:
            return
        if not self._startup_timer.isActive():
            self._startup_timer.start()
        if not self._hourly_timer.isActive():
            self._hourly_timer.start()

    def _on_timer_check(self) -> None:
        if not self.auto_check:
            return
        self.check(silent=True)

    def set_auto_check_enabled(self, enabled: bool) -> None:
        self.auto_check = bool(enabled)
        config_store.save_auto_check_updates(self.auto_check)
        if self.auto_check:
            if not self._hourly_timer.isActive():
                self._hourly_timer.start()
            if self.result is None and not self._startup_timer.isActive():
                self._startup_timer.start()
        else:
            self._hourly_timer.stop()
            self._startup_timer.stop()

    def set_auto_download_enabled(self, enabled: bool) -> None:
        self.auto_download = bool(enabled)
        config_store.save_auto_download_updates(self.auto_download)
        if (
            self.auto_download
            and self.has_update
            and self.result is not None
            and self.result.asset is not None
            and not self.is_downloaded()
            and not self.is_busy()
        ):
            self.start_download()

    # ------------------------------------------------------------------ checking
    def check(self, silent: bool = False) -> None:
        if self.is_busy():
            return
        self.checking = True
        self.last_error = ""
        self.state_changed.emit()

        def worker() -> None:
            try:
                result = updater.check_for_update()
            except Exception as exc:  # noqa: BLE001 - surface as error state
                result = updater.UpdateCheckResult(
                    status="error",
                    current_version=__version__,
                    message=tr("检查更新失败：{}").format(exc),
                )
            self._safe_emit(self._check_done, result)

        threading.Thread(target=worker, name="wfp-update-check", daemon=True).start()

    def _on_check_done(self, result: updater.UpdateCheckResult) -> None:
        self.checking = False
        self.result = result
        if result.status == "error":
            self.last_error = result.message
        else:
            self.last_error = ""
        if result.has_update:
            if self._notified_version != result.latest_version:
                self._notified_version = result.latest_version
                self._log(tr("检测到新版本 v{}（当前 v{}）。").format(result.latest_version, result.current_version))
            if (
                self.auto_download
                and result.asset is not None
                and not self.is_downloaded()
            ):
                self.start_download()
                return
        self.state_changed.emit()

    # ------------------------------------------------------------------ downloading
    def start_download(self, auto_install: bool = False) -> None:
        result = self.result
        if not result or not result.has_update or result.asset is None:
            return
        if self.is_busy():
            return
        if self.is_downloaded():
            if auto_install:
                self.install_downloaded()
            return
        asset = result.asset
        version = result.latest_version
        self.downloading = True
        self.last_error = ""
        self.install_result = None
        self.download_received = 0
        self.download_total = asset.size or 0
        self._auto_install_after_download = bool(auto_install)
        self.state_changed.emit()

        last_percent = {"value": -1}

        def progress(received: int, total: int) -> None:
            percent = int(received * 100 / total) if total > 0 else -1
            if percent != last_percent["value"]:
                last_percent["value"] = percent
                self._safe_emit(self._download_progress, (int(received), int(total)))

        def worker() -> None:
            try:
                path = updater.download_update(asset, progress=progress)
            except Exception as exc:  # noqa: BLE001
                self._safe_emit(self._download_failed, str(exc))
                return
            self._safe_emit(self._download_done, (str(path), version))

        threading.Thread(target=worker, name="wfp-update-download", daemon=True).start()

    def _on_download_progress(self, payload) -> None:
        received, total = payload
        self.download_received = received
        self.download_total = total
        self.state_changed.emit()

    def _on_download_done(self, payload) -> None:
        path, version = payload
        self.downloading = False
        self.downloaded_path = Path(path)
        self.downloaded_version = version
        self.download_received = self.downloaded_path.stat().st_size if self.downloaded_path.exists() else self.download_received
        self.download_total = self.download_total or self.download_received
        self._log(tr("新版本 v{} 已下载，可在“设置 → 更新管理”中安装。").format(version))
        self.state_changed.emit()
        if self._auto_install_after_download:
            self._auto_install_after_download = False
            self.install_downloaded()

    def _on_download_failed(self, message: str) -> None:
        self.downloading = False
        self._auto_install_after_download = False
        self.last_error = message or tr("下载失败，请重试。")
        self.state_changed.emit()

    # ------------------------------------------------------------------ installing
    def install_downloaded(self) -> None:
        if self.is_busy():
            return
        if not self.is_downloaded() or self.downloaded_path is None:
            self.last_error = tr("更新包尚未下载完成。")
            self.state_changed.emit()
            return
        installer_path = self.downloaded_path
        self.installing = True
        self.last_error = ""
        self.install_result = None
        self.state_changed.emit()

        def worker() -> None:
            try:
                result = updater.install_update(installer_path)
            except Exception as exc:  # noqa: BLE001
                result = updater.UpdateInstallResult(False, tr("安装失败：{}").format(exc))
            self._safe_emit(self._install_done, result)

        threading.Thread(target=worker, name="wfp-update-install", daemon=True).start()

    def _on_install_done(self, result: updater.UpdateInstallResult) -> None:
        self.installing = False
        self.install_result = result
        if result.success:
            self.last_error = ""
            self._log(result.message)
        else:
            self.last_error = result.message
        self.state_changed.emit()
        self.install_finished.emit(result)

    # ------------------------------------------------------------------ changelog
    def load_releases(self, reset: bool = True) -> None:
        if self.releases_loading:
            return
        if not reset and not self.releases_has_more:
            return
        page = 1 if reset else self.releases_page + 1
        self.releases_loading = True
        self.releases_error = ""
        if reset:
            self.releases = []
            self.releases_page = 0
            self.releases_has_more = True
        self.releases_changed.emit()

        def worker() -> None:
            try:
                items = updater.fetch_releases(page=page, per_page=RELEASES_PAGE_SIZE)
            except Exception:  # noqa: BLE001
                self._safe_emit(self._releases_failed, tr("无法获取更新日志，请检查网络后重试。"))
                return
            self._safe_emit(self._releases_done, (page, tuple(items)))

        threading.Thread(target=worker, name="wfp-update-releases", daemon=True).start()

    def _on_releases_done(self, payload) -> None:
        page, items = payload
        self.releases_loading = False
        entries = list(items)
        if page <= 1:
            self.releases = entries
        else:
            self.releases.extend(entries)
        self.releases_page = page
        self.releases_has_more = len(entries) >= RELEASES_PAGE_SIZE
        self.releases_changed.emit()

    def _on_releases_failed(self, message: str) -> None:
        self.releases_loading = False
        self.releases_error = message
        self.releases_changed.emit()

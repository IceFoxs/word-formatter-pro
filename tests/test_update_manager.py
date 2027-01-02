"""Async update manager tests (all network/install operations mocked)."""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from wfp.platform import config_store, updater
from wfp.ui.app import create_app
from wfp.ui.update_manager import (
    HOURLY_CHECK_INTERVAL_MS,
    STARTUP_CHECK_DELAY_MS,
    UpdateManager,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = create_app([])
    return app


@pytest.fixture
def manager(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(config_store, "ui_prefs_path", lambda: tmp_path / "ui.json")
    monkeypatch.setattr(config_store, "app_home_dir", lambda: tmp_path)
    logs = []
    instance = UpdateManager(log_callback=logs.append)
    instance._logs = logs
    yield instance
    instance._hourly_timer.stop()
    instance._startup_timer.stop()
    instance.deleteLater()
    qapp.processEvents()


def _wait_for(qapp, predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def _update_result(asset=True):
    assets = ()
    chosen = None
    if asset:
        chosen = updater.ReleaseAsset(
            "WordFormatterPro-Setup-9.9.9-win64.exe",
            "https://example.test/setup.exe",
            2048,
        )
        assets = (chosen,)
    return updater.UpdateCheckResult(
        status="update_available",
        current_version="9.0.0",
        latest_version="9.9.9",
        release_url="https://example.test/releases/v9.9.9",
        release_notes="说明",
        message="发现新版本 v9.9.9（当前 v9.0.0）。",
        assets=assets,
        asset=chosen,
    )


class TestAutoCheckTimers:
    def test_start_auto_check_schedules_startup_and_hourly(self, manager):
        assert manager.auto_check is True
        assert manager.auto_download is False
        manager.start_auto_check()
        assert manager._startup_timer.isActive()
        assert manager._startup_timer.isSingleShot()
        assert manager._startup_timer.interval() == STARTUP_CHECK_DELAY_MS == 5000
        assert manager._hourly_timer.isActive()
        assert manager._hourly_timer.interval() == HOURLY_CHECK_INTERVAL_MS

    def test_toggle_auto_check_persists_and_stops_timers(self, manager, qapp):
        manager.start_auto_check()
        manager.set_auto_check_enabled(False)
        assert manager.auto_check is False
        assert config_store.load_auto_check_updates() is False
        assert not manager._startup_timer.isActive()
        assert not manager._hourly_timer.isActive()

        manager.set_auto_check_enabled(True)
        assert manager.auto_check is True
        assert config_store.load_auto_check_updates() is True
        assert manager._hourly_timer.isActive()
        assert manager._startup_timer.isActive()

    def test_toggle_auto_download_persists(self, manager):
        manager.set_auto_download_enabled(True)
        assert manager.auto_download is True
        assert config_store.load_auto_download_updates() is True
        manager.set_auto_download_enabled(False)
        assert config_store.load_auto_download_updates() is False

    def test_disabled_auto_check_does_not_start(self, manager):
        manager.auto_check = False
        manager.start_auto_check()
        assert not manager._startup_timer.isActive()
        assert not manager._hourly_timer.isActive()


class TestAsyncCheckDownloadInstall:
    def test_check_auto_downloads_in_background(self, manager, qapp, monkeypatch, tmp_path):
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: _update_result())
        downloaded = tmp_path / "setup.exe"
        progress_seen = []

        def fake_download(asset, progress=None, **kwargs):
            if progress:
                progress(512, 2048)
                progress(2048, 2048)
            downloaded.write_bytes(b"x" * 2048)
            return downloaded

        monkeypatch.setattr(updater, "download_update", fake_download)
        manager.set_auto_download_enabled(True)
        manager.state_changed.connect(lambda: progress_seen.append(manager.download_received))
        manager.check()
        assert manager.checking is True
        assert _wait_for(qapp, lambda: not manager.checking and manager.downloaded_version == "9.9.9")
        assert _wait_for(qapp, lambda: not manager.downloading)
        assert manager.downloaded_path == downloaded
        assert manager.is_downloaded() is True
        assert manager.install_result is None
        assert 512 in progress_seen and 2048 in progress_seen
        assert any("检测到新版本 v9.9.9" in line for line in manager._logs)
        assert any("已下载" in line for line in manager._logs)

    def test_confirm_download_auto_installs(self, manager, qapp, monkeypatch, tmp_path):
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: _update_result())
        downloaded = tmp_path / "setup.exe"
        install_calls = []
        finished = []

        def fake_download(asset, progress=None, **kwargs):
            if progress:
                progress(2048, 2048)
            downloaded.write_bytes(b"x" * 2048)
            return downloaded

        def fake_install(path, **kwargs):
            install_calls.append(path)
            return updater.UpdateInstallResult(True, "更新已完成，软件正在重新启动…")

        monkeypatch.setattr(updater, "download_update", fake_download)
        monkeypatch.setattr(updater, "install_update", fake_install)
        manager.install_finished.connect(finished.append)

        manager.check()
        assert _wait_for(qapp, lambda: manager.has_update and not manager.checking)
        assert manager.downloaded_path is None
        manager.start_download(auto_install=True)
        assert _wait_for(qapp, lambda: manager.install_result is not None and not manager.installing)
        assert install_calls == [downloaded]
        assert manager.install_result.success is True
        assert len(finished) == 1 and finished[0].success is True
        assert any("更新已完成" in line for line in manager._logs)

    def test_install_failure_recorded(self, manager, qapp, monkeypatch, tmp_path):
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: _update_result())
        downloaded = tmp_path / "setup.exe"
        monkeypatch.setattr(
            updater,
            "download_update",
            lambda asset, progress=None, **k: (downloaded.write_bytes(b"x"), downloaded)[1],
        )
        monkeypatch.setattr(
            updater,
            "install_update",
            lambda path, **k: updater.UpdateInstallResult(False, "安装失败：权限不足"),
        )
        manager.check()
        assert _wait_for(qapp, lambda: manager.has_update and not manager.checking)
        manager.start_download(auto_install=True)
        assert _wait_for(qapp, lambda: manager.install_result is not None and not manager.installing)
        assert manager.install_result.success is False
        assert manager.last_error == "安装失败：权限不足"

    def test_download_failure_recorded(self, manager, qapp, monkeypatch):
        monkeypatch.setattr(updater, "check_for_update", lambda *a, **k: _update_result())

        def fail_download(*args, **kwargs):
            raise updater.UpdateDownloadError("下载失败，请检查网络后重试。")

        monkeypatch.setattr(updater, "download_update", fail_download)
        manager.check()
        assert _wait_for(qapp, lambda: manager.has_update and not manager.checking)
        manager.start_download()
        assert _wait_for(qapp, lambda: not manager.downloading and manager.last_error)
        assert manager.last_error == "下载失败，请检查网络后重试。"
        assert manager.install_result is None

    def test_check_error_result(self, manager, qapp, monkeypatch):
        def fail_check(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(updater, "check_for_update", fail_check)
        manager.check()
        assert _wait_for(qapp, lambda: not manager.checking and manager.result is not None)
        assert manager.result.status == "error"
        assert "检查更新失败" in manager.last_error


class TestReleasesPagination:
    def _release(self, version):
        return updater.ReleaseInfo(
            tag=f"v{version}",
            version=version,
            name=f"v{version}",
            url=f"https://example.test/releases/v{version}",
            notes="说明",
            published_at="2026-12-30T00:00:00Z",
        )

    def test_load_more_appends_and_tracks_has_more(self, manager, qapp, monkeypatch):
        from wfp.ui import update_manager as update_manager_module

        monkeypatch.setattr(update_manager_module, "RELEASES_PAGE_SIZE", 8)
        pages = []

        def fake_fetch(page=1, per_page=8, timeout=6.0):
            pages.append(page)
            if page == 1:
                return tuple(self._release(f"9.{i}.0") for i in range(8))
            return (self._release("1.0.0"),)

        monkeypatch.setattr(updater, "fetch_releases", fake_fetch)
        changed = []
        manager.releases_changed.connect(lambda: changed.append(1))
        manager.load_releases(reset=True)
        assert manager.releases_loading is True
        assert _wait_for(qapp, lambda: not manager.releases_loading)
        assert len(manager.releases) == 8
        assert manager.releases_has_more is True
        assert manager.releases_page == 1

        manager.load_releases(reset=False)
        assert _wait_for(qapp, lambda: not manager.releases_loading and len(manager.releases) == 9)
        assert pages == [1, 2]
        assert manager.releases[-1].version == "1.0.0"
        assert manager.releases_has_more is False
        assert len(changed) >= 4

        manager.load_releases(reset=False)
        qapp.processEvents()
        assert pages == [1, 2]  # no more pages

    def test_releases_error_sets_message(self, manager, qapp, monkeypatch):
        def fail_fetch(*args, **kwargs):
            raise OSError("offline")

        monkeypatch.setattr(updater, "fetch_releases", fail_fetch)
        manager.load_releases(reset=True)
        assert _wait_for(qapp, lambda: not manager.releases_loading and manager.releases_error)
        assert "无法获取更新日志" in manager.releases_error
        assert manager.releases == []

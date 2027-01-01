"""Version check tests (no real network: HTTP layer is monkeypatched)."""

from __future__ import annotations

import json
import os
from urllib import error

import pytest

from wfp.platform import updater


class TestVersionComparison:
    @pytest.mark.parametrize(
        ("latest", "current", "expected"),
        [
            ("1.2.0", "1.1.9", True),
            ("v1.0.1", "1.0.0", True),
            ("1.10.0", "1.9.0", True),
            ("1.0.0", "1.0.0", False),
            ("1.0.0", "1.0.1", False),
            ("1.1.0", "1.1.0-rc.1", True),
            ("1.1.0-rc.2", "1.1.0-rc.1", True),
            ("1.1.0-rc.10", "1.1.0-rc.2", True),
            ("1.1.0-rc.1", "1.1.0", False),
            ("not-a-version", "1.0.0", False),
            ("1.0.0", "not-a-version", False),
        ],
    )
    def test_is_newer_version(self, latest, current, expected):
        assert updater.is_newer_version(latest, current) is expected

    def test_parse_version_normalizes_v_prefix_and_prerelease(self):
        assert updater.parse_version("v1.2.3") == ((1, 2, 3), 1, ())
        key = updater.parse_version("1.2.3-rc.2")
        assert key is not None and key[0] == (1, 2, 3) and key[1] == 0
        assert updater.parse_version("") is None
        assert updater.parse_version(None) is None


class TestCheckForUpdate:
    def test_update_available(self, monkeypatch):
        payload = {
            "tag_name": "v9.9.9",
            "name": "v9.9.9",
            "html_url": "https://example.test/releases/v9.9.9",
            "body": "修复若干问题\n优化启动速度",
            "published_at": "2026-01-01T00:00:00Z",
            "draft": False,
        }
        monkeypatch.setattr(updater, "fetch_latest_release", lambda timeout=6.0: payload)
        result = updater.check_for_update("1.0.0")
        assert result.status == "update_available"
        assert result.has_update is True
        assert result.latest_version == "9.9.9"
        assert result.release_url == "https://example.test/releases/v9.9.9"
        assert result.published_at == "2026-01-01T00:00:00Z"
        assert "9.9.9" in result.message

    def test_up_to_date_when_same_or_older(self, monkeypatch):
        payload = {
            "tag_name": "v1.0.0",
            "html_url": "https://example.test/releases/v1.0.0",
            "body": "",
            "draft": False,
        }
        monkeypatch.setattr(updater, "fetch_latest_release", lambda timeout=6.0: payload)
        result = updater.check_for_update("1.0.0")
        assert result.status == "up_to_date"
        assert result.has_update is False
        assert "最新版本" in result.message

        payload["tag_name"] = "v0.9.0"
        result = updater.check_for_update("1.0.0")
        assert result.status == "up_to_date"
        assert result.latest_version == "0.9.0"

    def test_missing_release_returns_up_to_date(self, monkeypatch):
        def raise_404(timeout=6.0):
            raise error.HTTPError(
                updater.API_LATEST_RELEASE_URL, 404, "Not Found", {}, None
            )

        monkeypatch.setattr(updater, "fetch_latest_release", raise_404)
        result = updater.check_for_update("1.0.0")
        assert result.status == "up_to_date"
        assert "尚未发现" in result.message

    def test_http_and_network_errors_are_reported(self, monkeypatch):
        def raise_500(timeout=6.0):
            raise error.HTTPError(
                updater.API_LATEST_RELEASE_URL, 500, "Server Error", {}, None
            )

        monkeypatch.setattr(updater, "fetch_latest_release", raise_500)
        result = updater.check_for_update("1.0.0")
        assert result.status == "error"
        assert "HTTP 500" in result.message

        def raise_network(timeout=6.0):
            raise error.URLError("offline")

        monkeypatch.setattr(updater, "fetch_latest_release", raise_network)
        result = updater.check_for_update("1.0.0")
        assert result.status == "error"
        assert "无法连接更新服务器" in result.message

    def test_invalid_payload_and_invalid_tag(self, monkeypatch):
        def raise_garbage(timeout=6.0):
            raise json.JSONDecodeError("bad", "", 0)

        monkeypatch.setattr(updater, "fetch_latest_release", raise_garbage)
        result = updater.check_for_update("1.0.0")
        assert result.status == "error"
        assert "无法解析" in result.message

        monkeypatch.setattr(
            updater, "fetch_latest_release", lambda timeout=6.0: {"tag_name": "??"}
        )
        result = updater.check_for_update("1.0.0")
        assert result.status == "error"
        assert "版本号" in result.message

    def test_fetch_uses_utf8_json_and_public_api(self, monkeypatch):
        captured = {}

        class FakeResponse:
            headers = type(
                "H", (), {"get_content_charset": staticmethod(lambda: "utf-8")}
            )()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({"tag_name": "v1.2.0"}).encode("utf-8")

        def fake_urlopen(req, timeout=None, context=None):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["timeout"] = timeout
            captured["has_context"] = context is not None
            return FakeResponse()

        monkeypatch.setattr(updater.request, "urlopen", fake_urlopen)
        data = updater.fetch_latest_release(timeout=3.0)
        assert data == {"tag_name": "v1.2.0"}
        assert captured["url"] == updater.API_LATEST_RELEASE_URL
        assert captured["timeout"] == 3.0
        assert captured["has_context"] is True
        assert "user-agent" in captured["headers"]
        assert captured["headers"]["accept"] == "application/vnd.github+json"


class TestAssetSelectionAndReleases:
    def _assets(self):
        from wfp.platform.updater import ReleaseAsset

        return (
            ReleaseAsset("WordFormatterPro-9.9.9-win64-portable.zip", "https://example.test/portable.zip", 10),
            ReleaseAsset("WordFormatterPro-Setup-9.9.9-win64.exe", "https://example.test/setup.exe", 20),
            ReleaseAsset("WordFormatterPro-9.9.9-macOS-x86_64.dmg", "https://example.test/x64.dmg", 30),
            ReleaseAsset("WordFormatterPro-9.9.9-macOS-arm64.dmg", "https://example.test/arm64.dmg", 40),
        )

    def test_select_windows_setup_installer(self):
        from wfp.platform.updater import select_installer_asset

        chosen = select_installer_asset(self._assets(), platform_name="win32", machine="AMD64")
        assert chosen is not None and chosen.name == "WordFormatterPro-Setup-9.9.9-win64.exe"
        assert select_installer_asset(self._assets(), platform_name="linux", machine="x86_64") is None

    def test_select_macos_dmg_by_architecture(self):
        from wfp.platform.updater import select_installer_asset

        arm = select_installer_asset(self._assets(), platform_name="darwin", machine="arm64")
        assert arm is not None and arm.name.endswith("macOS-arm64.dmg")
        x64 = select_installer_asset(self._assets(), platform_name="darwin", machine="x86_64")
        assert x64 is not None and x64.name.endswith("macOS-x86_64.dmg")
        only_x64 = (self._assets()[2],)
        fallback = select_installer_asset(only_x64, platform_name="darwin", machine="arm64")
        assert fallback is not None and fallback.name.endswith("macOS-x86_64.dmg")

    def test_check_for_update_attaches_matching_asset(self, monkeypatch):
        payload = {
            "tag_name": "v9.9.9",
            "html_url": "https://example.test/releases/v9.9.9",
            "body": "",
            "draft": False,
            "assets": [
                {
                    "name": "WordFormatterPro-Setup-9.9.9-win64.exe",
                    "browser_download_url": "https://example.test/setup.exe",
                    "size": 1234,
                    "content_type": "application/octet-stream",
                },
                {
                    "name": "WordFormatterPro-9.9.9-macOS-arm64.dmg",
                    "browser_download_url": "https://example.test/arm64.dmg",
                    "size": 5678,
                },
            ],
        }
        monkeypatch.setattr(updater, "fetch_latest_release", lambda timeout=6.0: payload)
        result = updater.check_for_update("1.0.0", platform_name="win32", machine="x86_64")
        assert result.has_update is True
        assert len(result.assets) == 2
        assert result.asset is not None
        assert result.asset.name == "WordFormatterPro-Setup-9.9.9-win64.exe"
        assert result.asset.size == 1234
        mac = updater.check_for_update("1.0.0", platform_name="darwin", machine="arm64")
        assert mac.asset is not None and mac.asset.name.endswith("macOS-arm64.dmg")

    def test_fetch_releases_parses_published_entries(self, monkeypatch):
        captured = {}

        class FakeResponse:
            headers = type("H", (), {"get_content_charset": staticmethod(lambda: "utf-8")})()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                payload = [
                    {
                        "tag_name": "v2.0.0",
                        "name": "v2.0.0",
                        "html_url": "https://example.test/releases/v2.0.0",
                        "body": "更新说明",
                        "published_at": "2026-12-30T00:00:00Z",
                        "prerelease": False,
                    },
                    {"tag_name": "v1.9.9", "draft": True},
                    {"tag_name": "v1.0.0", "body": "", "published_at": "2026-12-01T00:00:00Z"},
                ]
                return json.dumps(payload).encode("utf-8")

        def fake_urlopen(req, timeout=None, context=None):
            captured["url"] = req.full_url
            return FakeResponse()

        monkeypatch.setattr(updater.request, "urlopen", fake_urlopen)
        releases = updater.fetch_releases(page=2, per_page=8)
        assert [r.version for r in releases] == ["2.0.0", "1.0.0"]
        assert releases[0].notes == "更新说明"
        assert releases[0].url == "https://example.test/releases/v2.0.0"
        assert captured["url"].endswith("/releases?per_page=8&page=2")


class TestReleasePageFallback:
    """When the GitHub API is unavailable, check/download straight from the Release page."""

    ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>tag:github.com,2008:Repository/1/v2.0.0</id>
    <updated>2026-12-30T16:08:32Z</updated>
    <link rel="alternate" type="text/html" href="https://github.com/IceFoxs/word-formatter-pro/releases/tag/v2.0.0"/>
    <title>演示版本 v2.0.0</title>
    <content type="html">&lt;p&gt;修复若干问题&lt;br&gt;优化启动速度&lt;/p&gt;</content>
  </entry>
</feed>"""

    EXPANDED = """
    <div><ul>
      <li><a href="/demo/demo/releases/download/v2.0.0/Demo-Setup-2.0.0-win64.exe"><span>Demo-Setup-2.0.0-win64.exe</span></a></li>
      <li><a href="/demo/demo/releases/download/v2.0.0/Demo-2.0.0-macOS-arm64.dmg"><span>Demo-2.0.0-macOS-arm64.dmg</span></a></li>
    </ul></div>
    """

    class Response:
        def __init__(self, body: str, final_url: str = ""):
            self._body = body.encode("utf-8")
            self._final_url = final_url
            self.headers = type(
                "H", (), {"get_content_charset": staticmethod(lambda: "utf-8")}
            )()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self._body

        def geturl(self):
            return self._final_url

    def _fake_urlopen(self, calls):
        def urlopen(req, timeout=None, context=None):
            url = req.full_url
            calls.append(url)
            if url.startswith("https://api.github.com/"):
                raise error.HTTPError(url, 403, "rate limit exceeded", {}, None)
            if url == updater.RELEASES_LATEST_PAGE_URL:
                return self.Response(
                    "<html></html>",
                    final_url="https://github.com/IceFoxs/word-formatter-pro/releases/tag/v2.0.0",
                )
            if url == updater.RELEASES_ATOM_URL:
                return self.Response(self.ATOM)
            if "/releases/expanded_assets/" in url:
                return self.Response(self.EXPANDED)
            raise error.HTTPError(url, 404, "Not Found", {}, None)

        return urlopen

    def test_latest_release_falls_back_to_release_pages(self, monkeypatch):
        calls = []
        monkeypatch.setattr(updater.request, "urlopen", self._fake_urlopen(calls))
        data = updater.fetch_latest_release(timeout=3.0)
        assert data["tag_name"] == "v2.0.0"
        assert data["name"] == "演示版本 v2.0.0"
        assert "修复若干问题" in data["body"]
        assert "优化启动速度" in data["body"]
        assert data["published_at"] == "2026-12-30T16:08:32Z"
        assert data["html_url"].endswith("/releases/tag/v2.0.0")
        assert [a["name"] for a in data["assets"]] == [
            "Demo-Setup-2.0.0-win64.exe",
            "Demo-2.0.0-macOS-arm64.dmg",
        ]
        assert all(
            a["browser_download_url"].startswith("https://github.com/")
            for a in data["assets"]
        )
        # 先走 API，失败后才请求 Release 页面 / Atom 源
        assert calls[0] == updater.API_LATEST_RELEASE_URL
        assert updater.RELEASES_ATOM_URL in calls

    def test_fallback_uses_latest_page_redirect_when_atom_unavailable(self, monkeypatch):
        calls = []

        def urlopen(req, timeout=None, context=None):
            url = req.full_url
            calls.append(url)
            if url == updater.RELEASES_ATOM_URL:
                raise error.URLError("atom blocked")
            if url == updater.RELEASES_LATEST_PAGE_URL:
                return self.Response(
                    "<html></html>",
                    final_url="https://github.com/IceFoxs/word-formatter-pro/releases/tag/v2.0.0",
                )
            if "/releases/expanded_assets/" in url:
                return self.Response(self.EXPANDED)
            raise AssertionError(url)

        monkeypatch.setattr(updater.request, "urlopen", urlopen)
        data = updater.fetch_latest_release_from_pages(timeout=3.0)
        assert data["tag_name"] == "v2.0.0"
        assert data["body"] == ""
        assert [a["name"] for a in data["assets"]] == [
            "Demo-Setup-2.0.0-win64.exe",
            "Demo-2.0.0-macOS-arm64.dmg",
        ]
        assert updater.RELEASES_LATEST_PAGE_URL in calls

    def test_check_for_update_and_asset_pick_via_fallback(self, monkeypatch):
        calls = []
        monkeypatch.setattr(updater.request, "urlopen", self._fake_urlopen(calls))
        result = updater.check_for_update(
            "1.0.0", timeout=3.0, platform_name="darwin", machine="arm64"
        )
        assert result.status == "update_available"
        assert result.latest_version == "2.0.0"
        assert result.asset is not None
        assert result.asset.name == "Demo-2.0.0-macOS-arm64.dmg"
        assert "/releases/download/v2.0.0/" in result.asset.download_url
        win = updater.check_for_update(
            "1.0.0", timeout=3.0, platform_name="win32", machine="AMD64"
        )
        assert win.asset is not None
        assert win.asset.name == "Demo-Setup-2.0.0-win64.exe"

    def test_fallback_failure_reports_original_api_error(self, monkeypatch):
        def only_api(req, timeout=None, context=None):
            raise error.HTTPError(req.full_url, 403, "rate limit exceeded", {}, None)

        monkeypatch.setattr(updater.request, "urlopen", only_api)
        result = updater.check_for_update("1.0.0", timeout=3.0)
        assert result.status == "error"
        assert "HTTP 403" in result.message

    def test_fetch_releases_falls_back_to_atom_feed(self, monkeypatch):
        calls = []
        monkeypatch.setattr(updater.request, "urlopen", self._fake_urlopen(calls))
        releases = updater.fetch_releases(page=1, per_page=8)
        assert [r.version for r in releases] == ["2.0.0"]
        assert releases[0].name == "演示版本 v2.0.0"
        assert "修复若干问题" in releases[0].notes
        assert releases[0].url.endswith("/releases/tag/v2.0.0")
        assert updater.fetch_releases(page=2, per_page=8) == ()

    def test_html_notes_are_converted_to_plain_text(self):
        text = updater._html_to_text(
            "<p>修复<strong>若干</strong>问题</p><ul><li>优化启动速度</li><li>改进主题</li></ul>"
        )
        assert text.splitlines()[0] == "修复若干问题"
        assert "- 优化启动速度" in text
        assert "- 改进主题" in text
        assert "<" not in text


class TestDownloadAndInstall:
    class FakeDownloadResponse:
        def __init__(self, data: bytes):
            self._chunks = [data[i : i + 64] for i in range(0, len(data), 64)]
            self.headers = {"Content-Length": str(len(data))}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return self._chunks.pop(0) if self._chunks else b""

    def test_download_update_writes_file_and_reports_progress(self, monkeypatch, tmp_path):
        from wfp.platform.updater import ReleaseAsset

        data = b"package-bytes" * 20
        monkeypatch.setattr(
            updater.request,
            "urlopen",
            lambda req, timeout=None, context=None: self.FakeDownloadResponse(data),
        )
        progress = []
        asset = ReleaseAsset("update.bin", "https://example.test/update.bin", len(data))
        path = updater.download_update(asset, destination_dir=tmp_path, progress=lambda d, t: progress.append((d, t)))
        assert path == tmp_path / "update.bin"
        assert path.read_bytes() == data
        assert progress[0] == (0, len(data))
        assert progress[-1] == (len(data), len(data))
        assert not (tmp_path / "update.bin.part").exists()

    def test_download_update_without_known_size_uses_response_length(self, monkeypatch, tmp_path):
        """Release 页面回退拿到的资产 size=0，进度改由响应头 Content-Length 提供。"""
        from wfp.platform.updater import ReleaseAsset

        data = b"fallback-bytes" * 10
        monkeypatch.setattr(
            updater.request,
            "urlopen",
            lambda req, timeout=None, context=None: self.FakeDownloadResponse(data),
        )
        progress = []
        asset = ReleaseAsset(
            "WordFormatterPro-Setup-9.9.9-win64.exe",
            "https://github.com/IceFoxs/word-formatter-pro/releases/download/v9.9.9/WordFormatterPro-Setup-9.9.9-win64.exe",
            0,
        )
        path = updater.download_update(
            asset, destination_dir=tmp_path, progress=lambda d, t: progress.append((d, t))
        )
        assert path.read_bytes() == data
        assert progress[0] == (0, len(data))
        assert progress[-1] == (len(data), len(data))

    def test_download_update_errors(self, monkeypatch, tmp_path):
        from wfp.platform.updater import ReleaseAsset, UpdateDownloadError

        asset = ReleaseAsset("update.bin", "https://example.test/update.bin", 100)
        monkeypatch.setattr(
            updater.request,
            "urlopen",
            lambda req, timeout=None, context=None: self.FakeDownloadResponse(b"short"),
        )
        with pytest.raises(UpdateDownloadError) as excinfo:
            updater.download_update(asset, destination_dir=tmp_path)
        assert "不完整" in str(excinfo.value)
        assert not (tmp_path / "update.bin").exists()

        def raise_http(req, timeout=None, context=None):
            raise error.HTTPError(req.full_url, 404, "Not Found", {}, None)

        monkeypatch.setattr(updater.request, "urlopen", raise_http)
        with pytest.raises(UpdateDownloadError) as excinfo:
            updater.download_update(asset, destination_dir=tmp_path)
        assert "HTTP 404" in str(excinfo.value)

        def raise_network(req, timeout=None, context=None):
            raise error.URLError("offline")

        monkeypatch.setattr(updater.request, "urlopen", raise_network)
        with pytest.raises(UpdateDownloadError) as excinfo:
            updater.download_update(asset, destination_dir=tmp_path)
        assert "检查网络" in str(excinfo.value)

    def test_install_update_dispatches_by_platform(self, monkeypatch, tmp_path):
        from wfp.platform.updater import UpdateInstallResult

        installer = tmp_path / "installer.exe"
        installer.write_bytes(b"x")
        calls = []

        monkeypatch.setattr(updater, "_install_windows", lambda p: calls.append(("win", p)) or UpdateInstallResult(True, "ok"))
        monkeypatch.setattr(
            updater,
            "_install_macos",
            lambda p, app_path=None, relaunch=True: calls.append(("mac", p, app_path)) or UpdateInstallResult(True, "ok"),
        )
        assert updater.install_update(installer, platform_name="win32").success is True
        assert updater.install_update(installer, platform_name="darwin", app_path=tmp_path / "App.app").success is True
        assert calls[0] == ("win", installer)
        assert calls[1] == ("mac", installer, tmp_path / "App.app")
        linux = updater.install_update(installer, platform_name="linux")
        assert linux.success is False and "暂不支持" in linux.message
        missing = updater.install_update(tmp_path / "missing.exe", platform_name="win32")
        assert missing.success is False

    def test_install_windows_launches_silent_installer(self, monkeypatch, tmp_path):
        installer = tmp_path / "setup.exe"
        installer.write_bytes(b"x")
        calls = []

        def fake_popen(args, **kwargs):
            calls.append(args)
            return object()

        monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)
        result = updater._install_windows(installer)
        assert result.success is True
        assert calls and calls[0][0] == str(installer)
        for flag in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"):
            assert flag in calls[0]

    def test_install_macos_mount_copies_and_relaunches(self, monkeypatch, tmp_path):
        import shutil
        import subprocess as real_subprocess
        from pathlib import Path

        dmg_dir = tmp_path / "dl"
        dmg_dir.mkdir()
        dmg = dmg_dir / "app.dmg"
        dmg.write_bytes(b"dmg")
        target = tmp_path / "Applications" / "WordFormatterPro.app"
        target.mkdir(parents=True)
        (target / "old.txt").write_text("old", encoding="utf-8")
        launched = []
        runs = []

        def fake_run(args, **kwargs):
            runs.append(args)
            if args[0] == "hdiutil" and args[1] == "attach":
                mount = args[args.index("-mountpoint") + 1]
                app = Path(mount) / "WordFormatterPro.app"
                app.mkdir(parents=True)
                (app / "new.txt").write_text("new", encoding="utf-8")
                return real_subprocess.CompletedProcess(args, 0, "", "")
            if args[0] == "ditto":
                shutil.copytree(args[1], args[2])
                return real_subprocess.CompletedProcess(args, 0, "", "")
            return real_subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(updater.subprocess, "run", fake_run)
        monkeypatch.setattr(
            updater.subprocess,
            "Popen",
            lambda args, **kwargs: launched.append(args) or object(),
        )
        result = updater.install_update(dmg, platform_name="darwin", app_path=target)
        assert result.success is True
        assert (target / "new.txt").read_text(encoding="utf-8") == "new"
        assert not (target / "old.txt").exists()
        assert len(launched) == 1
        assert launched[0][:2] == ["/bin/sh", "-c"]
        # 先等待旧进程退出，再打开新安装的 bundle，避免出现两个 Dock 图标
        assert "kill -0" in launched[0][2]
        assert "open -n" in launched[0][2]
        assert launched[0][-2:] == [str(os.getpid()), str(target)]
        assert not dmg.exists()
        assert any(a[:2] == ["hdiutil", "detach"] for a in runs)
        backup = target.with_name(target.name + ".backup")
        assert not backup.exists()

    def test_relaunch_helper_waits_for_pid_and_is_detached(self, monkeypatch, tmp_path):
        calls = []

        def fake_popen(args, **kwargs):
            calls.append((args, kwargs))
            return object()

        monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)
        target = tmp_path / "App.app"
        updater._spawn_macos_relaunch(target, wait_pid=4321)
        args, kwargs = calls[0]
        assert args[:3] == ["/bin/sh", "-c", args[2]]
        assert args[-2:] == ["4321", str(target)]
        assert kwargs["start_new_session"] is True
        assert kwargs["stdin"] == updater.subprocess.DEVNULL

    def test_install_macos_reports_failure(self, monkeypatch, tmp_path):
        dmg = tmp_path / "app.dmg"
        dmg.write_bytes(b"dmg")

        def failing_run(args, **kwargs):
            raise __import__("subprocess").CalledProcessError(1, args, output="", stderr="permission denied")

        monkeypatch.setattr(updater.subprocess, "run", failing_run)
        result = updater._install_macos(dmg, app_path=tmp_path / "Applications" / "App.app", relaunch=False)
        assert result.success is False
        assert "自动安装失败" in result.message

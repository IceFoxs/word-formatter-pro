"""Browser detection / default-browser / launching tests (synthetic fixtures only)."""

from __future__ import annotations

import os
import plistlib

from wfp.platform import browsers


class TestMacDetection:
    def test_scans_app_dirs_for_known_browsers(self, tmp_path):
        apps = tmp_path / "Applications"
        apps.mkdir()
        for name in ("Safari.app", "Google Chrome.app", "Firefox.app", "Note.app"):
            (apps / name).mkdir()
        second = tmp_path / "UserApplications"
        second.mkdir()
        # 同一浏览器在多目录出现时只保留第一个；未知应用忽略
        (second / "Google Chrome.app").mkdir()
        (second / "Microsoft Edge.app").mkdir()

        found = browsers._detect_macos([apps, second])
        assert [b.id for b in found] == ["safari", "chrome", "edge", "firefox"]
        assert found[1].name == "Google Chrome"
        assert found[1].path == str(apps / "Google Chrome.app")
        assert found[2].path == str(second / "Microsoft Edge.app")

    def test_macos_default_browser_from_launchservices_plist(self, tmp_path):
        plist_path = tmp_path / "launchservices.plist"

        def write(handlers):
            plist_path.write_bytes(plistlib.dumps({"LSHandlers": handlers}))

        write(
            [
                {"LSHandlerContentType": "public.html", "LSHandlerRoleAll": "com.google.Chrome"},
                {
                    "LSHandlerURLScheme": "http",
                    "LSHandlerRoleAll": "com.apple.Safari",
                },
            ]
        )
        # http scheme 优先于 public.html 内容类型
        assert browsers._macos_default_browser_id(plist_path) == "safari"

        write([{"LSHandlerContentType": "public.html", "LSHandlerRoleAll": "org.mozilla.firefox"}])
        assert browsers._macos_default_browser_id(plist_path) == "firefox"

        write([{"LSHandlerURLScheme": "http", "LSHandlerRoleViewer": "com.microsoft.edgemac"}])
        assert browsers._macos_default_browser_id(plist_path) == "edge"

        # 新版 Chrome 写入小写 bundle id
        write([{"LSHandlerURLScheme": "http", "LSHandlerRoleAll": "com.google.chrome"}])
        assert browsers._macos_default_browser_id(plist_path) == "chrome"

        write([{"LSHandlerURLScheme": "http", "LSHandlerRoleAll": "com.example.unknown"}])
        assert browsers._macos_default_browser_id(plist_path) is None

        write([])
        assert browsers._macos_default_browser_id(plist_path) is None

    def test_missing_or_broken_plist_returns_none(self, tmp_path):
        assert browsers._macos_default_browser_id(tmp_path / "missing.plist") is None
        broken = tmp_path / "broken.plist"
        broken.write_text("not a plist", encoding="utf-8")
        assert browsers._macos_default_browser_id(broken) is None


class TestWindowsDetection:
    def test_detects_via_registry_and_common_folders(self):
        registry = {
            "msedge.exe": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            "chrome.exe": r"X:\Moved\Chrome\chrome.exe",  # 路径不存在，应继续回退目录探测
        }
        existing = {
            registry["msedge.exe"],
            r"D:\Profiles\Me\AppData\Local\Google\Chrome\Application\chrome.exe",
            r"D:\Profiles\Me\AppData\Local\Programs\Opera\launcher.exe",
        }
        env = {
            "ProgramFiles": r"C:\Program Files",
            "programfiles(x86)": r"C:\Program Files (x86)",
            "LocalAppData": r"D:\Profiles\Me\AppData\Local",
        }
        found = browsers._detect_windows(
            env=env,
            exists=lambda p: p in existing,
            app_path_lookup=lambda exe: registry.get(exe),
        )
        assert [b.id for b in found] == ["chrome", "edge", "opera"]
        assert found[0].path == r"D:\Profiles\Me\AppData\Local\Google\Chrome\Application\chrome.exe"
        assert found[1].path == registry["msedge.exe"]
        assert found[2].path == r"D:\Profiles\Me\AppData\Local\Programs\Opera\launcher.exe"

    def test_no_browsers_installed_returns_empty(self):
        found = browsers._detect_windows(
            env={"ProgramFiles": r"C:\Program Files", "LocalAppData": r"C:\Users\a\AppData\Local"},
            exists=lambda p: False,
            app_path_lookup=lambda exe: None,
        )
        assert found == []

    def test_windows_default_browser_from_progid(self):
        assert browsers._windows_default_browser_id("ChromeHTML.ABC123") == "chrome"
        assert browsers._windows_default_browser_id("MSEdgeHTM") == "edge"
        assert browsers._windows_default_browser_id("MSEdgeDHTML") == "edge"
        assert browsers._windows_default_browser_id("FirefoxURL-308046B0AF4A39CB") == "firefox"
        assert browsers._windows_default_browser_id("BraveHTML") == "brave"
        assert browsers._windows_default_browser_id("OperaStable") == "opera"
        assert browsers._windows_default_browser_id("VivaldiHTM.123") == "vivaldi"
        assert browsers._windows_default_browser_id("UnknownHTML") is None
        assert browsers._windows_default_browser_id("") is None
        if os.name != "nt":
            # 非 Windows 下不读取注册表，None 直接视为未识别
            assert browsers._windows_default_browser_id(None) is None


class TestLinuxAndHelpers:
    def test_linux_detects_binaries_from_path_lookup(self):
        table = {
            "firefox": "/usr/bin/firefox",
            "google-chrome": "/usr/bin/google-chrome",
            "chromium": None,
        }
        found = browsers._detect_linux(which=table.get)
        assert [b.id for b in found] == ["chrome", "firefox"]
        assert found[0].path == "/usr/bin/google-chrome"

    def test_find_browser_and_display_name(self, monkeypatch):
        detected = [
            browsers.Browser("chrome", "Google Chrome", "/Applications/Google Chrome.app"),
            browsers.Browser("firefox", "Firefox", "/Applications/Firefox.app"),
        ]
        monkeypatch.setattr(browsers, "detect_browsers", lambda: detected)
        monkeypatch.setattr(browsers, "default_browser_id", lambda: "chrome")

        assert browsers.find_browser("chrome") == detected[0]
        assert browsers.find_browser("CHROME") == detected[0]
        assert browsers.find_browser("default") is None
        assert browsers.find_browser("") is None
        assert browsers.find_browser("missing") is None
        assert browsers.browser_display_name("default") == "Google Chrome"
        assert browsers.browser_display_name("firefox") == "Firefox"
        assert browsers.browser_display_name("missing") == "系统默认浏览器"

        monkeypatch.setattr(browsers, "default_browser_id", lambda: None)
        assert browsers.browser_display_name("default") == "系统默认浏览器"

    def test_launch_browser_uses_open_on_macos(self, monkeypatch):
        calls = []

        class FakePopen:
            def __init__(self, cmd, **kwargs):
                calls.append(cmd)

        monkeypatch.setattr(browsers.sys, "platform", "darwin")
        monkeypatch.setattr(browsers.subprocess, "Popen", FakePopen)
        browser = browsers.Browser("chrome", "Google Chrome", "/Applications/Google Chrome.app")
        url = "file:///tmp/wfp-preview/preview.html"
        assert browsers.launch_browser(browser, url) is True
        assert calls == [["/usr/bin/open", "-a", "/Applications/Google Chrome.app", url]]

    def test_launch_browser_runs_executable_on_windows(self, monkeypatch):
        calls = []

        class FakePopen:
            def __init__(self, cmd, **kwargs):
                calls.append(cmd)

        monkeypatch.setattr(browsers.sys, "platform", "win32")
        monkeypatch.setattr(browsers.subprocess, "Popen", FakePopen)
        browser = browsers.Browser("edge", "Microsoft Edge", r"C:\Edge\msedge.exe")
        assert browsers.launch_browser(browser, "file:///C:/temp/preview.html") is True
        assert calls == [[r"C:\Edge\msedge.exe", "file:///C:/temp/preview.html"]]

    def test_launch_browser_returns_false_on_error(self, monkeypatch):
        def boom(*args, **kwargs):
            raise OSError("cannot launch")

        monkeypatch.setattr(browsers.sys, "platform", "darwin")
        monkeypatch.setattr(browsers.subprocess, "Popen", boom)
        browser = browsers.Browser("chrome", "Google Chrome", "/Applications/Google Chrome.app")
        assert browsers.launch_browser(browser, "file:///tmp/x.html") is False

    def test_detect_browsers_dispatches_by_platform(self, monkeypatch):
        sentinel = [browsers.Browser("chrome", "Google Chrome", "/x")]
        monkeypatch.setattr(browsers, "_detect_macos", lambda *a: sentinel)
        monkeypatch.setattr(browsers, "_detect_linux", lambda *a: sentinel)
        monkeypatch.setattr(browsers, "_detect_windows", lambda *a: sentinel)

        monkeypatch.setattr(browsers.sys, "platform", "darwin")
        assert browsers.detect_browsers() is sentinel
        monkeypatch.setattr(browsers.sys, "platform", "linux")
        assert browsers.detect_browsers() is sentinel
        monkeypatch.setattr(browsers.sys, "platform", "win32")
        monkeypatch.setattr(browsers.os, "name", "nt")
        assert browsers.detect_browsers() is sentinel

    def test_normalize_browser_id(self):
        assert browsers.normalize_browser_id(None) == "default"
        assert browsers.normalize_browser_id("  ") == "default"
        assert browsers.normalize_browser_id(" Chrome ") == "chrome"

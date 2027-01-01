"""Installed-browser detection and launching for the offline document preview.

* macOS: scan ``/Applications`` and ``~/Applications`` for known ``*.app``
  bundles; the default HTML handler is read from LaunchServices preferences.
* Windows: look up ``App Paths`` in the registry plus the common install
  folders (``%ProgramFiles%`` / ``%ProgramFiles(x86)%`` / ``%LocalAppData%``);
  the default browser comes from the ``http`` ``UserChoice`` ProgId.
* Linux: resolve known browser binaries from ``PATH``.

Everything is pure-Python and side-effect free except ``launch_browser`` so the
logic can be unit-tested on any OS by injecting directories / environment /
lookup callables.
"""

from __future__ import annotations

from ..i18n import tr

import ntpath
import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_BROWSER_ID = "default"


@dataclass(frozen=True)
class Browser:
    """One installed browser that can open a local preview page."""

    id: str
    name: str
    path: str


@dataclass(frozen=True)
class _BrowserSpec:
    id: str
    name: str
    mac_apps: Tuple[str, ...] = ()
    mac_bundles: Tuple[str, ...] = ()
    win_exes: Tuple[str, ...] = ()
    win_candidates: Tuple[Tuple[str, str], ...] = ()
    win_progid_prefixes: Tuple[str, ...] = ()
    linux_bins: Tuple[str, ...] = ()


# Order = display order in the settings dropdown.
_KNOWN_BROWSERS: Tuple[_BrowserSpec, ...] = (
    _BrowserSpec(
        "safari",
        "Safari",
        mac_apps=("Safari",),
        mac_bundles=("com.apple.Safari",),
    ),
    _BrowserSpec(
        "chrome",
        "Google Chrome",
        mac_apps=("Google Chrome",),
        mac_bundles=("com.google.Chrome",),
        win_exes=("chrome.exe",),
        win_candidates=(
            ("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
            ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
            ("LocalAppData", r"Google\Chrome\Application\chrome.exe"),
        ),
        win_progid_prefixes=("ChromeHTML",),
        linux_bins=("google-chrome", "google-chrome-stable"),
    ),
    _BrowserSpec(
        "edge",
        "Microsoft Edge",
        mac_apps=("Microsoft Edge",),
        mac_bundles=("com.microsoft.edgemac",),
        win_exes=("msedge.exe",),
        win_candidates=(
            ("ProgramFiles(x86)", r"Microsoft\Edge\Application\msedge.exe"),
            ("ProgramFiles", r"Microsoft\Edge\Application\msedge.exe"),
            ("LocalAppData", r"Microsoft\Edge\Application\msedge.exe"),
        ),
        win_progid_prefixes=("MSEdge",),
        linux_bins=("microsoft-edge", "microsoft-edge-stable"),
    ),
    _BrowserSpec(
        "firefox",
        "Firefox",
        mac_apps=("Firefox",),
        mac_bundles=("org.mozilla.firefox",),
        win_exes=("firefox.exe",),
        win_candidates=(
            ("ProgramFiles", r"Mozilla Firefox\firefox.exe"),
            ("ProgramFiles(x86)", r"Mozilla Firefox\firefox.exe"),
        ),
        win_progid_prefixes=("FirefoxURL",),
        linux_bins=("firefox",),
    ),
    _BrowserSpec(
        "brave",
        "Brave",
        mac_apps=("Brave Browser",),
        mac_bundles=("com.brave.Browser",),
        win_exes=("brave.exe",),
        win_candidates=(
            ("ProgramFiles", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("ProgramFiles(x86)", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("LocalAppData", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        ),
        win_progid_prefixes=("BraveHTML",),
        linux_bins=("brave-browser", "brave"),
    ),
    _BrowserSpec(
        "arc",
        "Arc",
        mac_apps=("Arc",),
        mac_bundles=("company.thebrowser.Browser",),
        win_exes=("Arc.exe",),
        win_candidates=(("LocalAppData", r"Arc\Arc.exe"),),
    ),
    _BrowserSpec(
        "opera",
        "Opera",
        mac_apps=("Opera",),
        mac_bundles=("com.operasoftware.Opera",),
        win_exes=("opera.exe", "launcher.exe"),
        win_candidates=(
            ("LocalAppData", r"Programs\Opera\launcher.exe"),
            ("LocalAppData", r"Programs\Opera\opera.exe"),
            ("ProgramFiles", r"Opera\launcher.exe"),
        ),
        win_progid_prefixes=("OperaStable", "Opera"),
        linux_bins=("opera",),
    ),
    _BrowserSpec(
        "vivaldi",
        "Vivaldi",
        mac_apps=("Vivaldi",),
        mac_bundles=("com.vivaldi.Vivaldi",),
        win_exes=("vivaldi.exe",),
        win_candidates=(
            ("LocalAppData", r"Vivaldi\Application\vivaldi.exe"),
            ("ProgramFiles", r"Vivaldi\Application\vivaldi.exe"),
        ),
        win_progid_prefixes=("VivaldiHTM",),
        linux_bins=("vivaldi", "vivaldi-stable"),
    ),
    _BrowserSpec(
        "chromium",
        "Chromium",
        mac_apps=("Chromium",),
        mac_bundles=("org.chromium.Chromium",),
        win_progid_prefixes=("ChromiumHTM",),
        linux_bins=("chromium", "chromium-browser"),
    ),
)


def _dedupe(browsers: Iterable[Browser]) -> List[Browser]:
    seen = set()
    out: List[Browser] = []
    for browser in browsers:
        if browser.id in seen:
            continue
        seen.add(browser.id)
        out.append(browser)
    return out


# ------------------------------------------------------------------ macOS
def _mac_app_dirs() -> List[Path]:
    return [Path("/Applications"), Path.home() / "Applications"]


def _detect_macos(app_dirs: Optional[Iterable[Path]] = None) -> List[Browser]:
    dirs = [Path(d) for d in (app_dirs if app_dirs is not None else _mac_app_dirs())]
    found: List[Browser] = []
    for spec in _KNOWN_BROWSERS:
        if not spec.mac_apps:
            continue
        for base in dirs:
            hit: Optional[Path] = None
            for app in spec.mac_apps:
                candidate = base / f"{app}.app"
                try:
                    if candidate.is_dir():
                        hit = candidate
                        break
                except OSError:
                    continue
            if hit is not None:
                found.append(Browser(spec.id, spec.name, str(hit)))
                break
    return _dedupe(found)


def _macos_default_plist_path() -> Path:
    home = Path.home()
    return (
        home
        / "Library"
        / "Preferences"
        / "com.apple.LaunchServices"
        / "com.apple.launchservices.secure.plist"
    )


def _macos_default_browser_id(plist_path: Optional[Path] = None) -> Optional[str]:
    path = Path(plist_path) if plist_path is not None else _macos_default_plist_path()
    if not path.is_file():
        return None
    try:
        with open(path, "rb") as handle:
            data = plistlib.load(handle)
    except Exception:
        return None
    handlers = data.get("LSHandlers") if isinstance(data, dict) else None
    if not isinstance(handlers, list):
        return None
    scheme_bundle = ""
    html_bundle = ""
    for entry in handlers:
        if not isinstance(entry, dict):
            continue
        bundle = str(entry.get("LSHandlerRoleAll") or entry.get("LSHandlerRoleViewer") or "").strip()
        if not bundle:
            continue
        if str(entry.get("LSHandlerURLScheme") or "").lower() == "http":
            scheme_bundle = bundle
            break
        if entry.get("LSHandlerContentType") == "public.html" and not html_bundle:
            html_bundle = bundle
    bundle = (scheme_bundle or html_bundle).lower()
    if not bundle:
        return None
    for spec in _KNOWN_BROWSERS:
        # 新版 Chrome 在 LaunchServices 里写的是小写 bundle id（com.google.chrome）
        if any(bundle == known.lower() for known in spec.mac_bundles):
            return spec.id
    return None


# ------------------------------------------------------------------ Windows
def _strip_quotes(value: str) -> str:
    return value.strip().strip('"').strip()


def _env_value(env: Dict[str, str], name: str) -> str:
    """Case-insensitive environment lookup (Windows env names vary in case)."""
    direct = env.get(name)
    if direct:
        return direct
    lowered = name.lower()
    for key, value in env.items():
        if key.lower() == lowered and value:
            return value
    return ""


def _windows_app_path_lookup(exe_name: str) -> Optional[str]:
    """Resolve ``exe_name`` through the registry App Paths (64/32-bit views)."""
    if os.name != "nt":
        return None
    try:
        import winreg
    except Exception:
        return None
    views = [0]
    for attr in ("KEY_WOW64_64KEY", "KEY_WOW64_32KEY"):
        flag = getattr(winreg, attr, 0)
        if flag:
            views.append(flag)
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in views:
            try:
                with winreg.OpenKey(
                    root,
                    rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                    0,
                    winreg.KEY_READ | view,
                ) as key:
                    value, _kind = winreg.QueryValueEx(key, None)
                    resolved = _strip_quotes(str(value or ""))
                    if resolved:
                        return resolved
            except OSError:
                continue
    return None


def _detect_windows(
    env: Optional[Dict[str, str]] = None,
    exists: Optional[Callable[[str], bool]] = None,
    app_path_lookup: Optional[Callable[[str], Optional[str]]] = None,
) -> List[Browser]:
    environ = os.environ if env is None else env
    checker = (lambda p: os.path.isfile(str(p))) if exists is None else exists
    lookup = _windows_app_path_lookup if app_path_lookup is None else app_path_lookup
    found: List[Browser] = []
    for spec in _KNOWN_BROWSERS:
        if not spec.win_exes and not spec.win_candidates:
            continue
        path = ""
        for exe in spec.win_exes:
            candidate = lookup(exe)
            if candidate and checker(candidate):
                path = candidate
                break
        if not path:
            for env_name, relative in spec.win_candidates:
                base = _env_value(environ, env_name)
                if not base:
                    continue
                candidate = ntpath.join(base, relative)
                try:
                    if checker(candidate):
                        path = candidate
                        break
                except OSError:
                    continue
        if path:
            found.append(Browser(spec.id, spec.name, path))
    return _dedupe(found)


def _windows_default_browser_id(progid: Optional[str] = None) -> Optional[str]:
    raw_value = progid
    if raw_value is None:
        if os.name != "nt":
            return None
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
            ) as key:
                value, _kind = winreg.QueryValueEx(key, "ProgId")
                raw_value = str(value or "")
        except OSError:
            return None
    raw = str(raw_value or "").strip().lower()
    if not raw:
        return None
    for spec in _KNOWN_BROWSERS:
        for prefix in spec.win_progid_prefixes:
            if raw.startswith(prefix.lower()):
                return spec.id
    return None


# ------------------------------------------------------------------ Linux
def _detect_linux(which: Optional[Callable[[str], Optional[str]]] = None) -> List[Browser]:
    resolver = shutil.which if which is None else which
    found: List[Browser] = []
    for spec in _KNOWN_BROWSERS:
        for binary in spec.linux_bins:
            path = resolver(binary)
            if path:
                found.append(Browser(spec.id, spec.name, path))
                break
    return _dedupe(found)


# ------------------------------------------------------------------ public API
def detect_browsers() -> List[Browser]:
    """Installed browsers on the current platform, in a stable display order."""
    if sys.platform == "darwin":
        return _detect_macos()
    if os.name == "nt":
        return _detect_windows()
    return _detect_linux()


def default_browser_id() -> Optional[str]:
    """Known browser id of the OS default browser, if it can be determined."""
    if sys.platform == "darwin":
        return _macos_default_browser_id()
    if os.name == "nt":
        return _windows_default_browser_id()
    return None


def normalize_browser_id(browser_id: Optional[str]) -> str:
    value = str(browser_id or "").strip().lower()
    return value or DEFAULT_BROWSER_ID


def find_browser(browser_id: Optional[str]) -> Optional[Browser]:
    """Return the installed browser for ``browser_id``; None means system default."""
    key = normalize_browser_id(browser_id)
    if key in (DEFAULT_BROWSER_ID, "system"):
        return None
    for browser in detect_browsers():
        if browser.id == key:
            return browser
    return None


def browser_display_name(browser_id: Optional[str]) -> str:
    """Human-readable label: chosen browser name, or the system default browser."""
    key = normalize_browser_id(browser_id)
    if key in (DEFAULT_BROWSER_ID, "system"):
        default_id = default_browser_id()
        if default_id:
            for spec in _KNOWN_BROWSERS:
                if spec.id == default_id:
                    return spec.name
        return tr("系统默认浏览器")
    browser = find_browser(key)
    return browser.name if browser is not None else tr("系统默认浏览器")


def launch_browser(browser: Browser, url: str) -> bool:
    """Open ``url`` with a specific browser; returns False when launching failed."""
    try:
        if sys.platform == "darwin":
            cmd = ["/usr/bin/open", "-a", browser.path, url]
        else:
            cmd = [browser.path, url]
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, ValueError):
        return False


__all__ = [
    "Browser",
    "DEFAULT_BROWSER_ID",
    "detect_browsers",
    "default_browser_id",
    "normalize_browser_id",
    "find_browser",
    "browser_display_name",
    "launch_browser",
]

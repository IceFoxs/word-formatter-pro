"""Version check + automatic update download/install.

Updates come from the project's GitHub Releases. The check prefers the GitHub
REST API and transparently falls back to the public Release pages / Atom feed
when the API is rate-limited or unreachable, so packages are still downloaded
straight from ``github.com/.../releases/download/...``. Update downloads the
platform installer from the asset list and installs it:

- macOS: mounts the ``.dmg``, copies the ``.app`` into place, relaunches.
- Windows: runs the Inno Setup installer silently (``/VERYSILENT``); the
  installer relaunches the app after updating.

TLS certificates prefer ``certifi`` so packaged macOS / Windows builds can
verify HTTPS without relying on system OpenSSL paths.
"""

from __future__ import annotations

from ..i18n import tr

import html as html_lib
import json
import os
import platform as std_platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple
from urllib import error, request
from urllib.parse import unquote
import xml.etree.ElementTree as ET

from ..version import PROJECT_URL, __version__

API_LATEST_RELEASE_URL = (
    "https://api.github.com/repos/IceFoxs/word-formatter-pro/releases/latest"
)
API_RELEASES_URL = "https://api.github.com/repos/IceFoxs/word-formatter-pro/releases"
RELEASES_PAGE_URL = f"{PROJECT_URL}/releases"
RELEASES_LATEST_PAGE_URL = f"{PROJECT_URL}/releases/latest"
RELEASES_ATOM_URL = f"{PROJECT_URL}/releases.atom"
RELEASE_TAG_PAGE_URL = f"{PROJECT_URL}/releases/tag"
RELEASE_EXPANDED_ASSETS_URL = f"{PROJECT_URL}/releases/expanded_assets"
GITHUB_ORIGIN = "https://github.com"
REQUEST_TIMEOUT = 6.0
DOWNLOAD_TIMEOUT = 30.0
DOWNLOAD_CHUNK_SIZE = 64 * 1024

_VERSION_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:[-_.+]?(.+))?$")


@dataclass(frozen=True)
class ReleaseInfo:
    """Entry in the release history list (更新日志)."""

    tag: str
    version: str
    name: str
    url: str
    notes: str
    published_at: str
    prerelease: bool = False


@dataclass(frozen=True)
class ReleaseAsset:
    """A downloadable file attached to a GitHub Release."""

    name: str
    download_url: str
    size: int = 0
    content_type: str = ""


@dataclass(frozen=True)
class UpdateCheckResult:
    """Outcome of a version check (UI-friendly, no exceptions leak to callers)."""

    status: str  # "update_available" | "up_to_date" | "error"
    current_version: str
    latest_version: str = ""
    release_url: str = ""
    release_name: str = ""
    release_notes: str = ""
    published_at: str = ""
    message: str = ""
    assets: Tuple[ReleaseAsset, ...] = ()
    asset: Optional[ReleaseAsset] = None  # installer asset matching this platform

    @property
    def has_update(self) -> bool:
        return self.status == "update_available"


@dataclass(frozen=True)
class UpdateInstallResult:
    """Outcome of downloading/installing an update."""

    success: bool
    message: str


class UpdateDownloadError(Exception):
    """Download failure with a user-facing message."""


def parse_version(text: str) -> Optional[Tuple[Tuple[int, ...], int, Tuple[Tuple[int, object], ...]]]:
    """Parse ``v1.2.3`` / ``1.2.3-rc.1`` into a sortable key (None if invalid)."""
    raw = str(text or "").strip()
    if not raw:
        return None
    match = _VERSION_RE.match(raw)
    if not match:
        return None
    core = tuple(int(part) for part in match.group(1).split("."))
    suffix = (match.group(2) or "").strip().lower().lstrip(".-_+")
    if not suffix:
        return core, 1, ()
    tokens = []
    for token in re.findall(r"\d+|[a-z]+", suffix):
        if token.isdigit():
            tokens.append((0, int(token)))
        else:
            tokens.append((1, token))
    return core, 0, tuple(tokens)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if ``latest`` is strictly newer than ``current``."""
    latest_key = parse_version(latest)
    current_key = parse_version(current)
    if latest_key is None or current_key is None:
        return False
    return latest_key > current_key


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001 - fall back to system trust store
        return ssl.create_default_context()


def _request_headers(
    accept: str = "application/vnd.github+json", *, api: bool = True
) -> dict:
    headers = {
        "Accept": accept,
        "User-Agent": f"WordFormatterPro/{__version__}",
    }
    if api:
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    return headers


def _read_text(response) -> str:
    charset = response.headers.get_content_charset() or "utf-8"
    return response.read().decode(charset, errors="replace")


def _fetch_latest_release_api(timeout: float = REQUEST_TIMEOUT) -> dict:
    """Fetch the latest published release from the GitHub REST API."""
    req = request.Request(
        API_LATEST_RELEASE_URL,
        headers=_request_headers(),
    )
    with request.urlopen(req, timeout=timeout, context=_ssl_context()) as response:
        payload = _read_text(response)
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("unexpected release payload")
    return data


def _web_get(url: str, accept: str, timeout: float) -> Tuple[str, str]:
    """GET a github.com page (following redirects); return (text, final_url)."""
    req = request.Request(url, headers=_request_headers(accept, api=False))
    with request.urlopen(req, timeout=timeout, context=_ssl_context()) as response:
        text = _read_text(response)
        final_url = response.geturl() if hasattr(response, "geturl") else url
    return text, str(final_url or url)


def _html_to_text(fragment: str) -> str:
    """Convert a small HTML fragment (release notes from the Atom feed) to text."""
    text = str(fragment or "")
    if not text:
        return ""
    text = re.sub(r"(?is)<\s*br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</\s*(p|div|li|h[1-6]|tr)\s*>", "\n", text)
    text = re.sub(r"(?is)<\s*li[^>]*>", "- ", text)
    text = re.sub(r"(?s)<[^>]+>", "", text)
    text = html_lib.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _tag_from_release_url(url: str) -> str:
    match = re.search(r"/releases/tag/([^/?#\s\"'<>]+)", str(url or ""))
    return unquote(match.group(1)) if match else ""


def _parse_atom_entries(text: str) -> Tuple[dict, ...]:
    """Parse a GitHub ``releases.atom`` feed into release dicts (newest first)."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("unexpected atom payload") from exc
    ns = "{http://www.w3.org/2005/Atom}"
    entries = []
    for node in root.findall(f"{ns}entry"):
        link = ""
        for link_node in node.findall(f"{ns}link"):
            if link_node.get("rel") in (None, "", "alternate"):
                link = str(link_node.get("href") or "")
                break
        tag = _tag_from_release_url(link)
        if not tag:
            continue
        title = ""
        content = ""
        updated = ""
        for child in node:
            local = child.tag.rsplit("}", 1)[-1]
            if local == "title":
                title = (child.text or "").strip()
            elif local == "content":
                content = child.text or ""
            elif local == "updated":
                updated = (child.text or "").strip()
        entries.append(
            {
                "tag": tag,
                "name": title or tag,
                "url": link or f"{RELEASE_TAG_PAGE_URL}/{tag}",
                "notes": _html_to_text(content),
                "published_at": updated,
            }
        )
    return tuple(entries)


def fetch_releases_from_atom(timeout: float = REQUEST_TIMEOUT) -> Tuple[dict, ...]:
    """Read release history from the public ``releases.atom`` feed (no API quota)."""
    text, _ = _web_get(RELEASES_ATOM_URL, "application/atom+xml,application/xml", timeout)
    return _parse_atom_entries(text)


def fetch_release_assets_from_pages(
    tag: str, timeout: float = REQUEST_TIMEOUT
) -> Tuple[ReleaseAsset, ...]:
    """Scrape the asset list of a release from GitHub's ``expanded_assets`` page."""
    from urllib.parse import quote

    url = f"{RELEASE_EXPANDED_ASSETS_URL}/{quote(tag, safe='')}"
    text, _ = _web_get(url, "text/html,application/xhtml+xml", timeout)
    assets = []
    seen = set()
    for href in re.findall(
        r'href="(/[^"\s]+/releases/download/[^"\s]+)"', text
    ):
        href = html_lib.unescape(href)
        if href in seen:
            continue
        seen.add(href)
        name = unquote(href.rsplit("/", 1)[-1].split("?", 1)[0])
        if not name:
            continue
        assets.append(
            ReleaseAsset(
                name=name,
                download_url=f"{GITHUB_ORIGIN}{href}",
                size=0,
            )
        )
    return tuple(assets)


def fetch_latest_release_from_pages(timeout: float = REQUEST_TIMEOUT) -> dict:
    """Build a release payload from GitHub Release web pages + Atom feed.

    Used when the REST API is rate-limited (HTTP 403) or blocked, so checking
    and downloading still work straight from GitHub Releases:
    ``releases.atom`` gives the newest tag/notes, then the release's
    ``expanded_assets`` page lists the installer download links.
    """
    entries: Tuple[dict, ...] = ()
    try:
        entries = fetch_releases_from_atom(timeout=timeout)
    except Exception:  # noqa: BLE001 - fall back to the /releases/latest redirect
        entries = ()
    tag = entries[0]["tag"] if entries else ""
    if not tag:
        _, final_url = _web_get(
            RELEASES_LATEST_PAGE_URL, "text/html,application/xhtml+xml", timeout
        )
        tag = _tag_from_release_url(final_url)
    if not tag:
        raise ValueError("no published release found")
    meta = {"name": tag, "notes": "", "published_at": ""}
    for entry in entries:
        if entry["tag"].lower() == tag.lower():
            meta = {
                "name": entry["name"] or tag,
                "notes": entry["notes"],
                "published_at": entry["published_at"],
            }
            break
    assets = fetch_release_assets_from_pages(tag, timeout=timeout)
    return {
        "tag_name": tag,
        "name": meta["name"],
        "html_url": f"{RELEASE_TAG_PAGE_URL}/{tag}",
        "body": meta["notes"],
        "published_at": meta["published_at"],
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": asset.name,
                "browser_download_url": asset.download_url,
                "size": asset.size,
                "content_type": "",
            }
            for asset in assets
        ],
    }


def fetch_latest_release(timeout: float = REQUEST_TIMEOUT) -> dict:
    """Fetch the latest published (non-prerelease) release payload.

    Tries the GitHub REST API first; when that is unavailable (rate limit,
    network policy, ...) it falls back to the GitHub Release web pages so the
    app can still download directly from GitHub Releases.
    """
    try:
        return _fetch_latest_release_api(timeout=timeout)
    except (
        error.HTTPError,
        error.URLError,
        TimeoutError,
        OSError,
        ssl.SSLError,
        ValueError,
        json.JSONDecodeError,
    ) as api_error:
        try:
            return fetch_latest_release_from_pages(timeout=timeout)
        except Exception:  # noqa: BLE001 - re-raise the original API error
            raise api_error from None


def fetch_releases(
    page: int = 1,
    per_page: int = 8,
    timeout: float = REQUEST_TIMEOUT,
) -> Tuple[ReleaseInfo, ...]:
    """Fetch published releases (newest first) for the changelog list.

    Falls back to the public Atom feed when the REST API is unavailable.
    """
    url = f"{API_RELEASES_URL}?per_page={int(per_page)}&page={int(page)}"
    try:
        req = request.Request(url, headers=_request_headers())
        with request.urlopen(req, timeout=timeout, context=_ssl_context()) as response:
            payload = _read_text(response)
        data = json.loads(payload)
        if not isinstance(data, list):
            raise ValueError("unexpected releases payload")
    except (
        error.HTTPError,
        error.URLError,
        TimeoutError,
        OSError,
        ssl.SSLError,
        ValueError,
        json.JSONDecodeError,
    ):
        if int(page) > 1:
            return ()
        entries = fetch_releases_from_atom(timeout=timeout)
        return tuple(
            ReleaseInfo(
                tag=entry["tag"],
                version=entry["tag"].lstrip("vV"),
                name=entry["name"],
                url=entry["url"],
                notes=entry["notes"],
                published_at=entry["published_at"],
            )
            for entry in entries[: max(0, int(per_page))]
        )
    releases = []
    for item in data:
        if not isinstance(item, dict) or item.get("draft"):
            continue
        tag = str(item.get("tag_name") or "").strip()
        if not tag:
            continue
        releases.append(
            ReleaseInfo(
                tag=tag,
                version=tag.lstrip("vV"),
                name=str(item.get("name") or tag),
                url=str(item.get("html_url") or RELEASES_PAGE_URL),
                notes=str(item.get("body") or "").strip(),
                published_at=str(item.get("published_at") or ""),
                prerelease=bool(item.get("prerelease")),
            )
        )
    return tuple(releases)


def _parse_assets(data: dict) -> Tuple[ReleaseAsset, ...]:
    assets = []
    raw_assets = data.get("assets")
    if isinstance(raw_assets, list):
        for item in raw_assets:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            url = str(item.get("browser_download_url") or "").strip()
            if not name or not url:
                continue
            size = item.get("size")
            try:
                size_int = int(size) if size is not None else 0
            except (TypeError, ValueError):
                size_int = 0
            assets.append(
                ReleaseAsset(
                    name=name,
                    download_url=url,
                    size=size_int,
                    content_type=str(item.get("content_type") or ""),
                )
            )
    return tuple(assets)


def _normalize_machine(machine: Optional[str] = None) -> str:
    value = (machine or std_platform.machine() or "").lower()
    if value in ("arm64", "aarch64"):
        return "arm64"
    if value in ("x86_64", "amd64", "x64"):
        return "x86_64"
    if value in ("x86", "i386", "i686", "i386"):
        return "x86"
    return value


def select_installer_asset(
    assets: Tuple[ReleaseAsset, ...] | list,
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> Optional[ReleaseAsset]:
    """Pick the installer asset for the current platform/architecture.

    - Windows: ``*Setup*.exe`` (Inno Setup installer; prefers ``win64``).
    - macOS: ``*macOS-<arch>.dmg`` matching the CPU arch (arm64 / x86_64).
    """
    system = (platform_name or sys.platform or "").lower()
    arch = _normalize_machine(machine)

    if system.startswith("win"):
        candidates = [
            a
            for a in assets
            if a.name.lower().endswith(".exe") and "setup" in a.name.lower()
        ]
        if not candidates:
            return None
        for candidate in candidates:
            if "win64" in candidate.name.lower() or "x64" in candidate.name.lower():
                return candidate
        return candidates[0]

    if system == "darwin":
        dmgs = [a for a in assets if a.name.lower().endswith(".dmg")]
        if arch == "arm64":
            for candidate in dmgs:
                lowered = candidate.name.lower()
                if "arm64" in lowered or "aarch64" in lowered:
                    return candidate
            # Apple Silicon can run x86_64 builds through Rosetta as a fallback.
            for candidate in dmgs:
                if "x86_64" in candidate.name.lower() or "x64" in candidate.name.lower():
                    return candidate
            return None
        for candidate in dmgs:
            lowered = candidate.name.lower()
            if "x86_64" in lowered or "x64" in lowered or "intel" in lowered:
                return candidate
        return None

    return None


def check_for_update(
    current_version: Optional[str] = None,
    timeout: float = REQUEST_TIMEOUT,
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> UpdateCheckResult:
    """Query GitHub Releases and compare with ``current_version`` (default: app)."""
    current = str(current_version or __version__).strip()
    try:
        data = fetch_latest_release(timeout=timeout)
    except error.HTTPError as exc:
        if exc.code == 404:
            return UpdateCheckResult(
                status="up_to_date",
                current_version=current,
                message=tr("尚未发现已发布的版本。"),
            )
        return UpdateCheckResult(
            status="error",
            current_version=current,
            message=tr(
                "更新服务器返回错误（HTTP {}），且未能从 GitHub Release 页面获取更新，请检查网络后重试。"
            ).format(exc.code),
        )
    except error.URLError:
        return UpdateCheckResult(
            status="error",
            current_version=current,
            message=tr("无法连接更新服务器，请检查网络后重试。"),
        )
    except (TimeoutError, OSError, ssl.SSLError):
        return UpdateCheckResult(
            status="error",
            current_version=current,
            message=tr("无法连接更新服务器，请检查网络后重试。"),
        )
    except (ValueError, json.JSONDecodeError):
        return UpdateCheckResult(
            status="error",
            current_version=current,
            message=tr("更新服务器返回的数据无法解析。"),
        )

    if data.get("draft"):
        return UpdateCheckResult(
            status="up_to_date",
            current_version=current,
            message=tr("尚未发现已发布的版本。"),
        )

    tag = str(data.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    if not latest or parse_version(latest) is None:
        return UpdateCheckResult(
            status="error",
            current_version=current,
            message=tr("未获取到有效的版本号信息。"),
        )

    release_url = str(data.get("html_url") or RELEASES_PAGE_URL)
    release_name = str(data.get("name") or tag)
    release_notes = str(data.get("body") or "").strip()
    published_at = str(data.get("published_at") or "")
    assets = _parse_assets(data)
    asset = select_installer_asset(assets, platform_name=platform_name, machine=machine)

    if is_newer_version(latest, current):
        return UpdateCheckResult(
            status="update_available",
            current_version=current,
            latest_version=latest,
            release_url=release_url,
            release_name=release_name,
            release_notes=release_notes,
            published_at=published_at,
            message=tr("发现新版本 v{}（当前 v{}）。").format(latest, current),
            assets=assets,
            asset=asset,
        )
    return UpdateCheckResult(
        status="up_to_date",
        current_version=current,
        latest_version=latest,
        release_url=release_url,
        release_name=release_name,
        release_notes=release_notes,
        published_at=published_at,
        message=tr("当前已是最新版本（v{}）。").format(current),
        assets=assets,
        asset=asset,
    )


def download_update(
    asset: ReleaseAsset,
    destination_dir: Optional[Path] = None,
    progress: Optional[Callable[[int, int], None]] = None,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> Path:
    """Download ``asset`` to a temp folder and return the local file path."""
    filename = Path(asset.name.replace("\\", "/")).name
    if not filename:
        raise UpdateDownloadError(tr("安装包文件名无效。"))
    target_dir = Path(destination_dir or tempfile.mkdtemp(prefix="wfp-update-"))
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / filename
    partial = destination.with_name(destination.name + ".part")
    req = request.Request(
        asset.download_url,
        headers={"User-Agent": f"WordFormatterPro/{__version__}", "Accept": "*/*"},
    )
    try:
        with request.urlopen(req, timeout=timeout, context=_ssl_context()) as response:
            try:
                header_total = int(response.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                header_total = 0
            total = asset.size or header_total
            received = 0
            if progress is not None:
                progress(0, total)
            with open(partial, "wb") as handle:
                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    handle.write(chunk)
                    received += len(chunk)
                    if progress is not None:
                        progress(received, total)
    except error.HTTPError as exc:
        partial.unlink(missing_ok=True)
        raise UpdateDownloadError(tr("下载失败（HTTP {}）。").format(exc.code)) from exc
    except (error.URLError, TimeoutError, OSError, ssl.SSLError) as exc:
        partial.unlink(missing_ok=True)
        raise UpdateDownloadError(tr("下载失败，请检查网络后重试。")) from exc
    if progress is not None and received:
        progress(received, total or received)
    if asset.size and partial.stat().st_size != asset.size:
        partial.unlink(missing_ok=True)
        raise UpdateDownloadError(tr("下载文件不完整，请重试。"))
    partial.replace(destination)
    return destination


def current_app_bundle() -> Optional[Path]:
    """Return the running ``.app`` bundle path on macOS (None when running from source)."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix.lower() == ".app":
            return parent
    return None


def _install_windows(installer: Path) -> UpdateInstallResult:
    flags = 0
    if os.name == "nt":  # pragma: no cover - Windows only
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    args = [
        str(installer),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
        "/SP-",
    ]
    try:
        subprocess.Popen(
            args,
            close_fds=True,
            creationflags=flags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        return UpdateInstallResult(False, tr("无法启动安装程序：{}").format(exc))
    return UpdateInstallResult(True, tr("安装程序已启动，软件将自动完成更新并重新启动。"))


def _spawn_macos_relaunch(target: Path, wait_pid: Optional[int] = None) -> None:
    """Relaunch the updated app *after* the current process has exited.

    Previously the updater ran ``open -n <app>`` straight away while the old
    process was still alive: ``-n`` forces a second instance, so for a moment
    two copies ran from the same bundle and macOS showed two Dock icons (the
    old one lingering from a bundle that had already been replaced/deleted).

    A detached shell now waits for the current PID to disappear and only then
    opens the freshly installed bundle, so exactly one process / Dock tile
    exists at any time.
    """
    pid = int(wait_pid if wait_pid is not None else os.getpid())
    script = (
        'i=0; while kill -0 "$1" 2>/dev/null && [ "$i" -lt 150 ]; do '
        'sleep 0.2; i=$((i + 1)); done; '
        'sleep 0.2; exec open -n "$2"'
    )
    subprocess.Popen(
        ["/bin/sh", "-c", script, "wfp-relaunch", str(pid), str(target)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
    )


def _install_macos(
    dmg_path: Path,
    app_path: Optional[Path] = None,
    relaunch: bool = True,
) -> UpdateInstallResult:
    target = Path(app_path) if app_path is not None else (current_app_bundle() or Path("/Applications/WordFormatterPro.app"))
    mount_dir = Path(tempfile.mkdtemp(prefix="wfp-update-mount-"))
    attached = False
    staged = target.with_name(target.name + ".update")
    backup = target.with_name(target.name + ".backup")
    try:
        subprocess.run(
            [
                "hdiutil",
                "attach",
                "-nobrowse",
                "-quiet",
                "-mountpoint",
                str(mount_dir),
                str(dmg_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        attached = True
        bundles = sorted(p for p in mount_dir.iterdir() if p.suffix.lower() == ".app")
        if not bundles:
            return UpdateInstallResult(False, tr("安装包中没有找到应用程序。"))
        source_app = bundles[0]
        target.parent.mkdir(parents=True, exist_ok=True)
        for stale in (staged, backup):
            if stale.exists():
                shutil.rmtree(stale, ignore_errors=True)
        subprocess.run(
            ["ditto", str(source_app), str(staged)],
            check=True,
            capture_output=True,
            text=True,
        )
        moved_old = False
        if target.exists():
            target.rename(backup)
            moved_old = True
        try:
            staged.rename(target)
        except OSError:
            if moved_old and backup.exists() and not target.exists():
                backup.rename(target)
            raise
        if moved_old:
            shutil.rmtree(backup, ignore_errors=True)
        if relaunch:
            try:
                _spawn_macos_relaunch(target)
            except OSError:
                # 安装本身已完成，重启失败时用户可手动重新打开应用。
                pass
        return UpdateInstallResult(True, tr("更新已完成，软件正在重新启动…"))
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip() if isinstance(exc.stderr, str) else ""
        if detail:
            return UpdateInstallResult(
                False,
                tr("自动安装失败：{}。可点击“前往下载”手动安装。").format(
                    detail.splitlines()[-1][:160]
                ),
            )
        return UpdateInstallResult(False, tr("自动安装失败。可点击“前往下载”手动安装。"))
    except OSError as exc:
        return UpdateInstallResult(False, tr("自动安装失败：{}。可点击“前往下载”手动安装。").format(exc))
    finally:
        if attached:
            subprocess.run(["hdiutil", "detach", str(mount_dir), "-quiet"], capture_output=True)
        shutil.rmtree(mount_dir, ignore_errors=True)
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        try:
            dmg_path.unlink(missing_ok=True)
            dmg_path.parent.rmdir()
        except OSError:
            pass


def install_update(
    installer_path: Path,
    *,
    platform_name: Optional[str] = None,
    app_path: Optional[Path] = None,
    relaunch: bool = True,
) -> UpdateInstallResult:
    """Install a downloaded update file for the current platform."""
    path = Path(installer_path)
    if not path.is_file():
        return UpdateInstallResult(False, tr("未找到已下载的安装包。"))
    system = (platform_name or sys.platform or "").lower()
    if system.startswith("win"):
        return _install_windows(path)
    if system == "darwin":
        return _install_macos(path, app_path=app_path, relaunch=relaunch)
    return UpdateInstallResult(False, tr("当前系统暂不支持自动安装，请前往发布页面手动下载。"))


__all__ = [
    "API_LATEST_RELEASE_URL",
    "API_RELEASES_URL",
    "RELEASES_PAGE_URL",
    "RELEASES_LATEST_PAGE_URL",
    "RELEASES_ATOM_URL",
    "RELEASE_TAG_PAGE_URL",
    "RELEASE_EXPANDED_ASSETS_URL",
    "ReleaseInfo",
    "REQUEST_TIMEOUT",
    "ReleaseAsset",
    "UpdateCheckResult",
    "UpdateInstallResult",
    "UpdateDownloadError",
    "parse_version",
    "is_newer_version",
    "fetch_latest_release",
    "fetch_latest_release_from_pages",
    "fetch_release_assets_from_pages",
    "fetch_releases",
    "fetch_releases_from_atom",
    "select_installer_asset",
    "check_for_update",
    "download_update",
    "install_update",
    "current_app_bundle",
]

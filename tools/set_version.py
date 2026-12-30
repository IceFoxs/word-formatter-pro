#!/usr/bin/env python3
"""按发布版本号自动同步软件版本号到所有派生文件。

版本号唯一来源：``src/wfp/version.py`` 的 ``__version__``。
派生位置（均由本工具写入，保持一致）：

  - ``src/wfp/version.py``                  展示版本号（如 ``3.0.0`` / ``3.1.0-rc.1``）
  - ``pyproject.toml``                      PEP 440 版本号（如 ``3.1.0rc1``）
  - ``packaging/windows/version_info.txt``  Windows 文件版本资源（四元组 + 字符串）
  - ``packaging/windows/installer.iss``     Inno Setup ``#define MyAppVersion``（数值 X.Y.Z）
  - ``README.md``                           已有版本号字样同步替换

用法::

    python tools/set_version.py 3.0.1      # 或 v3.0.1
    python tools/set_version.py --check    # 只校验派生文件是否同步（CI 用）
    python tools/set_version.py --show     # 打印当前版本号

GitHub Actions 在推送 ``v*`` 标签或手动指定 ``version`` 输入时会自动调用本工具。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]

VERSION_PY = Path("src/wfp/version.py")
PYPROJECT = Path("pyproject.toml")
VERSION_INFO = Path("packaging/windows/version_info.txt")
INSTALLER_ISS = Path("packaging/windows/installer.iss")
README = Path("README.md")

_SEMVER_RE = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?"
    r"(?:\+(?P<build>[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?$"
)

_PRE_LABELS = {
    "alpha": "a",
    "a": "a",
    "beta": "b",
    "b": "b",
    "rc": "rc",
    "c": "rc",
    "pre": "rc",
    "preview": "rc",
}


def normalize_version(raw: str) -> str:
    """去掉前缀 v/V 并校验是否为 X.Y.Z[-pre][+build] 形式。"""
    text = str(raw or "").strip()
    if text[:1] in ("v", "V"):
        text = text[1:]
    if not _SEMVER_RE.match(text):
        raise ValueError(f"无效版本号：{raw!r}（应为 X.Y.Z，例如 3.0.1 或 v3.0.1）")
    return text


def numeric_parts(version: str) -> Tuple[int, int, int]:
    match = _SEMVER_RE.match(normalize_version(version))
    assert match is not None
    return int(match.group("major")), int(match.group("minor")), int(match.group("patch"))


def numeric_version(version: str) -> str:
    """Windows 文件版本 / Inno Setup 使用的纯数值版本（X.Y.Z）。"""
    major, minor, patch = numeric_parts(version)
    return f"{major}.{minor}.{patch}"


def pep440_version(version: str) -> str:
    """转换为 PEP 440 版本（供 pyproject.toml 使用）。"""
    normalized = normalize_version(version)
    match = _SEMVER_RE.match(normalized)
    assert match is not None
    base = numeric_version(normalized)
    pre = match.group("pre")
    if not pre:
        return base
    parts = pre.split(".")
    short = _PRE_LABELS.get(parts[0].lower())
    if short is None:
        return base
    digits = "".join(ch for ch in "".join(parts[1:]) if ch.isdigit())
    return f"{base}{short}{int(digits or 0)}"


def _read(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def _sub_once(pattern: str, replacement: str, text: str, *, label: str, flags: int = 0) -> str:
    new_text, count = re.subn(pattern, replacement, text, count=1, flags=flags)
    if count != 1:
        raise ValueError(f"在 {label} 中未找到待替换的版本号位置（pattern={pattern!r}）")
    return new_text


def read_version(root: Optional[Path] = None) -> str:
    """读取 src/wfp/version.py 中的当前版本号。"""
    base = Path(root) if root is not None else ROOT
    text = _read(base / VERSION_PY)
    match = re.search(r'(?m)^__version__\s*=\s*"([^"]+)"', text)
    if not match:
        raise ValueError(f"无法在 {VERSION_PY.as_posix()} 中找到 __version__")
    return match.group(1)


# ------------------------------------------------------------------ 各派生文件


def update_version_py(text: str, version: str) -> str:
    return _sub_once(
        r'(?m)^(__version__\s*=\s*")[^"]*(")',
        lambda m: f"{m.group(1)}{version}{m.group(2)}",
        text,
        label=VERSION_PY.as_posix(),
    )


def update_pyproject(text: str, version: str) -> str:
    return _sub_once(
        r'(?m)^(version\s*=\s*")[^"]*(")',
        lambda m: f"{m.group(1)}{pep440_version(version)}{m.group(2)}",
        text,
        label=PYPROJECT.as_posix(),
    )


def update_version_info(text: str, version: str) -> str:
    major, minor, patch = numeric_parts(version)
    tuple_text = f"({major}, {minor}, {patch}, 0)"
    for key in ("filevers", "prodvers"):
        text = _sub_once(
            rf"({key}=)\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)",
            lambda m, t=tuple_text: f"{m.group(1)}{t}",
            text,
            label=VERSION_INFO.as_posix(),
        )
    for key in ("FileVersion", "ProductVersion"):
        text = _sub_once(
            rf"('{key}', ')[^']*(')",
            lambda m: f"{m.group(1)}{version}{m.group(2)}",
            text,
            label=VERSION_INFO.as_posix(),
        )
    return text


def update_installer_iss(text: str, version: str) -> str:
    return _sub_once(
        r'(#define\s+MyAppVersion\s+")[^"]*(")',
        lambda m: f"{m.group(1)}{numeric_version(version)}{m.group(2)}",
        text,
        label=INSTALLER_ISS.as_posix(),
    )


def update_readme(text: str, old_version: str, new_version: str) -> str:
    if not old_version or old_version == new_version:
        return text
    pattern = rf"(?<![\d.]){re.escape(old_version)}(?![\d.])"
    return re.sub(pattern, new_version, text)


def _expected_files(root: Path, version: str) -> List[Tuple[Path, str]]:
    return [
        (VERSION_PY, update_version_py(_read(root / VERSION_PY), version)),
        (PYPROJECT, update_pyproject(_read(root / PYPROJECT), version)),
        (VERSION_INFO, update_version_info(_read(root / VERSION_INFO), version)),
        (INSTALLER_ISS, update_installer_iss(_read(root / INSTALLER_ISS), version)),
    ]


def apply_version(raw: str, root: Optional[Path] = None) -> str:
    """把发布版本号写入所有派生文件，返回规范化后的版本号。"""
    base = Path(root) if root is not None else ROOT
    version = normalize_version(raw)
    try:
        old_version = read_version(base)
    except Exception:  # noqa: BLE001 - 首次写入时允许旧值缺失
        old_version = ""

    for relative, expected in _expected_files(base, version):
        _write(base / relative, expected)

    readme_path = base / README
    if old_version and old_version != version and readme_path.is_file():
        _write(readme_path, update_readme(_read(readme_path), old_version, version))
    return version


def check_version(root: Optional[Path] = None) -> List[str]:
    """校验所有派生文件是否与 src/wfp/version.py 一致，返回问题列表。"""
    base = Path(root) if root is not None else ROOT
    version = read_version(base)
    problems: List[str] = []
    for relative, expected in _expected_files(base, version):
        if _read(base / relative) != expected:
            problems.append(f"{relative.as_posix()} 未与 {VERSION_PY.as_posix()} 的版本 {version} 同步")
    readme_path = base / README
    if readme_path.is_file():
        pattern = rf"(?<![\d.]){re.escape(version)}(?![\d.])"
        if not re.search(pattern, _read(readme_path)):
            problems.append(f"{README.as_posix()} 中未出现当前版本号 {version}")
    return problems


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="按发布版本号同步软件版本号（version.py / pyproject.toml / Windows 版本资源 / Inno Setup / README）。"
    )
    parser.add_argument("version", nargs="?", help="发布版本号，如 3.0.1 或 v3.0.1")
    parser.add_argument("--check", action="store_true", help="只校验派生文件是否同步，不修改文件")
    parser.add_argument("--show", action="store_true", help="打印当前版本号")
    args = parser.parse_args(argv)

    if args.check:
        problems = check_version()
        if problems:
            for problem in problems:
                print(f"ERROR: {problem}", file=sys.stderr)
            print("提示：运行 python tools/set_version.py <版本号> 以同步版本号。", file=sys.stderr)
            return 1
        print(f"版本号一致：{read_version()}")
        return 0

    if not args.version:
        if args.show:
            print(read_version())
            return 0
        parser.print_help()
        return 2

    try:
        version = apply_version(args.version)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        f"版本号已更新为 {version}（version.py / pyproject.toml / Windows 版本资源 / Inno Setup / README）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

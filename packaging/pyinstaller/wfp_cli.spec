# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the console CLI (single executable, no Qt)."""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PyInstaller.utils.hooks import collect_data_files  # noqa: E402

from wfp.version import __version__  # noqa: E402

a = Analysis(
    [str(ROOT / "packaging" / "entry_cli.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=collect_data_files("docx") + [(str(ROOT / "packaging" / "pyinstaller" / "docx_parts_marker.txt"), "docx/parts")],
    hiddenimports=["wfp.cli"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6", "tkinter", "pytest", "unittest", "lxml.html", "lxml.isoschematron"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="wfp-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

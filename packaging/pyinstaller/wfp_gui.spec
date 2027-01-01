# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the GUI application (macOS .app / Windows onedir)."""

import sys
from pathlib import Path

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

if IS_MAC:
    from PyInstaller.building.osx import BUNDLE  # noqa: F401

ROOT = Path(SPECPATH).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PyInstaller.utils.hooks import collect_data_files  # noqa: E402

from wfp.version import APP_BINARY_BASENAME, APP_NAME, __version__  # noqa: E402

ASSETS = SRC / "wfp" / "ui" / "assets"
LOCALES = SRC / "wfp" / "locales"
ICONS = ROOT / "packaging" / "icons"

datas = [(str(ASSETS), "wfp/ui/assets"), (str(LOCALES), "wfp/locales")]
datas += collect_data_files("docx")
datas.append((str(ROOT / "packaging" / "pyinstaller" / "docx_parts_marker.txt"), "docx/parts"))

excludes = [
    "tkinter",
    "unittest",
    "pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtQuick3D",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtSvgWidgets",
    "PySide6.QtPrintSupport",
    "PySide6.QtDBus",
    "PySide6.QtSerialPort",
    "PySide6.QtWebSockets",
    "PySide6.QtLocation",
    "PySide6.QtSensors",
    "PySide6.QtNfc",
    "PySide6.QtBluetooth",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtHttpServer",
    "PySide6.QtSpatialAudio",
    "PySide6.QtGraphs",
    "PySide6.QtGraphsWidgets",
]

a = Analysis(
    [str(ROOT / "packaging" / "entry_gui.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "wfp.ui.app",
        "wfp.ui.main_window",
        "wfp.ui.markdown_view",
        "wfp.ui.params_panel",
        "wfp.ui.preview_dialog",
        "wfp.ui.retranslate",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe_kwargs = dict(
    name=APP_BINARY_BASENAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
if IS_WIN:
    exe_kwargs["icon"] = str(ICONS / "app.ico")
    exe_kwargs["version"] = str(ROOT / "packaging" / "windows" / "version_info.txt")
elif IS_MAC:
    exe_kwargs["icon"] = str(ICONS / "WordFormatterPro.icns")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    **exe_kwargs,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_BINARY_BASENAME,
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name=f"{APP_BINARY_BASENAME}.app",
        icon=str(ICONS / "WordFormatterPro.icns"),
        bundle_identifier="com.wordformatterpro.desktop",
        version=__version__,
        info_plist={
            "CFBundleName": APP_BINARY_BASENAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "CFBundleDevelopmentRegion": "zh_CN",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSPrincipalClass": "NSApplication",
            "LSMultipleInstancesProhibited": True,
            "NSHumanReadableCopyright": f"Copyright © 2026 {APP_NAME}",
        },
    )

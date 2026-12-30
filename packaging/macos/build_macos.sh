#!/usr/bin/env bash
# Build macOS .app bundle, CLI executable and .dmg installer.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then
  # 允许通过 PYTHON=python 这类命令名指定，或回退到环境中的 python3 / python
  PYTHON="$(command -v "$PYTHON" 2>/dev/null || command -v python3 || command -v python || true)"
fi
if [[ -z "$PYTHON" ]] || ! "$PYTHON" -c "import PySide6, PyInstaller, docx" >/dev/null 2>&1; then
  echo "Missing build dependencies. Run: python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'" >&2
  exit 1
fi

VERSION="$("$PYTHON" -c "import sys; sys.path.insert(0, 'src'); from wfp.version import __version__; print(__version__)")"
ARCH="$(uname -m)"
APP_NAME="WordFormatterPro"
APP_PATH="dist/${APP_NAME}.app"
DMG_PATH="dist/${APP_NAME}-${VERSION}-macOS-${ARCH}.dmg"

echo "==> Generating icons/assets"
"$PYTHON" tools/make_icons.py

echo "==> Writing build info"
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || true)"
BUILD_DATE="$(date +%F)"
printf '{"commit": "%s", "date": "%s"}\n' "$COMMIT" "$BUILD_DATE" > "$ROOT/src/wfp/ui/assets/build_info.json"

echo "==> Building GUI app bundle"
"$PYTHON" -m PyInstaller --noconfirm --clean packaging/pyinstaller/wfp_gui.spec

echo "==> Building CLI executable"
"$PYTHON" -m PyInstaller --noconfirm --clean packaging/pyinstaller/wfp_cli.spec

if [[ ! -d "$APP_PATH" ]]; then
  echo "ERROR: missing $APP_PATH" >&2
  exit 1
fi

echo "==> Code signing"
if [[ -n "${SIGN_IDENTITY:-}" ]]; then
  echo "    using Developer ID: $SIGN_IDENTITY"
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_IDENTITY" "$APP_PATH"
  if [[ -n "${NOTARY_PROFILE:-}" ]]; then
    echo "==> Notarizing (notarytool keychain profile: $NOTARY_PROFILE)"
    ditto -c -k --keepParent "$APP_PATH" "dist/${APP_NAME}.zip"
    xcrun notarytool submit "dist/${APP_NAME}.zip" --keychain-profile "$NOTARY_PROFILE" --wait
    xcrun stapler staple "$APP_PATH"
    rm -f "dist/${APP_NAME}.zip"
  fi
else
  echo "    no SIGN_IDENTITY provided; applying ad-hoc signature"
  codesign --force --deep --sign - "$APP_PATH"
  echo "    note: ad-hoc signed apps require right-click Open on first launch."
fi

echo "==> Building DMG"
STAGE="$ROOT/build/dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -R "$APP_PATH" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "Word Formatter Pro" -srcfolder "$STAGE" -ov -format UDZO "$DMG_PATH" >/dev/null
rm -rf "$STAGE"

echo "==> Done"
echo "    App: $APP_PATH"
echo "    CLI: dist/wfp-cli"
echo "    DMG: $DMG_PATH"
ls -lh "$DMG_PATH" dist/wfp-cli

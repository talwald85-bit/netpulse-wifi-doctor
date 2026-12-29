#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
DIST_DIR="$PROJECT_DIR/dist"
MAC_DIST="$DIST_DIR/macOS"
WIN_DIST="$DIST_DIR/Windows/NetPulse-Windows"
APP_DIR="$MAC_DIST/NetPulse.app"
LEGACY_APP="$DIST_DIR/WiFiDoctor.app"

rm -rf "$MAC_DIST" "$WIN_DIST" "$LEGACY_APP" "$DIST_DIR/NetPulse-Windows.zip" "$DIST_DIR/NetPulse-macOS.zip"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources/app" "$WIN_DIST"

echo "1/6 Generating macOS AppIcon.icns..."
swift "$PROJECT_DIR/Resources/generate_icon.swift" "$APP_DIR/Contents/Resources/AppIcon.icns"

echo "2/6 Copying Info.plist & embedding cross-platform core + UI into NetPulse.app..."
cp "$PROJECT_DIR/Resources/Info.plist" "$APP_DIR/Contents/Info.plist"
cp -R "$PROJECT_DIR/netpulse_core" "$APP_DIR/Contents/Resources/app/netpulse_core"
cp -R "$PROJECT_DIR/ui" "$APP_DIR/Contents/Resources/app/ui"
find "$APP_DIR/Contents/Resources/app" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

echo "3/6 Compiling Universal macOS WKWebView desktop wrapper (arm64 + x86_64)..."
BIN_ARM="$DIST_DIR/NetPulse-arm64"
BIN_X64="$DIST_DIR/NetPulse-x86_64"
swiftc -O -swift-version 5 -target arm64-apple-macosx14.0 \
  -framework AppKit -framework WebKit -framework Foundation \
  "$PROJECT_DIR/macOS/NetPulseDesktop.swift" -o "$BIN_ARM"
swiftc -O -swift-version 5 -target x86_64-apple-macosx14.0 \
  -framework AppKit -framework WebKit -framework Foundation \
  "$PROJECT_DIR/macOS/NetPulseDesktop.swift" -o "$BIN_X64"
lipo -create "$BIN_ARM" "$BIN_X64" -output "$APP_DIR/Contents/MacOS/WiFiDoctor"
rm -f "$BIN_ARM" "$BIN_X64"

echo "4/6 Ad-hoc signing NetPulse.app (and updating WiFiDoctor.app copy)..."
codesign --force --deep --sign - "$APP_DIR"
cp -R "$APP_DIR" "$LEGACY_APP"
codesign --force --deep --sign - "$LEGACY_APP"

echo "5/6 Creating NetPulse-macOS.zip (preserving macOS app bundle & signature)..."
ditto -c -k --sequesterRsrc --keepParent "$APP_DIR" "$DIST_DIR/NetPulse-macOS.zip"

echo "6/6 Building Windows cross-platform package + ZIP..."
cp -R "$PROJECT_DIR/netpulse_core" "$WIN_DIST/netpulse_core"
cp -R "$PROJECT_DIR/ui" "$WIN_DIST/ui"
cp "$PROJECT_DIR/windows/run_windows.py" "$WIN_DIST/run_windows.py"
cp "$PROJECT_DIR/windows/NetPulse.bat" "$WIN_DIST/NetPulse.bat"
cp "$PROJECT_DIR/windows/build_windows_exe.ps1" "$WIN_DIST/build_windows_exe.ps1"
find "$WIN_DIST" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

(cd "$DIST_DIR/Windows" && zip -qr "$DIST_DIR/NetPulse-Windows.zip" "NetPulse-Windows")

echo "SUCCESS!"
file "$APP_DIR/Contents/MacOS/WiFiDoctor"
ls -lh "$DIST_DIR/NetPulse-macOS.zip" "$DIST_DIR/NetPulse-Windows.zip"

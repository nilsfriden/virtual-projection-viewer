#!/bin/bash
# Builds dist/VirtualProjectionViewer.app and dist/VirtualProjectionViewer-macOS.zip.
# Needs the packages in requirements.txt and pyinstaller.
set -e
cd "$(dirname "$0")"
version=$(sed -n 's/^VERSION = "\([0-9.]*\)".*/\1/p' main.py)

python3 -m PyInstaller --noconfirm --windowed --name VirtualProjectionViewer --icon icon.icns \
  --osx-bundle-identifier se.velourfilm.virtualprojectionviewer \
  --add-data "assets:assets" \
  --hidden-import glm \
  --collect-all NDIlib \
  --collect-all imgui_bundle \
  --collect-all moderngl \
  main.py

app=dist/VirtualProjectionViewer.app
plist=$app/Contents/Info.plist

# The oldest macOS that everything in the bundle runs on.
oldest=$(find "$app/Contents" -type f \( -name "*.dylib" -o -name "*.so" \) \
  -exec vtool -show-build {} \; 2>/dev/null | awk '$1 == "minos" {print $2}' | sort -V | tail -1)

set_key() {
  /usr/libexec/PlistBuddy -c "Delete :$1" "$plist" 2>/dev/null || true
  /usr/libexec/PlistBuddy -c "Add :$1 $2 '$3'" "$plist"
}
set_key CFBundleShortVersionString string "$version"
set_key CFBundleName string "Virtual Projection Viewer"
set_key CFBundleDisplayName string "Virtual Projection Viewer"
set_key LSMinimumSystemVersion string "$oldest"
set_key NSHighResolutionCapable bool true
# The file picker runs through Apple events. Without this key macOS refuses them.
set_key NSAppleEventsUsageDescription string "Virtual Projection Viewer uses this to show the file picker when you load a model."
# macOS asks before an app may look for devices on the local network.
set_key NSLocalNetworkUsageDescription string "Virtual Projection Viewer looks for NDI video sources on your network."
plutil -lint "$plist"
codesign --force --deep --sign - "$app"   # the changes above need a new signature
codesign --verify --deep --strict "$app"

rm -f dist/VirtualProjectionViewer-macOS.zip
ditto -c -k --keepParent "$app" dist/VirtualProjectionViewer-macOS.zip   # keeps the links; zip -r would not
echo "v$version for $(uname -m), needs macOS $oldest or later"

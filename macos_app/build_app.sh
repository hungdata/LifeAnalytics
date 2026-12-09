#!/usr/bin/env bash
# =============================================================================
# Clean-Room Native macOS `LifeAnalytics.app` Builder
# Compiles Swift/SwiftUI Menu Bar Agent into `macos_app/dist/LifeAnalytics.app`
# Includes automatic Clang VFS overlay for macOS CommandLineTools 16.x SwiftBridging
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
MODULE_CACHE="${BUILD_DIR}/ModuleCache"
APP_BUNDLE="${SCRIPT_DIR}/dist/LifeAnalytics.app"
MACOS_DIR="${APP_BUNDLE}/Contents/MacOS"
RESOURCES_DIR="${APP_BUNDLE}/Contents/Resources"

mkdir -p "${BUILD_DIR}" "${MODULE_CACHE}" "${MACOS_DIR}" "${RESOURCES_DIR}"
cp -f "${SCRIPT_DIR}/Info.plist" "${APP_BUNDLE}/Contents/Info.plist"

python3 "${SCRIPT_DIR}/generate_icon.py"

VFS_ARGS=()
if [[ -f "/Library/Developer/CommandLineTools/usr/include/swift/module.modulemap" && \
      -f "/Library/Developer/CommandLineTools/usr/include/swift/bridging.modulemap" ]]; then
  printf "// empty\n" > "${BUILD_DIR}/empty.modulemap"
  cat > "${BUILD_DIR}/vfs_overlay.yaml" <<EOF
{
  "version": 0,
  "case-sensitive": "false",
  "roots": [
    {
      "name": "/Library/Developer/CommandLineTools/usr/include/swift",
      "type": "directory",
      "contents": [
        {
          "name": "module.modulemap",
          "type": "file",
          "external-contents": "${BUILD_DIR}/empty.modulemap"
        }
      ]
    }
  ]
}
EOF
  VFS_ARGS=(-vfsoverlay "${BUILD_DIR}/vfs_overlay.yaml")
fi

/usr/bin/swiftc \
  -O \
  -swift-version 5 \
  -module-cache-path "${MODULE_CACHE}" \
  ${VFS_ARGS[@]+"${VFS_ARGS[@]}"} \
  "${SCRIPT_DIR}/Sources/main.swift" \
  -o "${MACOS_DIR}/LifeAnalytics" \
  -framework Cocoa \
  -framework SwiftUI \
  -framework ApplicationServices \
  -framework CoreAudio \
  -framework CoreGraphics \
  -framework CoreServices

/usr/bin/codesign --force --deep --sign - --identifier "io.hungdata.LifeAnalytics" "${APP_BUNDLE}" >/dev/null 2>&1 || true

MACOS_ZIP="${SCRIPT_DIR}/dist/LifeAnalytics-macOS.zip"
/usr/bin/ditto -c -k --sequesterRsrc --keepParent "${APP_BUNDLE}" "${MACOS_ZIP}"
echo "Built native macOS bundle: ${APP_BUNDLE}"
echo "Packaged macOS zip: ${MACOS_ZIP}"

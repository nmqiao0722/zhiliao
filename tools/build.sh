#!/bin/bash
# Build the offline native preview. No Python runtime or account data is bundled.
set -euo pipefail
preview_root="$(cd "$(dirname "$0")/.." && pwd)"
preview_app="$preview_root/dist/智了 Preview.app"
preview_identifier="${ZHILIAO_PREVIEW_BUNDLE_ID:-com.zhiliao.preview.v042}"
if [[ ! "$preview_identifier" =~ ^[A-Za-z][A-Za-z0-9.-]+$ ]]; then
  echo 'ZHILIAO_PREVIEW_BUNDLE_ID must be a valid dotted application identifier.' >&2
  exit 1
fi
if [ "$(uname -s)" != Darwin ]; then
  echo 'The native preview requires macOS 14 or newer and Xcode Command Line Tools.' >&2
  exit 1
fi
if [ -d "$preview_app" ]; then
  # This exact path is a disposable build product created by this script.
  # Start clean so no manually added runtime/account files enter a later preview.
  rm -rf "$preview_app"
fi
mkdir -p "$preview_app/Contents/MacOS" "$preview_app/Contents/Resources"
xcrun swiftc -parse-as-library -swift-version 5 -target arm64-apple-macos14.0 \
  "$preview_root"/Sources/Core/*.swift "$preview_root"/Sources/Desktop/*.swift \
  -framework SwiftUI -framework AppKit -framework Combine -framework Security \
  -o "$preview_app/Contents/MacOS/ZhiliaoPreview"
cp "$preview_root"/Resources/* "$preview_app/Contents/Resources/"
cat > "$preview_app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.zhiliao.preview.v042</string>
<key>CFBundleExecutable</key><string>ZhiliaoPreview</string>
<key>CFBundleName</key><string>智了 Preview</string>
<key>CFBundleDisplayName</key><string>智了 Preview</string>
<key>CFBundleShortVersionString</key><string>0.4.2</string>
<key>CFBundleVersion</key><string>6</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>LSUIElement</key><false/>
<key>NSHighResolutionCapable</key><true/>
<key>NSAppleEventsUsageDescription</key><string>仅在你显式连接并启动本机微信适配器后，按你的选择控制微信。</string>
</dict></plist>
PLIST
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $preview_identifier" "$preview_app/Contents/Info.plist"
/usr/bin/codesign --force --sign - "$preview_app"
/usr/bin/codesign --verify --deep --strict "$preview_app"
printf 'Built offline preview: %s\n' "$preview_app"

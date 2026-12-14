#!/bin/bash
# Build the offline preview, or a separate local Mac test app.
set -euo pipefail
build_root="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$(uname -s)" != Darwin ]; then
  echo 'The native preview requires macOS 14 or newer and Xcode Command Line Tools.' >&2
  exit 1
fi
case "${1:-}" in
  "")
    app_name="智了 Preview"
    bundle_id="${ZHILIAO_PREVIEW_BUNDLE_ID:-com.zhiliao.preview.v010}"
    ;;
  --mac-test)
    if [[ "${RUNTIME_APP:-}" != /* ]]; then
      echo 'Set RUNTIME_APP to the absolute path of the trusted R15 app.' >&2
      exit 1
    fi
    app_name="智了·本机测试版"
    bundle_id="com.zhiliao.mactest.v010"
    ;;
  *)
    echo 'Usage: tools/build.sh [--mac-test]' >&2
    exit 1
    ;;
esac
if [[ ! "$bundle_id" =~ ^[A-Za-z][A-Za-z0-9.-]+$ ]]; then
  echo 'ZHILIAO_PREVIEW_BUNDLE_ID must be a valid dotted application identifier.' >&2
  exit 1
fi
dist="$build_root/dist"
if [[ -L "$dist" ]]; then
  echo 'Refusing to build into a symbolic link.' >&2
  exit 1
fi
mkdir -p "$dist"
stage="$(mktemp -d "$dist/.build.XXXXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
app="$stage/$app_name.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
xcrun swiftc -parse-as-library -swift-version 5 -target arm64-apple-macos14.0 \
  "$build_root"/Sources/Core/*.swift "$build_root"/Sources/Desktop/*.swift \
  -framework SwiftUI -framework AppKit -framework Combine -framework Security \
  -o "$app/Contents/MacOS/ZhiliaoPreview"
cp "$build_root"/Resources/* "$app/Contents/Resources/"
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$bundle_id</string>
<key>CFBundleExecutable</key><string>ZhiliaoPreview</string>
<key>CFBundleName</key><string>$app_name</string>
<key>CFBundleDisplayName</key><string>$app_name</string>
<key>CFBundleShortVersionString</key><string>0.10.0</string>
<key>CFBundleVersion</key><string>13</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>LSUIElement</key><false/>
<key>NSHighResolutionCapable</key><true/>
<key>NSAppleEventsUsageDescription</key><string>仅在你显式连接并启动本机微信适配器后，按你的选择控制微信。</string>
</dict></plist>
PLIST
if [[ "${1:-}" == --mac-test ]]; then
  python3 "$build_root/tools/bundle_test_runtime.py" "$RUNTIME_APP" "$app"
fi
/usr/bin/codesign --force --sign - "$app"
/usr/bin/codesign --verify --deep --strict "$app"
output="$dist/$app_name.app"
# Replace only this generated output, after the new bundle has passed checks.
rm -rf -- "$output"
mv "$app" "$output"
printf 'Built: %s\n' "$output"

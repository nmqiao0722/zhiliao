#!/bin/zsh
set -euo pipefail
TASK_ROOT="${0:A:h:h}"
exec xcodebuild \
  -project "$TASK_ROOT/Mobile/ZhiliaoMobile.xcodeproj" \
  -scheme ZhiliaoMobile -configuration Debug -jobs 1 \
  -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath "$TASK_ROOT/build/mobile-simulator" \
  CODE_SIGNING_ALLOWED=NO 'OTHER_SWIFT_FLAGS=$(inherited) -j1' "$@" build

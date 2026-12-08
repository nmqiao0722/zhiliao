#!/bin/zsh
set -euo pipefail
TASK_ROOT="${0:A:h:h}"
TASK_KIND="${1:-phone}"
if (( $# )); then shift; fi
TASK_SIMULATOR="$("$TASK_ROOT/tools/mobile-simulator.sh" "$TASK_KIND" --fresh)"
TASK_STAMP="$(date +%Y%m%d-%H%M%S)"
trap 'xcrun simctl shutdown "$TASK_SIMULATOR" >/dev/null 2>&1 || true; xcrun simctl delete "$TASK_SIMULATOR" >/dev/null 2>&1 || true' EXIT
# Keep the Simulator host visible for native touch tests. On the local iPadOS
# runtime, headless runs intermittently synthesized touches without actions.
open -a Simulator --args -CurrentDeviceUDID "$TASK_SIMULATOR"
xcodebuild \
  -project "$TASK_ROOT/Mobile/ZhiliaoMobile.xcodeproj" \
  -scheme ZhiliaoMobile -configuration Debug -jobs 1 \
  -destination "platform=iOS Simulator,id=$TASK_SIMULATOR" \
  -derivedDataPath "$TASK_ROOT/build/mobile-simulator" \
  -resultBundlePath "$TASK_ROOT/build/TestResults/$TASK_KIND-$TASK_STAMP.xcresult" \
  -parallel-testing-enabled NO \
  CODE_SIGNING_ALLOWED=NO 'OTHER_SWIFT_FLAGS=$(inherited) -j1' "$@" test

#!/bin/zsh
set -euo pipefail
TASK_ROOT="${0:A:h:h}"
TASK_KIND="${1:-phone}"
TASK_SIMULATOR="$("$TASK_ROOT/tools/mobile-simulator.sh" "$TASK_KIND")"
"$TASK_ROOT/tools/mobile-build.sh"
TASK_STATE="$(xcrun simctl list devices available -j | python3 -c 'import json,sys; uid=sys.argv[1]; print(next(v["state"] for vs in json.load(sys.stdin)["devices"].values() for v in vs if v["udid"]==uid))' "$TASK_SIMULATOR")"
if [[ "$TASK_STATE" != Booted ]]; then xcrun simctl boot "$TASK_SIMULATOR"; fi
xcrun simctl bootstatus "$TASK_SIMULATOR" -b
xcrun simctl install "$TASK_SIMULATOR" "$TASK_ROOT/build/mobile-simulator/Build/Products/Debug-iphonesimulator/ZhiliaoMobile.app"
open -a Simulator --args -CurrentDeviceUDID "$TASK_SIMULATOR"
xcrun simctl launch "$TASK_SIMULATOR" com.zhiliao.mobile.preview.v041

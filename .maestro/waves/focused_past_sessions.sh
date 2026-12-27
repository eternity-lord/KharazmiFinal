#!/usr/bin/env bash
set -euo pipefail
app=com.example.kharazmiadmin
apk_dir="$GITHUB_WORKSPACE/$EDITION/KharazmiAdmin/app/build/outputs/apk"
adb install "$apk_dir/androidTest/debug/app-debug-androidTest.apk"
# Keep the screen unlocked and dismiss system surfaces before Espresso takes focus.
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
adb shell cmd statusbar collapse
adb shell settings put global heads_up_notifications_enabled 0
adb shell settings put secure immersive_mode_confirmations confirmed
printf '%s\n' '<map><string name="SERVER_IP">http://10.0.2.2:18765/</string></map>' |
  adb shell run-as "$app" sh -c "'mkdir -p shared_prefs && cat > shared_prefs/AppConfig.xml'"
adb shell am instrument -w -r -e class "$app.PastSessionsDeviceTest" \
  "$app.test/androidx.test.runner.AndroidJUnitRunner" | tee "$RUNNER_TEMP/gap-evidence/past-sessions.txt"
grep -F 'OK (2 tests)' "$RUNNER_TEMP/gap-evidence/past-sessions.txt"

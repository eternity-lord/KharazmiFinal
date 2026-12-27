#!/usr/bin/env bash
set -euo pipefail
server="$GITHUB_WORKSPACE/$EDITION/Kharazmi_Server"
export DATABASE_URL="sqlite:///$RUNNER_TEMP/gap-ui-only.sqlite3"
export KHARAZMI_UPLOAD_ROOT="$RUNNER_TEMP/gap-upload-fixtures"
export JWT_SECRET_KEY="gap-emulator-$(python -c 'import secrets; print(secrets.token_hex(24))')"
export FCM_SERVER_KEY='' FCM_SERVICE_ACCOUNT_FILE='' FCM_ENDPOINT='' KHARAZMI_UPDATES_ENABLED=0
mkdir -p "$RUNNER_TEMP/gap-evidence"
(
  cd "$server"
  export PYTHONPATH="$server"
  python -c 'import main'
  python "$GITHUB_WORKSPACE/.maestro/gap/seed.py"
  if [[ -n "${APP_TEST_WAVES:-}" ]]; then
    python "$GITHUB_WORKSPACE/.maestro/waves/seed.py"
  fi
  app=main:app
  if [[ "${APP_TEST_SCREEN:-}" == screens11-03 ]]; then
    export PYTHONPATH="$server:$GITHUB_WORKSPACE/.maestro/waves"
    app=guide_test_service:app
  elif [[ "${APP_TEST_WAVES:-}" == focused-controls ]]; then
    export PYTHONPATH="$server:$GITHUB_WORKSPACE/.maestro/waves"
    app=focused_test_service:app
  elif [[ "${APP_TEST_WAVES:-}" == session-counts ]]; then
    export PYTHONPATH="$server:$GITHUB_WORKSPACE/.maestro/waves"
    app=session_counts_test_service:app
  fi
  exec python -m uvicorn "$app" --host 0.0.0.0 --port 18765
) > "$RUNNER_TEMP/gap-ui-server.log" 2>&1 &
service=$!
trap 'kill "$service" 2>/dev/null || true' EXIT
if ! curl -fsS --retry 24 --retry-connrefused --retry-delay 1 'http://127.0.0.1:18765/openapi.json' >/dev/null; then
  tail -40 "$RUNNER_TEMP/gap-ui-server.log"
  exit 1
fi
# A background ANR from the test image's launcher must not cover the app under test.
adb shell settings put global hide_error_dialogs 1
adb shell settings put secure anr_show_background 0
adb shell am force-stop com.google.android.apps.nexuslauncher
adb install "$GITHUB_WORKSPACE/$EDITION/KharazmiAdmin/app/build/outputs/apk/debug/app-debug.apk"
case "${APP_TEST_VIEWPORT:-reference}" in
  reference) size=1080x1920; density=420; font=1.0; rotation=0 ;;
  compact) size=960x1704; density=480; font=1.0; rotation=0 ;;
  tablet) size=1600x2400; density=320; font=1.0; rotation=0 ;;
  landscape) size=1920x1080; density=420; font=1.0; rotation=0 ;;
  *) echo 'Unknown App Test viewport' >&2; exit 2 ;;
esac
adb shell wm size "$size"
adb shell wm density "$density"
adb shell settings put system font_scale "$font"
adb shell wm user-rotation lock "$rotation"
if [[ "${APP_TEST_VIEWPORT:-reference}" != reference ]]; then
  export APP_TEST_EXPECTED_SIZE="$size"
  printf 'App Test viewport: %s pixels, %s dpi, font %s\n' "$APP_TEST_EXPECTED_SIZE" "$density" "$font"
fi
adb shell settings put secure show_ime_with_hard_keyboard 1
python - "$RUNNER_TEMP/GapFixture.png" <<'PYPNG'
import struct
import sys
import zlib
from pathlib import Path

def chunk(kind, payload):
    return struct.pack('!I', len(payload)) + kind + payload + struct.pack('!I', zlib.crc32(kind + payload))

rgb = bytes((179, 132, 31))
Path(sys.argv[1]).write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', 256, 256, 8, 2, 0, 0, 0))
    + chunk(b'IDAT', zlib.compress((b'\0' + rgb * 256) * 256)) + chunk(b'IEND', b''))
PYPNG
adb shell mkdir -p /sdcard/Download
adb push "$RUNNER_TEMP/GapFixture.png" /sdcard/Download/GapFixture.png
adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Download/GapFixture.png
if [[ "${APP_TEST_WAVES:-}" == session-counts ]]; then
  python "$GITHUB_WORKSPACE/.maestro/waves/session_counts_journey.py"
elif [[ "${APP_TEST_WAVES:-}" == focused-controls ]]; then
  if [[ "$APP_TEST_FOCUS_CASE" == past-sessions ]]; then
    bash "$GITHUB_WORKSPACE/.maestro/waves/focused_past_sessions.sh"
  else
    python "$GITHUB_WORKSPACE/.maestro/waves/focused_controls.py"
  fi
elif [[ -n "${APP_TEST_WAVES:-}" ]]; then
  # The app points only at the disposable host via the emulator's special host alias.
  # No cloud messaging credentials exist, and the SMS test does not press Send.
  PYTHONPATH="$GITHUB_WORKSPACE/.maestro/gap" python "$GITHUB_WORKSPACE/.maestro/waves/acceptance.py"
else
  python "$GITHUB_WORKSPACE/.maestro/gap/acceptance.py"
fi

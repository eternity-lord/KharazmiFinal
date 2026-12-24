#!/usr/bin/env bash
set -euo pipefail
server="$GITHUB_WORKSPACE/$EDITION/Kharazmi_Server"
export DATABASE_URL="sqlite:///$RUNNER_TEMP/gap-ui-only.sqlite3"
export KHARAZMI_UPLOAD_ROOT="$RUNNER_TEMP/gap-upload-fixtures"
export JWT_SECRET_KEY="gap-emulator-$(python -c 'import secrets; print(secrets.token_hex(24))')"
export FCM_SERVER_KEY='' FCM_SERVICE_ACCOUNT_FILE='' FCM_ENDPOINT=''
mkdir -p "$RUNNER_TEMP/gap-evidence"
(
  cd "$server"
  export PYTHONPATH="$server"
  python -c 'import main'
  python "$GITHUB_WORKSPACE/.maestro/gap/seed.py"
  exec python -m uvicorn main:app --host 0.0.0.0 --port 18765
) > "$RUNNER_TEMP/gap-ui-server.log" 2>&1 &
service=$!
trap 'kill "$service" 2>/dev/null || true' EXIT
if ! curl -fsS --retry 24 --retry-connrefused --retry-delay 1 'http://127.0.0.1:18765/openapi.json' >/dev/null; then
  tail -40 "$RUNNER_TEMP/gap-ui-server.log"
  exit 1
fi
adb install "$GITHUB_WORKSPACE/$EDITION/KharazmiAdmin/app/build/outputs/apk/debug/app-debug.apk"
adb shell wm size 1080x1920
adb shell wm density 420
adb shell settings put system font_scale 1.0
python "$GITHUB_WORKSPACE/.maestro/gap/acceptance.py"

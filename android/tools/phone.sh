#!/usr/bin/env bash
# phone.sh [setup|store|keyboard|screens|devices|models|writer]...
# Installs the app afresh on a running emulator and runs the tests that need a phone, the way a new user meets it: the
# set-up first, without any permission, and with the real download. Build first:
#
#     ./gradlew :app:assembleDebug :app:assembleDebugAndroidTest
#
# "devices" lets the phone meet a real Sotto and a sync server on this computer, see desktop_for_phone.py. PYTHON is one that can run them.
# OTHER is the ID of another keyboard, already installed, whose microphone key to try. Pictures of the screens end up in build/pictures, or in PICTURES. PHONE names the emulator, and REUSE=1 keeps the app and its model.
set -euo pipefail
cd "$(dirname "$0")/.."
phone=${PHONE:-emulator-5554}
[[ $phone == emulator-* ]] || { echo "Only on an emulator: this deletes the app with everything in it." >&2; exit 2; }
id=$(sed -n 's/^sotto.applicationId=//p' gradle.properties)
apk=app/build/outputs/apk
on() { adb -s "$phone" "$@"; }

if [ -z "${REUSE:-}" ]; then
  on uninstall "$id" >/dev/null 2>&1 || true
  on uninstall "$id.test" >/dev/null 2>&1 || true
fi
on install -r "$apk/debug/app-debug.apk" >/dev/null
on install -r "$apk/androidTest/debug/app-debug-androidTest.apk" >/dev/null
[ -n "${REUSE:-}" ] || on shell rm -rf /data/local/tmp/sotto-pictures

# Android's own keyboard crashes now and then when a test looks at it. Its message would cover everything that follows.
on shell settings put global hide_error_dialogs 1
on shell settings put secure show_ime_with_hard_keyboard 1 # an emulator has one
# A clock and a battery that are the same in every picture.
on shell settings put global sysui_demo_allowed 1
demo() { on shell am broadcast -a com.android.systemui.demo -e command "$@" >/dev/null; }
demo enter; demo clock -e hhmm 0941; demo battery -e level 100 -e plugged false; demo notifications -e visible false; demo network -e satellite hide -e wifi hide -e mobile hide

fails=0
run() {
  echo "== $1"
  local out
  out=$(timeout 600 adb -s "$phone" shell am instrument -w ${OTHER:+-e other "'$OTHER'"} ${KEY:+-e key "'$KEY'"} ${LAPTOP:+-e laptop "'$LAPTOP'"} -e class "$1" "$id.test/androidx.test.runner.AndroidJUnitRunner" | tee /dev/stderr) || true
  grep -q '^OK (' <<<"$out" || fails=1
}
[ $# -gt 0 ] || set -- setup store keyboard screens
for part in "$@"; do
  case $part in
    setup) run sotto.android.SetUpTest ;;
    store) run sotto.android.StoreTest,sotto.core.CleanTest,sotto.core.LearnTest,sotto.core.ListenTest,sotto.core.ParityTest,sotto.core.sync.VectorsTest ;;
    keyboard) run sotto.android.KeyboardTest ;;
    screens) run sotto.android.ScreensTest ;;
    devices)
      port=$(mktemp)
      ${PYTHON:-python3} tools/desktop_for_phone.py "$port" &
      other=$!
      trap 'kill $other 2>/dev/null; wait $other 2>/dev/null; rm -f "$port"' EXIT
      for _ in {1..150}; do [ -s "$port" ] && break; sleep 0.4; done
      on reverse "tcp:$(cat "$port")" "tcp:$(cat "$port")" >/dev/null
      LAPTOP=http://127.0.0.1:$(cat "$port") run sotto.android.DevicesTest
      ;;
    models) run sotto.android.BigModelsTest ;;
    writer) run sotto.android.WriterTest ;;
    *) run "sotto.android.$part" ;;
  esac
done
demo exit
pictures=${PICTURES:-build/pictures}
mkdir -p "$(dirname "$pictures")"
rm -rf "$pictures"
on pull /data/local/tmp/sotto-pictures "$pictures" >/dev/null 2>&1 || true
exit $fails

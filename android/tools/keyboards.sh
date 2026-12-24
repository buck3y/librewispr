#!/usr/bin/env bash
# keyboards.sh
# Do the microphone keys of other keyboards open Sotto? Installs each of them on a running emulator, and presses the key.
# In the list below: how to get to the key, as places on the screen to press or swipe between, or its name. "ask": it wants to know which voice input to use. phone.sh has to have run before, for the app and its model. PHONE names the emulator.
set -uo pipefail
cd "$(dirname "$0")/.."
phone=${PHONE:-emulator-5554}
[[ $phone == emulator-* ]] || { echo "Only on an emulator." >&2; exit 2; }
on() { adb -s "$phone" "$@" </dev/null; } # or it eats the list below
mkdir -p build/keyboards
fails=0
while read -r name part key sha url; do
  apk=build/keyboards/$name.apk
  [ -f "$apk" ] || curl -sSfL -o "$apk" "$url" || { fails=1; continue; }
  echo "$sha  $apk" | sha256sum --check --quiet || { fails=1; continue; }
  on install -r -g "$apk" >/dev/null
  id=
  for _ in {1..20}; do # Android takes a moment to notice it
    id=$(on shell ime list -a -s | tr -d '\r' | grep "$part" | head -1) && break
    sleep 1
  done
  [ -n "$id" ] || { echo "$name isn't in Android's list of keyboards"; fails=1; continue; }
  echo "== $name, $id"
  on shell rm -rf /data/local/tmp/sotto-pictures
  OTHER=$id KEY=$key REUSE=1 PHONE=$phone PICTURES=build/keyboards/pictures/$name tools/phone.sh 'KeyboardTest#theMicrophoneKeyOfAnotherKeyboard' </dev/null || fails=1
  on uninstall "${id%%/*}" >/dev/null
done <<'LIST'
HeliBoard helium314 0.045,0.647;voice 69b2b2fb349934371b1ed2d3569541cc0bda987f8aaf5eb5f5b157961f76de86 https://github.com/Helium314/HeliBoard/releases/download/v4.2/HeliBoard_4.2-release.apk
FlorisBoard florisboard 0.94,0.68 139624e579018e7fb28fc946cd7740096d964d4b97d88f65ffd37e1b23d20de0 https://github.com/florisboard/florisboard/releases/download/v0.5.2/florisboard-0.5.2-stable.apk
Unexpected juloo 0.909,0.907>0.84,0.875;ask 14296902591e5e3c8f9040b3fc8a309d0071cd0fa4085c159f1187a48722881d https://github.com/Julow/Unexpected-Keyboard/releases/download/2.2.1/Unexpected-Keyboard-release.apk
LIST
exit $fails

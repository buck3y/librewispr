#!/usr/bin/env bash
# Runs a command on a display inside a hidden display: nested.sh hands.sh COMMAND...   Keys that are pressed on the outer one, whose name is in
# SOTTO_HANDS, reach the inner one like those of a real keyboard. On a display of its own, pressed keys always look as if a program had pressed them.
set -euo pipefail
n=$((${DISPLAY#:} + 40)) x= wm=
trap 'kill -- -$wm 2>/dev/null; kill $x 2>/dev/null || true' EXIT
Xephyr ":$n" -screen 1200x780 -ac -br -noreset >/dev/null 2>&1 &
x=$!
for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X$n" ] && break; sleep 0.1; done
sleep 0.5
export SOTTO_HANDS=$DISPLAY DISPLAY=:$n
setsid metacity --sm-disable >/dev/null 2>&1 &
wm=$!
sleep 0.7
"$@"

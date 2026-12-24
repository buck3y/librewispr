#!/usr/bin/env bash
# Runs a command on a hidden, throwaway X display, so synthetic keys never reach the real desktop.
# SOTTO_TEST_WM: another window manager than Metacity, such as "muffin --x11 --sm-disable", Cinnamon's.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
n=${SOTTO_TEST_DISPLAY:-97} size=${SOTTO_TEST_SCREEN:-1280x860}
exec 3< <(exec "$here/../../.venv/bin/python" "$here/hidden_parent.py" "$size")
parent=$! wm= x= home=
trap 'kill -- -$wm 2>/dev/null; kill $x $parent 2>/dev/null; [ -z "$home" ] || rm -rf "$home"; true' EXIT  # the window manager's whole group: its message bus would stay behind
read -r id <&3
Xephyr ":$n" -parent "$id" +extension GLX -ac -br -noreset >/dev/null 2>&1 &
x=$!
for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X$n" ] && break; sleep 0.1; done
sleep 0.3
if [ -n "${SOTTO_TEST_WM:-}" ]; then
  home=$(mktemp -d "${TMPDIR:-/tmp}/sotto-wm-XXXX")
  HOME=$home XDG_CONFIG_HOME=$home/config DISPLAY=:$n setsid dbus-run-session $SOTTO_TEST_WM >/dev/null 2>&1 &
  wm=$!
  sleep 4
else
  DISPLAY=:$n setsid dbus-run-session metacity --sm-disable >/dev/null 2>&1 &
  wm=$!
  sleep 0.7
fi
DISPLAY=:$n "$@"

#!/usr/bin/env bash
# Sway: key bindings run `librewispr press` and `librewispr release`, pasting goes through wtype and wl-copy.
. /src/tests/tools/wayland/common.sh
export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman XDG_CURRENT_DESKTOP=sway
cat > /tmp/sway.conf <<C
xwayland enable
bindsym --no-repeat F9 exec $S press
bindsym --release F9 exec $S release
exec sh -c 'env > /tmp/sway.env'
C
sway -c /tmp/sway.conf > /tmp/sway.log 2>&1 &
sleep 2.5
export $(grep -E '^(WAYLAND_DISPLAY|DISPLAY|SWAYSOCK)=' /tmp/sway.env)
$S run --hidden > /tmp/sotto.log 2>&1 &
sleep 3.5
for kind in terminal editor; do
  : > /tmp/box
  if [ $kind = terminal ]; then foot $P /src/tests/tools/ttybox.py /tmp/box > /dev/null 2>&1 & else python3 $W/gtkbox.py /tmp/box > /tmp/gtk.log 2>&1 & fi
  app=$!; sleep 2
  wl-copy ORIGINAL
  wtype -P F9 -s 5600 -p F9
  wait_for /tmp/box report 12
  expect has /tmp/box "report by" "pasted into a Wayland $kind: $(cat /tmp/box)"
  sleep 1.8
  expect "$(wl-paste -n)" ORIGINAL "the clipboard is put back"
  [ $kind = terminal ] && grim /shots/sway.png
  kill $app; sleep 0.5
done
[ -z "$LOG" ] || grep -vE '^$|portal' /tmp/sotto.log | tail -"$LOG"
exit $bad

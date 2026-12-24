#!/usr/bin/env bash
# KDE Plasma, with its panel and clipboard history: the shortcut window, a dictation, the permission to paste, and a second dictation, all by key and mouse.
# Then what is particular to KDE: the clipboard, highlighted text, and shortcuts without keys. Started by run.sh through system.sh.
export XDG_CURRENT_DESKTOP=KDE KDE_FULL_SESSION=true KDE_SESSION_VERSION=6 XDG_MENU_PREFIX=plasma-
R=$XDG_RUNTIME_DIR; . /src/tests/tools/wayland/common.sh; export XDG_RUNTIME_DIR=$R; unset NO_AT_BRIDGE; H="python3 $W/kwinhands.py"; K=Control_L+Alt_L+space
printf '[KDE]\nAnimationDurationFactor=0\n' > $HOME/.config/kdeglobals
sent() { grep -c 'paste: keys sent' /tmp/sotto.log; }
history() { busctl --user call org.kde.klipper /klipper org.kde.klipper.klipper "$@"; }
$P -c "import sys; sys.path.insert(0,'/src'); from sotto.app import install_menu_entry; print('menu entry', install_menu_entry())"
rpm -q kwin plasma-workspace xdg-desktop-portal-kde xdg-desktop-portal | tr '\n' ' '; echo
dbus-update-activation-environment XDG_CURRENT_DESKTOP KDE_FULL_SESSION KDE_SESSION_VERSION XDG_SESSION_TYPE LIBGL_ALWAYS_SOFTWARE XDG_MENU_PREFIX
pipewire > /tmp/pw.log 2>&1 & wireplumber > /tmp/wp.log 2>&1 &
KWIN_WAYLAND_NO_PERMISSION_CHECKS=1 KWIN_SCREENSHOT_NO_PERMISSION_CHECKS=1 kwin_wayland --virtual --width 1280 --height 768 --xwayland --no-lockscreen > /tmp/kwin.log 2>&1 & kwin=$!
for _ in $(seq 100); do [ -S $R/wayland-0 ] && [ -S /tmp/.X11-unix/X0 ] && busctl --user status org.kde.KWin > /dev/null 2>&1 && break; sleep 0.1; done; sleep 1
export WAYLAND_DISPLAY=wayland-0 DISPLAY=:0; dbus-update-activation-environment WAYLAND_DISPLAY DISPLAY; pkill -f xdg-desktop-portal
plasmashell > /tmp/plasma.log 2>&1 &
for _ in $(seq 150); do busctl --user status org.kde.klipper > /dev/null 2>&1 && break; sleep 0.1; done; sleep 2

$S run --hidden > /tmp/sotto.log 2>&1 & app=$!
sleep 5
$H shot /shots/kde-keys.png tap Return wait 1.5
: > /tmp/box; python3 $W/gtkbox.py /tmp/box > /tmp/gtk.log 2>&1 & box=$!
sleep 2.5
$H hold $K 5.6 wait 1.4 shot /shots/kde-offer.png click 747 659 wait 2.5 shot /shots/kde-allow.png tap Return wait 2.5
expect has /tmp/box "report" "once allowed, the text is pasted: $(cat /tmp/box)"
history clearClipboardHistory > /dev/null; magick -size 300x200 xc:red /tmp/red.png; wl-copy -t image/png < /tmp/red.png; sleep 0.5
$H hold $K 5.6 wait 3 shot /shots/kde.png
expect "$(grep -o report /tmp/box | wc -l)" 2 "the next dictation is pasted without asking"
expect "$(timeout 3 wl-paste -t image/png | cksum)" "$(cksum < /tmp/red.png)" "a picture copied in a Wayland app is put back"
expect "$(history getClipboardHistoryMenu | grep -c report)" 0 "dictations stay out of the clipboard history"
expect has $HOME/.config/sotto/config.json '"paste_token": "[^"]' "the permission is remembered"
kill $box $app; wait $app 2> /dev/null

: > /tmp/note.txt; kwrite /tmp/note.txt > /tmp/kwrite.log 2>&1 &
$S run --hidden > /tmp/sotto.log 2>&1 & app=$!
sleep 4; wl-copy ORIGINAL
$H hold $K 5.6 wait 3 shot /shots/kde-kwrite.png tap Control_L+s wait 0.7
expect has /tmp/note.txt report "after a restart, the text goes into KWrite and nothing is asked"
expect "$(timeout 3 wl-paste -n)" ORIGINAL "text copied in a Wayland app is put back"
$H hold $K 5.6 & for _ in $(seq 100); do [ "$(sent)" = 2 ] && break; sleep 0.1; done
sleep 0.2; wl-copy NEWER; wait $!; sleep 2.5
expect "$(timeout 3 wl-paste -n)" NEWER "something copied right after a paste is left alone"
$H click 1050 738 wait 0.7 shot /shots/kde-end.png tap Down tap Return wait 0.7 hold $K 5.6 wait 1.4 shot /shots/kde-ended.png
lines=$(wc -l < /tmp/sotto.log); $H click 747 659 wait 1
[ "$(wc -l < /tmp/sotto.log)" != "$lines" ] || { echo "note the first click on the message didn't arrive"; $H click 747 659; }  # only here, after the tray's menu, and we don't know why yet
$H wait 2.5 shot /shots/kde-again.png
expect "$(grep -c 'notice Copied' /tmp/sotto.log) $(sent)" "1 3" "after End on the Remote Control icon, the text is copied, and pasting can be allowed again"
$H tap Control_L+a wait 0.3 hold Control_L+Alt_L+e 1 wait 1
expect "$(grep -o 'selection: .*' /tmp/sotto.log)" "selection: $(timeout 3 wl-paste --primary -n | wc -m) characters" "highlighted text can be edited"
kill $app; wait $app 2> /dev/null

python3 $W/kdekeys.py forget
$P $W/kdekeys.py watch > /tmp/keys.log 2>&1 &
sleep 2.5; $H shot /shots/kde-refuse.png tap Escape wait 1
expect has /tmp/keys.log "^unset: Dictation has no keys yet" "someone who closes the shortcut window is told where to choose keys"
python3 $W/kdekeys.py choose-f9; $H wait 0.5 hold F9 1 wait 0.5
expect "$(tail -3 /tmp/keys.log | tr '\n' ' ')" "ready: F9 down up " "and once chosen, they work at once"
kill -0 $kwin 2> /dev/null || { bad=1; echo "FAIL KWin stopped"; tail -5 /tmp/kwin.log; }
[ -z "$LOG" ] || grep -vE '^$|portal|level' /tmp/sotto.log | tail -"$LOG"
exit $bad

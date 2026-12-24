#!/usr/bin/env bash
# GNOME: the shortcut window, a dictation, the permission to paste, and a second dictation, all by key and mouse. Started by run.sh through system.sh.
export HOME=/tmp/home XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_TYPE=wayland LIBGL_ALWAYS_SOFTWARE=1
R=$XDG_RUNTIME_DIR; . /src/tests/tools/wayland/common.sh; export XDG_RUNTIME_DIR=$R; unset NO_AT_BRIDGE; H="python3 /src/tests/tools/wayland/hands.py"
gsettings set org.gnome.desktop.interface enable-animations false; gsettings set org.gnome.desktop.interface enable-hot-corners false; gsettings set org.gnome.desktop.notifications show-banners false
$P -c "import sys; sys.path.insert(0,'/src'); from sotto.app import install_menu_entry; print('menu entry', install_menu_entry())"
pipewire > /tmp/pw.log 2>&1 & wireplumber > /tmp/wp.log 2>&1 &
gnome-shell --headless --virtual-monitor 1280x800 --unsafe-mode > /tmp/shell.log 2>&1 &
for _ in $(seq 100); do [ -S $R/wayland-0 ] && busctl --user status org.gnome.Shell > /dev/null 2>&1 && break; sleep 0.1; done; sleep 2.5
export WAYLAND_DISPLAY=wayland-0 DISPLAY=:0; dbus-update-activation-environment WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE 2>/dev/null
for x in $R/.mutter-Xwaylandauth.*; do export XAUTHORITY=$x; done
pkill -f xdg-desktop-portal; sleep 0.5
busctl --user set-property org.gnome.Shell /org/gnome/Shell org.gnome.Shell OverviewActive b false
$S run --hidden > /tmp/sotto.log 2>&1 &
sleep 5
$H shot /shots/gnome-keys.png tap Shift_L+Tab tap Return wait 1.5
: > /tmp/box
python3 $W/gtkbox.py /tmp/box > /tmp/gtk.log 2>&1 &
sleep 2.5
$H hold Control_L+Alt_L+space 5.6 wait 1.4 shot /shots/gnome-offer.png click 747 745 wait 2 click 885 323 wait 0.5 shot /shots/gnome-allow.png click 925 190 wait 2.5
expect has /tmp/box "report" "once allowed, the text is pasted: $(cat /tmp/box)"
: > /tmp/box.before; cp /tmp/box /tmp/box.before
$H hold Control_L+Alt_L+space 5.6 wait 2.5 shot /shots/gnome.png
expect "$(grep -o report /tmp/box | wc -l)" 2 "the next dictation is pasted without asking"
expect "$(grep -c 'clipboard: restoring' /tmp/sotto.log)" 2 "the clipboard is put back"
expect has $HOME/.local/share/sotto/settings.json '"paste_token": "[^"]' "the permission is remembered"
[ -z "$LOG" ] || grep -vE '^$|portal|level' /tmp/sotto.log | tail -"$LOG"
exit $bad

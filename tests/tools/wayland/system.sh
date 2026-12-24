#!/usr/bin/env bash
# Runs as root in the container: a system message bus with a stand-in for the login service, which GNOME and KDE won't start without.
# Then runs the given script as the user with number $1.
uid=$1; shift
usermod -o -u "$uid" tester 2> /dev/null
mkdir -p /run/dbus /run/systemd/seats /run/systemd/sessions /run/systemd/users /run/user/$uid && chown $uid /run/user/$uid && chmod 700 /run/user/$uid
[ ! -e /dev/udmabuf ] || chmod 666 /dev/udmabuf  # this container's own copy: KWin makes its picture buffers with it
dbus-daemon --system --fork
python3 -m dbusmock --system --template logind > /tmp/logind.log 2>&1 &
for _ in $(seq 50); do busctl --system status org.freedesktop.login1 > /dev/null 2>&1 && break; sleep 0.1; done
mock() { dbus-send --system --print-reply --dest=org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.DBus.Mock.$1 "${@:2}" > /dev/null; }
mock AddSeat string:seat0
mock AddUser uint32:$uid string:tester boolean:true
mock AddSession string:c1 string:seat0 uint32:$uid string:tester boolean:true
exec setpriv --reuid "$uid" --regid "$uid" --clear-groups env HOME=/tmp/home XDG_RUNTIME_DIR=/run/user/$uid XDG_SESSION_ID=c1 "$@"

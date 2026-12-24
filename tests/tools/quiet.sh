#!/usr/bin/env bash
# Runs a command with a sound system of its own: one made-up pair of speakers called "sotto_test", and none of the real ones. What is
# played can't be heard, and what is recorded can't come from the real computer. quiet.sh COMMAND...
# PipeWire by default. With SOTTO_TEST_PULSE set, PulseAudio (a folder with an unpacked package, or "yes" for the installed one).
set -euo pipefail
export SOTTO_HOME=${SOTTO_HOME:-/nowhere}  # each test has a folder of its own. One that forgets must not find the real one
if [ -z "${SOTTO_QUIET:-}" ]; then  # a message bus of its own too, which can't start any services: WirePlumber wants one
  d=$(mktemp -d "${TMPDIR:-/tmp}/sotto-quiet-XXXX")
  export SOTTO_QUIET=$d XDG_RUNTIME_DIR=$d GIO_USE_VFS=local XDG_STATE_HOME=$d/state
  trap 'rm -rf "$d"' EXIT
  cat > "$d/bus.conf" <<-'CONF'
	<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>
	<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>
	CONF
  env -u GNOME_KEYRING_CONTROL -u SSH_AUTH_SOCK dbus-run-session --config-file="$d/bus.conf" -- "$0" "$@"; exit $?
fi
d=$SOTTO_QUIET jobs=()
trap 'kill "${jobs[@]}" 2>/dev/null; wait 2>/dev/null' EXIT
if [ -n "${SOTTO_TEST_PULSE:-}" ]; then
  r=${SOTTO_TEST_PULSE%/}/usr; [ -d "$r" ] || r=/usr
  modules=$(dirname "$(find "$r/lib" "$r/lib64" -name module-null-sink.so 2>/dev/null | head -1)")
  LD_LIBRARY_PATH=$(dirname "$(find "$r/lib" "$r/lib64" -name 'libpulsecore-*.so' 2>/dev/null | head -1)"):$modules HOME=$d \
    "$r/bin/pulseaudio" -n --daemonize=no --exit-idle-time=-1 --disable-shm=yes --use-pid-file=no --log-level=error -p "$modules" \
    -L "module-null-sink sink_name=sotto_test rate=48000" -L "module-native-protocol-unix socket=$d/sound auth-anonymous=1" 2>/dev/null &
  jobs+=($!) socket=$d/sound
else
  mkdir -p "$d/pw" "$d/wp"
  cp /usr/share/pipewire/*.conf "$d/pw/"; cp -r /usr/share/wireplumber/* "$d/wp/"
  sed -i '0,/^context.objects = \[/s//&\n    { factory = adapter args = { factory.name = support.null-audio-sink node.name = sotto_test media.class = Audio\/Sink object.linger = true audio.position = [ FL FR ] monitor.channel-volumes = true } }/' "$d/pw/pipewire.conf"
  # No hardware: neither sound cards nor cameras nor Bluetooth.
  rm -f "$d"/wp/main.lua.d/*alsa* "$d"/wp/main.lua.d/*v4l2* "$d"/wp/main.lua.d/*libcamera* "$d"/wp/bluetooth.lua.d/*
  sed -i 's/^\(alsa\|v4l2\|libcamera\)_monitor.enable()//' "$d/wp/main.lua.d/90-enable-all.lua" 2>/dev/null || true
  sed -i '/bluetooth.lua/d' "$d/wp/wireplumber.conf"
  export PIPEWIRE_RUNTIME_DIR=$d PIPEWIRE_CONFIG_DIR=$d/pw WIREPLUMBER_CONFIG_DIR=$d/wp WIREPLUMBER_DATA_DIR=$d/wp PULSE_RUNTIME_PATH=$d/pulse
  pipewire > "$d/pw.log" 2>&1 & jobs+=($!); sleep 0.6
  wireplumber > "$d/wp.log" 2>&1 & jobs+=($!)
  pipewire-pulse > "$d/pp.log" 2>&1 & jobs+=($!) socket=$d/pulse/native
fi
for _ in $(seq 80); do [ -S "$socket" ] && break; sleep 0.1; done
export PULSE_SERVER=unix:$socket
for _ in $(seq 50); do pactl info 2>/dev/null | grep -q "Default Sink: sotto_test" && break; sleep 0.1; done
pactl info | grep -q "Default Sink: sotto_test" || { echo "quiet.sh: the private sound system didn't start" >&2; exit 1; }
"$@"

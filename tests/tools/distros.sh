#!/usr/bin/env bash
# Does the finished AppImage start on other distributions than the one it was built on?
# distros.sh FILE.AppImage MODELS_FOLDER [image...]   (needs Docker)
# With DEB=file.deb, also installs that on the newer Ubuntu and Debian, where its dependencies have to be right.
set -euo pipefail
app=$(readlink -f "$1") models=$(readlink -f "$2"); shift 2
here=$(cd "$(dirname "$0")" && pwd)
images=("$@"); [ ${#images[@]} -gt 0 ] || images=(ubuntu:22.04 ubuntu:24.04 debian:13 fedora:latest archlinux:latest)
work=$(mktemp -d)
chmod 755 "$work"
(cd "$work" && "$app" --appimage-extract > /dev/null)
chmod -R a+rX "$work"
cat > "$work/inside.sh" <<'S'
# Only what any desktop has: a screen, graphics drivers and the basic libraries.
{
if [ -s /sotto.deb ]; then export DEBIAN_FRONTEND=noninteractive; apt-get update -q; cp /sotto.deb /tmp/; apt-get install -qy --no-install-recommends xvfb libgl1-mesa-dri /tmp/sotto.deb
elif command -v apt-get; then export DEBIAN_FRONTEND=noninteractive; apt-get update -q; apt-get install -qy --no-install-recommends xvfb libgl1-mesa-dri libegl1 libgl1 \
  libglib2.0-0 libdbus-1-3 libfontconfig1 libfreetype6 libx11-xcb1 libxkbcommon0 libxcb-shape0 libxcb-xkb1 libxcb-randr0 libxcb-xfixes0 libxcb-sync1 libxcb-shm0 \
  libxcb-render0 libxcb-glx0 pulseaudio-utils fonts-dejavu-core
elif command -v dnf; then dnf install -qy xorg-x11-server-Xvfb mesa-dri-drivers mesa-libGL mesa-libEGL glib2 dbus-libs fontconfig freetype libX11-xcb libxkbcommon pulseaudio-utils dejavu-sans-fonts
elif command -v pacman; then pacman -Sy --noconfirm --needed xorg-server-xvfb mesa glib2 dbus fontconfig freetype2 libx11 libxkbcommon libpulse ttf-dejavu
fi
} > /tmp/setup.log 2>&1 || { tail -5 /tmp/setup.log; exit 3; }
Xvfb :5 -screen 0 1200x800x24 2> /dev/null & sleep 2
DISPLAY=:5 SOTTO_MODELS=/models timeout 90 $([ -s /sotto.deb ] && echo sotto || echo /app/AppRun) selftest /speech.wav
S
pids=() failed=0
[ -z "${DEB:-}" ] || images+=(ubuntu:24.04+deb debian:13+deb)
for image in "${images[@]}"; do
  extra=(); [[ $image != *+deb ]] || extra=(-v "$(readlink -f "$DEB"):/sotto.deb:ro")
  docker run --rm "${extra[@]}" -v "$work/squashfs-root:/app:ro" -v "$models:/models:ro" -v "$here/../data/speech.wav:/speech.wav:ro" -v "$work/inside.sh:/inside.sh:ro" \
    "${image%+deb}" sh /inside.sh > "$work/${image//[:\/]/-}.log" 2>&1 & pids+=($!)
done
for i in "${!images[@]}"; do
  if wait "${pids[$i]}"; then echo "ok   ${images[$i]}"; else failed=1; echo "FAIL ${images[$i]}"; tail -15 "$work/${images[$i]//[:\/]/-}.log"; fi
done
exit $failed

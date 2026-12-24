#!/usr/bin/env bash
# Tries LibreWispr on real Wayland desktops, inside a container: run.sh MODELS_FOLDER [sway gnome kde]   (needs Docker)
cd "$(dirname "$0")/../../.."
models=$(readlink -f "$1"); shift
image=sotto-wayland:$(cksum < tests/tools/wayland/Dockerfile | cut -d' ' -f1)  # a changed recipe makes a new one
docker image inspect "$image" > /dev/null 2>&1 || docker build -q -t "$image" tests/tools/wayland
py=$(dirname "$(dirname "$(dirname "$(readlink -f .venv/bin/python)")")")  # where uv keeps its Pythons
shots=${SOTTO_SHOTS:-$(mktemp -d)}; mkdir -p "$shots"
folders=(); for m in "$models"/*; do folders+=(-v "$(readlink -f "$m"):/models/$(basename "$m"):ro"); done  # they may be links to elsewhere
bad=0
for d in "${@:-sway}"; do
  echo "== $d"
  as=(--user "$(id -u):$(id -g)") start=()
  [ "$d" = sway ] || { as=(); start=(bash /src/tests/tools/wayland/system.sh "$(id -u)" dbus-run-session --); }  # GNOME and KDE need a system message bus
  if [ "$d" = kde ]; then  # without a graphics card KWin draws into these buffers, and crashes at the first window if it has neither
    [ -e /dev/udmabuf ] || { echo "FAIL KDE needs /dev/udmabuf here: sudo modprobe udmabuf"; bad=1; continue; }
    as=(--device /dev/udmabuf)
  fi
  docker run --rm --memory 3g --memory-swap 3g "${as[@]}" -e LOG="$LOG" -v "$PWD:/src:ro" -v "$PWD:$PWD:ro" -v "$py:$py:ro" "${folders[@]}" -v "$shots:/shots" \
    --shm-size 512m "$image" "${start[@]}" bash /src/tests/tools/wayland/$d.sh || bad=1
done
exit $bad

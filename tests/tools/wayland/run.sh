#!/usr/bin/env bash
# Tries Sotto on real Wayland desktops, inside a container: run.sh MODELS_FOLDER [sway gnome kde]   (needs Docker)
cd "$(dirname "$0")/../../.."
models=$(readlink -f "$1"); shift
docker image inspect sotto-wayland > /dev/null 2>&1 || docker build -q -t sotto-wayland tests/tools/wayland
py=$(dirname "$(dirname "$(dirname "$(readlink -f .venv/bin/python)")")")  # where uv keeps its Pythons
shots=${SOTTO_SHOTS:-$(mktemp -d)}; mkdir -p "$shots"
bad=0
for d in "${@:-sway}"; do
  echo "== $d"
  docker run --rm --user "$(id -u):$(id -g)" -e LOG="$LOG" -v "$PWD:/src:ro" -v "$PWD:$PWD:ro" -v "$py:$py:ro" -v "$models:/models:ro" -v "$shots:/shots" \
    --shm-size 512m sotto-wayland bash /src/tests/tools/wayland/$d.sh || bad=1
done
exit $bad

#!/usr/bin/env bash
# Makes the pictures in docs/images from the real app, on a hidden display. Needs ffmpeg, img2webp and cwebp, and SOTTO_MODELS
# pointing at a folder with Cohere Transcribe and Text Edit 2B. Usage: pictures.sh [demo] [pages] [scenes] [art]
set -euo pipefail
cd "$(dirname "$0")/../.."
export OUT=${OUT:-$PWD/build/pictures} SOTTO_TEST_SCREEN=3300x2400
export DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent  # or the app would put its tray icon in the real panel
images=$PWD/docs/images
mkdir -p "$OUT" "$images"
draw() { tests/tools/nested.sh .venv/bin/python tests/tools/pictures.py "$@"; }

for what in ${*:-demo pages scenes art}; do case $what in
  demo) for t in light dark; do
      draw demo $t
      xargs img2webp -loop 0 -min_size -lossless -o "$images/demo-$t.webp" < "$OUT/demo-$t/frames.txt"
      # For people who have asked their system for less movement: the last frame.
      frames=("$OUT/demo-$t"/*.png)
      cwebp -quiet -lossless -m 6 -metadata none "${frames[-1]}" -o "$images/demo-still-$t.webp"
    done ;;
  pages) draw pages ;;
  scenes) draw scenes
    for t in light dark; do cwebp -quiet -m 6 -q 90 -sharp_yuv -resize 2200 0 -metadata none "$OUT/capture-$t.png" -o "$images/capture-$t.webp"; done ;;
  art) draw art
    for f in "$OUT"/art-*.png; do
      name=$(basename "$f" .png); name=${name#art-}
      [ "$name" = social-preview ] || cwebp -quiet -m 6 -q 92 -alpha_q 100 -sharp_yuv -metadata none "$f" -o "$images/$name.webp"
    done
    ffmpeg -loglevel error -y -i "$OUT/art-social-preview.png" -vf scale=1280:640:flags=lanczos -map_metadata -1 "$images/social-preview.png" ;;
esac; done
ls -l "$images"

#!/usr/bin/env bash
# Runs the end-to-end scenarios side by side, one nested display each: e2e.sh SHORT.pcm LONG.pcm [scenario...]
cd "$(dirname "$0")/../.."
short=$1 long=$2; shift 2
n=90
for s in "${@:-hold terminal handsfree cancel down offline}"; do for s in $s; do
  n=$((n + 1)); pcm=$short; speed=1
  [ "$s" = handsfree ] && pcm=$long  # real time, because its latency matters
  log=/tmp/e2e-$s.log term=
  [ "$s" = terminal ] && s=hold term="ghostty --gtk-single-instance=false -e"  # a real terminal, not a text box
  (export SOTTO_TEST_TERMINAL=$term; SOTTO_MIC_SPEED=$speed SOTTO_TEST_DISPLAY=$n SOTTO_TEST_SCREEN=900x600 timeout 50 tests/tools/nested.sh .venv/bin/python tests/tools/e2e.py $s "$pcm" > "$log" 2>&1; echo "exit $?" >> "$log") &
done; done; wait
for f in /tmp/e2e-*.log; do echo "== $(basename "$f" .log)"; grep -hE '^(ok|FAIL|exit [^0]|     \[)' "$f"; done

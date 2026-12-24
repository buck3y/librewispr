# Shared by the Wayland tests. Runs inside the container as an ordinary user.
export XDG_RUNTIME_DIR=/tmp/run HOME=/tmp/home XDG_SESSION_TYPE=wayland LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1 SOTTO_DEBUG=1
mkdir -p -m 700 $XDG_RUNTIME_DIR $HOME/.config/sotto
S=/src/.venv/bin/sotto P=/src/.venv/bin/python W=/src/tests/tools/wayland
tail -c +45 /src/tests/data/speech.wav > /tmp/speech.pcm
cat > $HOME/.config/sotto/config.json <<C
{"setup_done": true, "sounds": false, "cleanup": false, "stt_source": "builtin", "stt_local": "parakeet-small", "mic_command": "$P /src/tests/tools/fake_mic.py /tmp/speech.pcm"${EXTRA_CONFIG:-}}
C
export SOTTO_MODELS=/models
bad=0
expect() { if [ "$1" = "$2" ] || { [ "$1" = has ] && grep -qi "$3" "$2" 2>/dev/null; }; then echo "ok   ${!#}"; else bad=1; echo "FAIL ${!#}"; fi; }
wait_for() { for _ in $(seq $(($3 * 10))); do grep -qi "$2" "$1" 2>/dev/null && return 0; sleep 0.1; done; return 1; }

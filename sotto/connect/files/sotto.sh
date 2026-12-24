#!/bin/sh
# Starts Sotto for the coding agents on this computer. Written by `sotto connect`. When Sotto moves or updates, it corrects this file itself.
if [ "$1" = hook ] && [ ! -e '@STATE@' ] && [ -z "$SSH_CONNECTION" ]; then  # Sotto isn't running: don't keep the agent waiting
  cat > /dev/null
  exit 0
fi
exec @SOTTO@ "$@"

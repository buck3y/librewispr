#!/bin/sh
# Starts LibreWispr for the coding agents on this computer. Written by `librewispr connect`. When LibreWispr moves or updates, it corrects this file itself.
if [ "$1" = hook ] && [ ! -e '@STATE@' ] && [ -z "$SSH_CONNECTION" ]; then  # LibreWispr isn't running: don't keep the agent waiting
  cat > /dev/null
  exit 0
fi
exec @SOTTO@ "$@"

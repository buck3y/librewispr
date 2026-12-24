#!/bin/sh
# LibreWispr's mark for the status line of a coding agent. Written by `librewispr connect`, taken away by `librewispr disconnect`.
# With a command, that command's own line is shown first: your status line stays as it was, and the mark comes after it.
mark= bars=
if { { read -r pid word && read -r _ && read -r bars || [ -n "$word" ]; } < '@STATE@'; } 2>/dev/null && kill -0 "$pid" 2>/dev/null; then
  case $word in
    ready) mark=$(printf '\033[2m@MARK@\033[0m') ;;
    'listening'|'tidying up')
      case $bars in *[[:cntrl:]]*|'') bars='@MARK@' ;; esac
      mark=$(printf '\033[35m%s %s\033[0m' "$bars" "$word") ;;
  esac
fi
sh="sh"; command -v bash >/dev/null 2>&1 && sh="bash"
if [ -z "$1" ]; then
  [ -z "$mark" ] || printf '%s\n' "$mark"
  exit 0
fi
[ -n "$mark" ] || exec "$sh" -c "$1"
line=$("$sh" -c "$1"); code=$?
printf '%s\n' "${line:+$line  }$mark"
exit "$code"

#!/bin/sh
# Installs Sotto Desktop, or brings it up to date. Read it first if you like: it is short, and nothing runs before the last line.
#
#   curl -fsSL ADDRESS/install.sh | sh
#   curl -fsSL ADDRESS/install.sh | sh -s -- --uninstall
#
# It downloads the latest release from GitHub, checks it against the release's SHA256SUMS.txt, and puts it in your home folder:
#   Linux   ~/.local/bin/sotto-desktop (the AppImage), or the .deb with apt if you choose that, which asks for your password
#   macOS   /Applications/Sotto.app, or ~/Applications if you may not write there
# The "sotto" command comes along, in ~/.local/bin. If you have Sotto CLI already, that one stays.
# Then it offers to connect Sotto to your coding agents. It never uses sudo unless you say yes to the .deb.
set -eu

FROM=${SOTTO_FROM:-https://github.com/buck3y/sotto/releases/latest/download}
BIN=$HOME/.local/bin

usage() {
  cat <<'U'
usage: install.sh [--deb | --appimage] [--yes] [--no-connect]
       install.sh --uninstall [--yes]

  --deb, --appimage  Linux: which one, without being asked
  --yes              don't ask anything: the AppImage, and no changes to your coding agents
  --no-connect       don't offer to connect Sotto to your coding agents
  --uninstall        take Sotto away again. Your settings, history and models stay unless you delete them
U
}

say() { printf '%s\n' "$*"; }
stop() { printf 'Sotto: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# Standard input is this script when it comes from curl, so questions go to the terminal itself.
can_ask() { [ -z "$yes" ] && (: < /dev/tty) 2>/dev/null; }
ask() {
  can_ask || return 1
  printf '%s ' "$1" > /dev/tty
  read -r answer < /dev/tty || return 1
  case $answer in [Yy]*) return 0 ;; *) return 1 ;; esac
}

fetch() {  # ADDRESS FILE OPTION-FOR-CURL
  if have curl; then curl -fL --proto '=https,file' --retry 3 "$3" -o "$2" "$1"
  elif have wget; then wget -q -O "$2" "$1"
  else stop "needs curl or wget"; fi
}

checksum() {
  if have sha256sum; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d ' ' -f 1
}

download() {  # ENDING OF THE NAME: finds the file in the release's list, downloads it, and compares it. Sets $file and $version.
  name=$(sed -n "s/^[0-9a-f]* [ *]\\([Ss]otto[-_][0-9][^ ]*$1\\)\$/\\1/p" "$tmp/sums" | head -n 1)
  [ -n "$name" ] || stop "the latest release has no file for this computer. See https://github.com/buck3y/sotto/releases"
  file=$tmp/$name
  say "Downloading $name"
  fetch "$FROM/$name" "$file" --progress-bar
  want=$(sed -n "s/^\\([0-9a-f]\\{64\\}\\) [ *]$name\$/\\1/p" "$tmp/sums")
  [ -n "$want" ] && [ "$(checksum "$file")" = "$want" ] || stop "the download doesn't match its checksum, so it was thrown away. Please try again"
}

latest() { sed -n 's/^[0-9a-f]* [ *][Ss]otto[-_]\([0-9][0-9.]*[0-9]\)[-_].*/\1/p' "$tmp/sums" | head -n 1; }

is_here() {  # COMMAND: is that Sotto, and the latest one already?
  [ -x "$1" ] && "$1" --version 2>/dev/null </dev/null | grep -q -e "^$(latest)\$" -e "Desktop $(latest),"
}

with_apt() { have dpkg-query && dpkg-query -W -f '${Status}' sotto 2>/dev/null | grep -q 'ok installed'; }

linux() {
  case $(uname -m) in x86_64 | amd64) ;; *) stop "there is no build for $(uname -m) yet. You can run it from source: https://github.com/buck3y/sotto/blob/main/docs/install.md" ;; esac
  from_apt=
  if with_apt; then from_apt=1; fi
  if [ -z "$kind" ]; then
    kind=appimage
    if [ -n "$from_apt" ]; then
      kind=deb
    elif have apt-get && [ ! -e "$BIN/sotto-desktop" ] && [ ! -e "$BIN/sotto" ] && ask "Install the .deb with apt? That asks for your password. Otherwise Sotto goes into your home folder. [y/N]"; then
      kind=deb
    fi
  fi
  if [ "$kind" = deb ]; then
    sotto=/usr/bin/sotto
    if is_here $sotto; then say "Sotto $(latest) is already installed."; return; fi
    have apt-get || stop "the .deb needs apt"
    [ -n "$from_apt" ] && [ -n "$yes" ] && stop "Sotto was installed with apt. Run this without --yes to update it, as it needs your password"
    download '_amd64\.deb'
    chmod 755 "$tmp"; chmod 644 "$file"  # apt reads it as another user
    # shellcheck disable=SC2024
    sudo apt-get install -y "$file" < /dev/tty
    return
  fi
  [ -z "$from_apt" ] || stop "Sotto is already installed with apt. Take that away first (sudo apt remove sotto), or run this with --deb"
  sotto=$BIN/sotto-desktop
  if [ -e "$sotto" ] && ! ours "$sotto"; then stop "$sotto is something else. Move it away first"; fi
  if [ ! -e "$sotto" ] && [ ! -L "$BIN/sotto" ] && is_app "$BIN/sotto"; then mv "$BIN/sotto" "$sotto"; fi  # where it was up to 0.6
  if is_here "$sotto"; then bring_command; say "Sotto $(latest) is already installed."; return; fi
  download '-x86_64\.AppImage'
  chmod +x "$file"
  "$file" --version >/dev/null 2>&1 </dev/null || stop "it doesn't start here. AppImages need FUSE: on Debian and Ubuntu, sudo apt install fuse3. To see what is wrong: APPIMAGE_EXTRACT_AND_RUN=1 with the file from https://github.com/buck3y/sotto/releases"
  mkdir -p "$BIN"
  mv -f "$file" "$sotto"
  bring_command
  "$sotto" install >/dev/null 2>&1 </dev/null || say "It couldn't be added to the applications menu. Start it with: sotto-desktop"
}

is_app() {  # is this file an AppImage of Sotto?
  [ "$(head -c 10 "$1" 2>/dev/null | tail -c 2)" = AI ] && "$1" --help 2>/dev/null </dev/null | grep -q '^usage: sotto'
}

ours() { is_app "$1" || grep -q 'Written by the Sotto installer' "$1" 2>/dev/null; }  # or the starter that this script writes

bring_command() {  # the "sotto" command inside the app, unless there is one already
  [ -e "$BIN/sotto" ] || ln -sf "$sotto" "$BIN/sotto"
}

mac() {
  [ "$(sw_vers -productVersion | cut -d . -f 1)" -ge 14 ] || stop "needs macOS 14 or later"
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ]; then chip='-apple-silicon\.dmg'; else chip='-intel\.dmg'; fi  # also right under Rosetta
  apps=/Applications
  [ -w $apps ] || apps=$HOME/Applications
  sotto=$BIN/sotto
  if [ -e "$sotto" ] && ! ours "$sotto"; then mine=''; else mine=1; fi  # Sotto CLI, installed by itself: it stays, and finds the app
  if is_here "$apps/Sotto.app/Contents/MacOS/Sotto"; then say "Sotto $(latest) is already installed."; starter; return; fi
  download "$chip"
  mkdir -p "$apps" "$tmp/disk"
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$tmp/disk" "$file"
  mounted=1
  cp -R "$tmp/disk/Sotto.app" "$apps/.Sotto-new.app"
  hdiutil detach -quiet "$tmp/disk" && mounted=
  if [ -e "$apps/Sotto.app" ]; then
    "$apps/Sotto.app/Contents/MacOS/Sotto" quit >/dev/null 2>&1 </dev/null || true
    mv "$apps/Sotto.app" "$tmp/Sotto-old.app"
  fi
  mv "$apps/.Sotto-new.app" "$apps/Sotto.app"
  starter
}

starter() {
  [ -n "$mine" ] || return 0
  mkdir -p "$BIN"
  printf '#!/bin/sh\n# Written by the Sotto installer.\nexec "%s/Sotto.app/Contents/MacOS/Sotto" "$@"\n' "$apps" > "$sotto"
  chmod +x "$sotto"
}

uninstall() {
  found='' cli=''
  for sotto in "$BIN/sotto" "$BIN/sotto-desktop" /usr/bin/sotto; do
    [ -x "$sotto" ] || continue
    if [ "$sotto" = /usr/bin/sotto ] && ! with_apt; then continue; fi
    if [ "$sotto" = "$BIN/sotto" ] && ! ours "$sotto"; then cli=1; say "$sotto isn't from this installer, so it stays."; continue; fi
    if [ -L "$sotto" ]; then rm -f "$sotto"; continue; fi
    found=1
    if [ -z "$cli" ] && "$sotto" --help </dev/null | grep -q disconnect; then
      "$sotto" disconnect </dev/null || say "Some of your coding agents may still be connected, see above."
    fi
    "$sotto" quit >/dev/null 2>&1 </dev/null || true
    if [ "$sotto" = /usr/bin/sotto ]; then
      can_ask || stop "Sotto was installed with apt. Take it away with: sudo apt remove sotto"
      # shellcheck disable=SC2024
      sudo apt-get remove -y sotto < /dev/tty
    else
      rm -f "$sotto"
    fi
  done
  config=${XDG_CONFIG_HOME:-$HOME/.config} data=${XDG_DATA_HOME:-$HOME/.local/share}
  if [ "$(uname -s)" = Darwin ]; then
    for app in /Applications/Sotto.app "$HOME/Applications/Sotto.app"; do
      if [ -d "$app" ]; then found=1; rm -rf "$app"; fi
    done
    rm -f "$HOME/Library/LaunchAgents/io.github.buck3y.sotto.plist"
    rest="$HOME/Library/Application Support/Sotto"
  else
    rm -f "$data/applications/sotto.desktop" "$data/icons/hicolor/256x256/apps/sotto.png" "$config/autostart/sotto.desktop"
    rest="$data/sotto"
  fi
  [ -n "$found" ] || { say "Sotto isn't installed here."; return; }
  say "Sotto is gone. Everything that's yours is still in ${SOTTO_HOME:-$HOME/.sotto}, and the models are in $rest. Delete those folders if you don't want them any more."
}

main() {
  yes='' kind='' connect=1 remove='' mounted=''
  while [ $# -gt 0 ]; do
    case $1 in
      --yes | -y) yes=1 ;;
      --deb) kind=deb ;;
      --appimage) kind=appimage ;;
      --no-connect) connect='' ;;
      --uninstall) remove=1 ;;
      -h | --help) usage; exit 0 ;;
      *) usage >&2; exit 2 ;;
    esac
    shift
  done
  [ -n "${HOME:-}" ] || stop "HOME isn't set"
  [ "$(id -u)" != 0 ] || [ -n "${SOTTO_AS_ROOT:-}" ] || stop "run this as yourself, without sudo"
  if [ -n "$remove" ]; then uninstall; return; fi
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/sotto-install.XXXXXX")
  trap '[ -z "$mounted" ] || hdiutil detach -quiet "$tmp/disk"; rm -rf "$tmp"' EXIT
  trap 'exit 130' INT TERM HUP
  fetch "$FROM/SHA256SUMS.txt" "$tmp/sums" -sS || stop "couldn't reach GitHub"
  [ -n "$(latest)" ] || stop "the latest release has no list of checksums"
  case $(uname -s) in
    Linux) linux ;;
    Darwin) mac ;;
    MINGW* | MSYS* | CYGWIN*) stop "on Windows, use the installer from https://github.com/buck3y/sotto/releases/latest" ;;
    *) stop "there is no build for $(uname -s)" ;;
  esac
  say "Sotto $(latest) is in $sotto"
  case :$PATH: in *":${sotto%/*}:"*) command=${sotto##*/} ;; *)
    command=$sotto
    say "Your shell doesn't look in ${sotto%/*} yet. Add this to its settings, such as ~/.profile:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
  esac
  if [ -n "$connect" ] && can_ask; then
    say ""
    say "Your coding agents:"
    "$sotto" connect || true  # shows what it would change, and asks
  elif [ -n "$connect" ]; then
    say "To plug it into your coding agents: ${command%-desktop} connect"
  fi
  say ""
  say "Start it from your applications menu, or with: $command"
}

main "$@"

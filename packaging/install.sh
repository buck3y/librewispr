#!/bin/sh
# Installs LibreWispr, or brings it up to date. Read it first if you like: it is short, and nothing runs before the last line.
#
#   curl -fsSL ADDRESS/install.sh | sh
#   curl -fsSL ADDRESS/install.sh | sh -s -- --uninstall
#
# It downloads the latest release from GitHub, checks it against the release's SHA256SUMS.txt, and puts it in your home folder:
#   Linux   ~/.local/bin/librewispr (the AppImage), or the .deb with apt if you choose that, which asks for your password
#   macOS   /Applications/LibreWispr.app, or ~/Applications if you may not write there, and a "librewispr" command in ~/.local/bin
# Then it offers to connect LibreWispr to your coding agents. It never uses sudo unless you say yes to the .deb.
set -eu

FROM=${SOTTO_FROM:-https://github.com/librewispr-org/librewispr-app/releases/latest/download}
BIN=$HOME/.local/bin

usage() {
  cat <<'U'
usage: install.sh [--deb | --appimage] [--yes] [--no-connect]
       install.sh --uninstall [--yes]

  --deb, --appimage  Linux: which one, without being asked
  --yes              don't ask anything: the AppImage, and no changes to your coding agents
  --no-connect       don't offer to connect LibreWispr to your coding agents
  --uninstall        take LibreWispr away again. Your settings, history and models stay unless you delete them
U
}

say() { printf '%s\n' "$*"; }
stop() { printf 'LibreWispr: %s\n' "$*" >&2; exit 1; }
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
  name=$(sed -n "s/^[0-9a-f]* [ *]\\([Ll]ibre[Ww]ispr[-_][0-9][^ ]*$1\\)\$/\\1/p" "$tmp/sums" | head -n 1)
  [ -n "$name" ] || stop "the latest release has no file for this computer. See https://github.com/librewispr-org/librewispr-app/releases"
  file=$tmp/$name
  say "Downloading $name"
  fetch "$FROM/$name" "$file" --progress-bar
  want=$(sed -n "s/^\\([0-9a-f]\\{64\\}\\) [ *]$name\$/\\1/p" "$tmp/sums")
  [ -n "$want" ] && [ "$(checksum "$file")" = "$want" ] || stop "the download doesn't match its checksum, so it was thrown away. Please try again"
}

latest() { sed -n 's/^[0-9a-f]* [ *][Ll]ibre[Ww]ispr[-_]\([0-9][0-9.]*[0-9]\)[-_].*/\1/p' "$tmp/sums" | head -n 1; }

is_here() {  # COMMAND: is that LibreWispr, and the latest one already?
  [ -x "$1" ] && [ "$("$1" --version 2>/dev/null </dev/null)" = "$(latest)" ]
}

# It was called Sotto until 0.9, also as a package.
with_apt() {
  for package in librewispr sotto; do
    if have dpkg-query && dpkg-query -W -f '${Status}' $package 2>/dev/null | grep -q 'ok installed'; then return 0; fi
  done
  return 1
}

linux() {
  case $(uname -m) in x86_64 | amd64) ;; *) stop "there is no build for $(uname -m) yet. You can run it from source: https://github.com/librewispr-org/librewispr-app/blob/main/docs/install.md" ;; esac
  from_apt=
  if with_apt; then from_apt=1; fi
  if [ -z "$kind" ]; then
    kind=appimage
    if [ -n "$from_apt" ]; then
      kind=deb
    elif have apt-get && [ ! -e "$BIN/librewispr" ] && [ ! -e "$BIN/sotto" ] && ask "Install the .deb with apt? That asks for your password. Otherwise LibreWispr goes into your home folder. [y/N]"; then
      kind=deb
    fi
  fi
  if [ "$kind" = deb ]; then
    app=/usr/bin/librewispr
    if is_here $app; then say "LibreWispr $(latest) is already installed."; return; fi
    have apt-get || stop "the .deb needs apt"
    [ -n "$from_apt" ] && [ -n "$yes" ] && stop "LibreWispr was installed with apt. Run this without --yes to update it, as it needs your password"
    download '_amd64\.deb'
    chmod 755 "$tmp"; chmod 644 "$file"  # apt reads it as another user
    # shellcheck disable=SC2024
    sudo apt-get install -y "$file" < /dev/tty
    restart
    return
  fi
  [ -z "$from_apt" ] || stop "LibreWispr is already installed with apt. Take that away first (sudo apt remove $package), or run this with --deb"
  app=$BIN/librewispr
  if [ -e "$app" ] && ! ours "$app"; then stop "$app is something else. Move it away first"; fi
  if is_here "$app"; then say "LibreWispr $(latest) is already installed."; return; fi
  download '-x86_64\.AppImage'
  chmod +x "$file"
  "$file" --version >/dev/null 2>&1 </dev/null || stop "it doesn't start here. AppImages need FUSE: on Debian and Ubuntu, sudo apt install fuse3. To see what is wrong: APPIMAGE_EXTRACT_AND_RUN=1 with the file from https://github.com/librewispr-org/librewispr-app/releases"
  mkdir -p "$BIN"
  mv -f "$file" "$app"
  old_name
  "$app" install >/dev/null 2>&1 </dev/null || say "It couldn't be added to the applications menu. Start it with: librewispr"
  restart
}

restart() {  # the old version goes on running, and starting the new one would only show the window of the old one
  "$app" quit >/dev/null 2>&1 </dev/null || return 0  # it isn't running
  n=0
  while "$app" quit >/dev/null 2>&1 </dev/null; do
    n=$((n + 1))
    [ $n -lt 20 ] || { say "The old version is still running. Quit it, and start LibreWispr again."; return 0; }
    sleep 0.5
  done
  again=1
  say "LibreWispr was running, so the new version is started. If it was recording, that recording has ended and is saved."
  if have setsid; then setsid "$app" --hidden >/dev/null 2>&1 </dev/null &
  else nohup "$app" --hidden >/dev/null 2>&1 </dev/null & fi
}

old_name() {  # whoever had it as "sotto" can go on using that command
  if [ -e "$BIN/sotto" ] && ours "$BIN/sotto"; then ln -sf librewispr "$BIN/sotto"; fi
}

ours() {  # is this file an AppImage of LibreWispr, or the starter that this script writes?
  if [ "$(head -c 10 "$1" 2>/dev/null | tail -c 2)" = AI ]; then "$1" --help 2>/dev/null </dev/null | grep -qE '^usage: (librewispr|sotto)'
  else grep -q 'Written by the LibreWispr installer' "$1" 2>/dev/null; fi
}

mac() {
  [ "$(sw_vers -productVersion | cut -d . -f 1)" -ge 14 ] || stop "needs macOS 14 or later"
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ]; then chip='-apple-silicon\.dmg'; else chip='-intel\.dmg'; fi  # also right under Rosetta
  apps=/Applications
  [ -w $apps ] || apps=$HOME/Applications
  app=$BIN/librewispr
  if is_here "$apps/LibreWispr.app/Contents/MacOS/LibreWispr"; then say "LibreWispr $(latest) is already installed."; starter; return; fi
  if [ -e "$app" ] && ! ours "$app"; then stop "$app is something else. Move it away first"; fi
  download "$chip"
  mkdir -p "$apps" "$tmp/disk"
  hdiutil attach -quiet -nobrowse -readonly -mountpoint "$tmp/disk" "$file"
  mounted=1
  new=$apps/.LibreWispr-new.app half=$apps/.LibreWispr-new.app
  rm -rf "$new"  # one that was cut off while it was being copied: cp would put this one inside it
  cp -R "$tmp/disk/LibreWispr.app" "$new"
  half=
  hdiutil detach -quiet "$tmp/disk" && mounted=
  if [ -e "$apps/LibreWispr.app" ]; then
    "$apps/LibreWispr.app/Contents/MacOS/LibreWispr" quit >/dev/null 2>&1 </dev/null || true
    mv "$apps/LibreWispr.app" "$tmp/LibreWispr-old.app"
  fi
  mv "$new" "$apps/LibreWispr.app"
  if [ "$(defaults read "$apps/Sotto.app/Contents/Info" CFBundleIdentifier 2>/dev/null)" = io.github.buck3y.sotto ]; then  # the same program under its old name
    "$apps/Sotto.app/Contents/MacOS/Sotto" quit >/dev/null 2>&1 </dev/null || true
    mv "$apps/Sotto.app" "$tmp/Sotto-old.app"
  fi
  starter
}

starter() {
  mkdir -p "$BIN"
  printf '#!/bin/sh\n# Written by the LibreWispr installer.\nexec "%s/LibreWispr.app/Contents/MacOS/LibreWispr" "$@"\n' "$apps" > "$app"
  chmod +x "$app"
  old_name
}

uninstall() {
  found=
  for app in "$BIN/librewispr" "$BIN/sotto" /usr/bin/librewispr /usr/bin/sotto; do
    if [ -L "$app" ] && [ ! -e "$app" ] && [ "${app%/*}" = "$BIN" ]; then rm -f "$app"; continue; fi  # the old name of what has just gone
    [ -x "$app" ] || continue
    if [ "${app%/*}" = /usr/bin ] && ! with_apt; then continue; fi
    if [ "${app%/*}" = "$BIN" ] && ! ours "$app"; then say "$app isn't from this installer, so it stays."; continue; fi
    found=1
    if "$app" --help </dev/null | grep -q disconnect; then
      "$app" disconnect </dev/null || say "Some of your coding agents may still be connected, see above."
    fi
    "$app" quit >/dev/null 2>&1 </dev/null || true
    if [ "${app%/*}" = /usr/bin ]; then
      can_ask || stop "LibreWispr was installed with apt. Take it away with: sudo apt remove $package"
      # shellcheck disable=SC2024
      sudo apt-get remove -y $package < /dev/tty
    else
      rm -f "$app"
    fi
  done
  config=${XDG_CONFIG_HOME:-$HOME/.config} data=${XDG_DATA_HOME:-$HOME/.local/share}
  if [ "$(uname -s)" = Darwin ]; then
    for bundle in /Applications/LibreWispr.app "$HOME/Applications/LibreWispr.app"; do
      if [ -d "$bundle" ]; then found=1; rm -rf "$bundle"; fi
    done
    rm -f "$HOME/Library/LaunchAgents/io.github.buck3y.sotto.plist"
    rest="$HOME/Library/Application Support/LibreWispr"
  else
    rm -f "$data/applications/sotto.desktop" "$data/icons/hicolor/256x256/apps/sotto.png" "$config/autostart/sotto.desktop"
    name=librewispr
    if [ -d "$data/sotto" ]; then name=sotto; fi  # from before the new name
    rest="$config/$name and $data/$name"
  fi
  [ -n "$found" ] || { say "LibreWispr isn't installed here."; return; }
  say "LibreWispr is gone. Your settings, history and models are still in $rest. Delete those folders if you don't want them any more."
}

main() {
  yes='' kind='' connect=1 remove='' mounted='' half='' again=''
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
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/librewispr-install.XXXXXX")
  trap '[ -z "$mounted" ] || hdiutil detach -quiet "$tmp/disk"; rm -rf "$tmp" ${half:+"$half"}' EXIT
  trap 'exit 130' INT TERM HUP
  fetch "$FROM/SHA256SUMS.txt" "$tmp/sums" -sS || stop "couldn't reach GitHub"
  [ -n "$(latest)" ] || stop "the latest release has no list of checksums"
  case $(uname -s) in
    Linux) linux ;;
    Darwin) mac ;;
    MINGW* | MSYS* | CYGWIN*) stop "on Windows, use the installer from https://github.com/librewispr-org/librewispr-app/releases/latest" ;;
    *) stop "there is no build for $(uname -s)" ;;
  esac
  say "LibreWispr $(latest) is in $app"
  case :$PATH: in *":${app%/*}:"*) command=librewispr ;; *)
    command=$app
    say "Your shell doesn't look in ${app%/*} yet. Add this to its settings, such as ~/.profile:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
  esac
  if [ -n "$connect" ] && can_ask; then
    say ""
    say "Your coding agents:"
    "$app" connect || true  # shows what it would change, and asks
  elif [ -n "$connect" ]; then
    say "To plug it into your coding agents: $command connect"
  fi
  [ -z "$again" ] || return 0
  say ""
  say "Start it from your applications menu, or with: $command"
}

main "$@"

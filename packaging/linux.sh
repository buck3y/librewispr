#!/usr/bin/env bash
# dist/sotto -> release/Sotto-VERSION-x86_64.AppImage and release/sotto_VERSION_amd64.deb
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -nE 's/.*"(.+)".*/\1/p' sotto/__init__.py)
mkdir -p release
desktop() { printf '[Desktop Entry]\nType=Application\nName=Sotto\nComment=Talk instead of typing\nExec=sotto-desktop\nIcon=sotto\nCategories=Utility;AudioVideo;\nStartupWMClass=sotto\nTerminal=false\n'; }

deb=build/deb
rm -rf $deb && mkdir -p $deb/DEBIAN $deb/opt $deb/usr/{bin,share/{applications,icons/hicolor/256x256/apps,doc/sotto}}
cp -a dist/sotto $deb/opt/sotto
ln -s /opt/sotto/sotto $deb/usr/bin/sotto-desktop
ln -s /opt/sotto/sotto $deb/usr/bin/sotto  # the CLI that comes along
desktop > $deb/usr/share/applications/sotto.desktop
cp build/icon-256.png $deb/usr/share/icons/hicolor/256x256/apps/sotto.png
printf 'Sotto is free software under the GNU GPL, version 3 or later.\nSee /usr/share/common-licenses/GPL-3. Bundled fonts: SIL OFL, see /opt/sotto/_internal/sotto/ui/fonts.\n' > $deb/usr/share/doc/sotto/copyright
cat > $deb/DEBIAN/control <<C
Package: sotto
Version: $version
Section: utils
Priority: optional
Architecture: amd64
Maintainer: Sotto contributors <38797610+buck3y@users.noreply.github.com>
Installed-Size: $(du -sk $deb/opt | cut -f1)
Depends: libc6 (>= 2.35), libstdc++6, libglib2.0-0, libegl1, libgl1, libx11-6, libx11-xcb1, libfreetype6, libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libdbus-1-3, libfontconfig1, pulseaudio-utils | pipewire-bin
Homepage: https://github.com/buck3y/sotto
Description: Talk instead of typing, in any app
 Clear transcription at the press of a key, typed wherever your cursor is.
 Speech recognition runs on your own computer.
C
chmod -R u+rwX,go+rX,go-w $deb
dpkg-deb --root-owner-group -Zxz --build $deb "release/sotto_${version}_amd64.deb"

dir=build/Sotto.AppDir
rm -rf $dir && mkdir -p $dir/usr/lib
cp -a dist/sotto $dir/usr/lib/sotto
desktop > $dir/sotto.desktop
cp build/icon-256.png $dir/sotto.png
printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/lib/sotto/sotto" "$@"\n' > $dir/AppRun
chmod +x $dir/AppRun
tool=${APPIMAGETOOL:-build/appimagetool}
[ -x "$tool" ] || { curl -fsSL -o "$tool" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage && chmod +x "$tool"; }
ARCH=x86_64 "$tool" --appimage-extract-and-run --no-appstream $dir "release/Sotto-$version-x86_64.AppImage"
ls -l release

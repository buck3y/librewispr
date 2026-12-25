#!/usr/bin/env bash
# dist/sotto -> release/LibreWispr-VERSION-x86_64.AppImage and release/librewispr_VERSION_amd64.deb
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -nE 's/.*"(.+)".*/\1/p' sotto/__init__.py)
mkdir -p release
desktop() { printf '[Desktop Entry]\nType=Application\nName=LibreWispr\nComment=Talk instead of typing\nExec=librewispr\nIcon=sotto\nCategories=Utility;AudioVideo;\nStartupWMClass=sotto\nTerminal=false\n'; }

deb=build/deb
rm -rf $deb && mkdir -p $deb/DEBIAN $deb/opt $deb/usr/{bin,share/{applications,icons/hicolor/256x256/apps,doc/librewispr,polkit-1/actions}}
cp -a dist/sotto $deb/opt/sotto
# It was called Sotto until 0.9. The folder and the old command stay, because shortcuts, autostart and coding agents point there.
ln -s /opt/sotto/sotto $deb/usr/bin/librewispr
ln -s /opt/sotto/sotto $deb/usr/bin/sotto
desktop > $deb/usr/share/applications/sotto.desktop
cp build/icon-256.png $deb/usr/share/icons/hicolor/256x256/apps/sotto.png
cp packaging/org.librewispr.update.policy $deb/usr/share/polkit-1/actions/
printf 'LibreWispr is free software under the GNU GPL, version 3 or later.\nSee /usr/share/common-licenses/GPL-3. Bundled fonts: SIL OFL, see /opt/sotto/_internal/sotto/ui/fonts.\n' > $deb/usr/share/doc/librewispr/copyright
cat > $deb/DEBIAN/control <<C
Package: librewispr
Provides: sotto
Conflicts: sotto
Replaces: sotto
Version: $version
Section: utils
Priority: optional
Architecture: amd64
Maintainer: LibreWispr contributors <38797610+buck3y@users.noreply.github.com>
Installed-Size: $(du -sk $deb/opt | cut -f1)
Depends: libc6 (>= 2.35), libstdc++6, libglib2.0-0, libegl1, libgl1, libx11-6, libx11-xcb1, libfreetype6, libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libdbus-1-3, libfontconfig1, pulseaudio-utils | pipewire-bin
Homepage: https://github.com/librewispr-org/librewispr-app
Description: Talk instead of typing, in any app
 Clear transcription at the press of a key, typed wherever your cursor is.
 Speech recognition runs on your own computer.
C
chmod -R u+rwX,go+rX,go-w $deb
dpkg-deb --root-owner-group -Zxz --build $deb "release/librewispr_${version}_amd64.deb"

dir=build/LibreWispr.AppDir
rm -rf $dir && mkdir -p $dir/usr/lib
cp -a dist/sotto $dir/usr/lib/sotto
desktop > $dir/sotto.desktop
cp build/icon-256.png $dir/sotto.png
printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/lib/sotto/sotto" "$@"\n' > $dir/AppRun
chmod +x $dir/AppRun
tool=${APPIMAGETOOL:-build/appimagetool}
[ -x "$tool" ] || { curl -fsSL -o "$tool" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage && chmod +x "$tool"; }
ARCH=x86_64 "$tool" --appimage-extract-and-run --no-appstream $dir "release/LibreWispr-$version-x86_64.AppImage"
ls -l release

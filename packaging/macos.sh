#!/usr/bin/env bash
# dist/LibreWispr.app -> release/LibreWispr-VERSION-ARCH.dmg
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -nE 's/.*"(.+)".*/\1/p' sotto/__init__.py)
arch=$(uname -m); [ "$arch" = arm64 ] && arch=apple-silicon || arch=intel
mkdir -p release build/dmg
# Signed for real when a certificate is set up, otherwise "ad hoc", which macOS asks the user to confirm.
codesign --force --deep --sign "${MACOS_IDENTITY:--}" dist/LibreWispr.app
codesign --verify --deep dist/LibreWispr.app
cp -R dist/LibreWispr.app build/dmg/
ln -sf /Applications build/dmg/Applications
for try in 1 2 3; do  # hdiutil is sometimes busy on CI machines
  hdiutil create -volname LibreWispr -srcfolder build/dmg -ov -format UDZO "release/LibreWispr-$version-$arch.dmg" && break || sleep 5
done
ls -l release

#!/usr/bin/env bash
# dist/Sotto.app -> release/Sotto-VERSION-ARCH.dmg
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -nE 's/.*"(.+)".*/\1/p' sotto/__init__.py)
arch=$(uname -m); [ "$arch" = arm64 ] && arch=apple-silicon || arch=intel
mkdir -p release build/dmg
# Signed for real when a certificate is set up, otherwise "ad hoc", which macOS asks the user to confirm.
codesign --force --deep --sign "${MACOS_IDENTITY:--}" dist/Sotto.app
codesign --verify --deep dist/Sotto.app
cp -R dist/Sotto.app build/dmg/
ln -sf /Applications build/dmg/Applications
for try in 1 2 3; do  # hdiutil is sometimes busy on CI machines
  hdiutil create -volname Sotto -srcfolder build/dmg -ov -format UDZO "release/Sotto-$version-$arch.dmg" && break || sleep 5
done
ls -l release

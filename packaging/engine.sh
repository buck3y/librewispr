#!/usr/bin/env bash
# dist/sotto-engine -> release/sotto-engine-VERSION-SYSTEM-CHIP.tar.gz, which the CLI's setup fetches
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -nE 's/.*"(.+)".*/\1/p' sotto/__init__.py)
case $(uname -s) in
  Darwin) system=macos what=sotto-engine.app
    codesign --force --deep --sign "${MACOS_IDENTITY:--}" dist/sotto-engine.app ;;
  Linux) system=linux what='' ;;
  *) system=windows what='' ;;
esac
chip=$(uname -m); [ "$chip" != aarch64 ] || chip=arm64
mkdir -p release build/engine/sotto-engine
# Always sotto-engine/… inside, whatever the system calls its programs.
if [ -n "$what" ]; then cp -R "dist/$what" build/engine/sotto-engine/; else cp -R dist/sotto-engine/. build/engine/sotto-engine/; fi
tar -czf "release/sotto-engine-$version-$system-$chip.tar.gz" -C build/engine sotto-engine
ls -l release/sotto-engine-*

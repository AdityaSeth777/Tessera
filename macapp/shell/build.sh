#!/bin/bash
# Builds the Tessera.app shell executable (Contents/MacOS/Tessera) for one architecture.
#
#   macapp/shell/build.sh <arm64|x86_64> <out-binary>
#
# Needs only the Command Line Tools (swiftc + macOS SDK); no Xcode project. The result targets
# macOS 13.0 and is unsigned (the bundle script signs the whole app, inside-out).
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 <arm64|x86_64> <out-binary>" >&2
  exit 2
fi
arch=$1
out=$2
case "$arch" in
  arm64|x86_64) ;;
  *) echo "error: arch must be arm64 or x86_64, not '$arch'" >&2; exit 2 ;;
esac

here=$(cd "$(dirname "$0")" && pwd)
sdk=$(xcrun --sdk macosx --show-sdk-path)
mkdir -p "$(dirname "$out")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

xcrun swiftc \
  -O -whole-module-optimization \
  -swift-version 5 \
  -sdk "$sdk" \
  -target "$arch-apple-macos13.0" \
  -module-name Tessera \
  -module-cache-path "$tmp/module-cache" \
  -framework AppKit -framework WebKit -framework ServiceManagement -framework UniformTypeIdentifiers \
  -Xlinker -dead_strip \
  -o "$out" \
  "$here/main.swift"

strip -x "$out"

# Fail loudly if anything would stop the app launching on macOS 13.
minos=$(xcrun vtool -show-build "$out" | awk '/minos/ {print $2; exit}')
built_arch=$(xcrun lipo -archs "$out")
if [ "$built_arch" != "$arch" ]; then
  echo "error: built $built_arch, expected $arch" >&2
  exit 1
fi
if [ "$minos" != "13.0" ]; then
  echo "error: minos is $minos, expected 13.0" >&2
  exit 1
fi
echo "built $out ($arch, minos $minos, $(wc -c < "$out" | tr -d ' ') bytes)"

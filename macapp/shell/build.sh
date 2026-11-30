#!/bin/bash
# Builds the Tessera.app shell executable (Contents/MacOS/Tessera) for one architecture.
#
#   macapp/shell/build.sh [--dev] <arm64|x86_64> <out-binary>
#
# Needs only the Command Line Tools (swiftc + macOS SDK); no Xcode project. The result targets
# macOS 13.0 and is unsigned (the bundle script signs the whole app, inside-out).
#
# --dev compiles in the TESSERA_SHELL_* development overrides and the self-test (-D TESSERA_DEV).
# Release builds (no --dev) ignore those environment variables entirely.
set -euo pipefail

dev_flags=()
args=()
for a in "$@"; do
  case "$a" in
    --dev) dev_flags=(-D TESSERA_DEV) ;;
    -*) echo "error: unknown option '$a'" >&2; exit 2 ;;
    *) args+=("$a") ;;
  esac
done
if [ ${#args[@]} -ne 2 ]; then
  echo "usage: $0 [--dev] <arm64|x86_64> <out-binary>" >&2
  exit 2
fi
arch=${args[0]}
out=${args[1]}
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
  ${dev_flags[@]+"${dev_flags[@]}"} \
  -framework AppKit -framework WebKit -framework ServiceManagement -framework UniformTypeIdentifiers \
  -framework Security -framework CryptoKit \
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
kind=release
[ ${#dev_flags[@]} -gt 0 ] && kind=dev
echo "built $out ($arch, $kind, minos $minos, $(wc -c < "$out" | tr -d ' ') bytes)"

#!/bin/bash
# Packs a signed, verified Tessera.app into the release disk image.
#
#   macapp/dmg/build_dmg.sh <path/to/Tessera.app> <arm64|x86_64> <version> <outdir>
#
# Writes <outdir>/Tessera-<version>-AppleSilicon.dmg (arm64) or -Intel.dmg (x86_64) and a
# matching .sha256 file ("<hash>  <file name>", as shasum -c expects).
# The image is APFS + LZMA (ULMO) with the app, an Applications link and a background that
# explains the first launch of an app that isn't notarized.
#
# Environment:
#   DMG_WORK  scratch folder (default <outdir>/work-dmg): dmgbuild venv, background images
#   PYTHON    Python >= 3.11 for the dmgbuild venv (default python3)
set -euo pipefail

usage() { echo "usage: $0 <path/to/Tessera.app> <arm64|x86_64> <version> <outdir>" >&2; exit 2; }
[[ $# -eq 4 && -d "$1/Contents" ]] || usage
APP=$(cd "$1" && pwd)
ARCH=$2 VERSION=$3
case "$ARCH" in arm64) LABEL=AppleSilicon ;; x86_64) LABEL=Intel ;; *) usage ;; esac
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$4"
OUT=$(cd "$4" && pwd)
WORK=${DMG_WORK:-$OUT/work-dmg}
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd)
NAME=Tessera-$VERSION-$LABEL.dmg
DMG=$OUT/$NAME

plist_ver=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist")
[[ "$plist_ver" == "$VERSION" ]] || { echo "error: app is version $plist_ver, not $VERSION" >&2; exit 1; }
[[ "$(lipo -archs "$APP/Contents/MacOS/Tessera")" == "$ARCH" ]] || { echo "error: app is not $ARCH" >&2; exit 1; }
[[ -x "$APP/Contents/Helpers/ffmpeg" && -x "$APP/Contents/Helpers/ffprobe" ]] \
  || { echo "error: $APP has no bundled ffmpeg (build it with macapp/build_app.sh)" >&2; exit 1; }
codesign --verify --deep --strict "$APP" || { echo "error: sign the app first (macapp/sign.sh)" >&2; exit 1; }

# dmgbuild in its own venv, from hash-pinned wheels.
VENV=$WORK/venv
if [[ ! -x "$VENV/bin/dmgbuild" ]] || ! cmp -s "$HERE/requirements.txt" "$VENV/.requirements.txt"; then
  rm -rf "$VENV"
  "${PYTHON:-python3}" -m venv "$VENV"
  PIP_CONFIG_FILE=/dev/null "$VENV/bin/python" -I -m pip install -q --disable-pip-version-check \
    --cache-dir "$WORK/pipcache" --require-hashes --only-binary=:all: -r "$HERE/requirements.txt"
  cp "$HERE/requirements.txt" "$VENV/.requirements.txt"
fi

# Background: 1x and 2x PNGs from background.swift, joined into one HiDPI TIFF.
BG=$WORK/background
mkdir -p "$BG"
xcrun swiftc -O -module-cache-path "$BG/module-cache" "$HERE/background.swift" -o "$BG/background"
"$BG/background" "$BG/background.png" 1
"$BG/background" "$BG/background@2x.png" 2
tiffutil -cathidpicheck "$BG/background.png" "$BG/background@2x.png" -out "$BG/background.tiff" >/dev/null

rm -f "$DMG" "$DMG.sha256"
"$VENV/bin/python" -I "$VENV/bin/dmgbuild" -s "$HERE/settings.py" -D app="$APP" -D background="$BG/background.tiff" \
  "Tessera" "$DMG"
hdiutil verify -quiet "$DMG"
(cd "$OUT" && shasum -a 256 "$NAME" > "$NAME.sha256")
echo "built $DMG ($(du -h "$DMG" | cut -f1)), sha256 $(cut -d' ' -f1 "$DMG.sha256")"

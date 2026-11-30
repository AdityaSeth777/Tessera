#!/bin/bash
# Ad-hoc signs Tessera.app inside-out, then seals the bundle.
#
#   macapp/sign.sh <path/to/Tessera.app>
#
# Order: every Mach-O under Contents/Helpers and Contents/Resources (ffmpeg, ffprobe, the Python
# interpreter, every .so/.dylib in python/ and site-packages/), deepest first; then any nested
# bundles; then the app itself, WITHOUT --deep, so the nested signatures made here are kept. That
# last step signs Contents/MacOS/Tessera and seals Resources, so every .py/.pyc/static file is
# covered by the signature.
#
# Identifiers: the app is in.adityaseth.tessera; the helpers get their own,
# in.adityaseth.tessera.ffmpeg, .ffprobe and .python (the interpreter). Extension modules and
# dylibs keep codesign's default (their file name).
#
# The signature is ad-hoc ("-"): there's no Developer ID, so Gatekeeper still asks on first
# launch (see macapp/README.md). No hardened runtime: with ad-hoc signatures, library validation
# would refuse to load the Python extension modules.
set -euo pipefail

[[ $# -eq 1 && -d "$1/Contents" ]] || { echo "usage: $0 <path/to/Tessera.app>" >&2; exit 2; }
APP=$(cd "$1" && pwd)
C=$APP/Contents
HERE=$(cd "$(dirname "$0")" && pwd)
BUNDLE_ID=in.adityaseth.tessera
# shellcheck source=macho.sh
source "$HERE/macho.sh"   # macho_files

sign() { codesign --force --sign - --timestamp=none "$@"; }

# identifier_for <path>: the explicit identifier of a helper, or nothing (codesign's default).
identifier_for() {
  case "${1#"$C"/}" in
    Helpers/ffmpeg) echo "$BUNDLE_ID.ffmpeg" ;;
    Helpers/ffprobe) echo "$BUNDLE_ID.ffprobe" ;;
    Resources/python/bin/python3*) echo "$BUNDLE_ID.python" ;;
  esac
}

# Extended attributes (Finder info, quarantine from a download) break codesign's sealing.
xattr -cr "$APP"

MACHO=$(macho_files "$C/Helpers" "$C/Resources")
[[ -n "$MACHO" ]] || { echo "error: no Mach-O files under $C/Helpers and $C/Resources" >&2; exit 1; }
n=0
# Deepest paths first, so anything nested is signed before what contains it.
while IFS= read -r f; do
  id=$(identifier_for "$f")
  if ! msg=$(sign ${id:+--identifier "$id"} "$f" 2>&1); then
    echo "$msg" >&2
    echo "error: could not sign $f" >&2
    exit 1
  fi
  n=$((n + 1))
done < <(awk '{ print gsub("/", "/") "\t" $0 }' <<< "$MACHO" | sort -rn -k1,1 | cut -f2-)
echo "signed $n Mach-O files"

# Nested bundles (none today, but pyobjc or a future dependency could add one).
while IFS= read -r b; do
  echo "signing nested bundle ${b#"$APP"/}"
  sign "$b"
done < <(find "$C/Helpers" "$C/Resources" -depth -type d \( -name '*.framework' -o -name '*.bundle' \
          -o -name '*.app' -o -name '*.xpc' \) 2>/dev/null)

# Seal: signs the shell and the bundle, hashing every file in Resources. No --deep: it would
# re-sign the helpers with the app's identifier and throw away the signatures made above.
sign --identifier "$BUNDLE_ID" "$APP"
codesign --display --verbose=2 "$APP" 2>&1 | grep -E '^(Identifier|Format|Signature|Sealed Resources|CodeDirectory)' || true
echo "sealed $APP"

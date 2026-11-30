#!/bin/bash
# Ad-hoc signs Tessera.app inside-out, then seals the bundle.
#
#   macapp/sign.sh <path/to/Tessera.app>
#
# Order: every Mach-O under Contents/Helpers and Contents/Resources (ffmpeg, ffprobe, the Python
# interpreter, every .so/.dylib in python/ and site-packages/), deepest first; then any nested
# bundles; then the whole app (which signs Contents/MacOS/Tessera and seals Resources, so every
# .py/.pyc/static file is covered by the signature).
#
# The signature is ad-hoc ("-"): there's no Developer ID, so Gatekeeper still asks on first
# launch (see macapp/README.md). No hardened runtime: with ad-hoc signatures, library validation
# would refuse to load the Python extension modules.
set -euo pipefail

[[ $# -eq 1 && -d "$1/Contents" ]] || { echo "usage: $0 <path/to/Tessera.app>" >&2; exit 2; }
APP=$(cd "$1" && pwd)
C=$APP/Contents
BUNDLE_ID=io.github.adityaseth777.tessera

sign() { codesign --force --sign - --timestamp=none "$@"; }

# Extended attributes (Finder info, quarantine from a download) break codesign's sealing.
xattr -cr "$APP"

n=0
# Deepest paths first, so anything nested is signed before what contains it.
while IFS= read -r f; do
  if ! msg=$(sign "$f" 2>&1); then
    echo "$msg" >&2
    echo "error: could not sign $f" >&2
    exit 1
  fi
  n=$((n + 1))
done < <(find "$C/Helpers" "$C/Resources" -type f -print0 | xargs -0 file -N -F '|' \
          | awk -F'|' '/Mach-O/ { sub(/ \(for architecture [^)]*\)$/, "", $1); print $1 }' | sort -u \
          | awk '{ print gsub("/", "/") "\t" $0 }' | sort -rn -k1,1 | cut -f2-)
echo "signed $n Mach-O files"

# Nested bundles (none today, but pyobjc or a future dependency could add one).
while IFS= read -r b; do
  echo "signing nested bundle ${b#"$APP"/}"
  sign "$b"
done < <(find "$C/Helpers" "$C/Resources" -depth -type d \( -name '*.framework' -o -name '*.bundle' \
          -o -name '*.app' -o -name '*.xpc' \) 2>/dev/null)

# Seal: signs the shell and the bundle, hashing every file in Resources.
codesign --force --deep --sign - --timestamp=none --identifier "$BUNDLE_ID" "$APP"
codesign --display --verbose=2 "$APP" 2>&1 | grep -E '^(Identifier|Format|Signature|Sealed Resources|CodeDirectory)' || true
echo "sealed $APP"

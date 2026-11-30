#!/bin/bash
# Assembles Tessera.app for one architecture (unsigned; run macapp/sign.sh next, then verify.sh).
#
#   macapp/build_app.sh <arm64|x86_64> <version> <outdir>
#
# Produces <outdir>/Tessera.app and <outdir>/Tessera-<version>-<arch>.buildinfo.txt. Work files
# (downloads, wheels, the FFmpeg build when it isn't given) go to <outdir>/work-<arch>/.
#
# Environment (all optional):
#   FFMPEG_DIR         output folder of macapp/ffmpeg/build.sh (ffmpeg, ffprobe, licenses/,
#                      BUILDINFO.txt). If unset, FFmpeg is built here (about 5 minutes).
#   FFMPEG_SKIP_CHECK=1  don't run macapp/ffmpeg/check.sh on it (CI runs it in its own step)
#   TESSERA_DOWNLOADS  download cache (default <outdir>/work-<arch>/downloads). Every file is
#                      checked against its pinned sha256 each time it is used.
#   BUILD_NUMBER       CFBundleVersion (default: <version>; letters, digits, '.' and '-' only)
#   PYTHON             host Python >= 3.10, only for FFmpeg's build tools (see macapp/ffmpeg)
#
# The bundled interpreter runs pip, compileall and the icon/licence helpers, so building the
# other architecture than the host's needs Rosetta 2 (CI builds each arch on its own runner).
#
# Layout (see macapp/README.md):
#   Contents/MacOS/Tessera            Swift shell (macapp/shell)
#   Contents/Helpers/ffmpeg, ffprobe  static FFmpeg (macapp/ffmpeg)
#   Contents/Resources/python/        python-build-standalone CPython, pruned
#   Contents/Resources/site-packages/ wheels from packaging/homebrew/requirements.lock
#   Contents/Resources/app/           server.py, collage/, static/, launch.py
#   Contents/Resources/licenses/      third-party licences + README.txt index
#   Contents/Resources/Tessera.icns
set -euo pipefail

usage() { echo "usage: $0 <arm64|x86_64> <version> <outdir>" >&2; exit 2; }
[[ $# -eq 3 ]] || usage
ARCH=$1 VERSION=$2
case "$ARCH" in arm64|x86_64) ;; *) usage ;; esac
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?([.-]?[A-Za-z0-9]+)*$ ]] || { echo "error: bad version '$VERSION'" >&2; exit 2; }

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
mkdir -p "$3"
OUT=$(cd "$3" && pwd)
WORK=$OUT/work-$ARCH
DL=${TESSERA_DOWNLOADS:-$WORK/downloads}
mkdir -p "$WORK" "$DL"
DL=$(cd "$DL" && pwd)
APP=$OUT/Tessera.app
C=$APP/Contents
R=$C/Resources
BUILD_NUMBER=${BUILD_NUMBER:-$VERSION}
# It goes into a sed replacement and into Info.plist, so only plain characters.
[[ "$BUILD_NUMBER" =~ ^[0-9A-Za-z]+([.-][0-9A-Za-z]+)*$ ]] || { echo "error: bad BUILD_NUMBER '$BUILD_NUMBER'" >&2; exit 2; }
T0=$(date +%s)
# Info.plist copyright: "2026", or "2026–<build year>" (en dash) once the build year is later.
FIRST_YEAR=2026
BUILD_YEAR=$(date +%Y)
if (( BUILD_YEAR > FIRST_YEAR )); then COPYRIGHT_YEARS="$FIRST_YEAR–$BUILD_YEAR"; else COPYRIGHT_YEARS=$FIRST_YEAR; fi

# shellcheck source=python.env
source "$HERE/python.env"
# shellcheck source=macho.sh
source "$HERE/macho.sh"              # macho_files
# shellcheck source=ffmpeg/versions.env
source "$HERE/ffmpeg/versions.env"   # MACOS_MIN and the FFmpeg pins
case "$ARCH" in
  arm64)  PBS_FILE=$PBS_ARM64_FILE;  PBS_URL=$PBS_ARM64_URL;  PBS_SHA=$PBS_ARM64_SHA256 ;;
  x86_64) PBS_FILE=$PBS_X86_64_FILE; PBS_URL=$PBS_X86_64_URL; PBS_SHA=$PBS_X86_64_SHA256 ;;
esac
PYMINOR=$PBS_PYTHON_MINOR
PYTAG=cp${PYMINOR/./}
PLATFORM=macosx_${MACOS_MIN/./_}_$ARCH
LOCK=$REPO/packaging/homebrew/requirements.lock

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { echo "error: $*" >&2; exit 1; }

# The app's version must be the server's version (the editor shows collage.__version__).
APP_VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$REPO/collage/__init__.py")
[[ "$APP_VERSION" == "$VERSION" ]] || die "version $VERSION doesn't match collage/__init__.py ($APP_VERSION)"

# Keep pip, compileall and friends out of ~/Library/Caches and the user's TMPDIR.
export TMPDIR=$WORK/tmp
mkdir -p "$TMPDIR"
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PIP_CONFIG_FILE PIP_INDEX_URL PIP_EXTRA_INDEX_URL
export PIP_CONFIG_FILE=/dev/null PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONNOUSERSITE=1

# fetch <subdir> <url> <file> <sha256>: download into its own folder of the cache, verify, print path.
fetch() {
  local dir=$DL/$1 url=$2 file=$3 sha=$4
  mkdir -p "$dir"
  if [[ ! -f "$dir/$file" ]]; then
    log "downloading $file" >&2
    curl -fL --retry 3 --proto '=https' -o "$dir/$file.part" "$url"
    mv "$dir/$file.part" "$dir/$file"
  fi
  echo "$sha  $dir/$file" | shasum -a 256 -c --quiet >&2 || { rm -f "$dir/$file"; die "sha256 mismatch for $file"; }
  echo "$dir/$file"
}

# ------------------------------------------------------------------ FFmpeg
if [[ -n "${FFMPEG_DIR:-}" ]]; then
  FF=$(cd "$FFMPEG_DIR" && pwd)
  log "using FFmpeg from $FF"
else
  FF=$WORK/ffmpeg-out
  log "building FFmpeg $FFMPEG_VERSION for $ARCH (log: $WORK/ffmpeg-prefix/logs)"
  TESSERA_FFMPEG_DOWNLOADS=${TESSERA_FFMPEG_DOWNLOADS:-$DL/ffmpeg-sources} \
    "$HERE/ffmpeg/build.sh" "$ARCH" "$WORK/ffmpeg-prefix" "$FF"
fi
for f in ffmpeg ffprobe licenses/FFMPEG-SOURCES.txt; do
  [[ -e "$FF/$f" ]] || die "$FF/$f is missing (FFMPEG_DIR must be an output folder of macapp/ffmpeg/build.sh)"
done
[[ "$(lipo -archs "$FF/ffmpeg")" == "$ARCH" ]] || die "$FF/ffmpeg is $(lipo -archs "$FF/ffmpeg"), not $ARCH"
if [[ "${FFMPEG_SKIP_CHECK:-0}" != 1 ]]; then
  log "checking FFmpeg"
  "$HERE/ffmpeg/check.sh" "$FF" "$ARCH"
fi

# ------------------------------------------------------------------ bundle skeleton
log "assembling $APP"
rm -rf "$APP"
mkdir -p "$C/MacOS" "$C/Helpers" "$R"
install -m 755 "$FF/ffmpeg" "$FF/ffprobe" "$C/Helpers/"

# ------------------------------------------------------------------ Python (python-build-standalone)
pbs=$(fetch "pbs-$ARCH" "$PBS_URL" "$PBS_FILE" "$PBS_SHA")
rm -rf "$WORK/pbs-extract"; mkdir -p "$WORK/pbs-extract"
tar -xzf "$pbs" -C "$WORK/pbs-extract"
[[ -x "$WORK/pbs-extract/python/bin/python$PYMINOR" ]] || die "unexpected layout in $PBS_FILE"
mv "$WORK/pbs-extract/python" "$R/python"
rmdir "$WORK/pbs-extract"
PY=$R/python/bin/python$PYMINOR
"$PY" -I -B -c "import sys, platform; assert sys.version.startswith('$PBS_PYTHON_VERSION'), sys.version; \
assert platform.machine() == '$ARCH', platform.machine()" \
  || die "the bundled Python doesn't run here (other arch without Rosetta?)"

# ------------------------------------------------------------------ wheels
# Download first (binary wheels only, for macOS $MACOS_MIN on $ARCH), record their hashes, then
# install from that folder with no index, so what's recorded is exactly what ships.
log "fetching wheels for $PLATFORM"
WHEELS=$WORK/wheels
rm -rf "$WHEELS"; mkdir -p "$WHEELS"
PIPARGS=(--only-binary=:all: --platform "$PLATFORM" --python-version "$PYMINOR" --implementation cp
         --abi "$PYTAG" --no-deps --cache-dir "$WORK/pipcache")
"$PY" -I -B -m pip download -q "${PIPARGS[@]}" -d "$WHEELS" -r "$LOCK"
nlock=$(grep -cE '^[A-Za-z0-9]' "$LOCK")
nwheel=$(find "$WHEELS" -name '*.whl' | wc -l | tr -d ' ')
[[ "$nlock" == "$nwheel" ]] || die "requirements.lock pins $nlock packages but $nwheel wheels were downloaded"
"$PY" -I -B -m pip install -q "${PIPARGS[@]}" --no-index --find-links "$WHEELS" \
  --target "$R/site-packages" -r "$LOCK"

# ------------------------------------------------------------------ app code
log "copying the app code"
mkdir -p "$R/app"
cp "$REPO/server.py" "$HERE/launch.py" "$R/app/"
cp -R "$REPO/collage" "$REPO/static" "$R/app/"
find "$R/app" \( -name __pycache__ -o -name .DS_Store -o -name '*.pyc' \) -prune -exec rm -rf {} +

# ------------------------------------------------------------------ licences (before pruning)
log "collecting licences"
"$PY" -I -B "$HERE/licenses/collect.py" --resources "$R" --ffmpeg-licenses "$FF/licenses" --repo "$REPO" \
  --version "$VERSION" --python-version "$PBS_PYTHON_VERSION" --pbs-tag "$PBS_TAG" \
  --copyright-years "$COPYRIGHT_YEARS"

# ------------------------------------------------------------------ icon (from assets/logo.svg)
log "making Tessera.icns"
ICONSET=$WORK/Tessera.iconset
rm -rf "$ICONSET"; mkdir -p "$ICONSET"
"$PY" -I -B - "$REPO/assets/logo.svg" "$ICONSET" "$R/site-packages" <<'PYEOF'
import sys
import xml.etree.ElementTree as ET
sys.path.insert(0, sys.argv[3])
from PIL import Image, ImageDraw, ImageFilter

svg, iconset = sys.argv[1], sys.argv[2]
root = ET.parse(svg).getroot()
vb = [float(v) for v in root.get("viewBox").split()]
rects = [r for r in root.iter() if r.tag.split("}")[-1] == "rect"]

S = 2048                       # draw at 2x, downsample for smooth edges
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
# macOS icon grid: an 824/1024 rounded square, centred, with a soft shadow below it.
inset, radius = S * 100 // 1024, S * 185 // 1024
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(shadow).rounded_rectangle((inset, inset + S // 64, S - inset, S - inset + S // 64), radius,
                                         fill=(0, 0, 0, 90))
img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(S // 80)))
body = Image.new("RGBA", (S, S), (0, 0, 0, 0))
grad = Image.linear_gradient("L").resize((S, S)).point(lambda v: 255 - v * 22 // 255)  # white -> light grey
tile = Image.merge("RGBA", (grad, grad, grad.point(lambda v: min(255, v + 4)), Image.new("L", (S, S), 255)))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle((inset, inset, S - inset, S - inset), radius, fill=255)
body.paste(tile, (0, 0), mask)
img.alpha_composite(body)
# The logo, about 60% of the body, centred.
logo = S * 500 // 1024
scale = logo / max(vb[2], vb[3])
ox = (S - vb[2] * scale) / 2 - vb[0] * scale
oy = (S - vb[3] * scale) / 2 - vb[1] * scale
d = ImageDraw.Draw(img)
for r in rects:
    x, y = float(r.get("x", 0)), float(r.get("y", 0))
    w, h = float(r.get("width")), float(r.get("height"))
    rx = float(r.get("rx", 0))
    d.rounded_rectangle((ox + x * scale, oy + y * scale, ox + (x + w) * scale, oy + (y + h) * scale),
                        rx * scale, fill=r.get("fill", "#000"))
master = img.resize((1024, 1024), Image.LANCZOS)
for size in (16, 32, 128, 256, 512):
    master.resize((size, size), Image.LANCZOS).save(f"{iconset}/icon_{size}x{size}.png")
    master.resize((size * 2, size * 2), Image.LANCZOS).save(f"{iconset}/icon_{size}x{size}@2x.png")
master.save(f"{iconset}/../Tessera-1024.png")
PYEOF
iconutil -c icns "$ICONSET" -o "$R/Tessera.icns"

# ------------------------------------------------------------------ prune
log "pruning"
P=$R/python
L=$P/lib/python$PYMINOR
# bin: only the interpreter (it is statically linked, so libpython*.dylib isn't needed either).
find "$P/bin" -mindepth 1 ! -name "python$PYMINOR" -exec rm -rf {} +
rm -rf "$P/include" "$P/share" "$P/lib/pkgconfig" "$P/lib/libpython$PYMINOR.dylib" \
       "$P"/lib/itcl* "$P"/lib/tcl* "$P"/lib/tk* "$P"/lib/thread* "$P"/lib/libtcl* "$P"/lib/libtk*
rm -rf "$L/test" "$L/idlelib" "$L/tkinter" "$L/turtledemo" "$L/ensurepip" "$L/turtle.py" \
       "$L"/config-"$PYMINOR"-darwin "$L/site-packages"/* \
       "$L"/lib-dynload/_tkinter.* "$L"/lib-dynload/_test*.so "$L"/lib-dynload/xxlimited*.so \
       "$L"/lib-dynload/_xxtestfuzz*.so "$L"/lib-dynload/_ctypes_test*.so
SP=$R/site-packages
rm -rf "${SP:?}/bin" "$SP/numpy/_core/include" "$SP/numpy/_core/lib" "$SP/numpy/f2py" "$SP/numpy/_pyinstaller" \
       "$SP"/pyobjc_core-*.dist-info/include
find "$SP" -type d \( -name tests -o -name testing_data \) -prune -exec rm -rf {} +
find "$R" \( -name __pycache__ -o -name .DS_Store \) -prune -exec rm -rf {} +

# Everything we ship must still import.
"$PY" -I -B - "$R/app" "$SP" <<'PYEOF'
import sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
import os
os.environ["TESSERA_HOME"] = os.environ["TMPDIR"] + "/import-check-home"
os.environ["TESSERA_INSTALL"] = "app"
import ssl, sqlite3, lzma, bz2, zlib, ctypes, json, hashlib, multiprocessing, concurrent.futures  # noqa
import numpy, PIL.Image, pillow_heif, flask, werkzeug, jinja2, objc, Quartz, AppKit  # noqa
import server  # noqa
print("import check ok: numpy", numpy.__version__, "Pillow", PIL.__version__, "pillow-heif", pillow_heif.__version__)
PYEOF
rm -rf "$TMPDIR/import-check-home"

# ------------------------------------------------------------------ one architecture only
log "thinning to $ARCH"
MACHO=$(macho_files "$R")
[[ -n "$MACHO" ]] || die "no Mach-O files found in $R"
nthin=0
while IFS= read -r f; do
  archs=$(lipo -archs "$f")
  [[ " $archs " == *" $ARCH "* ]] || die "$f has no $ARCH slice ($archs)"
  if [[ "$archs" != "$ARCH" ]]; then
    lipo -thin "$ARCH" "$f" -output "$f.thin"
    chmod "$(stat -f %Lp "$f")" "$f.thin"
    mv "$f.thin" "$f"
    nthin=$((nthin + 1))
  fi
done <<< "$MACHO"
log "thinned $nthin of $(wc -l <<< "$MACHO" | tr -d ' ') Mach-O files"

# Wheels keep LC_RPATH entries from the machines they were built on (/Users/runner/..., /opt/gfortran/...).
# They point nowhere here, but an app without the hardened runtime shouldn't search folders that
# someone could create later, so drop every search path that isn't relative or a system folder.
nrpath=0
while IFS= read -r f; do
  while IFS= read -r rp; do
    case "$rp" in @loader_path*|@executable_path*|/usr/lib/*|/System/Library/*) continue ;; esac
    install_name_tool -delete_rpath "$rp" "$f" 2>/dev/null || die "couldn't remove LC_RPATH $rp from $f"
    nrpath=$((nrpath + 1))
  done < <(otool -l "$f" | awk '/cmd LC_RPATH/ {getline; getline; print $2}')
done <<< "$MACHO"
log "removed $nrpath build-machine search paths"

# ------------------------------------------------------------------ bytecode
# unchecked-hash .pyc files are used as-is (no mtime check), so they stay valid after codesign,
# copying and a read-only install; the shell also runs Python with -B so nothing is written.
log "compiling bytecode"
"$PY" -I -m compileall -q -f -j0 --invalidation-mode unchecked-hash "$L" "$SP" "$R/app" >/dev/null

# ------------------------------------------------------------------ shell and Info.plist
log "building the shell"
"$HERE/shell/build.sh" "$ARCH" "$C/MacOS/Tessera"
# @YEAR@ is the older name of @COPYRIGHT_YEARS@; both get the same text. LC_ALL=C: the file is UTF-8
# (© and the en dash) and sed only has to copy those bytes.
LC_ALL=C sed -e "s/@VERSION@/$VERSION/g" -e "s/@BUILD@/$BUILD_NUMBER/g" \
  -e "s/@COPYRIGHT_YEARS@/$COPYRIGHT_YEARS/g" -e "s/@YEAR@/$COPYRIGHT_YEARS/g" \
  "$HERE/shell/Info.plist.in" > "$C/Info.plist"
plutil -lint -s "$C/Info.plist"
if grep -q '@[A-Z][A-Z0-9_]*@' "$C/Info.plist"; then die "unfilled placeholder in Info.plist"; fi
printf 'APPL????' > "$C/PkgInfo"

# ------------------------------------------------------------------ build info
{
  echo "Tessera $VERSION ($BUILD_NUMBER) for $ARCH, built $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "commit=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)$(git -C "$REPO" diff --quiet 2>/dev/null || echo '-dirty')"
  echo "macos_min=$MACOS_MIN sdk=$(xcrun --sdk macosx --show-sdk-version)"
  echo "python=$PBS_PYTHON_VERSION pbs=$PBS_TAG $PBS_FILE sha256=$PBS_SHA"
  echo "shell sha256=$(shasum -a 256 "$C/MacOS/Tessera" | cut -d' ' -f1)"
  echo "ffmpeg sha256=$(shasum -a 256 "$C/Helpers/ffmpeg" | cut -d' ' -f1)"
  echo "ffprobe sha256=$(shasum -a 256 "$C/Helpers/ffprobe" | cut -d' ' -f1)"
  [[ -f "$FF/BUILDINFO.txt" ]] && sed 's/^/ffmpeg-build: /' "$FF/BUILDINFO.txt"
  echo "wheels:"
  (cd "$WHEELS" && shasum -a 256 ./*.whl | sed 's|  \./|  |; s/^/  /')
} > "$R/BUILDINFO.txt"
cp "$R/BUILDINFO.txt" "$OUT/Tessera-$VERSION-$ARCH.buildinfo.txt"

chmod -R u+rwX,go+rX,go-w "$APP"
log "done in $(( $(date +%s) - T0 ))s: $APP ($(du -sh "$APP" | cut -f1))"
echo "next: $HERE/sign.sh $APP && $HERE/verify.sh $APP $ARCH"

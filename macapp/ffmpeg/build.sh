#!/bin/bash
# Builds the static, GPLv2+ ffmpeg and ffprobe that ship in Tessera.app/Contents/Helpers.
#
#   macapp/ffmpeg/build.sh <arm64|x86_64> <prefix> <outdir>
#
#   <prefix>  private work/install prefix: downloads/, src/, build/, logs/, tools/ and the static
#             libraries (lib/, include/) of x264, x265 and dav1d. Safe to delete afterwards.
#   <outdir>  receives ffmpeg, ffprobe, licenses/ and BUILDINFO.txt.
#
# Optional environment:
#   TESSERA_FFMPEG_DOWNLOADS  reuse a download cache (default <prefix>/downloads)
#   JOBS                      parallel jobs (default: number of CPUs)
#
# Needs only Xcode Command Line Tools and python3 (for a private venv with cmake, meson, ninja
# and pkgconf from PyPI). Nothing from Homebrew is used: PATH is reset to the system directories.
# Run macapp/ffmpeg/check.sh <outdir> afterwards.
set -euo pipefail

usage() { echo "usage: $0 <arm64|x86_64> <prefix> <outdir>" >&2; exit 2; }
[[ $# -eq 3 ]] || usage
ARCH=$1
case "$ARCH" in arm64|x86_64) ;; *) usage ;; esac

HERE=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=versions.env
source "$HERE/versions.env"

mkdir -p "$2" "$3"
PREFIX=$(cd "$2" && pwd)
OUT=$(cd "$3" && pwd)
DL=${TESSERA_FFMPEG_DOWNLOADS:-$PREFIX/downloads}
mkdir -p "$DL"
DL=$(cd "$DL" && pwd)
SRC=$PREFIX/src
BUILD=$PREFIX/build
LOGS=$PREFIX/logs
TOOLS=$PREFIX/tools
JOBS=${JOBS:-$(sysctl -n hw.ncpu)}

case "$PREFIX$OUT" in *" "*) echo "error: paths must not contain spaces" >&2; exit 2 ;; esac

# ------------------------------------------------------------------ clean environment
# Only the system toolchain and our private tools; nothing leaks in from Homebrew or the shell.
# Python >= 3.10 for the build-tool venv (meson needs it; Apple's /usr/bin/python3 is 3.9).
# It only runs cmake/meson; nothing from it ends up in ffmpeg. Override with PYTHON=/path/to/python3.
HOST_PYTHON=$(command -v "${PYTHON:-python3}" || true)
if [[ -z "$HOST_PYTHON" ]] || ! "$HOST_PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  echo "error: need Python >= 3.10 for the build tools (set PYTHON=/path/to/python3)" >&2
  exit 2
fi
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS OBJCFLAGS ASFLAGS CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH \
      LIBRARY_PATH DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH PKG_CONFIG_PATH CMAKE_PREFIX_PATH \
      CC CXX AS LD AR NM RANLIB STRIP
export PATH="$TOOLS/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export MACOSX_DEPLOYMENT_TARGET=$MACOS_MIN
SDK=$(xcrun --sdk macosx --show-sdk-path)
export SDKROOT=$SDK
export PKG_CONFIG_LIBDIR=$PREFIX/lib/pkgconfig
export PKG_CONFIG_PATH=
CC=$(xcrun --sdk macosx -f clang)
CXX=$(xcrun --sdk macosx -f clang++)
HOST_ARCH=$(uname -m)
ARCH_FLAGS="-arch $ARCH -mmacosx-version-min=$MACOS_MIN -isysroot $SDK"
case "$ARCH" in
  arm64)  TRIPLE=aarch64-apple-darwin; FF_ARCH=aarch64; MESON_CPU_FAMILY=aarch64; MESON_CPU=arm64 ;;
  x86_64) TRIPLE=x86_64-apple-darwin;  FF_ARCH=x86_64;  MESON_CPU_FAMILY=x86_64;  MESON_CPU=x86_64 ;;
esac
CROSS=0; [[ "$ARCH" != "$HOST_ARCH" ]] && CROSS=1

mkdir -p "$SRC" "$BUILD" "$LOGS" "$PREFIX/lib" "$PREFIX/include"
T0=$(date +%s)
STEP_TIMES=""

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

# run <logname> <cmd...>: run a step with its output in logs/<logname>.log; show the tail on failure.
run() {
  local name=$1; shift
  if ! "$@" >>"$LOGS/$name.log" 2>&1; then
    echo "error: step '$name' failed: $*" >&2
    tail -n 40 "$LOGS/$name.log" >&2
    exit 1
  fi
}

step_done() { STEP_TIMES+="$1: $(( $(date +%s) - $2 ))s"$'\n'; log "$1 done ($(( $(date +%s) - $2 ))s)"; }

# fetch <name> <url> <sha256>: download into its own directory, verify, unpack into a fresh src dir.
# Prints the unpacked top-level directory.
fetch() {
  local name=$1 url=$2 sha=$3
  local dir="$DL/$name" file
  file=$(basename "${url%%\?*}")
  mkdir -p "$dir"
  if [[ ! -f "$dir/$file" ]] || [[ $(shasum -a 256 "$dir/$file" | cut -d' ' -f1) != "$sha" ]]; then
    rm -f "$dir/$file.part"
    curl -fL --retry 3 --proto '=https' --tlsv1.2 -sS -o "$dir/$file.part" "$url"
    mv "$dir/$file.part" "$dir/$file"
  fi
  local got
  got=$(shasum -a 256 "$dir/$file" | cut -d' ' -f1)
  if [[ "$got" != "$sha" ]]; then
    echo "error: sha256 mismatch for $file: got $got, want $sha" >&2
    exit 1
  fi
  rm -rf "${SRC:?}/$name"
  mkdir -p "$SRC/$name"
  tar -xf "$dir/$file" -C "$SRC/$name"
  local top
  top=$(find "$SRC/$name" -mindepth 1 -maxdepth 1 -type d | head -n 1)
  [[ -n "$top" ]] || { echo "error: $file unpacked to nothing" >&2; exit 1; }
  echo "$top"
}

log "Tessera FFmpeg $FFMPEG_VERSION for $ARCH (host $HOST_ARCH, macOS >= $MACOS_MIN, SDK $(xcrun --sdk macosx --show-sdk-version))"
log "prefix $PREFIX"
log "logs   $LOGS"

# ------------------------------------------------------------------ build tools (pip venv)
t=$(date +%s)
if [[ ! -x "$TOOLS/bin/cmake" || ! -x "$TOOLS/bin/meson" || ! -x "$TOOLS/bin/ninja" || ! -x "$TOOLS/bin/pkg-config" ]]; then
  log "creating build-tool venv ($TOOL_PIP_PACKAGES)"
  rm -rf "$TOOLS"
  run tools "$HOST_PYTHON" -m venv "$TOOLS"
  # shellcheck disable=SC2086
  run tools "$TOOLS/bin/python" -m pip install --disable-pip-version-check -q --only-binary=:all: $TOOL_PIP_PACKAGES
fi
PKG_CONFIG=$TOOLS/bin/pkg-config

NASM=""
if [[ "$ARCH" == x86_64 ]]; then
  # x86 assembly (x264, x265, dav1d, FFmpeg) needs nasm; build it from source as a host tool.
  if [[ ! -x "$TOOLS/bin/nasm" ]]; then
    log "building nasm $NASM_VERSION (host tool)"
    d=$(fetch nasm "$NASM_URL" "$NASM_SHA256")
    (cd "$d" && run nasm ./configure --prefix="$TOOLS" CC="$CC" \
        CFLAGS="-O2 -isysroot $SDK" && run nasm make -j"$JOBS" nasm ndisasm)
    install -m 755 "$d/nasm" "$d/ndisasm" "$TOOLS/bin/"
  fi
  NASM=$TOOLS/bin/nasm
fi
step_done tools "$t"

# ------------------------------------------------------------------ x264 (8+10-bit, static)
t=$(date +%s)
log "building x264 $X264_VERSION"
d=$(fetch x264 "$X264_URL" "$X264_SHA256")
x264_args=(--prefix="$PREFIX" --host="$TRIPLE" --enable-static --enable-pic --disable-cli
           --disable-opencl --disable-lavf --disable-swscale --disable-ffms --disable-gpac
           --disable-lsmash --bit-depth=all --chroma-format=all
           --extra-cflags="$ARCH_FLAGS" --extra-ldflags="$ARCH_FLAGS")
# arm64: the .S files are assembled by clang (AS defaults to $CC); x86_64: nasm.
[[ "$ARCH" == arm64 ]] && x264_args+=(--extra-asflags="-mmacosx-version-min=$MACOS_MIN -isysroot $SDK")
(
  cd "$d"
  export CC
  if [[ -n "$NASM" ]]; then export AS=$NASM; fi
  run x264 ./configure "${x264_args[@]}"
  run x264 make -j"$JOBS"
  run x264 make install-lib-static
)
step_done x264 "$t"

# ------------------------------------------------------------------ x265 (multilib, static)
t=$(date +%s)
log "building x265 $X265_VERSION (bit depths: $X265_BITDEPTHS)"
d=$(fetch x265 "$X265_URL" "$X265_SHA256")
x265_cmake=(-G Ninja -DCMAKE_BUILD_TYPE=Release
            -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX"
            -DCMAKE_OSX_ARCHITECTURES="$ARCH" -DCMAKE_OSX_DEPLOYMENT_TARGET="$MACOS_MIN"
            -DCMAKE_OSX_SYSROOT="$SDK" -DCMAKE_INSTALL_PREFIX="$PREFIX"
            -DCMAKE_IGNORE_PREFIX_PATH="/opt/homebrew;/usr/local;/opt/local"
            -DENABLE_SHARED=OFF -DENABLE_CLI=OFF -DENABLE_LIBNUMA=OFF)
if [[ "$ARCH" == x86_64 ]]; then
  x265_cmake+=(-DNASM_EXECUTABLE="$NASM")
  [[ $CROSS == 1 ]] && x265_cmake+=(-DCMAKE_SYSTEM_PROCESSOR=x86_64)
else
  [[ $CROSS == 1 ]] && x265_cmake+=(-DCMAKE_SYSTEM_PROCESSOR=aarch64 -DCROSS_COMPILE_ARM64=ON)
fi
X265B=$BUILD/x265
rm -rf "$X265B"; mkdir -p "$X265B"
extra_libs=()
linked=()
for depth in $X265_BITDEPTHS; do
  case "$depth" in
    8) ;;
    10) run x265 cmake -S "$d/source" -B "$X265B/10bit" "${x265_cmake[@]}" \
            -DHIGH_BIT_DEPTH=ON -DEXPORT_C_API=OFF
        run x265 cmake --build "$X265B/10bit" -j "$JOBS"
        mkdir -p "$X265B/8bit"; mv "$X265B/10bit/libx265.a" "$X265B/8bit/libx265_main10.a"
        extra_libs+=(x265_main10.a); linked+=(-DLINKED_10BIT=ON) ;;
    12) run x265 cmake -S "$d/source" -B "$X265B/12bit" "${x265_cmake[@]}" \
            -DHIGH_BIT_DEPTH=ON -DMAIN12=ON -DEXPORT_C_API=OFF
        run x265 cmake --build "$X265B/12bit" -j "$JOBS"
        mkdir -p "$X265B/8bit"; mv "$X265B/12bit/libx265.a" "$X265B/8bit/libx265_main12.a"
        extra_libs+=(x265_main12.a); linked+=(-DLINKED_12BIT=ON) ;;
    *) echo "error: unsupported x265 bit depth '$depth'" >&2; exit 1 ;;
  esac
done
case " $X265_BITDEPTHS " in *" 8 "*) ;; *) echo "error: X265_BITDEPTHS must include 8" >&2; exit 1 ;; esac
mkdir -p "$X265B/8bit"
x265_main_args=()
if [[ ${#extra_libs[@]} -gt 0 ]]; then
  x265_main_args=("${linked[@]}" -DEXTRA_LINK_FLAGS=-L. "-DEXTRA_LIB=$(IFS=';'; echo "${extra_libs[*]}")")
fi
run x265 cmake -S "$d/source" -B "$X265B/8bit" "${x265_cmake[@]}" ${x265_main_args[@]+"${x265_main_args[@]}"}
run x265 cmake --build "$X265B/8bit" -j "$JOBS"
if [[ ${#extra_libs[@]} -gt 0 ]]; then
  # cmake's EXTRA_LIB takes the -l style names above; libtool needs the real file names.
  members=(libx265_main.a)
  for x in "${extra_libs[@]}"; do members+=("lib$x"); done
  (
    cd "$X265B/8bit"
    mv libx265.a libx265_main.a
    for m in "${members[@]}"; do
      [[ -f "$m" ]] || { echo "error: x265 multilib member $m is missing" >&2; exit 1; }
    done
    run x265 libtool -static -o libx265.a "${members[@]}"
  )
  for x in "${extra_libs[@]}"; do   # x265_main10.a -> namespace x265_10bit
    ns="x265_${x#x265_main}"; ns="${ns%.a}bit"
    [[ $(nm -U "$X265B/8bit/libx265.a" 2>/dev/null | grep -c "$ns") -gt 0 ]] \
      || { echo "error: libx265.a lacks the $ns build" >&2; exit 1; }
  done
fi
run x265 cmake --install "$X265B/8bit"
step_done x265 "$t"

# ------------------------------------------------------------------ dav1d (static)
t=$(date +%s)
log "building dav1d $DAV1D_VERSION"
d=$(fetch dav1d "$DAV1D_URL" "$DAV1D_SHA256")
cross="$BUILD/meson-$ARCH.ini"
{
  echo "[binaries]"
  echo "c = '$CC'"
  echo "cpp = '$CXX'"
  echo "ar = '$(xcrun -f ar)'"
  echo "strip = '$(xcrun -f strip)'"
  echo "pkg-config = '$PKG_CONFIG'"
  [[ -n "$NASM" ]] && echo "nasm = '$NASM'"
  echo "[built-in options]"
  echo "c_args = [$(printf "'%s', " $ARCH_FLAGS)]"
  echo "c_link_args = [$(printf "'%s', " $ARCH_FLAGS)]"
  echo "[host_machine]"
  echo "system = 'darwin'"
  echo "cpu_family = '$MESON_CPU_FAMILY'"
  echo "cpu = '$MESON_CPU'"
  echo "endian = 'little'"
} > "$cross"
rm -rf "$BUILD/dav1d"
run dav1d meson setup "$BUILD/dav1d" "$d" --cross-file "$cross" --prefix "$PREFIX" --libdir lib \
    --buildtype release --default-library static -Denable_tools=false -Denable_tests=false \
    -Denable_examples=false -Denable_docs=false
run dav1d ninja -C "$BUILD/dav1d" -j "$JOBS"
run dav1d ninja -C "$BUILD/dav1d" install
step_done dav1d "$t"

# ------------------------------------------------------------------ FFmpeg
t=$(date +%s)
log "building FFmpeg $FFMPEG_VERSION"
d=$(fetch ffmpeg "$FFMPEG_URL" "$FFMPEG_SHA256")
ff_args=(
  --prefix="$PREFIX/ffmpeg" --arch="$FF_ARCH" --target-os=darwin
  --cc="$CC" --cxx="$CXX" --host-cc="$CC"
  --pkg-config="$PKG_CONFIG" --pkg-config-flags=--static
  --extra-cflags="$ARCH_FLAGS -I$PREFIX/include"
  --extra-cxxflags="$ARCH_FLAGS -I$PREFIX/include"
  --extra-ldflags="$ARCH_FLAGS -L$PREFIX/lib"
  --enable-static --disable-shared
  --enable-gpl --disable-autodetect --enable-pthreads
  --enable-libx264 --enable-libx265 --enable-libdav1d --enable-zlib --enable-bzlib
  --disable-network --disable-avdevice --disable-ffplay --disable-doc --disable-debug
)
[[ $CROSS == 1 ]] && ff_args+=(--enable-cross-compile)
[[ -n "$NASM" ]] && ff_args+=(--x86asmexe="$NASM")
rm -rf "$BUILD/ffmpeg"; mkdir -p "$BUILD/ffmpeg"
(
  cd "$BUILD/ffmpeg"
  run ffmpeg "$d/configure" "${ff_args[@]}"
  run ffmpeg make -j"$JOBS"
  run ffmpeg make install
)
step_done ffmpeg "$t"

# Fail on any object built for a newer macOS than we target (the linker only warns).
if grep -h -E "built for newer (macOS|OSX) version|was built for newer" "$LOGS"/*.log >/dev/null 2>&1; then
  grep -h -E "built for newer (macOS|OSX) version|was built for newer" "$LOGS"/*.log | sort -u | head >&2
  echo "error: some objects target a macOS newer than $MACOS_MIN" >&2
  exit 1
fi

# ------------------------------------------------------------------ outputs
rm -f "$OUT/ffmpeg" "$OUT/ffprobe"
for b in ffmpeg ffprobe; do
  install -m 755 "$PREFIX/ffmpeg/bin/$b" "$OUT/$b"
  strip -x "$OUT/$b"
  # Ad-hoc sign so the binary runs standalone; the app build re-signs it inside the bundle.
  codesign --force --sign - "$OUT/$b" >/dev/null 2>&1
done

rm -rf "$OUT/licenses"; mkdir -p "$OUT/licenses"
cp "$SRC/ffmpeg"/*/COPYING.GPLv2 "$OUT/licenses/FFmpeg-COPYING.GPLv2"
cp "$SRC/ffmpeg"/*/LICENSE.md "$OUT/licenses/FFmpeg-LICENSE.md"
cp "$SRC/x264"/*/COPYING "$OUT/licenses/x264-COPYING"
cp "$SRC/x265"/*/COPYING "$OUT/licenses/x265-COPYING"
cp "$SRC/dav1d"/*/COPYING "$OUT/licenses/dav1d-COPYING"
cat > "$OUT/licenses/FFMPEG-SOURCES.txt" <<EOF
The ffmpeg and ffprobe programs in Tessera.app are licensed under the GNU General Public
License, version 2 or later (see FFmpeg-COPYING.GPLv2). They were built from these
unmodified sources, which are published next to each Tessera release:

  FFmpeg $FFMPEG_VERSION   $FFMPEG_URL
                sha256 $FFMPEG_SHA256
  x264 $X264_VERSION   $X264_URL
                sha256 $X264_SHA256
  x265 $X265_VERSION     $X265_URL
                sha256 $X265_SHA256
  dav1d $DAV1D_VERSION   $DAV1D_URL
                sha256 $DAV1D_SHA256

Build scripts: macapp/ffmpeg/ in the Tessera repository (build.sh, versions.env).
FFmpeg configure line:
  ./configure ${ff_args[*]//$PREFIX/<prefix>}
EOF

ELAPSED=$(( $(date +%s) - T0 ))
cat > "$OUT/BUILDINFO.txt" <<EOF
arch=$ARCH
host_arch=$HOST_ARCH
macos_min=$MACOS_MIN
sdk=$(xcrun --sdk macosx --show-sdk-version)
clang=$("$CC" --version | head -n 1)
ffmpeg=$FFMPEG_VERSION
x264=$X264_VERSION
x265=$X265_VERSION ($X265_BITDEPTHS bit)
dav1d=$DAV1D_VERSION
jobs=$JOBS
build_seconds=$ELAPSED
$STEP_TIMES
EOF

log "done in ${ELAPSED}s"
ls -l "$OUT/ffmpeg" "$OUT/ffprobe"

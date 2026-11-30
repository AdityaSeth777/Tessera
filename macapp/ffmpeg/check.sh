#!/bin/bash
# Verifies an ffmpeg/ffprobe pair built by build.sh before it goes into Tessera.app.
#
#   macapp/ffmpeg/check.sh <outdir> [arm64|x86_64]
#
# The arch defaults to arch= in <outdir>/BUILDINFO.txt. Exits non-zero unless ALL of these hold:
#   - ffmpeg and ffprobe exist, are Mach-O for exactly that arch (lipo -archs),
#   - every Mach-O in <outdir> has minos <= MACOS_MIN from versions.env (vtool -show-build),
#   - they link only /usr/lib and /System libraries (otool -L),
#   - ffmpeg -L reports GPL version 2 or later (not nonfree, not v3-only),
#   - every encoder, decoder, filter, muxer, demuxer and protocol Tessera uses is present
#     (collage/render.py and collage/media.py),
#   - libx265 accepts yuv420p10le, and small real encodes (x265 10-bit HLG, x264 + lut3d,
#     the FFV1/mergeplanes/rotate clip path, the amix/aac path) work and probe back correctly.
# An x86_64 build checked on Apple Silicon needs Rosetta 2 to run the functional part.
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
# shellcheck source=versions.env
source "$HERE/versions.env"

[[ $# -ge 1 && $# -le 2 ]] || { echo "usage: $0 <outdir> [arm64|x86_64]" >&2; exit 2; }
OUT=$(cd "$1" 2>/dev/null && pwd) || { echo "error: no such directory: $1" >&2; exit 2; }
ARCH=${2:-}
if [[ -z "$ARCH" && -f "$OUT/BUILDINFO.txt" ]]; then
  ARCH=$(sed -n 's/^arch=//p' "$OUT/BUILDINFO.txt" | head -n 1)
fi
case "$ARCH" in arm64|x86_64) ;; *) echo "error: give the arch (arm64 or x86_64)" >&2; exit 2 ;; esac

FFMPEG=$OUT/ffmpeg
FFPROBE=$OUT/ffprobe
FAILS=0
pass() { printf '  ok    %s\n' "$*"; }
fail() { printf '  FAIL  %s\n' "$*"; FAILS=$((FAILS + 1)); }

# version_le A B: true if dotted version A <= B
version_le() {
  local IFS=.
  # shellcheck disable=SC2206
  local a=($1) b=($2) i
  for i in 0 1 2; do
    local x=${a[i]:-0} y=${b[i]:-0}
    (( 10#$x < 10#$y )) && return 0
    (( 10#$x > 10#$y )) && return 1
  done
  return 0
}

echo "Checking $OUT ($ARCH, macOS >= $MACOS_MIN)"

# ------------------------------------------------------------------ Mach-O checks
echo "binaries:"
for b in "$FFMPEG" "$FFPROBE"; do
  [[ -x "$b" ]] || { fail "$(basename "$b") missing or not executable"; }
done
[[ $FAILS -eq 0 ]] || { echo "FAILED ($FAILS)"; exit 1; }

MACHOS=()
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q 'Mach-O'; then MACHOS+=("$f"); fi
done < <(find "$OUT" -type f -print0)

for b in ffmpeg ffprobe; do
  printf '%s\n' ${MACHOS[@]+"${MACHOS[@]}"} | grep -qx "$OUT/$b" || fail "$b is not a Mach-O file"
done
for f in ${MACHOS[@]+"${MACHOS[@]}"}; do
  name=${f#"$OUT"/}
  archs=$(lipo -archs "$f" 2>/dev/null)
  if [[ "$archs" == "$ARCH" ]]; then pass "$name: lipo -archs = $archs"
  else fail "$name: lipo -archs = '$archs', want exactly '$ARCH'"; fi

  # vtool prints one "minos X.Y" per LC_BUILD_VERSION; older load commands use "version".
  mins=$(vtool -show-build "$f" 2>/dev/null | awk '$1=="minos"{print $2} $1=="version" && prev ~ /LC_VERSION_MIN/{print $2} {prev=$0}')
  if [[ -z "$mins" ]]; then
    fail "$name: no minos found (vtool -show-build)"
  else
    for m in $mins; do
      if version_le "$m" "$MACOS_MIN"; then pass "$name: minos $m <= $MACOS_MIN"
      else fail "$name: minos $m > $MACOS_MIN"; fi
    done
    plat=$(vtool -show-build "$f" 2>/dev/null | awk '$1=="platform"{print $2}' | sort -u)
    [[ -z "$plat" || "$plat" == MACOS ]] || fail "$name: platform '$plat', want MACOS"
  fi

  bad=$(otool -L "$f" | tail -n +2 | awk '{print $1}' | grep -v -E '^(/usr/lib/|/System/Library/)' || true)
  if [[ -z "$bad" ]]; then
    pass "$name: links only /usr/lib and /System ($(otool -L "$f" | tail -n +2 | awk '{print $1}' | xargs -n1 basename | tr '\n' ' '))"
  else
    fail "$name: links non-system libraries: $(echo "$bad" | tr '\n' ' ')"
  fi
  # No paths to the build machine's package managers or build prefix may be baked in as rpaths.
  rp=$(otool -l "$f" | awk '/LC_RPATH/{getline; getline; print $2}')
  [[ -z "$rp" ]] && pass "$name: no LC_RPATH" || fail "$name: has LC_RPATH $rp"
done

# ------------------------------------------------------------------ can we run it?
if ! "$FFMPEG" -hide_banner -version >/dev/null 2>&1; then
  fail "ffmpeg does not run on this Mac ($(uname -m)); functional checks need it (Rosetta 2 for x86_64)"
  echo "FAILED ($FAILS)"; exit 1
fi
echo "version: $("$FFMPEG" -hide_banner -version | head -n 1)"

# ------------------------------------------------------------------ license
echo "license:"
lic=$("$FFMPEG" -hide_banner -L 2>&1)
if grep -q "GNU General Public License" <<<"$lic" && grep -q "version 2 of the License, or" <<<"$lic"; then
  pass "ffmpeg -L: GPL version 2 or later"
else
  fail "ffmpeg -L does not report GPLv2+: $(head -n 3 <<<"$lic" | tr '\n' ' ')"
fi
grep -qi "nonfree\|unredistributable" <<<"$lic" && fail "ffmpeg -L mentions nonfree"
cfg=$("$FFMPEG" -hide_banner -buildconf 2>&1)
for want in --enable-gpl --enable-libx264 --enable-libx265 --enable-libdav1d --disable-network; do
  grep -q -- "$want" <<<"$cfg" && pass "configured $want" || fail "not configured with $want"
done
for bad in --enable-nonfree --enable-version3 --enable-libfdk-aac --enable-openssl; do
  grep -q -- "$bad" <<<"$cfg" && fail "configured with $bad"
done

# ------------------------------------------------------------------ components
# names <tool> <listing flag>: component names from -encoders/-decoders/-filters/-muxers/-demuxers.
names() {
  "$1" -hide_banner "$2" 2>/dev/null | awk '/^ *-+ *$/ {body=1; next} body {print $2}' | tr ',' '\n'
}

# Everything Tessera's own pipeline runs (collage/render.py, collage/media.py) ...
NEED_ENCODERS="libx264 libx265 aac pcm_s16le ffv1 png"
NEED_FILTERS="setpts fps scale format lut3d crop setsar pad mergeplanes rotate loop overlay setparams
              aresample amix testsrc2 anullsrc"
NEED_MUXERS="mp4 mov matroska image2pipe"
NEED_DEMUXERS="mov matroska image2 png_pipe rawvideo"
# ... plus decoders for its own intermediates and for the clips people import
# (.mov .mp4 .m4v .webm .mkv .avi .3gp: iPhone/Android/camera/screen-recording codecs).
NEED_DECODERS="png rawvideo ffv1 pcm_s16le aac
               h264 hevc prores vp8 vp9 libdav1d mpeg4 mjpeg h263 mpeg2video
               mp3float alac opus vorbis flac pcm_s24le ac3 eac3 amrnb"
NEED_DEMUXERS_INPUT="avi flac mp3 wav"

echo "components:"
check_set() {  # check_set <tool> <flag> <label> <names...>
  local tool=$1 flag=$2 label=$3; shift 3
  local have missing=()
  have=$(names "$tool" "$flag")
  for n in "$@"; do
    grep -qx -- "$n" <<<"$have" || missing+=("$n")
  done
  if [[ ${#missing[@]} -eq 0 ]]; then pass "$(basename "$tool") $label: $*"
  else fail "$(basename "$tool") $label missing: ${missing[*]}"; fi
}
# shellcheck disable=SC2086
{
  check_set "$FFMPEG" -encoders encoders $NEED_ENCODERS
  check_set "$FFMPEG" -decoders decoders $NEED_DECODERS
  check_set "$FFMPEG" -filters filters $NEED_FILTERS
  check_set "$FFMPEG" -muxers muxers $NEED_MUXERS
  check_set "$FFMPEG" -demuxers demuxers $NEED_DEMUXERS $NEED_DEMUXERS_INPUT
  check_set "$FFPROBE" -decoders decoders $NEED_DECODERS
  check_set "$FFPROBE" -demuxers demuxers $NEED_DEMUXERS $NEED_DEMUXERS_INPUT
}
protos=$("$FFMPEG" -hide_banner -protocols 2>/dev/null)
for p in file pipe; do grep -qx "  $p" <<<"$protos" && pass "protocol $p" || fail "protocol $p missing"; done
grep -qx -E "  (http|https|tcp|udp|tls)" <<<"$protos" && fail "network protocols are enabled (expected --disable-network)"

x265fmts=$("$FFMPEG" -hide_banner -h encoder=libx265 2>/dev/null | sed -n 's/.*Supported pixel formats: //p')
grep -qw yuv420p10le <<<"$x265fmts" && pass "libx265 pixel formats include yuv420p10le" \
  || fail "libx265 has no yuv420p10le (pixel formats: $x265fmts)"

# ------------------------------------------------------------------ functional encodes
echo "encodes:"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/tessera-ffcheck.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
FFLOG=$TMP/ffmpeg.log

ff() { "$FFMPEG" -hide_banner -nostdin -y -v error "$@" >>"$FFLOG" 2>&1; }
probe() { "$FFPROBE" -v error -select_streams "$1" -show_entries "$2" -of default=nw=1:nk=1 "$3" 2>>"$FFLOG" | tr '\n' ' ' | sed 's/ $//'; }
expect() {  # expect <label> <got> <want>
  if [[ "$2" == "$3" ]]; then pass "$1: $2"; else fail "$1: got '$2', want '$3'"; fi
}

# Identity 3D LUT in the .cube format color.py writes.
python_free_cube() {
  local n=2 r g b
  echo "LUT_3D_SIZE $n"
  for b in 0 1; do for g in 0 1; do for r in 0 1; do echo "$r.0 $g.0 $b.0"; done; done; done
}
python_free_cube > "$TMP/id.cube"

# 1. x265 10-bit HLG, tagged exactly the way render_video does it.
if ff -filter_complex "testsrc2=s=320x180:r=30:d=1,format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc:range=tv[v]" \
      -map "[v]" -c:v libx265 -preset ultrafast -crf 22 -tag:v hvc1 \
      -x265-params colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:range=limited:log-level=error \
      -color_primaries bt2020 -color_trc arib-std-b67 -colorspace bt2020nc -color_range tv \
      -movflags +faststart "$TMP/hlg.mov"; then
  expect "x265 HLG codec/tag/pix_fmt/trc" \
    "$(probe v:0 stream=codec_name,codec_tag_string,pix_fmt,color_transfer,color_primaries "$TMP/hlg.mov")" \
    "hevc hvc1 yuv420p10le arib-std-b67 bt2020"
  expect "x265 HLG profile" "$(probe v:0 stream=profile "$TMP/hlg.mov")" "Main 10"
else
  fail "x265 10-bit HLG encode failed: $(tail -n 3 "$FFLOG")"
fi

# 2. x264 + lut3d (tetrahedral), the proxy path from media._make_proxy, with AAC audio.
if ff -filter_complex "testsrc2=s=320x180:r=30:d=1,scale=in_color_matrix=bt709:in_range=tv,format=rgb48le,lut3d=file='$TMP/id.cube':interp=tetrahedral,scale=320:180:flags=bicubic:out_color_matrix=bt709:out_range=tv,format=yuv420p[v];anullsrc=r=48000:cl=stereo,atrim=0:1[a]" \
      -map "[v]" -map "[a]" -c:v libx264 -preset veryfast -crf 23 \
      -color_primaries bt709 -color_trc bt709 -colorspace bt709 -c:a aac -b:a 128k \
      -movflags +faststart "$TMP/proxy.mp4"; then
  expect "x264+lut3d video" "$(probe v:0 stream=codec_name,pix_fmt "$TMP/proxy.mp4")" "h264 yuv420p"
  expect "x264+lut3d audio" "$(probe a:0 stream=codec_name "$TMP/proxy.mp4")" "aac"
else
  fail "x264 + lut3d encode failed: $(tail -n 3 "$FFLOG")"
fi

# 3. The per-clip FFV1 segment path: png mask via image2 -loop, mergeplanes, rotate, pcm audio.
ff -filter_complex "color=c=white:s=64x64:d=0.04,format=gray" -frames:v 1 "$TMP/mask.png" || fail "png encode failed"
if ff -i "$TMP/proxy.mp4" -loop 1 -framerate 30 -i "$TMP/mask.png" -filter_complex \
      "[0:v]setpts=PTS-STARTPTS,fps=30,scale=in_color_matrix=bt709:in_range=tv,format=rgb48le,crop=300:160:10:10,scale=64:64:flags=lanczos,setsar=1,format=rgba64le,pad=64:64:0:0:color=0x00000000,format=gbrp16le[c];[1:v]setsar=1,format=gray16le[m];[c][m]mergeplanes=format=gbrap16le:map0s=0:map0p=0:map1s=0:map1p=1:map2s=0:map2p=2:map3s=1:map3p=0[a];[a]format=rgba64le,rotate=0.1:ow=rotw(0.1):oh=roth(0.1):c=none:bilinear=1,format=gbrap16le[v]" \
      -map "[v]" -map 0:a:0 -c:a pcm_s16le -ar 48000 -t 0.5 -c:v ffv1 -level 3 -pix_fmt gbrap16le "$TMP/clip.mkv"; then
  expect "ffv1 clip segment" "$(probe v:0 stream=codec_name,pix_fmt "$TMP/clip.mkv") $(probe a:0 stream=codec_name "$TMP/clip.mkv")" "ffv1 gbrap16le pcm_s16le"
else
  fail "FFV1/mergeplanes/rotate segment failed: $(tail -n 3 "$FFLOG")"
fi

# 4. Final composite path: -stream_loop, overlay in yuv444p10, amix, filter graph from a file (-/filter_complex).
cat > "$TMP/graph.txt" <<'EOF'
[0:v]setpts=PTS-STARTPTS,fps=30:round=near,scale=out_color_matrix=bt2020:out_range=tv,format=yuva444p10le,loop=loop=-1:size=1[b];
[1:v]setpts=PTS-STARTPTS,fps=30:round=near,scale=out_color_matrix=bt2020:out_range=tv,format=yuva444p10le[v1];
[b][v1]overlay=x='100-w/2':y='60-h/2':format=yuv444p10:eof_action=repeat[o];
[o]format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc:range=tv[vout];
[1:a][2:a]amix=inputs=2:duration=longest:normalize=0,aresample=48000[aout]
EOF
if ff -framerate 30 -i "$TMP/mask.png" -stream_loop -1 -i "$TMP/clip.mkv" -stream_loop -1 -i "$TMP/clip.mkv" \
      -/filter_complex "$TMP/graph.txt" -map "[vout]" -map "[aout]" -c:a aac -b:a 192k \
      -c:v libx265 -preset ultrafast -crf 20 -tag:v hvc1 -x265-params log-level=error \
      -color_primaries bt2020 -color_trc arib-std-b67 -colorspace bt2020nc -color_range tv \
      -r 30 -t 1.000 -movflags +faststart "$TMP/final.mov"; then
  expect "composite (overlay/amix/-/filter_complex)" \
    "$(probe v:0 stream=codec_name,pix_fmt "$TMP/final.mov") $(probe a:0 stream=codec_name "$TMP/final.mov")" "hevc yuv420p10le aac"
else
  fail "composite encode failed: $(tail -n 3 "$FFLOG")"
fi

# 5. ffprobe calls from media.py: JSON streams/format, packet counting, first-frame side data.
json=$("$FFPROBE" -v error -print_format json -show_streams -show_format "$TMP/hlg.mov" 2>>"$FFLOG")
if grep -q '"codec_name": "hevc"' <<<"$json"; then
  pass "ffprobe -print_format json"
else
  fail "ffprobe JSON output failed"
fi
expect "ffprobe -count_packets" "$("$FFPROBE" -v error -select_streams v:0 -count_packets -show_entries stream=nb_read_packets -of csv=p=0 "$TMP/hlg.mov" 2>>"$FFLOG")" "30"
"$FFPROBE" -v error -select_streams v:0 -read_intervals "%+#1" -show_frames -show_entries frame=side_data_list \
  -of json "$TMP/hlg.mov" >/dev/null 2>>"$FFLOG" && pass "ffprobe -read_intervals" || fail "ffprobe -read_intervals failed"

# 6. Grab one frame as PNG through image2pipe, as media.extract_frame does.
if "$FFMPEG" -hide_banner -nostdin -v error -ss 0.100 -i "$TMP/proxy.mp4" -frames:v 1 \
     -vf "scale=in_color_matrix=bt709:in_range=tv,format=rgb48le,format=rgb24" -f image2pipe -vcodec png - \
     >"$TMP/frame.png" 2>>"$FFLOG" \
   && [[ "$(head -c 8 "$TMP/frame.png" | od -An -tx1 | tr -d ' \n')" == 89504e470d0a1a0a ]]; then
  pass "extract_frame (image2pipe png)"
else
  fail "extract_frame (image2pipe png) failed"
fi

echo
if [[ $FAILS -eq 0 ]]; then
  echo "PASSED: $OUT is fit to ship ($ARCH)"
  exit 0
fi
echo "FAILED ($FAILS problems)"
[[ -s "$FFLOG" ]] && { echo "--- ffmpeg log tail"; tail -n 20 "$FFLOG"; }
exit 1

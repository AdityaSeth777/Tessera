# FFmpeg for Tessera.app

Tessera.app ships its own `ffmpeg` and `ffprobe` in `Contents/Helpers/`. They are static
builds of FFmpeg 9.1 with libx264, libx265 (8- and 10-bit in one library) and dav1d. They
link only to macOS system libraries and frameworks and run on macOS 13.0 or later. There is
one build per architecture (arm64 and x86_64), and no universal binary.

The Homebrew CLI (`brew install tessera`) does not use these binaries. It uses Homebrew's
`ffmpeg`.

## Files

| File | What it does |
| --- | --- |
| `versions.env` | Pinned versions, source URLs and sha256 of FFmpeg, x264, x265, dav1d (and nasm, a build tool), plus the PyPI build tools. |
| `build.sh` | `build.sh <arm64\|x86_64> <prefix> <outdir>`: downloads and checks the sources, builds the static libraries, then builds FFmpeg and writes `ffmpeg`, `ffprobe`, `licenses/` and `BUILDINFO.txt` to `<outdir>`. |
| `check.sh` | `check.sh <outdir> [arch]`: exits non-zero unless the binaries are fit to ship (see below). |

## Building

You need the Xcode Command Line Tools and a Python 3.10 or newer (`python3` on PATH, or set
`PYTHON=/path/to/python3`). That Python only creates a private venv with cmake, meson, ninja
and pkgconf, installed as wheels from PyPI. Nothing from Homebrew or MacPorts is used: the
script resets `PATH` to `<prefix>/tools/bin:/usr/bin:/bin:/usr/sbin:/sbin`, clears
`CFLAGS`/`LDFLAGS`/`PKG_CONFIG_PATH` and similar variables, and tells cmake to ignore
`/opt/homebrew` and `/usr/local`.

```sh
macapp/ffmpeg/build.sh arm64  /tmp/ff-arm64  out/ffmpeg-arm64
macapp/ffmpeg/check.sh out/ffmpeg-arm64

macapp/ffmpeg/build.sh x86_64 /tmp/ff-x86_64 out/ffmpeg-x86_64
macapp/ffmpeg/check.sh out/ffmpeg-x86_64     # on Apple Silicon this needs Rosetta 2
```

Optional environment variables:

- `TESSERA_FFMPEG_DOWNLOADS=<dir>` reuses one download cache across builds. Each tarball
  goes in its own subdirectory and is checked against its sha256 every time it is used.
- `JOBS=<n>` sets the number of parallel jobs. The default is the CPU count.

What `build.sh` does, for `-arch <arch>` with `MACOSX_DEPLOYMENT_TARGET=13.0`:

1. Build tools: a venv in `<prefix>/tools` with cmake, meson, ninja and pkgconf. For x86_64
   it also builds **nasm** from source as a host tool, because the x86 assembly in x264,
   x265, dav1d and FFmpeg needs it. arm64 does not need nasm: all of its assembly is `.S`,
   which clang assembles.
2. x264: static, all bit depths and chroma formats, no CLI.
3. x265: built once with `HIGH_BIT_DEPTH=ON` (10-bit), then the 8-bit main build with
   `LINKED_10BIT=ON`. The two are merged with `libtool -static` into one `libx265.a`, so
   `libx265` accepts both 8-bit formats and `yuv420p10le`. Set `X265_BITDEPTHS="8 10 12"` in
   `versions.env` to add 12-bit.
4. dav1d: static, through meson with a generated cross file.
5. FFmpeg: `--enable-gpl --disable-autodetect --enable-libx264 --enable-libx265
   --enable-libdav1d --enable-zlib --enable-bzlib --disable-network --disable-avdevice
   --disable-ffplay --disable-doc --enable-static --disable-shared`. zlib, bzip2 and libc++
   come from macOS (`/usr/lib`). `--disable-autodetect` keeps out VideoToolbox, AudioToolbox,
   SDL, iconv, lzma and anything else on the build machine, so the build is reproducible and
   only does what Tessera needs.
6. The binaries are stripped (`strip -x`) and ad-hoc signed so they run on their own. The app
   build signs them again inside the bundle, inside-out.

The build stops if the linker reports any object "built for newer macOS version". Per-step
logs are in `<prefix>/logs/`. You can delete `<prefix>` once the build is done.

## What check.sh verifies

- `ffmpeg` and `ffprobe` exist, and `lipo -archs` reports exactly the target architecture.
- Every Mach-O file in the output folder has `minos` <= 13.0 (`vtool -show-build`) and
  platform MACOS.
- `otool -L` lists only `/usr/lib/...` and `/System/Library/...`, and there is no `LC_RPATH`.
- `ffmpeg -L` reports GPL version 2 or later. The configure line has `--enable-gpl` and the
  three external libraries, and does not have `--enable-nonfree`, `--enable-version3`,
  fdk-aac or openssl. Network protocols are off; `file` and `pipe` are present.
- Every component used by `collage/render.py` and `collage/media.py` is present:
  - encoders: libx264, libx265, aac, pcm_s16le, ffv1, png
  - filters: setpts, fps, scale, format, lut3d, crop, setsar, pad, mergeplanes, rotate, loop,
    overlay, setparams, aresample, amix
  - muxers: mp4, mov, matroska, image2pipe
  - demuxers: mov, matroska, image2, png_pipe, rawvideo
  - decoders for imported clips: h264, hevc, prores, vp8, vp9, libdav1d (AV1), mpeg4, mjpeg,
    h263, mpeg2video, aac, mp3, alac, opus, vorbis, flac, pcm, ac3, eac3, amr-nb
- `libx265` lists `yuv420p10le`.
- Real encodes that are probed back with the built `ffprobe`:
  1. x265 10-bit HLG, tagged the way `render_video` tags it (hvc1, bt2020, arib-std-b67,
     Main 10).
  2. x264 through `lut3d` (tetrahedral) with AAC, as in `media._make_proxy`.
  3. A clip segment like `_render_clip_segment` makes: png mask through `-loop 1`,
     `mergeplanes`, `rotate`, then FFV1 gbrap16le with pcm_s16le in Matroska.
  4. A composite like the final render: `-stream_loop -1`, `overlay` in yuv444p10, `amix`,
     a filter graph read from a file (`-/filter_complex`), x265 + AAC.
  5. The `ffprobe` calls in `media.py`: JSON, `-count_packets`, `-read_intervals`.
  6. One frame as PNG through `image2pipe`, as in `media.extract_frame`.

If Tessera starts using a new codec, filter or format, add it to the lists in `check.sh`.

## Licensing: what must ship with each release

With `--enable-gpl` and libx264/libx265 linked in, the `ffmpeg` and `ffprobe` binaries are
licensed under the **GNU GPL, version 2 or later**. That applies to those two programs only.
Tessera's own code talks to them as separate programs (subprocess), so its license is
unaffected.

The GPL requires the corresponding source to be available along with the binaries.
**Attach these exact tarballs to every GitHub Release that has a DMG**. The URLs and sha256
are in `versions.env`:

| Component | License | Tarball |
| --- | --- | --- |
| FFmpeg 9.1 | GPLv2+ as configured (LGPL-2.1+ code base) | `ffmpeg-9.1.tar.xz` |
| x264 (stable, commit `b35605a`) | GPLv2+ | `x264-b35605ace3ddf7c1a5d67a2eb553f034aef41d55.tar.bz2` |
| x265 4.3 | GPLv2+ | `x265_4.3.tar.gz` |
| dav1d 1.5.5 | BSD-2-Clause | `dav1d-1.5.5.tar.xz` (not required by its license; shipped for completeness) |

The app has more GPL/LGPL code than FFmpeg: the pillow-heif wheel bundles x265 (GPL-2.0),
libheif and libde265 (LGPL-3.0) in `site-packages/pillow_heif/.dylibs/`. Their sources are
pinned separately in `macapp/licenses/bundled-sources.env` (the x265 tarball is the same one as
above), and the release workflow attaches them next to these.

Also publish the build scripts (this folder) at the release tag. They count as the "scripts
used to control compilation and installation". The repository being public at that tag
covers this. nasm, cmake, meson, ninja and pkgconf are build tools only: they are not part
of the binaries and do not need to ship.

Inside the app, `build.sh` writes the following into `<outdir>/licenses/`, and the app build
must copy them to `Contents/Resources/licenses/`:

- `FFmpeg-COPYING.GPLv2`, `FFmpeg-LICENSE.md`, `x264-COPYING`, `x265-COPYING`,
  `dav1d-COPYING`
- `FFMPEG-SOURCES.txt`: the versions, source URLs, sha256 values and the exact configure
  line, with a pointer to the sources published next to the release.

Keep these off: `--enable-nonfree` (it would make the binaries non-redistributable),
fdk-aac, and openssl. Adding `--enable-version3` would turn the binaries into GPLv3. The
FFmpeg `aac` encoder is good enough for Tessera's 128 to 192 kbit/s audio.

Patents: H.264, HEVC and AAC may be covered by patents in some countries. Like every
FFmpeg-based app, Tessera uses software encoders and does not deal with patent licensing.

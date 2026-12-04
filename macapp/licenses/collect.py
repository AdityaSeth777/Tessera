"""Collects the licenses of everything inside Tessera.app into Contents/Resources/licenses.

Usage (run by macapp/build_app.sh with the bundled interpreter, before pruning):
    python3 -I -B collect.py --resources <Contents/Resources> --ffmpeg-licenses <ffmpeg outdir>/licenses
                             --repo <repo root> --version <app version>

Writes:
    licenses/README.txt                  index: every component, its version, license and folder
    licenses/Tessera/LICENSE.txt         Tessera itself (MIT)
    licenses/FFmpeg/...                  from macapp/ffmpeg/build.sh (FFmpeg, x264, x265, dav1d + sources)
    licenses/Python/...                  CPython (python-build-standalone) and the libraries built into it
    licenses/python-packages/<name>-<version>/...   every wheel in Resources/site-packages
    licenses/python-packages/pillow_heif-<v>/SOURCES.txt  sources of the GPL/LGPL libraries in that wheel
    licenses/texts/...                   full GPL/LGPL texts referenced by the above

Fails if a wheel ships no license file and has no entry in BORROWED, so a new dependency
can't slip in without its license. Also fails if the bundled pillow-heif (and the libheif,
libde265 and x265 inside it) doesn't match macapp/licenses/bundled-sources.env, whose tarballs
the release attaches next to the DMGs.
"""

import argparse
import email.parser
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Packages whose wheel has no license file of its own. Text comes from a sibling package by the
# same authors under the same license.
BORROWED = {
    "pyobjc-core": ("pyobjc_framework_cocoa", "PyObjC is released under the MIT license; pyobjc-core's "
                    "wheel carries no license file, so this is the identical text from pyobjc-framework-Cocoa."),
    "pyobjc-framework-coreml": ("pyobjc_framework_cocoa", "PyObjC is released under the MIT license; "
                                "pyobjc-framework-CoreML's wheel carries no license file, so this is the "
                                "identical text from pyobjc-framework-Cocoa."),
    "pyobjc-framework-vision": ("pyobjc_framework_cocoa", "PyObjC is released under the MIT license; "
                                "pyobjc-framework-Vision's wheel carries no license file, so this is the "
                                "identical text from pyobjc-framework-Cocoa."),
}

# Libraries bundled inside wheels, listed in the index so they are easy to find.
BUNDLED_IN = {
    "pillow": "Pillow's LICENSE file also covers the libraries bundled in PIL/.dylibs: libjpeg-turbo, libpng, "
              "libtiff, libwebp, libavif, FreeType, HarfBuzz, Little CMS, OpenJPEG, libxcb/libXau, Brotli, "
              "zlib-ng and xz/liblzma.",
    "numpy": "numpy's LICENSE.txt also covers the bundled OpenBLAS (scipy-openblas, BSD-3-Clause) and the "
             "libraries vendored in numpy's sources.",
    "pillow-heif": "pillow-heif bundles libheif (LGPL-3.0) and libde265 (LGPL-3.0) and x265 (GPL-2.0), so its "
                   "binary wheel is GPL-2.0 as a whole. SOURCES.txt in this folder lists the exact source "
                   "tarballs, which are published with the release (see ../../README.txt). Full license "
                   "texts: ../../texts/LGPL-3.0.txt, ../../texts/GPL-3.0.txt (LGPL-3.0 builds on it) and "
                   "../../texts/GPL-2.0.txt.",
}

# Shown in the index instead of the wheel's metadata, where the binary differs from the source.
LICENSE_OVERRIDE = {
    "pillow-heif": "BSD-3-Clause (source); binary wheel GPL-2.0 (bundles libheif, libde265, x265)",
}

PYTHON_NOTICE = """\
Python {pyver} in Tessera.app is a python-build-standalone ({pbs}) build of CPython,
"install_only_stripped" flavor, from https://github.com/astral-sh/python-build-standalone.
Tessera removes the test suite, IDLE, Tkinter/Tcl/Tk, turtledemo, ensurepip and pip from it.

CPython is licensed under the Python Software Foundation License Version 2 (LICENSE.txt).
CPython-license.rst is CPython's own license document ("Licenses and Acknowledgements for
Incorporated Software"); it includes the full texts for the third-party code built into the
interpreter, among them OpenSSL 3 (Apache License 2.0), expat, libffi, zlib, libmpdec
(mpdecimal), HACL*, mimalloc, Zstandard and SipHash.

python-build-standalone also links these libraries statically into the interpreter:
  bzip2 (bzip2 license, https://sourceware.org/bzip2/)
  xz / liblzma (BSD Zero Clause / public domain, https://tukaani.org/xz/)
  SQLite (public domain, https://sqlite.org/copyright.html)
  zstd (BSD-3-Clause, https://github.com/facebook/zstd/blob/dev/LICENSE)
  libuuid from util-linux (BSD-3-Clause)
It uses macOS's own zlib, libedit and ncurses from /usr/lib.
"""


def read_env(path: Path) -> dict[str, str]:
    """KEY=value lines of a pinned .env file (no shell logic in these files)."""
    env = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key] = value.strip().strip('"')
    return env


def check_heif(sp: Path, dist: Path | None, meta, pins: dict[str, str]) -> list[str]:
    """Problems that make the pinned pillow-heif sources not match what ships (empty if they match)."""
    if dist is None:
        return []  # pillow-heif isn't bundled: nothing to publish
    problems = []
    if meta["Version"] != pins["PILLOW_HEIF_VERSION"]:
        problems.append(f"pillow-heif is {meta['Version']} but bundled-sources.env pins "
                        f"{pins['PILLOW_HEIF_VERSION']}: re-pin libheif, libde265 and x265 from its build_libs.py")
    dylibs = sp / "pillow_heif" / ".dylibs"

    def one(pattern: str) -> Path | None:
        found = sorted(dylibs.glob(pattern))
        if len(found) != 1:
            problems.append(f"expected one {pattern} in {dylibs}, found {[f.name for f in found]}")
            return None
        return found[0]

    heif = one("libheif.*.dylib")
    if heif and heif.name != f"libheif.{pins['HEIF_LIBHEIF_VERSION']}.dylib":
        problems.append(f"{heif.name} is not libheif {pins['HEIF_LIBHEIF_VERSION']}")
    for pattern, want in (("libde265.*.dylib", pins["HEIF_LIBDE265_VERSION"]),
                          ("libx265.*.dylib", pins["HEIF_X265_BUILD_STRING"])):
        lib = one(pattern)
        if lib and not re.search(rb"(?<![0-9A-Za-z.+-])" + re.escape(want.encode()) + rb"\x00", lib.read_bytes()):
            problems.append(f"{lib.name} doesn't contain the version string {want!r}")
    return problems


HEIF_SOURCES = """\
Source code of the GPL/LGPL libraries inside pillow-heif {heif} (pillow_heif/.dylibs)
=====================================================================================

These exact tarballs are attached to the GitHub release of this app:
  https://github.com/AdityaSeth777/Tessera/releases/tag/v{version}
They are the files pillow-heif's own macOS wheel build downloads (libheif/build_libs.py in the
pillow-heif source below), unpatched. Pinned in macapp/licenses/bundled-sources.env.

x265 {x265} (libx265, GPL-2.0-or-later; reports itself as {x265_build})
  {x265_url}
  sha256 {x265_sha}
libheif {libheif} (libheif, LGPL-3.0)
  {libheif_url}
  sha256 {libheif_sha}
libde265 {libde265} (libde265, LGPL-3.0)
  {libde265_url}
  sha256 {libde265_sha}
pillow-heif {heif} source (BSD-3-Clause; includes libheif/build_libs.py, the build script)
  {sdist_url}
  sha256 {sdist_sha}
"""


def read_metadata(dist: Path) -> email.message.Message:
    return email.parser.Parser().parsestr((dist / "METADATA").read_text(encoding="utf-8", errors="replace"))


def license_files(dist: Path, meta) -> list[tuple[str, Path]]:
    """(relative name, path) of every license file the wheel ships (PEP 639 and older layouts)."""
    found: dict[str, Path] = {}
    for rel in meta.get_all("License-File") or []:
        for cand in (dist / "licenses" / rel, dist / rel):
            if cand.is_file():
                found[rel] = cand
                break
    lic_dir = dist / "licenses"
    if lic_dir.is_dir():
        for p in sorted(lic_dir.rglob("*")):
            if p.is_file():
                found.setdefault(str(p.relative_to(lic_dir)), p)
    for p in sorted(dist.iterdir()):
        if p.is_file() and p.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")):
            found.setdefault(p.name, p)
    return sorted(found.items())


def license_name(meta) -> str:
    expr = meta.get("License-Expression")
    if expr:
        return expr.strip()
    lic = (meta.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) < 60:
        return lic
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return ", ".join(classifiers) or "see license file"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--resources", type=Path, required=True)
    ap.add_argument("--ffmpeg-licenses", type=Path, required=True)
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--copyright-years", required=True, help="same text as the About window, e.g. 2026 or 2026–2027")
    ap.add_argument("--python-version", required=True)
    ap.add_argument("--pbs-tag", required=True)
    ap.add_argument("--bundled-sources", type=Path, default=HERE / "bundled-sources.env")
    a = ap.parse_args()
    pins = read_env(a.bundled_sources)

    out = a.resources / "licenses"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    rows: list[tuple[str, str, str, str]] = []  # component, version, license, folder

    # Tessera
    (out / "Tessera").mkdir()
    shutil.copy2(a.repo / "LICENSE", out / "Tessera" / "LICENSE.txt")
    rows.append(("Tessera", a.version, "MIT", "Tessera/"))

    # FFmpeg and its libraries (written by macapp/ffmpeg/build.sh)
    ff = a.ffmpeg_licenses
    if not (ff / "FFMPEG-SOURCES.txt").is_file():
        print(f"error: {ff} has no FFMPEG-SOURCES.txt (not an output of macapp/ffmpeg/build.sh?)", file=sys.stderr)
        return 1
    shutil.copytree(ff, out / "FFmpeg")
    sources = (ff / "FFMPEG-SOURCES.txt").read_text()

    def ver(label: str) -> str:
        for line in sources.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == label:
                return parts[1]
        return "?"

    rows += [
        ("FFmpeg (ffmpeg, ffprobe in Contents/Helpers)", ver("FFmpeg"), "GPL-2.0-or-later (as built)", "FFmpeg/"),
        ("x264 (linked into ffmpeg)", ver("x264"), "GPL-2.0-or-later", "FFmpeg/x264-COPYING"),
        ("x265 (linked into ffmpeg)", ver("x265"), "GPL-2.0-or-later", "FFmpeg/x265-COPYING"),
        ("dav1d (linked into ffmpeg)", ver("dav1d"), "BSD-2-Clause", "FFmpeg/dav1d-COPYING"),
    ]

    # CPython
    py_lic = a.resources / "python" / "lib" / f"python{'.'.join(a.python_version.split('.')[:2])}" / "LICENSE.txt"
    (out / "Python").mkdir()
    shutil.copy2(py_lic, out / "Python" / "LICENSE.txt")
    shutil.copy2(HERE / "texts" / "CPython-3.14-license.rst", out / "Python" / "CPython-license.rst")
    (out / "Python" / "NOTICE.txt").write_text(PYTHON_NOTICE.format(pyver=a.python_version, pbs=a.pbs_tag))
    rows.append((f"CPython (python-build-standalone {a.pbs_tag})", a.python_version,
                 "PSF-2.0 (+ bundled: Apache-2.0 OpenSSL, MIT, BSD, public domain)", "Python/"))

    # Full GPL/LGPL texts referenced by pillow-heif (libheif, libde265) and FFmpeg's LGPL code base.
    shutil.copytree(HERE / "texts", out / "texts", ignore=shutil.ignore_patterns("CPython-*", "SOURCES.txt"))

    # Wheels
    sp = a.resources / "site-packages"
    dists = {d: read_metadata(d) for d in sorted(sp.glob("*.dist-info"))}
    by_module = {d.name.split("-")[0].lower(): d for d in dists}
    missing = []
    heif_dist = None
    for dist, meta in dists.items():
        name, version = meta["Name"], meta["Version"]
        key = name.lower().replace("_", "-")
        folder = out / "python-packages" / f"{name}-{version}"
        folder.mkdir(parents=True)
        files = license_files(dist, meta)
        for rel, src in files:
            dst = folder / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        note = BUNDLED_IN.get(key, "")
        if key == "pillow-heif":
            heif_dist = dist
            (folder / "SOURCES.txt").write_text(HEIF_SOURCES.format(
                heif=version, version=a.version, x265=pins["HEIF_X265_VERSION"],
                x265_build=pins["HEIF_X265_BUILD_STRING"], x265_url=pins["HEIF_X265_URL"],
                x265_sha=pins["HEIF_X265_SHA256"], libheif=pins["HEIF_LIBHEIF_VERSION"],
                libheif_url=pins["HEIF_LIBHEIF_URL"], libheif_sha=pins["HEIF_LIBHEIF_SHA256"],
                libde265=pins["HEIF_LIBDE265_VERSION"], libde265_url=pins["HEIF_LIBDE265_URL"],
                libde265_sha=pins["HEIF_LIBDE265_SHA256"], sdist_url=pins["PILLOW_HEIF_SDIST_URL"],
                sdist_sha=pins["PILLOW_HEIF_SDIST_SHA256"]))
        if not files:
            if key not in BORROWED:
                missing.append(name)
                continue
            sibling, why = BORROWED[key]
            src_dist = by_module.get(sibling)
            src_files = license_files(src_dist, dists[src_dist]) if src_dist else []
            if not src_files:
                missing.append(name)
                continue
            for rel, src in src_files:
                shutil.copy2(src, folder / Path(rel).name)
            note = why
        if note:
            (folder / "NOTE.txt").write_text(note + "\n")
        home = meta.get("Home-page") or next((u.split(",", 1)[1].strip() for u in meta.get_all("Project-URL") or []
                                             if u.lower().startswith(("source", "homepage", "repository"))), "")
        rows.append((name + (f"  <{home}>" if home else ""), version, LICENSE_OVERRIDE.get(key) or license_name(meta),
                     f"python-packages/{name}-{version}/"))

    if missing:
        print(f"error: no license file found for: {', '.join(missing)} (add it to BORROWED in {__file__})",
              file=sys.stderr)
        return 1
    problems = check_heif(sp, heif_dist, dists.get(heif_dist), pins)
    if problems:
        for p in problems:
            print(f"error: {p} (see {a.bundled_sources})", file=sys.stderr)
        return 1
    if heif_dist is not None:
        heif_folder = f"python-packages/{heif_dist.name.removesuffix('.dist-info')}/"
        rows += [
            ("x265 (libx265 in pillow_heif/.dylibs)", pins["HEIF_X265_VERSION"], "GPL-2.0-or-later",
             heif_folder + "SOURCES.txt"),
            ("libheif (in pillow_heif/.dylibs)", pins["HEIF_LIBHEIF_VERSION"], "LGPL-3.0",
             heif_folder + "SOURCES.txt"),
            ("libde265 (in pillow_heif/.dylibs)", pins["HEIF_LIBDE265_VERSION"], "LGPL-3.0",
             heif_folder + "SOURCES.txt"),
        ]

    w1 = max(len(r[0]) for r in rows)
    w2 = max(len(r[1]) for r in rows)
    lines = [
        f"Third-party software in Tessera {a.version} for Mac",
        "=" * 60,
        "",
        f"Tessera © {a.copyright_years} Aditya Seth, MIT License (Tessera/LICENSE.txt).",
        "https://adityaseth.in · https://github.com/AdityaSeth777/Tessera",
        "",
        "The app also contains the components below, each under its own license. The folder next",
        "to each entry holds the full license text.",
        "",
        "ffmpeg and ffprobe (Contents/Helpers) are separate programs licensed under the GNU GPL,",
        "version 2 or later. The pillow-heif wheel contains x265 (GPL-2.0) and libheif and libde265",
        "(LGPL-3.0), so that wheel's binary is GPL-2.0 as a whole. The complete source code of all of",
        "them (FFmpeg, x264, x265, dav1d, libheif, libde265 and the pillow-heif source with its build",
        "script) is published as assets of the same GitHub release as this app:",
        f"  https://github.com/AdityaSeth777/Tessera/releases/tag/v{a.version}",
        "and the scripts used to build FFmpeg are in macapp/ffmpeg/ of the repository at that tag.",
        "See FFmpeg/FFMPEG-SOURCES.txt for FFmpeg's exact versions, checksums and configure line, and",
        "SOURCES.txt in the pillow_heif folder under python-packages/ for the pillow-heif libraries.",
        "",
        f"{'Component'.ljust(w1)}  {'Version'.ljust(w2)}  License / folder",
        f"{'-' * w1}  {'-' * w2}  {'-' * 30}",
    ]
    for comp, version, lic, folder in rows:
        lines.append(f"{comp.ljust(w1)}  {version.ljust(w2)}  {lic}")
        lines.append(f"{''.ljust(w1)}  {''.ljust(w2)}    -> {folder}")
    lines += ["", "Full texts of the GNU licenses referenced above are in texts/.", ""]
    (out / "README.txt").write_text("\n".join(lines))
    print(f"licenses: {len(rows)} components -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

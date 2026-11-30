#!/bin/bash
# Checks a signed Tessera.app before it goes into a DMG.
#
#   macapp/verify.sh <path/to/Tessera.app> <arm64|x86_64> [--skip-smoke]
#
# 1. codesign --verify --deep --strict, the app's and the helpers' identifiers, and every
#    Mach-O's own signature
# 2. Info.plist (bundle id, minimum macOS, copyright) and the expected layout
# 3. every Mach-O (thin or universal): exactly one architecture (= target), minos <= 13.0, loads
#    nothing outside /usr/lib, /System and the bundle, no absolute rpaths, and no Homebrew path
#    (/opt/homebrew, /usr/local/Cellar, /usr/local/opt, /usr/local/Homebrew) anywhere in its bytes
# 4. symlinks stay inside the bundle
# 5. smoke test on a read-only COPY: starts the bundled Python + launch.py like the shell does
#    (scratch TESSERA_HOME and HOME, free port, a per-launch TESSERA_TOKEN, PATH =
#    Contents/Helpers + system dirs). Checks the token protocol (403 without it, the proof in
#    /api/capabilities, /?token= sets the cookie, the 0600 token file), imports a PNG, a HEIC and
#    a 2 s clip made with the bundled ffmpeg, exports one still (JPEG Display P3) and one video
#    (HEVC 10-bit .mov), probes them with the bundled ffprobe, then closes stdin and checks the
#    server and its process group stop and the token file is gone. Nothing may be written into
#    the bundle.
# 6. the repo's tests/test_video.py with Contents/Helpers first on PATH (bundled ffmpeg)
#
# Environment:
#   VERIFY_WORK     scratch folder (default: a new mktemp -d, deleted afterwards)
#   PYTEST_PYTHON   Python with requirements-dev.txt installed, for step 6 (default: the repo's
#                   .venv-test/bin/python, else python3). Set to "skip" to skip step 6.
# Running an x86_64 app's smoke test on Apple Silicon needs Rosetta 2.
set -euo pipefail

usage() { echo "usage: $0 <path/to/Tessera.app> <arm64|x86_64> [--skip-smoke]" >&2; exit 2; }
[[ $# -ge 2 && -d "$1/Contents" ]] || usage
APP=$(cd "$1" && pwd)
ARCH=$2
SMOKE=1
[[ "${3:-}" == --skip-smoke ]] && SMOKE=0
case "$ARCH" in arm64|x86_64) ;; *) usage ;; esac
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
# shellcheck source=ffmpeg/versions.env
source "$HERE/ffmpeg/versions.env"   # MACOS_MIN
# shellcheck source=python.env
source "$HERE/python.env"
# shellcheck source=macho.sh
source "$HERE/macho.sh"              # macho_files
C=$APP/Contents
R=$C/Resources
BUNDLE_ID=in.adityaseth.tessera
FAILS=0
pass() { printf '  ok    %s\n' "$*"; }
fail() { printf '  FAIL  %s\n' "$*"; FAILS=$((FAILS + 1)); }
section() { printf '\n== %s\n' "$*"; }

# version_le A B: true if dotted version A <= B
version_le() {
  awk -v a="$1" -v b="$2" 'BEGIN {
    na = split(a, x, "."); nb = split(b, y, "."); n = na > nb ? na : nb
    for (i = 1; i <= n; i++) { p = x[i] + 0; q = y[i] + 0; if (p < q) exit 0; if (p > q) exit 1 }
    exit 0 }'
}

# ------------------------------------------------------------------ 1. signature
section "code signature"
if out=$(codesign --verify --deep --strict --verbose=2 "$APP" 2>&1); then
  pass "codesign --verify --deep --strict"
else
  echo "$out" | sed 's/^/        /'
  fail "codesign --verify --deep --strict"
fi
# Captured once: piping codesign into `grep -q` breaks codesign's pipe, which pipefail reports as a failure.
display=$(codesign --display --verbose=2 "$APP" 2>&1)
ident=$(sed -n 's/^Identifier=//p' <<< "$display")
[[ "$ident" == "$BUNDLE_ID" ]] && pass "signed identifier $ident" || fail "signed identifier is '$ident', expected $BUNDLE_ID"
grep -q '^Signature=adhoc' <<< "$display" && pass "ad-hoc signature" || fail "not an ad-hoc signature"
grep -q '^Sealed Resources' <<< "$display" && pass "resources sealed" || fail "resources not sealed"
# sign.sh gives each helper its own identifier (a --deep seal would overwrite them with the app's).
for h in Helpers/ffmpeg:ffmpeg Helpers/ffprobe:ffprobe "Resources/python/bin/python$PBS_PYTHON_MINOR:python"; do
  f=$C/${h%:*} want=$BUNDLE_ID.${h##*:}
  got=$(codesign --display --verbose=2 "$f" 2>&1 | sed -n 's/^Identifier=//p')
  [[ "$got" == "$want" ]] && pass "${h%:*} signed as $got" || fail "${h%:*} identifier is '$got', expected $want"
done

# ------------------------------------------------------------------ 2. Info.plist and layout
section "Info.plist and layout"
plist() { /usr/libexec/PlistBuddy -c "Print :$1" "$C/Info.plist" 2>/dev/null || true; }
[[ "$(plist CFBundleIdentifier)" == "$BUNDLE_ID" ]] && pass "CFBundleIdentifier $BUNDLE_ID" || fail "CFBundleIdentifier"
[[ "$(plist LSMinimumSystemVersion)" == "$MACOS_MIN" ]] && pass "LSMinimumSystemVersion $MACOS_MIN" \
  || fail "LSMinimumSystemVersion is '$(plist LSMinimumSystemVersion)'"
VERSION=$(plist CFBundleShortVersionString)
[[ -n "$VERSION" ]] && pass "version $VERSION" || fail "no CFBundleShortVersionString"
copyright=$(plist NSHumanReadableCopyright)
if [[ "$copyright" =~ ^Copyright\ ©\ 2026(–20[0-9][0-9])?\ Aditya\ Seth\.\ Includes\ FFmpeg\ \(GPLv2\+\)\.$ ]]; then
  pass "copyright: $copyright"
else
  fail "NSHumanReadableCopyright is '$copyright'"
fi
grep -q '@[A-Z][A-Z0-9_]*@' "$C/Info.plist" && fail "unfilled placeholder in Info.plist"
for f in MacOS/Tessera Helpers/ffmpeg Helpers/ffprobe "Resources/python/bin/python$PBS_PYTHON_MINOR" \
         Resources/app/launch.py Resources/app/server.py Resources/app/collage/__init__.py \
         Resources/app/static/index.html Resources/site-packages Resources/licenses/README.txt \
         Resources/licenses/FFmpeg/FFMPEG-SOURCES.txt Resources/Tessera.icns PkgInfo; do
  [[ -e "$C/$f" ]] && pass "$f" || fail "missing Contents/$f"
done
app_ver=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$R/app/collage/__init__.py" 2>/dev/null || true)
[[ "$app_ver" == "$VERSION" ]] && pass "server version matches ($app_ver)" || fail "server version $app_ver != $VERSION"
for d in test idlelib tkinter turtledemo ensurepip site-packages/pip; do
  [[ ! -e "$R/python/lib/python$PBS_PYTHON_MINOR/$d" ]] || fail "not pruned: python/lib/python$PBS_PYTHON_MINOR/$d"
done

# ------------------------------------------------------------------ 3. Mach-O files
section "Mach-O files (arch $ARCH, minos <= $MACOS_MIN, load paths, no Homebrew paths)"
n=0 maxmin=0 hb=0
if ! MACHO=$(macho_files "$C"); then
  fail "could not list the Mach-O files"; MACHO=
fi
while IFS= read -r f; do
  [[ -n "$f" ]] || continue
  n=$((n + 1))
  rel=${f#"$APP"/}
  archs=$(lipo -archs "$f" 2>/dev/null || echo '?')
  [[ "$archs" == "$ARCH" ]] || fail "$rel: architectures '$archs'"
  mins=$(xcrun vtool -show-build "$f" 2>/dev/null | awk '
    /cmd LC_VERSION_MIN_MACOSX/ { vm = 1 }
    $1 == "minos" { print $2 }
    vm && $1 == "version" { print $2; vm = 0 }')
  [[ -n "$mins" ]] || fail "$rel: no minimum macOS version"
  for m in $mins; do
    version_le "$m" "$MACOS_MIN" || fail "$rel: minos $m > $MACOS_MIN"
    version_le "$m" "$maxmin" || maxmin=$m
  done
  # Only real load commands. `otool -L` also lists a dylib's own LC_ID_DYLIB (e.g. delocate's
  # /DLC/... names), which is not something it loads.
  while IFS= read -r dep; do
    case "$dep" in
      /usr/lib/*|/System/Library/*|@rpath/*|@loader_path/*|@executable_path/*) ;;
      *) fail "$rel: loads $dep" ;;
    esac
  done < <(otool -l "$f" | awk '/cmd LC_(LOAD_DYLIB|LOAD_WEAK_DYLIB|REEXPORT_DYLIB|LOAD_UPWARD_DYLIB|LAZY_LOAD_DYLIB)$/ {
             getline; getline; print $2 }')
  # build_app.sh strips search paths left by the machines the wheels were built on.
  while IFS= read -r rp; do
    case "$rp" in @loader_path*|@executable_path*|/usr/lib/*|/System/Library/*) ;; *) fail "$rel: LC_RPATH $rp" ;; esac
  done < <(otool -l "$f" | awk '/cmd LC_RPATH/ {getline; getline; print $2}')
  codesign --verify --strict "$f" 2>/dev/null || fail "$rel: own signature invalid"
  # -a: read binaries as text (grep skips binary files otherwise, so nothing would ever match).
  if found=$(grep -a -o -e /opt/homebrew -e /usr/local/Cellar -e /usr/local/opt -e /usr/local/Homebrew "$f" \
               | sort -u | paste -sd ' ' -); [[ -n "$found" ]]; then
    fail "$rel: embeds Homebrew path(s) $found"; hb=1
  fi
done <<< "$MACHO"
[[ $n -gt 0 ]] && pass "$n Mach-O files checked (highest minos $maxmin)" || fail "no Mach-O files found"
for d in MacOS/Tessera Helpers/ffmpeg Helpers/ffprobe; do
  grep -qxF "$C/$d" <<< "$MACHO" || fail "$d is not in the Mach-O list"
done
[[ $hb == 0 && $n -gt 0 ]] && pass "no Homebrew paths in any Mach-O (MacOS, Helpers, Resources)"

# ------------------------------------------------------------------ 4. symlinks
section "symlinks"
bad=0
while IFS= read -r l; do
  target=$(readlink "$l")
  resolved=$(cd "$(dirname "$l")" && cd "$(dirname "$target")" 2>/dev/null && pwd -P || echo /nonexistent)
  if [[ "$target" == /* || "$resolved" != "$APP"* ]]; then
    fail "${l#"$APP"/} -> $target points outside the bundle"; bad=1
  fi
done < <(find "$APP" -type l)
[[ $bad == 0 ]] && pass "all symlinks are relative and inside the bundle"

if [[ $SMOKE == 0 ]]; then
  section "smoke test skipped (--skip-smoke)"
else
  # ---------------------------------------------------------------- 5. smoke test (read-only copy)
  section "smoke test on a read-only copy"
  if [[ -n "${VERIFY_WORK:-}" ]]; then
    mkdir -p "$VERIFY_WORK"; WORK=$(cd "$VERIFY_WORK" && pwd); KEEP=1
  else
    WORK=$(mktemp -d -t tessera-verify); KEEP=0
  fi
  COPY=$WORK/ro/Tessera.app
  cleanup() {
    [[ -d "$WORK/ro" ]] && chmod -R u+w "$WORK/ro" 2>/dev/null
    rm -rf "$WORK/ro"
    [[ $KEEP == 1 ]] || rm -rf "$WORK"
  }
  trap cleanup EXIT
  rm -rf "$WORK/ro" "$WORK/smoke"; mkdir -p "$WORK/ro" "$WORK/smoke"
  ditto "$APP" "$COPY"
  chmod -R a-w "$COPY"
  (cd "$COPY" && find . -print0 | xargs -0 stat -f '%N %z %m %p' | sort) > "$WORK/smoke/before.txt"

  cat > "$WORK/smoke/smoke.py" <<'PYEOF'
"""Starts the server from a read-only Tessera.app copy like the shell does and exports a still and a video."""
import hashlib, json, os, secrets, signal, socket, stat, subprocess, sys, time, urllib.error, urllib.request, uuid
from pathlib import Path

contents, work = Path(sys.argv[1]), Path(sys.argv[2])
res, helpers = contents / "Resources", contents / "Helpers"
sys.path.insert(0, str(res / "site-packages"))   # Pillow/pillow-heif, only to make test images
from PIL import Image
import pillow_heif

ffmpeg, ffprobe = str(helpers / "ffmpeg"), str(helpers / "ffprobe")
report = {}


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what, flush=True)
    if not cond:
        report.setdefault("failures", []).append(what)


def free_port(start=5180):
    for p in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                pass
    raise SystemExit("no free port")


def probe(path):
    out = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


# Test media: a PNG gradient, the same as HEIC (via pillow-heif), a 2 s clip from the bundled ffmpeg.
media = work / "media"
media.mkdir(parents=True, exist_ok=True)
img = Image.linear_gradient("L").resize((640, 480)).convert("RGB")
img = Image.merge("RGB", (img.getchannel(0), img.getchannel(0).transpose(Image.FLIP_LEFT_RIGHT),
                          Image.new("L", img.size, 128)))
img.save(media / "gradient.png")
pillow_heif.from_pillow(img).save(media / "gradient.heic", quality=80)
clip = media / "clip.mp4"
has_ffmpeg = os.access(ffmpeg, os.X_OK) and os.access(ffprobe, os.X_OK)
check(has_ffmpeg, "bundled ffmpeg and ffprobe present")
if has_ffmpeg:  # without them, still run the server and the still export, then fail
    subprocess.run([ffmpeg, "-v", "error", "-y", "-filter_complex",
                    "testsrc2=size=640x360:rate=30:duration=2[v];sine=frequency=440:duration=2[a]",
                    "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-movflags", "+faststart", str(clip)], check=True)
    p = probe(clip)
    check(abs(float(p["format"]["duration"]) - 2.0) < 0.2,
          f"bundled ffmpeg made a 2 s test clip ({p['format']['duration']} s)")

port = free_port()
base = f"http://127.0.0.1:{port}"
home = work / "home"
data = home / "Library" / "Application Support" / "Tessera"
data.mkdir(parents=True, exist_ok=True)
token = secrets.token_urlsafe(32)  # the per-launch secret, as the shell passes it
auth = {"X-Tessera-Token": token}
token_file = data / f"server-{port}.token"
env = {"HOME": str(home), "TESSERA_INSTALL": "app", "TESSERA_HOME": str(data), "PORT": str(port),
       "NO_BROWSER": "1", "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(work / "tmp"),
       "PATH": f"{helpers}:/usr/bin:/bin:/usr/sbin:/sbin", "TESSERA_TOKEN": token}
(work / "tmp").mkdir(exist_ok=True)
log = open(work / "server.log", "wb")
t0 = time.monotonic()
proc = subprocess.Popen([str(res / "python/bin/python3.14"), "-I", "-B", str(res / "app/launch.py")],
                        stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, env=env, cwd="/")


def get(path, timeout=5):
    with urllib.request.urlopen(urllib.request.Request(base + path, headers=auth), timeout=timeout) as r:
        return r.status, r.read()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def raw_get(path, headers=None):
    """(status, headers, body) without the token header and without following redirects."""
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=5) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def post_json(path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Origin": base, **auth})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def upload(path):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{path.name}\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(base + "/api/media", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}", "Origin": base,
                                          **auth})
    with urllib.request.urlopen(req, timeout=180) as r:
        up = json.load(r)
    if up.get("errors"):
        raise RuntimeError(f"import of {path.name} failed: {up['errors']}")
    return up["items"][0]


def export(body, timeout=300):
    t = time.monotonic()
    jid = post_json("/api/export", body)["id"]
    while time.monotonic() - t < timeout:
        job = json.loads(get(f"/api/export/{jid}")[1])
        if job["status"] != "running":
            return job, round(time.monotonic() - t, 2)
        time.sleep(0.2)
    raise RuntimeError("export timed out")


def group():
    out = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,comm="], capture_output=True, text=True).stdout
    return [l.split(None, 2) for l in out.splitlines() if int(l.split()[1]) == proc.pid]


try:
    caps = None
    while time.monotonic() - t0 < 60:
        if proc.poll() is not None:
            raise RuntimeError("server exited early")
        try:
            caps = json.loads(get("/api/capabilities", 1)[1])
            break
        except OSError:
            time.sleep(0.05)
    report["startup_s"] = round(time.monotonic() - t0, 2)
    check(bool(caps) and caps.get("install") == "app", f"server up on port {port} in {report['startup_s']} s, install=app")
    want = hashlib.sha256(f"tessera-proof:{token}".encode()).hexdigest()
    check(bool(caps) and caps.get("proof") == want, "/api/capabilities proves it knows this launch's token")
    try:
        st_mode = token_file.stat().st_mode
        check(stat.S_IMODE(st_mode) == 0o600 and token_file.read_text() == token,
              f"token file {token_file.name} holds the token, mode {oct(stat.S_IMODE(st_mode))}")
    except OSError as e:
        check(False, f"token file {token_file.name}: {e}")
    st, hdrs, body = raw_get("/", {"Accept": "text/html"})
    check(st == 403 and b"<code>" in body and b"tessera" in body.lower(), f"GET / without the token: {st}, the help page")
    st, hdrs, body = raw_get("/api/capabilities")
    check(st == 403 and "json" in (hdrs.get("Content-Type") or ""), f"GET /api/capabilities without the token: {st} JSON")
    st, hdrs, body = raw_get("/?token=not-the-token", {"Accept": "text/html"})
    check(st == 403, f"GET /?token=<wrong> is refused ({st})")
    st, hdrs, body = raw_get(f"/?token={token}")
    cookie = hdrs.get("Set-Cookie") or ""
    check(st == 302 and hdrs.get("Location", "").endswith("/") and cookie.startswith(f"tessera_{port}={token}")
          and "HttpOnly" in cookie and "SameSite=Strict" in cookie,
          f"GET /?token=<token>: {st} to {hdrs.get('Location')}, session cookie set")
    st, hdrs, html = raw_get("/", {"Cookie": f"tessera_{port}={token}"})
    check(st == 200 and b"<script" in html, "the cookie opens the editor")
    st, html = get("/")
    check(st == 200 and b"<script" in html, "editor page served")
    check(get("/static/js/app.js")[0] == 200, "app.js served")

    png, heic = upload(media / "gradient.png"), upload(media / "gradient.heic")
    check(heic.get("width") == 640 and png.get("kind") != "video", "imported PNG and HEIC")
    vid = upload(clip) if has_ffmpeg else None
    if vid:
        check(vid.get("kind") == "video", "imported the clip")

    still = {"canvas": {"aspect": [2, 1], "bg": "#ffffff"},
             "tiles": [{"mediaId": heic["id"], "x": 0, "y": 0, "w": 0.5, "h": 1},
                       {"mediaId": png["id"], "x": 0.5, "y": 0, "w": 0.5, "h": 1}]}
    job, secs = export({"format": "jpeg-p3", "longEdge": 1600, "quality": 90, "collage": still})
    ok = job["status"] == "done" and Path(job["path"]).is_file()
    check(ok, f"still export (JPEG Display P3) in {secs} s")
    if ok:
        out = Path(job["path"])
        check(str(out).startswith(str(home)), "export went to the scratch HOME")
        p3 = (res / "app/collage/assets/DisplayP3.icc").read_bytes()  # the compact P3 profile Tessera embeds
        with Image.open(out) as im:
            check(im.size == (1600, 800) and im.info.get("icc_profile") == p3,
                  f"still is {im.size[0]}x{im.size[1]} with Tessera's Display P3 profile")

    if not vid:
        raise RuntimeError("video export skipped: no bundled ffmpeg")
    vbody = {"canvas": {"aspect": [16, 9], "bg": "#000000"},
             "tiles": [{"mediaId": vid["id"], "x": 0, "y": 0, "w": 0.5, "h": 1},
                       {"mediaId": png["id"], "x": 0.5, "y": 0, "w": 0.5, "h": 1}]}
    job, secs = export({"format": "mov-hevc-p3", "longEdge": 1280, "collage": vbody,
                        "video": {"durationMode": "longest"}})
    ok = job["status"] == "done" and Path(job["path"]).is_file()
    check(ok, f"video export (HEVC 10-bit .mov) in {secs} s" + ("" if ok else f": {job}"))
    if ok:
        p = probe(job["path"])
        v = next(s for s in p["streams"] if s["codec_type"] == "video")
        check(v["codec_name"] == "hevc" and v["pix_fmt"] == "yuv420p10le" and v.get("codec_tag_string") == "hvc1",
              f"video is {v['codec_name']} {v['pix_fmt']} {v.get('codec_tag_string')} {v['width']}x{v['height']}")
        check(abs(float(p["format"]["duration"]) - 2.0) < 0.3, f"video lasts {p['format']['duration']} s")

    t1 = time.monotonic()
    proc.stdin.close()
    rc = proc.wait(15)
    while group() and time.monotonic() - t1 < 10:
        time.sleep(0.05)
    check(rc == 0 and not group(), f"closing stdin stopped the server (exit {rc}) and its process group")
    check(not token_file.exists(), "the token file was removed on exit")
except Exception as e:  # noqa: BLE001
    check(False, f"{type(e).__name__}: {e}")
finally:
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
    log.close()

(work / "report.json").write_text(json.dumps(report, indent=1))
if report.get("failures"):
    print("---- server.log (tail)")
    print("\n".join((work / "server.log").read_text(errors="replace").splitlines()[-40:]))
    sys.exit(1)
PYEOF

  if "$COPY/Contents/Resources/python/bin/python$PBS_PYTHON_MINOR" -I -B "$WORK/smoke/smoke.py" \
       "$COPY/Contents" "$WORK/smoke"; then
    :
  else
    FAILS=$((FAILS + 1))
  fi
  (cd "$COPY" && find . -print0 | xargs -0 stat -f '%N %z %m %p' | sort) > "$WORK/smoke/after.txt"
  if cmp -s "$WORK/smoke/before.txt" "$WORK/smoke/after.txt"; then
    pass "nothing in the read-only bundle changed"
  else
    diff "$WORK/smoke/before.txt" "$WORK/smoke/after.txt" | head -20 | sed 's/^/        /'
    fail "the bundle changed while running"
  fi

  # ---------------------------------------------------------------- 6. tests/test_video.py
  section "tests/test_video.py with the bundled ffmpeg"
  PYTEST_PYTHON=${PYTEST_PYTHON:-}
  if [[ -z "$PYTEST_PYTHON" ]]; then
    if [[ -x "$REPO/.venv-test/bin/python" ]]; then PYTEST_PYTHON=$REPO/.venv-test/bin/python; else PYTEST_PYTHON=python3; fi
  fi
  if [[ "$PYTEST_PYTHON" == skip ]]; then
    echo "  (skipped: PYTEST_PYTHON=skip)"
  else
    H=$COPY/Contents/Helpers
    mkdir -p "$WORK/pytest-tmp"
    if [[ "$(PATH="$H:$PATH" command -v ffmpeg)" != "$H/ffmpeg" ]]; then
      fail "bundled ffmpeg is not first on PATH"
    elif out=$(cd "$REPO" && PATH="$H:$PATH" TMPDIR="$WORK/pytest-tmp" "$PYTEST_PYTHON" -m pytest -q -rs \
                 -p no:cacheprovider tests/test_video.py 2>&1); then
      echo "$out" | tail -n 3 | sed 's/^/        /'
      # The WebM probe test needs a VP9 encoder, which the bundled FFmpeg leaves out on purpose
      # (Tessera never writes WebM). Any other skip means the bundled ffmpeg is missing something.
      other_skips=$(grep '^SKIPPED' <<< "$out" | grep -v 'built without libvpx' || true)
      if [[ -n "$other_skips" ]]; then fail "tests/test_video.py skipped tests: $other_skips"; else pass "tests/test_video.py"; fi
    else
      echo "$out" | tail -n 30 | sed 's/^/        /'
      fail "tests/test_video.py"
    fi
  fi
fi

echo
if [[ $FAILS -gt 0 ]]; then
  echo "verify: $FAILS check(s) FAILED for $APP"
  exit 1
fi
echo "verify: all checks passed for $APP ($ARCH, $(du -sh "$APP" | cut -f1))"

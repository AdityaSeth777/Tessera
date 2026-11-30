# Tessera for Mac (Tessera.app)

Tessera.app is the same local editor as `./start.sh` and the Homebrew `tessera` CLI, wrapped in a
native window. Nothing in the server or the editor is forked for the app. The shell starts the
unchanged `server.py` on a private Python and shows it in a WKWebView.

- Two single-architecture builds: **Apple Silicon** (arm64) and **Intel** (x86_64). macOS 13.0 or later.
- Ad-hoc signed and not notarized, so Gatekeeper asks once (see [First launch](#first-launch-gatekeeper)).
- Bundle id `in.adityaseth.tessera`. Homebrew cask `tessera-app` (the formula `tessera` is the CLI).
- Shares the photo library and settings with the CLI: `~/Library/Application Support/Tessera`.
- Every launch has its own secret, so only the app's window can use its server (see
  [Per-launch secret](#per-launch-secret)).
- **Tessera > About Tessera** credits the author (Aditya Seth, adityaseth.in), links the GitHub
  repo and @AdityaSeth777, and credits FFmpeg. **Help > Third-party Licenses** opens
  `Resources/licenses`. The copyright in `Info.plist` and the licence index is
  `2026–<build year>` Aditya Seth (just `2026` in 2026); the repo's `LICENSE` keeps 2026.

## Architecture

```
Tessera.app/Contents/
  Info.plist                      from shell/Info.plist.in (@VERSION@, @BUILD@, @COPYRIGHT_YEARS@)
  MacOS/Tessera                   Swift AppKit shell (shell/main.swift, built with swiftc)
  Helpers/ffmpeg, ffprobe         static FFmpeg 9.1, GPLv2+ (ffmpeg/)
  Resources/
    python/                       python-build-standalone CPython 3.14, pruned (python.env)
    site-packages/                wheels from packaging/homebrew/requirements.lock
    app/                          server.py, collage/, static/, launch.py
    licenses/                     every third-party licence + README.txt index (licenses/collect.py)
    BUILDINFO.txt                 versions and sha256 of everything that went in
    Tessera.icns                  made from assets/logo.svg
```

When it starts, the shell:

1. Picks port 5180, or the next free one, and makes this launch's secret: 32 random bytes from
   `SecRandomCopyBytes`, base64url.
2. Runs `Resources/python/bin/python3.14 -I -B Resources/app/launch.py`. The environment is
   `TESSERA_INSTALL=app`, `TESSERA_HOME=~/Library/Application Support/Tessera`, `PORT`,
   `TESSERA_TOKEN=<secret>`, `NO_BROWSER=1`, `PYTHONDONTWRITEBYTECODE=1` and
   `PATH=<app>/Contents/Helpers:/usr/bin:/bin:/usr/sbin:/sbin`.
   stdin is a pipe the shell holds open. Output goes to `~/Library/Logs/Tessera/server.log`
   (moved to `server.log.1` at launch once it is over 5 MB). The shell creates the data folder
   and the log folder as 0700 and the log file as 0600.
3. `launch.py` adds `app/` and `site-packages/` to `sys.path`, since `-I` ignores `PYTHONPATH`.
   It then becomes a process group leader and watches stdin. When the shell goes away for any
   reason (quit, crash or force quit), stdin reaches EOF and `launch.py` stops the whole group,
   including running ffmpeg exports, and removes the server's token file.
4. Polls `GET /api/capabilities` with `X-Tessera-Token`. It trusts the server only when the reply
   has `"app": "Tessera"`, `"install": "app"` and `"proof"` equal to
   `sha256("tessera-proof:" + secret)`, so a different program that grabbed the port can't pose
   as its child.
5. Loads `http://127.0.0.1:<port>/?token=<secret>` in a WKWebView as the first page. The server
   sets the session cookie and redirects to `/`. It injects `window.tesseraNative` (see
   [Native bridge](#native-bridge-windowtesseranative)); only that origin can use it. Every HTTP
   request the shell makes itself (polling, `/api/settings`, ...) sends `X-Tessera-Token`.

The CLI (port 5173, or the next free one) and the app (port 5180, or the next free one) can run at the same time on the same library
and settings folder. The media index and settings use cross-process locks (`collage/media.py`,
`collage/settings.py`).

### Per-launch secret

The same protocol is used by every way of starting Tessera (`./start.sh`, the `tessera` command,
`brew services` and the app):

- Whoever starts the server may pass `TESSERA_TOKEN`. Without it, `server.py` makes one
  (`secrets.token_urlsafe(32)`). `server.py` removes it from its environment at start, so
  ffmpeg and other child processes don't inherit it.
- While it runs, the server keeps the token in `<TESSERA_HOME>/server-<port>.token` (mode 0600)
  and removes it on exit. `tessera` reads it to open a server it didn't start.
- A request is accepted with the header `X-Tessera-Token: <token>` or the cookie
  `tessera_<port>=<token>` (the port is in the name because cookies on 127.0.0.1 are shared by
  all ports). `GET /?token=<token>` sets that cookie (HttpOnly, SameSite=Strict, session) and
  redirects to `/`.
- Without it, pages get a 403 page that says to open Tessera with the `tessera` command or the
  app (old bookmarks land there), and everything else gets a 403 JSON error. The Host and Origin
  checks still come first.
- `/api/capabilities` includes `"proof"`: the sha256 hex of `"tessera-proof:" + token`.
- `./start.sh` keeps Werkzeug's request log; a log filter replaces `?token=` values in it with
  `<hidden>`.

`verify.sh` checks all of this against the bundled server.

### Native bridge (`window.tesseraNative`)

The shell injects this frozen object only into its own page (`http://127.0.0.1:<port>`), and
the message handler answers only the main frame of that origin in the app's own web view. Every
method returns a Promise. The editor uses it only when `/api/capabilities` says
`"install": "app"` and the object exists; browsers never take these paths.

| Member | Result | What it does |
| --- | --- | --- |
| `version` | string | The app version (`CFBundleShortVersionString`). Not a function. |
| `pickFolder(initialPath)` | `string` or `null` | Native folder picker as a sheet, starting at `initialPath` (or its nearest existing parent). `null` when cancelled. |
| `revealFile(absPath)` | `boolean` | Shows the file or folder in Finder. `false` unless the path exists inside the export folder or the data folder (see the folder rule below). |
| `openFile(absPath)` | `boolean` | Opens an image or video in its default app, or a plain folder in Finder, with the same folder rule. Apps and other packages, SVG files (they open in a browser, where scripts run) and every other file type are refused (`false`). |
| `getLoginItem()` | `{enabled, status, canChange, reason}` | "Open at login" state (`SMAppService.mainApp`). `status` is `enabled`, `notRegistered`, `requiresApproval`, `notFound` or `unavailable`. |
| `setLoginItem(enabled)` | same object | Turns it on or off and returns the new state. |
| `getCloseBehavior()` | `"ask"`, `"quit"` or `"keep"` | What closing the window does. |
| `setCloseBehavior(value)` | the stored value | Rejects anything other than the three values. |
| `welcomeNeeded()` | `boolean` | `true` until `markWelcomeDone()` was called once. |
| `markWelcomeDone()` | `null` | Records that the app welcome was shown. |
| `copyText(text)` | `boolean` | Puts `text` (1 to 10,000 characters) on the clipboard. `navigator.clipboard` isn't dependable in WKWebView, so the editor's Copy buttons use this in the app and fall back to `navigator.clipboard` elsewhere. |

The folder rule: paths must be absolute and are resolved (symlinks and `..`) before the check.
The data folder is always allowed. The export folder is read from `<data folder>/settings.json`
on disk at each call, never over HTTP, and defaults to `~/Pictures/Tessera` when the file doesn't
set it. If the export folder is relative, a package, or a broad folder such as `/`, the home
folder, `~/Library`, `/Applications` or `/Volumes` (`isBroadRoot` has the full list), only the
data folder is allowed.

The shell in turn calls `window.tesseraEditor` for its menus. Keep this table, `bridgeScript` in
`shell/main.swift` and `static/js/app.js` in step.

Nothing is written inside the bundle at runtime. The `.pyc` files are compiled ahead of time
with `--invalidation-mode unchecked-hash` and the interpreter runs with `-B`, so the signature
stays valid. `verify.sh` checks this on a read-only copy.

## Building locally

You need the Xcode Command Line Tools, plus a Python 3.11 or newer for the build tools only
(the cmake/meson venv for FFmpeg needs 3.10 or newer, the dmgbuild venv 3.11 or newer; set
`PYTHON=/path/to/python3` if `python3` is older). Nothing from Homebrew goes into the app.
Building only the Swift shell needs nothing but the Command Line Tools.

```sh
V=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' collage/__init__.py)
OUT=build/macapp          # any folder; build/ isn't in .gitignore, so don't commit it

# 1. FFmpeg (about 5 minutes the first time; reuse the folder afterwards)
macapp/ffmpeg/build.sh arm64 "$OUT/ffmpeg-prefix" "$OUT/ffmpeg-arm64"
macapp/ffmpeg/check.sh "$OUT/ffmpeg-arm64"

# 2. The app: Python, wheels, app code, shell, icon, licences, pruning, bytecode
FFMPEG_DIR="$OUT/ffmpeg-arm64" macapp/build_app.sh arm64 "$V" "$OUT"

# 3. Sign inside-out (ad hoc) and seal
macapp/sign.sh "$OUT/Tessera.app"

# 4. Verify: signature, single arch, minos <= 13.0, no Homebrew paths, then a smoke test
#    on a read-only copy (still + video export) and tests/test_video.py on the bundled ffmpeg
macapp/verify.sh "$OUT/Tessera.app" arm64

# 5. Disk image + .sha256
macapp/dmg/build_dmg.sh "$OUT/Tessera.app" arm64 "$V" "$OUT/dist"
```

If you leave out `FFMPEG_DIR`, `build_app.sh` builds FFmpeg itself into `<outdir>/work-<arch>/`.
The version must match `collage/__init__.py`. Use `x86_64` for the Intel build. Building or
smoke-testing the architecture your Mac isn't needs Rosetta 2, because the build runs the
bundled interpreter. CI builds each architecture on its own runner.

To try the shell against the repo without building a bundle, build it with
`macapp/shell/build.sh --dev arm64 <out>`. Only `--dev` builds read the dev environment variables listed
at the top of `shell/main.swift` (`TESSERA_SHELL_PYTHON`, `TESSERA_SHELL_APPDIR`, ...); release builds
ignore them, so nothing in the launch environment can redirect a shipped app. For example, with
the repo's `.venv` (made by `./start.sh`) and a separate data folder:

```sh
macapp/shell/build.sh --dev arm64 /tmp/tessera-dev/Tessera
TESSERA_SHELL_PYTHON="$PWD/.venv/bin/python" \
TESSERA_SHELL_APPDIR="$PWD/macapp" \
TESSERA_SHELL_HELPERS="$(dirname "$(command -v ffmpeg)")" \
TESSERA_SHELL_HOME=/tmp/tessera-dev/home \
TESSERA_SHELL_INSPECTABLE=1 \
  /tmp/tessera-dev/Tessera
```

`launch.py` finds `server.py` one folder up when it isn't next to it, and uses the interpreter's
own packages (or `TESSERA_DEV_SITE_PACKAGES`). A bare binary isn't an app bundle, so "Open at
login" reports `unavailable` there.

### What each script does

| Script | Purpose |
| --- | --- |
| `build_app.sh <arch> <version> <outdir>` | Assembles `Tessera.app`. It checks each download against its pin: pbs by sha256, wheels downloaded first and their sha256 recorded in `BUILDINFO.txt`. It also prunes pbs (test, idlelib, tkinter/Tcl/Tk, turtledemo, ensurepip, pip, headers, libpython) and the wheels (tests, numpy headers/f2py, bin), thins universal2 binaries to one arch, and runs an import check. `BUILD_NUMBER` (CFBundleVersion, default the version) may only hold letters, digits, `.` and `-`. The copyright reads `2026`, or `2026–<build year>` in later years. |
| `sign.sh <app>` | `codesign -s -` on every Mach-O in `Helpers/` and `Resources/`, deepest first, with the identifiers `in.adityaseth.tessera.ffmpeg`, `.ffprobe` and `.python` for the helpers. Then `codesign --force -s -` on the app (no `--deep`, which would overwrite those signatures) to sign the shell and seal `Resources`. No hardened runtime, because library validation would reject ad-hoc signed extension modules. |
| `verify.sh <app> <arch>` | Everything listed in its header, including the token protocol and a scan of every Mach-O's bytes for Homebrew paths. It exits non-zero on any failure. |
| `macho.sh` | `macho_files <dir>...`, shared by the three scripts above: every Mach-O file, thin or universal. `file` prints extra "(for architecture ...)" lines for universal files; only its main lines are used. |
| `dmg/build_dmg.sh` | Uses dmgbuild (hash-pinned in `dmg/requirements.txt`, in its own venv) to build an APFS/ULMO image with the app, an `Applications` link and a background with the first-launch steps (`dmg/background.swift`). It writes `Tessera-<ver>-AppleSilicon.dmg` or `-Intel.dmg` plus `.sha256`. |
| `cask/generate_cask.py` | Writes `Casks/tessera-app.rb` from `cask/tessera-app.rb.template` and the two DMG checksums. |
| `licenses/collect.py` | Fills `Resources/licenses/`. It fails if a wheel has no licence file, or if the bundled pillow-heif (and the libheif, libde265 and x265 inside it) doesn't match `licenses/bundled-sources.env`. |
| `licenses/bundled-sources.env` | Pinned URLs and sha256 of the GPL/LGPL sources inside the pillow-heif wheel, and of the pillow-heif source. Re-pin it whenever `requirements.lock` changes pillow-heif (the file says how). |

## How releases are produced

Pushing a tag `vX.Y.Z` runs `.github/workflows/release.yml`. The Homebrew formula and the Mac
app ship together, in one release and one tap PR:

1. **release** (unchanged): tests, a tag/version check, the source tarball, notes from
   CHANGELOG.md, and the GitHub release.
2. **macapp** calls `.github/workflows/macapp.yml` with the version. It builds on `macos-15`
   (arm64) and `macos-15-intel` (x86_64): FFmpeg (cached by the hash of `ffmpeg/versions.env` and
   `ffmpeg/build.sh`), then `check.sh`, `build_app.sh`, `sign.sh`, `verify.sh` and
   `build_dmg.sh`. It mounts the DMG to check it, then uploads `Tessera-<ver>-<label>.dmg`, its
   `.sha256` and the `.buildinfo.txt` as the artifact `tessera-dmg-<arch>`, all at the artifact's
   root (every path comes from `build/dist/`).
3. **macapp-release** attaches both DMGs and their `.sha256` files to the release. It also
   attaches every source tarball the GPL and LGPL require, downloaded again and checked against
   their pins: FFmpeg, x264, x265 and dav1d (`ffmpeg/versions.env`), and libheif, libde265 and
   the pillow-heif source (`licenses/bundled-sources.env`; pillow-heif's x265 is the same
   tarball as FFmpeg's, attached once). It appends a "Tessera for Mac" section to the release
   notes. All of this goes onto the **draft** release that the release job created.
4. **publish** checks that the tarball and both DMGs are on the draft, then publishes it. The
   repository has GitHub's immutable releases on, so a published release's files are locked and
   its tag can't be reused: nothing may be attached after this step.
5. **tap** opens **one** PR in `AdityaSeth777/homebrew-tap` with `Formula/tessera.rb` and
   `Casks/tessera-app.rb`, after publishing (the download URLs only work for a published
   release). It needs the `TESSERA_BOT_TOKEN` secret.

**The formula PR waits for the Mac app.** Before the app existed, the formula PR opened right
after the release job. Now `tap` runs after `macapp-release`, so the CLI update reaches the tap
only when both Mac builds are done: up to about an hour (90 minute job
timeout) when FFmpeg isn't cached. This is deliberate (one release, one PR). If the Mac app
fails, the release stays an unpublished draft and no PR opens: fix the cause and re-run the failed
jobs (`gh run rerun <run-id> --failed`); the draft then publishes and the PR opens. If a run is
cancelled, do the same, or publish and update the tap by hand with
`packaging/homebrew/generate_formula.py` and `cask/generate_cask.py`.

In the tap, CI tests the formula and builds the Apple Silicon bottle (test-bot skips Intel while homebrew/core has no Intel bottles for `ffmpeg` and `python@3.14`), and a cask job audits the cask
(`brew audit --cask --strict --online`) and installs it on Apple Silicon and Intel. The PR
publishes the bottles and merges itself only when all of them pass.

`macapp.yml` also runs on its own for pull requests (and pushes to `main` and `dev`) that touch
anything that goes into the app or that `verify.sh` runs: `macapp/`,
`.github/workflows/macapp.yml`, `server.py`, `collage/`, `static/`, `assets/logo.svg`,
`packaging/homebrew/requirements.lock`, `requirements-dev.txt` and `tests/test_video.py`. So a
change that breaks the app build fails its pull request, not the release.

### Licences and sources

The release must carry the corresponding source for every GPL/LGPL binary in the app:
`ffmpeg`/`ffprobe` (see `ffmpeg/README.md`) and the dylibs in the pillow-heif wheel (x265,
GPL-2.0; libheif and libde265, LGPL-3.0). `macapp-release` attaches them; `Resources/licenses/`
in the app lists them (`README.txt`, `FFmpeg/FFMPEG-SOURCES.txt` and
`python-packages/pillow_heif-<v>/SOURCES.txt`). When `requirements.lock` moves pillow-heif to a
new version, re-pin `licenses/bundled-sources.env` from that tag's `libheif/build_libs.py`;
the build stops until you do.

## First launch (Gatekeeper)

Tessera isn't notarized, because there is no paid Apple Developer ID. Downloads from a browser
and `brew install --cask` keep the quarantine flag, so macOS blocks the first launch. On
macOS 15 and later, right-click > Open no longer gets around this. The way through is:

1. Open Tessera. macOS says it can't check it for malicious software. Click **Done**.
2. Open **System Settings > Privacy & Security**, scroll down, click **Open Anyway** next to
   Tessera, and confirm with your password.

This is needed once per version, because each build has a new signature. The DMG background
and the cask caveat both explain it. Nobody is told to remove the quarantine flag.

### Manual test checklist (needs a person: these dialogs can't be automated)

Run these on a release-candidate DMG, downloaded with a browser so it's quarantined. Test on
the newest macOS, and on macOS 13 if possible. Use one Apple Silicon Mac, and one Intel Mac or
Rosetta for the Intel DMG.

- [ ] The DMG opens. The window shows the app, the Applications link and readable steps in
      light and dark mode. The volume icon is the Tessera icon.
- [ ] Opening the app straight from the DMG shows the shell's "move to Applications" message.
- [ ] Drag the app to /Applications and open it. Gatekeeper blocks it with **Done** /
      **Move to Trash**, and nothing runs.
- [ ] **Open Anyway** in Privacy & Security appears for Tessera. After confirming, the app opens.
- [ ] The window shows the editor within a few seconds. The first run shows "Set up Tessera"
      with the Mac app section. If the CLI was set up before, it shows the small welcome.
- [ ] "Open Tessera at login" turns on. After logging out and back in, Tessera starts. Turning
      it off in Settings works, and so does System Settings > General > Login Items.
- [ ] Closing the window asks once: Quit or keep running. The choice is remembered and can be
      changed in Settings. Reopening from the Dock brings the window back.
- [ ] Import a HEIC, a Live Photo/video, and a ProRes or HEVC clip. Export JPEG HDR and HEVC
      HLG. **Show in Finder** and **Open** work.
- [ ] Run `tessera` (CLI) at the same time. Both see the same library, and imports from both
      survive.
- [ ] Quit during a video export. The app warns. After quitting, no `ffmpeg` or `python3.14`
      processes are left (`pgrep -fl Tessera.app`).
- [ ] Help > Third-party Licenses opens `Resources/licenses`, and README.txt lists everything.
- [ ] Settings > check for updates shows the app hint (Releases page or
      `brew upgrade --cask tessera-app`).
- [ ] `brew install --cask adityaseth777/tap/tessera-app` shows the caveat and installs to
      /Applications, quarantined. `brew uninstall --zap --cask tessera-app` leaves
      `~/Library/Application Support/Tessera` alone.
- [ ] An old bookmark to `http://127.0.0.1:5180/` in a browser shows the "open Tessera with the
      app" page, not the editor.

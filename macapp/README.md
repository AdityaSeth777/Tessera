# Tessera for Mac (Tessera.app)

Tessera.app is the same local editor as `./start.sh` and the Homebrew `tessera` CLI, wrapped in a
native window. Nothing in the server or the editor is forked for the app. The shell starts the
unchanged `server.py` on a private Python and shows it in a WKWebView.

- Two single-architecture builds: **Apple Silicon** (arm64) and **Intel** (x86_64). macOS 13.0 or later.
- Ad-hoc signed and not notarized, so Gatekeeper asks once (see [First launch](#first-launch-gatekeeper)).
- Bundle id `io.github.adityaseth777.tessera`. Homebrew cask `tessera-app` (the formula `tessera` is the CLI).
- Shares the photo library and settings with the CLI: `~/Library/Application Support/Tessera`.

## Architecture

```
Tessera.app/Contents/
  Info.plist                      from shell/Info.plist.in (@VERSION@, @BUILD@, @YEAR@)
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

1. Picks port 5180, or the next free one.
2. Runs `Resources/python/bin/python3.14 -I -B Resources/app/launch.py`. The environment is
   `TESSERA_INSTALL=app`, `TESSERA_HOME=~/Library/Application Support/Tessera`, `PORT`,
   `NO_BROWSER=1`, `PYTHONDONTWRITEBYTECODE=1` and
   `PATH=<app>/Contents/Helpers:/usr/bin:/bin:/usr/sbin:/sbin`.
   stdin is a pipe the shell holds open. Output goes to `~/Library/Logs/Tessera/server.log`.
3. `launch.py` adds `app/` and `site-packages/` to `sys.path`, since `-I` ignores `PYTHONPATH`.
   It then becomes a process group leader and watches stdin. When the shell goes away for any
   reason (quit, crash or force quit), stdin reaches EOF and `launch.py` stops the whole group,
   including running ffmpeg exports.
4. Loads `http://127.0.0.1:<port>/` in a WKWebView and injects `window.tesseraNative` (folder
   picker, Show in Finder, Open, login item, close behavior). Only that origin can use it.

The CLI (port 5173) and the app (port 5180) can run at the same time on the same library. The
media index uses a cross-process lock (`collage/media.py`).

Nothing is written inside the bundle at runtime. The `.pyc` files are compiled ahead of time
with `--invalidation-mode unchecked-hash` and the interpreter runs with `-B`, so the signature
stays valid. `verify.sh` checks this on a read-only copy.

## Building locally

You need the Xcode Command Line Tools, plus a Python 3.11 or newer for the build tools only
(cmake/meson venv for FFmpeg and the dmgbuild venv). Nothing from Homebrew goes into the app.

```sh
V=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' collage/__init__.py)
OUT=build/macapp          # any folder; brag-output/ and build/ are fine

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

To try the shell against the repo without building a bundle, see the dev environment variables
at the top of `shell/main.swift` (`TESSERA_SHELL_PYTHON`, `TESSERA_SHELL_APPDIR`, ...).

### What each script does

| Script | Purpose |
| --- | --- |
| `build_app.sh <arch> <version> <outdir>` | Assembles `Tessera.app`. It checks each download against its pin: pbs by sha256, wheels downloaded first and their sha256 recorded in `BUILDINFO.txt`. It also prunes pbs (test, idlelib, tkinter/Tcl/Tk, turtledemo, ensurepip, pip, headers, libpython) and the wheels (tests, numpy headers/f2py, bin), thins universal2 binaries to one arch, and runs an import check. |
| `sign.sh <app>` | `codesign -s -` on every Mach-O in `Helpers/` and `Resources/`, deepest first. Then `codesign --force --deep -s -` on the app to sign the shell and seal `Resources`. No hardened runtime, because library validation would reject ad-hoc signed extension modules. |
| `verify.sh <app> <arch>` | Everything listed in its header. It exits non-zero on any failure. |
| `dmg/build_dmg.sh` | Uses dmgbuild (hash-pinned in `dmg/requirements.txt`, in its own venv) to build an APFS/ULMO image with the app, an `Applications` link and a background with the first-launch steps (`dmg/background.swift`). It writes `Tessera-<ver>-AppleSilicon.dmg` or `-Intel.dmg` plus `.sha256`. |
| `cask/generate_cask.py` | Writes `Casks/tessera-app.rb` from `cask/tessera-app.rb.template` and the two DMG checksums. |
| `licenses/collect.py` | Fills `Resources/licenses/`. It fails if a wheel has no licence file. |

## How releases are produced

Pushing a tag `vX.Y.Z` runs `.github/workflows/release.yml`:

1. **release** (unchanged): tests, a tag/version check, the source tarball, notes from
   CHANGELOG.md, and the GitHub release.
2. **macapp** calls `.github/workflows/macapp.yml` with the version. It builds on `macos-15`
   (arm64) and `macos-15-intel` (x86_64): FFmpeg (cached by the hash of `ffmpeg/versions.env` and
   `ffmpeg/build.sh`), then `check.sh`, `build_app.sh`, `sign.sh`, `verify.sh` and
   `build_dmg.sh`. It mounts the DMG to check it, then uploads the DMG and `.sha256` as artifacts.
3. **macapp-release** attaches both DMGs and their `.sha256` files to the release. It also
   attaches the FFmpeg, x264, x265 and dav1d source tarballs (downloaded again and checked
   against `ffmpeg/versions.env`; the GPL requires them) and appends a "Tessera for Mac" section
   to the release notes.
4. **tap** opens **one** PR in `AdityaSeth777/homebrew-tap` with `Formula/tessera.rb` and
   `Casks/tessera-app.rb`. If the Mac app failed, the PR updates only the formula and the job
   shows a warning. It needs the `TESSERA_BOT_TOKEN` secret.

`macapp.yml` also runs on its own for pull requests and pushes that touch `macapp/`, so the app
build is tested before a release depends on it.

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

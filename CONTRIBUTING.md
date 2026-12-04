# Contributing to Tessera

Thanks for helping. Tessera is a small project, so the process is light. These notes cover what keeps the app correct.

## Ground rules

- **Everything stays on the user's machine.** No telemetry, CDNs or remote fonts, and media is never sent anywhere. The only network request allowed is the update check in `collage/updates.py`, which runs only if the user opted in or clicked "Check now", and sends nothing but a request for the latest version number.
- **Color is the product.** A change that makes colors slightly duller or drops HDR is a regression, even if the result looks fine at a glance.
- **No frontend build step.** `static/` is plain HTML, CSS and ES modules that the browser loads directly. Please keep it that way.
- Be kind. This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Setting up

You need macOS, Python 3 and ffmpeg (`brew install ffmpeg`).

```sh
git clone https://github.com/AdityaSeth777/Tessera.git
cd Tessera
./start.sh                 # creates .venv, installs requirements, serves http://127.0.0.1:5173 and opens it
```

Every request needs the server's per-launch secret (see [Security model](README.md#security-model)), so open the editor with the link `./start.sh` opens, not a bookmark. To call the API with curl, send the secret from `workspace/server-5173.token`:

```sh
curl -H "X-Tessera-Token: $(cat workspace/server-5173.token)" http://127.0.0.1:5173/api/capabilities
```

Tests get an authenticated Flask test client from the `client` fixture in `tests/conftest.py` (`anon` has no token).

macOS is the only platform tested by hand. Only the Apple HDR HEIC export needs macOS (ImageIO). CI also runs the tests on Ubuntu, so please keep the Python code free of other macOS-only dependencies.

## Running the tests

```sh
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Tests that need ffmpeg or macOS are skipped automatically when those aren't available. CI runs the suite on macOS and Ubuntu for every push and pull request.

## Where things live

The [Project layout](README.md#project-layout) and [Architecture](README.md#architecture) sections of the README map out the code. In short:

| Area | Files |
| --- | --- |
| Editor UI, state, undo | `static/js/app.js` |
| Layout math, templates, auto layout | `static/js/layout.js` |
| HTTP server, security checks, per-launch secret, export jobs | `server.py` |
| Import, previews, proxies | `collage/media.py` |
| Color transforms, LUTs, tone mapping | `collage/color.py` |
| HDR gain maps | `collage/gainmap.py` |
| Compositing stills and video | `collage/render.py` |
| Auto post: what belongs on a slide | `collage/auto/group.py`, `collage/auto/shape.py` |
| Auto post: arranging, filling and writing a slide | `collage/auto/plan.py`, `collage/auto/build.py` |
| Auto post: the review surface | `collage/auto/web.py`, `static/js/auto.js` |

## Things that must stay in sync

- **Placement math exists twice:** in `layout.js` for the preview and in `render.py` for the export. If you change crop, pan or zoom in one, change the other the same way, or exports will stop matching the editor.
- **The browser owns layout for the editor.** When you are editing, the server receives final normalized rectangles and never recomputes the layout. Keep it that way.
- **Layout math exists twice too:** `static/js/layout.js` for the editor, and `collage/layout.py` so Auto post can arrange a slide with no browser in the loop. They must agree exactly; `tests/test_layout_parity.py` runs both over the same inputs and fails if they don't. Change one, change the other.
- **The grouper and the planner must cost a slide the same way.** `shape.shape_cost()` decides *what* goes on a slide and `plan.misfit()` decides *how* it is arranged; if they drift, the grouper puts photos together expecting one arrangement and the planner picks another. `tests/test_auto_consistency.py` is the guard.
- **Clip timing:** the preview transport and the video exporter both use `clip_time(t) = start + (t mod (duration − start))`.

## Changing color or HDR code

Changes to `color.py`, `gainmap.py` or the color parts of `render.py` need evidence, not just "looks right":

- Add or update a test with known reference values. The README's [How it was verified](README.md#how-it-was-verified) table lists the ones already used.
- If you change a file format writer, say which viewers you opened the output in (Preview, Photos, Chrome, an Android phone) and on what kind of screen (SDR or HDR).
- Note any bit-depth effects. Some ffmpeg filters silently drop to 8-bit; see the bit-depth table in [Video export pipeline](README.md#710-video-export-pipeline) in the README.

## Changing the server

Every route goes through `local_only()` in `server.py`. New routes must not weaken it. If you add a route that writes or deletes anything, add a test showing that a request from a foreign `Origin` is rejected.

Found a security problem? Report it privately as described in [SECURITY.md](SECURITY.md), not in a public issue.

## Working on the Mac app

The Mac app (`macapp/`) is a small Swift window around the unchanged server and editor. Most changes to `server.py`, `collage/` or `static/` need nothing app-specific. [macapp/README.md](macapp/README.md) has the details: how the app starts the server, the per-launch secret, the `window.tesseraNative` bridge and the release jobs.

What you need:

- To build only the Swift shell: the Xcode Command Line Tools (`xcode-select --install`). No Xcode project.
- To build the whole app: the same, plus a Python 3.11 or newer that runs the build tools only (FFmpeg's cmake and meson, and dmgbuild). Nothing from Homebrew goes into the app.

Quick loop for shell changes. A `--dev` build reads the `TESSERA_SHELL_*` overrides listed at the top of `macapp/shell/main.swift`, so it can run the repo's code with the repo's `.venv` (run `./start.sh` once first). Release builds ignore those variables.

```sh
macapp/shell/build.sh --dev arm64 /tmp/tessera-dev/Tessera
TESSERA_SHELL_PYTHON="$PWD/.venv/bin/python" \
TESSERA_SHELL_APPDIR="$PWD/macapp" \
TESSERA_SHELL_HELPERS="$(dirname "$(command -v ffmpeg)")" \
TESSERA_SHELL_HOME=/tmp/tessera-dev/home \
TESSERA_SHELL_INSPECTABLE=1 \
  /tmp/tessera-dev/Tessera
```

Full build and check with the same scripts CI runs (`OUT` can be any folder outside your commits):

```sh
V=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' collage/__init__.py)
OUT=/tmp/tessera-build
macapp/build_app.sh arm64 "$V" "$OUT"            # builds FFmpeg each run (about 5 minutes); set FFMPEG_DIR to reuse one (see macapp/README.md)
macapp/sign.sh "$OUT/Tessera.app"                # ad-hoc signature, inside-out
macapp/verify.sh "$OUT/Tessera.app" arm64        # exits non-zero if any check fails
macapp/dmg/build_dmg.sh "$OUT/Tessera.app" arm64 "$V" "$OUT/dist"
```

Use `x86_64` for the Intel build (on Apple Silicon this needs Rosetta 2). `verify.sh` checks the signature, a single architecture, a minimum macOS of 13.0 or lower, that nothing points at Homebrew, and the token protocol. It then runs a real still and video export from a read-only copy of the app, and checks that shutting down stops the server and everything it started. Its last step runs `tests/test_video.py` with the bundled ffmpeg, using the Python in `.venv-test` (else `python3`; set `PYTEST_PYTHON` to choose, or `skip`).

If your change touches `macapp/` or anything that goes into the app, run `verify.sh` on a fresh build and say so in the pull request. The **Mac app** workflow builds and verifies both architectures on pull requests that change those files. The first-launch dialogs (Gatekeeper, Open Anyway, login item) can't be automated; macapp/README.md has a checklist for testing them by hand before a release.

Keep these in step when you change the bridge: the table in macapp/README.md, `bridgeScript` in `macapp/shell/main.swift`, and `static/js/app.js`.

## Pull requests

1. Fork the repo, branch from `main`, and keep each PR to one change.
2. Run the tests. If you changed `macapp/` or code that goes into the app, also build the app and run `macapp/verify.sh` (see [Working on the Mac app](#working-on-the-mac-app)).
3. For UI changes, add a screenshot or short screen recording.
4. Add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md).
5. Write commit messages in the imperative ("Add carousel export", not "Added").

## Releasing (maintainers)

Only tagged releases reach users. Everything on `main` in between is unreleased.

1. Set `__version__` in `collage/__init__.py` to the new version.
2. In `CHANGELOG.md`, rename **Unreleased** to `## [X.Y.Z] - YYYY-MM-DD` and start a new empty **Unreleased** section.
3. Merge to `main`, then tag and push:
   ```sh
   git tag vX.Y.Z && git push origin vX.Y.Z
   ```
4. The **Release** workflow runs the tests, checks the tag matches `__version__`, and creates the GitHub release as a **draft** with the tarball and the CHANGELOG notes. It then builds the Mac app for Apple Silicon and Intel (`macapp.yml`), attaches both DMGs and the GPL/LGPL source tarballs (FFmpeg, x264, x265, dav1d, and the libraries bundled in pillow-heif), **publishes** the release once every file is there, and opens **one** PR in [homebrew-tap](https://github.com/AdityaSeth777/homebrew-tap) with the regenerated `Formula/tessera.rb` and `Casks/tessera-app.rb`. That PR opens only after both Mac builds finish, which takes up to about an hour when FFmpeg isn't cached. Releases are immutable once published (a repository setting): files can't be added later and the tag can't be reused, which is why everything is attached to the draft first. If a Mac build fails, the draft stays unpublished; re-run the failed jobs with `gh run rerun <run-id> --failed`. See [macapp/README.md](macapp/README.md).
5. Nothing else to do. The tap's CI tests the formula and builds the Apple Silicon bottle (Intel is skipped while Homebrew has no Intel bottles for FFmpeg and Python), and audits and installs the cask on Apple Silicon and Intel; when everything passes, it publishes the bottles and merges the PR. Users get the update with `brew upgrade tessera` or `brew upgrade --cask tessera-app`.

If you change Python dependencies in `requirements.txt`, refresh the pins the formula uses:

```sh
uv pip compile requirements.txt --python-version 3.14 --python-platform aarch64-apple-darwin \
  --no-header --no-annotate -o packaging/homebrew/requirements.lock
```

The formula installs prebuilt wheels for those pins into its own virtualenv, so `brew install` never compiles anything or touches other Python installs.

Download counts, stars and traffic are recorded daily on the `stats` branch.

## Reporting bugs

Use the bug report template. The most useful details are how you run Tessera (Mac app, Homebrew `tessera`, or from source), its version (shown at the top of Settings, or `tessera --version`), your macOS version, Mac model (Apple silicon or Intel), and the kind of file involved (iPhone HEIC, HDR, video, and so on). When running from source, add the ffmpeg version too. If you can share a sample file, that helps a lot. Only share files you're happy to make public.

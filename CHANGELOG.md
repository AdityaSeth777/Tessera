# Changelog

All notable changes to Tessera are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Install with Homebrew: `brew install adityaseth777/tap/tessera`, then run `tessera`.
- First-run setup in the terminal: choose the export folder, whether to check for updates, and whether Tessera runs on demand or in the background (`brew services`). Rerun it with `tessera setup`.
- Settings dialog: change the export folder with the Finder folder picker, turn update checks on or off, or check now.
- Optional update check. It asks GitHub for the latest version number only, and only if you turned it on or clicked "Check now".
- "Show in Finder" after an export.
- Running `tessera` again opens the copy that's already running, and Tessera moves to a free port if 5173 is taken.
- A new private link each time Tessera starts. The server only answers requests that carry that launch's secret, so other programs, other accounts on the Mac and web pages can't use it. `tessera`, `./start.sh` and the Mac app open the editor with it for you. Bookmarks and old tabs show a page that says to open Tessera with `tessera`.
- MIT license, contributing guide, code of conduct, security policy, and issue and pull request templates.
- Automated test suite and CI on macOS and Ubuntu.
- Launch video with an animated README preview, and a rewritten README.

### Changed
- Renamed the project from local-collage to **Tessera**.
- `/exports/` serves only Tessera's own exports (`collage-…` files), never other files that happen to be in the export folder, and marks them so a browser won't run anything in them.
- Two exports in the same second no longer overwrite each other. The second one gets `-2` added to its name.
- The export folder can't be an app or another package.

### Fixed
- With the `tessera` command and the Mac app sharing one library, changing the export folder in one now takes effect in the other right away, for exports, "Show in Finder" and opening exports.
- Settings, the media library index and the color lookup tables could fail to save, or lose a change, when two Tessera processes wrote them at the same moment.
- Display P3 previews and exports failed on anything but macOS, because the P3 profile was read from a macOS system folder. Tessera now ships a public-domain (CC0) Display P3 profile that matches Apple's to within 1 code value.

## [0.1.0] - 2026-11-02

First working version.

### Added
- Collage editor for 1–10 tiles: auto layout, a gallery of up to 106 templates, draggable dividers and freeform mode.
- Native HEIC decoding in Display P3, with one encode at export.
- iPhone HDR gain maps carried into Ultra HDR JPEG and Apple HDR HEIC exports.
- Video tiles with frame-accurate looping from a chosen start point, plus MP4 H.264, HEVC P3 and HEVC HLG HDR exports.
- BT.2446 Method A tone mapping for HDR video shown in SDR.
- Server that only listens on `127.0.0.1`, with Host and Origin checks.

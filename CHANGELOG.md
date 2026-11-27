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
- MIT license, contributing guide, code of conduct, security policy, and issue and pull request templates.
- Automated test suite and CI on macOS and Ubuntu.
- Launch video with an animated README preview, and a rewritten README.

### Changed
- Renamed the project from local-collage to **Tessera**.

### Fixed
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

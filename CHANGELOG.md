# Changelog

All notable changes to Tessera are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed
- **Some iPhone photos got a glow they don't have.** A photo can carry an HDR gain map without the headroom that says how strong it is. Tessera assumed 4×; macOS applies no boost to such a photo, and Apple's documentation calls its gain map unusable. It is now imported as an ordinary photo. Photos already in your library keep the old value until you add them again.

## [1.3.0] - 2026-12-30

### Added
- **WhatsApp status and Instagram story slides in Auto post.** `tessera auto <folder> --shape status` (or `story`, or `9:16`), or **Status / Story** under Slide shape in the Auto post dialog, makes 9:16 slides that fill a phone screen. Add `--one-slide` for a single status.
  - Photos are trimmed to fill the screen, by up to a third each. The crop keeps faces and follows whatever draws the eye, instead of always taking the middle. A photo that would lose more than a third, or a face, is shown whole over a blurred copy of itself.
  - Slides are written at up to 2160×3840, so a photo is a few MB, and go to `<folder name> status`, so they don't replace the feed post made from the same folder.
- `--shape` accepts ratios such as `4:5`.

### Changed
- The first Auto post run on a folder sorted by an earlier version looks at every file again, to learn where each crop should go.

### Fixed
- A slide edited to fill a cell or zoom in could be written larger than its photos' own pixels.
- A `--shape` that makes no sense now gets a one-line explanation instead of a traceback, and a clear error from the server.

## [1.2.0] - 2026-12-25

### Added
- **Mixed slide shapes in Auto post.** `tessera auto <folder> --shape mixed`, or **Mixed** under Slide shape in the Auto post dialog, gives each slide the shape that suits its own photos instead of one shape for the whole carousel, so less of each slide is blurred fill. It suits slides posted separately: Instagram shows a carousel at one shape, and is reported to drop HDR when slides differ. 3:4 is still the default.
- **Every photo on one slide in Auto post.** `tessera auto <folder> --one-slide`, or **Put every photo on one slide** in the Auto post dialog, makes a single collage of up to 10 photos in the shape that suits them. With more than 10, the best-looking are kept. Clips are left out, so the slide stays a photo and keeps its HDR.

## [1.1.1] - 2026-12-22

### Fixed
- **Auto post reported the wrong fill.** The percentage in the terminal and in `slides.json` was the fill of the best arrangement a slide's photos could have, not the one actually drawn. Four 4:3 landscapes on a 3:4 slide said 6% and rendered at 40%. It is now measured from the rendered tiles. For an edited slide it is read from the edited tiles, though zoom and pan are not modelled.
- **Auto post put four landscapes on one slide that rendered mostly as blur.** The grouper counted arrangements the planner cannot build, so four 4:3 photos on a 3:4 slide were costed at 0.392 but could only reach 0.438, about 40% blurred fill. The grouper now counts only what the planner can build, and four landscapes come out as two pairs at about 10% each. Groups of two and three landscapes are unchanged.
- **Burst frames could both reach the post.** Two frames of one burst, a hair apart in zoom, measured 0.0236 apart against a duplicate cutoff of 0.02. The cutoff is now 0.035. It is based on one folder; the nearest pair of genuinely different shots there was 0.0604.

## [1.1.0] - 2026-12-04

### Added
- **Auto post**: point Tessera at a folder of photos and clips and get one Instagram carousel out of it. Click **Auto post** in the editor, or run `tessera auto ~/Pictures/Trip`.
  - Photos that belong together share a slide. Tessera looks at what is in each photo and how it looks, using Apple's Vision framework, and groups by subject first; shape is only used to settle what is left over.
  - **Nothing is cropped.** Each slide's arrangement is chosen so that the photos on it fill a slide of the carousel's shape by themselves. Where that can't be reached, the gap is filled with a blurred, zoomed copy of the photo rather than cutting into it.
  - Every slide comes out the same shape, which is what lets Instagram keep the HDR. 3:4, 4:5, 1:1, or whichever shape suits the folder best.
  - Photos are written at the largest size that enlarges nothing; clips are capped at 1080p, muted, and grouped only with other clips.
  - Screenshots, scans and receipts are left out, and the same shot twice is kept once. Both can be turned off.
  - **You can change any slide before it is written.** The review strip shows the real slides; click **Edit** on one and it opens in the full editor, with the folder's other photos in the library panel to swap one in. Save it back to the post, or discard it. Your own collage is kept and comes back when you finish.
  - Each post keeps its own photo library, so nothing from the folder lands in the library you curated by hand. It is what lets you reopen a slide later without reading the whole folder again. **Folders Tessera is keeping something for**, in the Auto post dialog, lists them with what each costs and a Delete button; `tessera auto <folder> --forget` does the same from the terminal.
  - Your folder is only read: files are copied, never moved, and nothing in it is changed.
  - Needs macOS, for Apple's Vision framework. The button and the command say so on other systems.

### Fixed
- **HDR was being dropped from every JPEG.** iPhones put the same gain map in a shared or `_Original.jpg` photo as in the HEIC it came from, but Tessera only read gain maps out of HEIC files, so a JPEG lost its HDR silently on import. It now reads them through ImageIO as well. In one folder of 39 photos this took the HDR count from 19 to 31.
- Videos whose only decodable audio was not the first audio track exported silently.

## [1.0.0] - 2026-11-30

The first release with **Tessera for Mac**. Everything from 0.2.0 is included; see the [0.2.0 notes](https://github.com/AdityaSeth777/Tessera/releases/tag/v0.2.0) for the full list (Homebrew install, setup and Settings, the per-launch secret, and more).

### Added
- **Tessera for Mac** downloads: `Tessera-1.0.0-AppleSilicon.dmg` for Macs with Apple chips and `Tessera-1.0.0-Intel.dmg` for Intel Macs (macOS 13 Ventura or later). Or install it with Homebrew: `brew install --cask adityaseth777/tap/tessera-app`. Python and FFmpeg are inside the app; nothing else to install.
  - Not sure which one you need? Open the Apple menu > **About This Mac**. If it says **Chip: Apple M…**, take AppleSilicon. If it says **Processor: Intel**, take Intel.
  - The app isn't notarized by Apple. The first time you open it, macOS blocks it: click **Done** (not Move to Trash), then open **System Settings > Privacy & Security** and click **Open Anyway** next to Tessera.
  - The app and the `tessera` command share one photo library. If you use both, keep both up to date (`brew upgrade tessera`).
- The source code of the GPL and LGPL parts inside the app (FFmpeg, x264, x265, dav1d, libheif, libde265, and the pillow-heif source) is attached to this release.

### Fixed
- Releases are now built as drafts and published only when every file is attached. 0.2.0 was published before its Mac app downloads could be added, and GitHub's immutable releases don't allow adding them afterwards, so 0.2.0 has no DMGs.
- The release workflow now opens the Homebrew tap pull request by itself.

## [0.2.0] - 2026-11-30

### Added
- **Tessera for Mac**, a regular Mac app. Download `Tessera-<version>-AppleSilicon.dmg` or `Tessera-<version>-Intel.dmg` from the release page, or run `brew install --cask adityaseth777/tap/tessera-app`. It needs macOS 13 Ventura or later. Nothing else to install: Python and FFmpeg are inside the app.
  - The app isn't notarized by Apple. The first time you open each version, macOS blocks it: click **Done**, then open **System Settings > Privacy & Security** and click **Open Anyway** next to Tessera.
  - It's the same editor in its own window. Exports save straight to your export folder, so **Show in Finder** replaces **Download**. The Settings folder picker is the normal Mac one.
  - On first open it asks where to save exports, whether to check for updates, whether to open Tessera at login, and what closing the window does (quit or keep running in the Dock). If you already use the `tessera` command, it asks only the last two. You can change all of them in Settings.
  - It shares your photo library and settings with the `tessera` command (`~/Library/Application Support/Tessera`), and both can run at the same time.
  - **Help > Third-party Licenses** lists every bundled component. The GPL and LGPL source code for FFmpeg, x264, x265, dav1d, libheif and libde265 is attached to each release.
- Install with Homebrew: `brew install adityaseth777/tap/tessera`, then run `tessera`. It installs prebuilt packages, so nothing is compiled.
- First-run setup in the terminal: choose the export folder, whether to check for updates, and whether Tessera runs on demand or in the background (`brew services`). Rerun it with `tessera setup`.
- Settings dialog: change the export folder with the Finder folder picker, turn update checks on or off, or check now.
- Optional update check. It asks GitHub for the latest version number only, and only if you turned it on or clicked "Check now".
- "Show in Finder" after an export.
- Running `tessera` again opens the copy that's already running, and Tessera moves to a free port if 5173 is taken.
- A new secret each time Tessera starts. The server only answers requests that carry that launch's secret, so other programs, other accounts on the Mac and web pages can't use it. `tessera`, `./start.sh` and the Mac app open the editor with it for you. Bookmarks and old tabs show a page that says how to open Tessera again: with `tessera`, the Mac app, or `./start.sh` when run from source.
- MIT license, contributing guide, code of conduct, security policy, and issue and pull request templates.
- Automated test suite and CI on macOS and Ubuntu.
- Launch video with an animated README preview, and a rewritten README.

### Changed
- Renamed the project from local-collage to **Tessera**.
- `/exports/` serves only Tessera's own exports (`collage-…` files), never other files that happen to be in the export folder, and marks them so a browser won't run anything in them.
- Two exports in the same second no longer overwrite each other. The second one gets `-2` added to its name.
- The export folder can't be an app or another package.
- A new Tessera data folder is created so that only your user account can open it.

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

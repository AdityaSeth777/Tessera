<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-wordmark-light.png">
    <img alt="Tessera" src="assets/logo-wordmark-dark.png" width="360">
  </picture>
</p>

**Make photo collages on your Mac without losing the color and HDR your iPhone captured.**

An iPhone photo holds more than an ordinary picture. It has colors richer than a standard screen can show (called *Display P3*), plus a hidden brightness layer that makes skies, lamps and reflections glow on HDR screens. Many collage apps and websites flatten all of that into a plain JPEG, often on a server you've never heard of. Tessera builds the collage on your own Mac and keeps both.

[![Silent preview of Auto post: a folder of photos is sorted into carousel slides, one slide is opened in the editor and saved back. Click for the full video of the editor.](assets/demo-preview.webp)](assets/demo.mp4)

<sub>Silent preview of [Auto post](#auto-post-a-folder-in-a-carousel-out): a folder of eight photos becomes four slides, and one slide is changed in the editor. **[Watch the full 54-second demo with sound](assets/demo.mp4)**. It is a walkthrough of the editor and does not include Auto post. Both use openly licensed photos ([credits](assets/CREDITS.md)).</sub>

---

## The problem

Here's what typically happens when iPhone photos go through a collage app or website:

- **Your photos get uploaded** to someone else's server.
- **HEIC is converted to JPEG**, which loses quality on every save.
- **The extra color is clipped to sRGB**, the older, smaller color range, so the deepest reds, greens and oranges come out duller.
- **The HDR layer is thrown away**, so highlights that glowed on your phone look flat.

You get back a duller copy of your own photos.

## The fix

Tessera keeps the whole process on your Mac.

- **HEIC stays HEIC.** Photos are decoded natively in Display P3 (via libheif), composited in P3, and re-encoded once. No JPEG round trip, so the "pop" survives.
- **HDR is kept.** iPhone HDR gain maps carry through to Ultra HDR JPEG or Apple HDR HEIC export. Highlights glow on HDR screens. Standard viewers just see the normal SDR image.
- **Zero uploads.** Photos never leave your machine. The server binds to `127.0.0.1` only. The only internet request Tessera can make is an optional update check, which you turn on or off during setup. It asks GitHub for the latest version number and nothing else.
- **Only you can use it.** Each time Tessera starts, it makes a new secret and opens the editor with it. Web pages, other programs and other accounts on your Mac can't use your Tessera without that secret.
- **A Mac app or a terminal command.** Download Tessera.app, or install the `tessera` command with Homebrew. Both use the same editor and the same photo library.
- **Mix anything.** HEIC, JPEG, PNG, TIFF, WebP, AVIF, plus MOV/MP4 — including iPhone HDR/HLG video.
- **Videos play inside their tile.** A collage with clips exports as a video.
- **Layouts for 1–10 tiles:** Auto layout (minimizes cropping), 106 templates, draggable dividers, freeform mode.
- **A whole folder into one carousel.** [Auto post](#auto-post-a-folder-in-a-carousel-out) sorts a folder into Instagram slides by what's in the photos, shaping each slide so nothing has to be cropped. It makes WhatsApp statuses and Instagram stories too. Change any slide in the editor before it's written. macOS only.
- **Style controls:** Canvas format (1:1, 4:5, 9:16, 16:9, print sizes, A-series, custom), sharp/rounded/circle tiles, spacing and border sliders, padding color by picker, hex code, or swatch.

---

## Install

There are three ways to run Tessera. Pick one.

| If you want… | Use |
| --- | --- |
| A normal Mac app with its own window | [The Mac app](#option-1-the-mac-app) |
| A `tessera` command that opens the editor in your browser | [Homebrew](#option-2-homebrew) |
| To read or change the code | [From source](#option-3-from-source) |

The Mac app and the Homebrew command share one photo library and one set of settings (`~/Library/Application Support/Tessera`). You can install both, and they can run at the same time.

### Option 1: the Mac app

Needs macOS 13 Ventura or later.

**1. Download the right file.** Open the newest [release](https://github.com/AdityaSeth777/Tessera/releases) and look under **Assets**. You need one of the two `.dmg` files (disk images); ignore the other files there, which are source code and checksums. To see which `.dmg` you need, open the Apple menu > **About This Mac**:

| About This Mac shows | Download |
| --- | --- |
| **Chip**: Apple M… | `Tessera-<version>-AppleSilicon.dmg` |
| **Processor**: Intel… | `Tessera-<version>-Intel.dmg` |

**2. Install.** Open the disk image and drag **Tessera** onto **Applications**.

**3. Open it the first time.** Tessera isn't notarized by Apple (that needs a paid Apple Developer account), so macOS blocks the first launch. It's a normal prompt, and you get past it once per version:

1. Open Tessera from Applications. macOS says it can't check it for malicious software. Click **Done** (not **Move to Trash**).
2. Open **System Settings > Privacy & Security**, scroll down, and click **Open Anyway** next to Tessera. Confirm with your password.

Tessera then opens. The first time, a **Set up Tessera** window asks where to save exports, whether to check for new versions, whether to open Tessera at login, and what closing the window does (ask each time, quit, or keep running in the Dock). If you already set up the `tessera` command, a shorter welcome asks only the last two. You can change all of these later in **Settings**.

**Or install it with Homebrew:**

```sh
brew install --cask adityaseth777/tap/tessera-app
```

The cask keeps macOS's download check, so the first launch needs the same **Open Anyway** steps. Homebrew prints them after installing.

| | |
| --- | --- |
| Update | Download the new version from the [Releases page](https://github.com/AdityaSeth777/Tessera/releases) and replace the app, or `brew upgrade --cask tessera-app` |
| Uninstall | Drag Tessera from Applications to the Trash, or `brew uninstall --cask tessera-app` |
| Also remove its caches, logs and app preferences | `brew uninstall --zap --cask tessera-app` |

Uninstalling never removes your library (`~/Library/Application Support/Tessera`) or your exports. To remove your library too, quit Tessera (and uninstall the `tessera` command if you use it, since it shares the folder), then delete that folder in Finder (Go > Go to Folder).

### Option 2: Homebrew

With [Homebrew](https://brew.sh):

```sh
brew install adityaseth777/tap/tessera
tessera
```

On Apple Silicon, Homebrew installs ready-made packages, so nothing is compiled on your Mac. On Intel Macs, Homebrew no longer provides ready-made packages for Tessera's dependencies (FFmpeg and Python), so it builds them from source, which can take a long time. The Mac app is the easier choice on Intel.

The first `tessera` asks three things: where to save exports, whether to check for new versions, and whether to run only when you type `tessera` or always in the background. Then it opens the editor in your browser. Change these choices any time in **Settings** or with `tessera setup`.

Always open the editor with `tessera`. Tessera makes a new secret each time it starts (see [Security model](#security-model)), so a bookmark or an old tab shows a page telling you to run `tessera`. If Tessera is already running, in the background or in another window, `tessera` opens it again.

| | |
| --- | --- |
| Update | `brew upgrade tessera` |
| Stop the background service | `brew services stop tessera` |
| Uninstall | `brew uninstall tessera` (your library in `~/Library/Application Support/Tessera` and your exports stay) |

### Option 3: from source

```sh
git clone https://github.com/AdityaSeth777/Tessera.git
cd Tessera
./start.sh
```

Opens the editor at `http://127.0.0.1:5173` with this launch's secret. If you close the tab, stop Tessera with Ctrl+C and run `./start.sh` again. The first run creates a Python venv and installs Flask, Pillow, pillow-heif, numpy, and (on macOS) PyObjC Quartz. Needs Python 3 and `ffmpeg` (`brew install ffmpeg`). Xcode is not required. Exports go to `exports/` and imported media lives in `workspace/`, unless you change the export folder in Settings.

| | |
| --- | --- |
| Update | `git pull`, then `./start.sh` |
| Uninstall | Delete the folder. This also deletes `workspace/` (the library) and `exports/`, so move any exports you want to keep first |

---

## Using it

| Action | How |
| --- | --- |
| Add media | Drop files onto the window, or click **Add files**. Click a library item to add it |
| Reposition a photo in its tile | Drag inside the tile |
| Zoom | Scroll or pinch on the tile, or use the Zoom slider |
| Resize cells | Drag the gap between tiles |
| Swap two tiles | Drag a tile's ⠿ handle onto another tile |
| Replace a tile | Drag a library item onto it |
| Free a tile | Click ⧉ on the tile (or switch to Freeform mode for all tiles). Then drag to move, use the corner handle to resize (⇧ = free aspect) and the top handle to rotate (⇧ = 15° steps). ⌥-drag pans the photo |
| Change format / shape / padding | Right panel, at any time. A new collage asks for these first |
| Undo / redo | ⌘Z / ⇧⌘Z |
| Play videos | Space, or the transport bar under the canvas |
| Change the export folder or update checks | **Settings** |
| Turn a whole folder into one carousel | **Auto post** (macOS). See [Auto post](#auto-post-a-folder-in-a-carousel-out) |

**In the Mac app**, a few things work like a Mac app instead of a web page:

- After an export, **Show in Finder** and **Open** replace Download. The file is already saved in your export folder.
- Choosing the export folder uses the normal Mac folder picker.
- **Open Tessera at login** and what closing the window does (quit, or keep running in the Dock) can be changed in **Settings**.
- Help > **Third-party Licenses** lists the open source parts inside the app.

## Auto post: a folder in, a carousel out

A folder of holiday photos is not a post. Sorting it by hand — what goes with what, which four
fit a slide without one of them being cut in half, what shape the whole thing should be — is the
slow part, and it's the part Tessera can do for you.

Click **Auto post** in the editor, or from the terminal:

```bash
tessera auto ~/Pictures/Trip            # make the post
tessera auto ~/Pictures/Trip --plan     # show what it would make, render nothing
tessera auto ~/Pictures/Trip --shape mixed   # give each slide its own shape
tessera auto ~/Pictures/Trip --one-slide     # every photo on one slide, up to 10
tessera auto ~/Pictures/Trip --shape status  # for a WhatsApp status or an Instagram story
```

You get one Instagram carousel: up to 20 slides, each the same shape unless you
ask for mixed, written to `~/Pictures/Tessera Auto/<folder name>` in posting order.

**Nothing is cropped**, except in a [status or story](#for-a-whatsapp-status-or-an-instagram-story). That is the whole constraint the rest follows from. If four portraits are
put in a 2×2 they make a slide of exactly 3:4 with no gaps; a 4:3 over two portraits makes
0.706. So Tessera works out, for every way a set of photos could be arranged, the shape that
arrangement wants to be, and picks groups and arrangements that land on the carousel's shape by
themselves. Where nothing in the folder can complete a shape, the gap is filled with a blurred,
zoomed copy of the photo rather than cutting into it.

Subject comes first, though. Photos are grouped by what is in them and how they look — Apple's
Vision framework reads both — and shape is only used to settle what is left over. Two shots of
the same toy car stay together even when splitting them would fill a slide better.

| | |
| --- | --- |
| Shape | One shape for the whole carousel, which is what lets Instagram keep the HDR. 3:4 by default; `--shape auto` picks what suits the folder. `--shape mixed` shapes each slide to its own photos, which leaves less blurred fill; use it for slides you post separately, since Instagram shows a carousel at one shape |
| One slide | `--one-slide` puts every photo on a single slide, up to 10, in the shape that suits them. With more than 10 the best-looking are kept; clips are left out so the slide stays a photo and keeps its HDR |
| Size | Photos at the largest size that enlarges nothing; clips capped at 1080p |
| Clips | Grouped only with other clips, and muted — add music when you post |
| Left out | Screenshots, scans and receipts, and the second copy of the same shot — including the frames of one burst, which differ by a hair of zoom. The weaker of the two is left out and the better one kept. `--keep-junk`, `--keep-duplicates` keep them |
| Your folder | Only read. Files are copied, never moved, and nothing in it is changed |

**Changing a slide before it is written.** The review strip shows the real slides, not a sketch.
Click **Edit** on one and it opens in the full editor — templates, dividers, freeform, the lot —
with the folder's other photos in the library panel so you can swap one in. **Save to the post**
keeps the change; **Discard** throws it away. The collage you were working on is kept the whole
time and comes back when you finish. Nothing is written to disk until you click **Write the
slides**.

### For a WhatsApp status or an Instagram story

`--shape status` (`story` and `9:16` mean the same), or **Status / Story** in the dialog, makes 9:16
slides that fill a phone screen. Post each slide on its own, or add `--one-slide` to get just one.

- **Photos are trimmed to fill the screen**, by up to a third each. The crop keeps every face Vision
  finds and otherwise follows whatever draws the eye. **Edit** a slide to move a crop yourself.
- **A photo that would lose more than that is shown whole**, over a blurred copy of itself. So is
  one whose faces would not all fit.
- Slides are up to 2160×3840, and photos keep their HDR. They go to `<folder name> status`, so
  they don't replace the feed post.
- Clips are cropped by one frame, a third of the way in, so check a clip where the subject moves.

Each post keeps its own photo library, under Tessera's data folder, so a scan never fills the
library you curated by hand. It is what lets you reopen a slide and change it without reading
the whole folder again. **Folders Tessera is keeping something for** in the Auto post dialog
lists them with what each costs and a Delete button; `tessera auto <folder> --forget` does the
same from the terminal. Your photos and any slides already written stay either way.

This needs macOS, because it uses Apple's Vision framework. Elsewhere the button is hidden and
the command says so.

## Export formats

| Format | Color | Notes |
| --- | --- | --- |
| JPEG Display P3 + HDR gain map | P3 + HDR | Ultra HDR JPEG. iPhone HDR highlights glow on HDR screens; other viewers show the normal image. Default when the collage contains HDR photos |
| HEIC Display P3 + HDR gain map | P3 + HDR | Apple's own iPhone HDR format, written by macOS ImageIO |
| JPEG Display P3 | P3 | Recommended for photos without HDR. Wide color, opens everywhere |
| HEIC Display P3 | P3 | Smallest files, Apple-native |
| PNG / TIFF Display P3 | P3 | Lossless |
| JPEG / PNG sRGB | sRGB | Maximum compatibility; colors outside sRGB are clipped |
| MP4 H.264 | BT.709 | For Instagram, WhatsApp, web |
| MOV HEVC 10-bit | Display P3 | Wide-color video for Apple devices |
| MOV HEVC 10-bit HDR | HLG BT.2020 | HDR clips stay HDR and photo gain maps carry over. SDR content sits at 203 nits (BT.2408) |

---

## Contents (technical reference)

1. [Architecture](#architecture)
   - [System overview](#system-overview)
   - [The Mac app](#the-mac-app)
   - [Where data lives](#where-data-lives)
2. [Data model](#data-model)
3. [Workflows (sequence diagrams)](#workflows)
4. [Algorithms](#algorithms)
   - [Layout tree and geometry](#71-layout-tree-and-geometry)
   - [Template generation](#72-template-generation)
   - [Auto layout](#73-auto-layout)
   - [Placement: crop, pan, zoom](#74-placement-crop-pan-zoom)
   - [Tile shapes and masks](#75-tile-shapes-and-masks)
   - [Color management for photos](#76-color-management-for-photos)
   - [Video color and HDR tone mapping (BT.2446 Method A)](#77-video-color-and-hdr-tone-mapping)
   - [HDR gain maps](#78-hdr-gain-maps)
   - [Ultra HDR JPEG file layout](#79-ultra-hdr-jpeg-file-layout)
   - [Video export pipeline](#710-video-export-pipeline)
   - [Frame-accurate looping](#711-frame-accurate-looping)
   - [Preview playback sync](#712-preview-playback-sync)
   - [Undo / redo history](#713-undo--redo-history)
   - [Auto post: grouping and slide shape](#714-auto-post-grouping-and-slide-shape)
5. [Security model](#security-model)
6. [HTTP API](#http-api)
7. [Project layout](#project-layout)
8. [How it was verified](#how-it-was-verified)
9. [Known limits](#known-limits)
10. [Contributing](#contributing)
11. [License](#license)

---

## Architecture

### System overview

```mermaid
flowchart LR
    subgraph Browser["Browser (editor UI, no build step)"]
        HTML["index.html + app.css"]
        APP["app.js<br/>state, history, stage, panels,<br/>dialogs, transport"]
        LAY["layout.js<br/>templates, auto layout,<br/>geometry, placement"]
        APP --> LAY
    end

    subgraph Server["server.py (Flask, 127.0.0.1:5173, Mac app 5180)"]
        API["REST endpoints"]
        JOBS["Export job threads<br/>(progress polling)"]
    end

    subgraph Core["collage/ package"]
        MEDIA["media.py<br/>ingest, probe, previews,<br/>proxies, frame grab"]
        COLOR["color.py<br/>ICC transforms, LUTs,<br/>BT.2446A, HLG math"]
        RENDER["render.py<br/>still + video compositor"]
        GAIN["gainmap.py<br/>read Apple gain maps,<br/>write Ultra HDR / Apple HDR"]
    end

    subgraph Tools["Local engines"]
        PIL["Pillow + LittleCMS"]
        HEIF["pillow-heif (libheif,<br/>libde265, x265)"]
        NP["numpy"]
        FF["ffmpeg / ffprobe"]
        IIO["macOS ImageIO<br/>(PyObjC Quartz)"]
    end

    subgraph Disk["Disk"]
        WS[("workspace/media<br/>source + previews +<br/>proxy + gainmap.png<br/>index.json")]
        CACHE[("workspace/cache<br/>LUTs, temp segments, logs")]
        EXP[("exports/")]
    end

    APP <-->|"fetch JSON / multipart"| API
    API --> MEDIA
    API --> JOBS
    JOBS --> RENDER
    RENDER --> COLOR
    RENDER --> GAIN
    RENDER --> MEDIA
    MEDIA --> COLOR
    MEDIA --> GAIN
    MEDIA --> PIL
    MEDIA --> HEIF
    MEDIA --> FF
    COLOR --> PIL
    COLOR --> NP
    GAIN --> HEIF
    GAIN --> NP
    GAIN --> IIO
    RENDER --> FF
    RENDER --> PIL
    MEDIA --> WS
    COLOR --> CACHE
    RENDER --> CACHE
    RENDER --> EXP
```

### Module dependencies

```mermaid
flowchart TD
    server["server.py"] --> media["collage/media.py"]
    server --> render["collage/render.py"]
    render --> media
    render --> color["collage/color.py"]
    render --> gainmap["collage/gainmap.py"]
    media --> color
    media --> gainmap
    appjs["static/js/app.js"] --> layoutjs["static/js/layout.js"]
    appjs --> autojs["static/js/auto.js"]
    server --> autoweb["collage/auto/web.py"]
    autoweb --> pipeline["collage/auto/pipeline.py"]
    pipeline --> analyse["collage/auto/analyse.py"]
    pipeline --> group["collage/auto/group.py"]
    pipeline --> planner["collage/auto/plan.py"]
    pipeline --> build["collage/auto/build.py"]
    group --> shape["collage/auto/shape.py"]
    planner --> shape
    planner --> layoutpy["collage/layout.py"]
    build --> render
    build --> media
```

### Responsibility split

The browser does all layout math and sends the server **final, normalized tile rectangles**. The server never re-runs the layout, so an export can't drift from what the editor shows.

```mermaid
flowchart LR
    S["Editor state<br/>(tree, tiles, style)"] -->|"computeLayout()"| R["Resolved tiles<br/>x, y, w, h in 0..1<br/>radius, rotation,<br/>fit, zoom, panX/Y,<br/>start, audio"]
    R -->|"POST /api/export"| X["render.py<br/>multiplies by W×H<br/>and composites"]
    X --> O["Exported file"]
```

### The Mac app

Tessera.app is the same editor and the same `server.py`, in a native window. Nothing in the server or the editor is forked for the app. A Swift AppKit shell starts the unchanged server as a child process on a private Python and shows the editor in a WKWebView.

```mermaid
flowchart LR
    subgraph App["Tessera.app"]
        SHELL["MacOS/Tessera<br/>Swift AppKit shell<br/>menus, About, folder picker,<br/>Open at login, close behavior"]
        WEB["WKWebView<br/>same editor (static/)"]
        subgraph Res["Resources + Helpers"]
            PY["Python 3.14<br/>(python-build-standalone)<br/>+ prebuilt wheels"]
            LAUNCH["launch.py → server.py<br/>port 5180 or next free"]
            FFM["ffmpeg / ffprobe<br/>static FFmpeg 9.1<br/>x264, x265, dav1d"]
        end
    end
    DATA[("~/Library/Application Support/Tessera<br/>shared with the tessera command")]
    LOG[("~/Library/Logs/Tessera/server.log")]

    SHELL -->|"spawns with TESSERA_TOKEN,<br/>holds stdin open"| LAUNCH
    PY --> LAUNCH
    SHELL -->|"polls /api/capabilities,<br/>checks proof"| LAUNCH
    SHELL -->|"loads /?token=…<br/>injects window.tesseraNative"| WEB
    WEB <-->|"fetch JSON / multipart"| LAUNCH
    LAUNCH --> FFM
    LAUNCH --> DATA
    LAUNCH --> LOG
```

- **Start.** The shell picks port 5180 (or the next free one), makes this launch's secret, and runs `launch.py` on the bundled Python. It trusts the server only after `/api/capabilities` returns the matching `proof`, then loads the editor with the secret.
- **Stop.** The shell holds the child's stdin open. When the shell goes away for any reason (quit, crash, force quit), `launch.py` sees end-of-file and stops the server and any running ffmpeg exports.
- **Native bridge.** The shell injects `window.tesseraNative` into its own page only. The editor uses it for Show in Finder, Open, the folder picker, Open at login, close behavior and Copy. Browsers never take these paths.
- **Read-only bundle.** Nothing is written inside the app at runtime, so its signature stays valid. Data goes to `~/Library/Application Support/Tessera` and the log to `~/Library/Logs/Tessera/server.log`.
- **Size.** About 170 MB installed and a 47 MB download on Apple Silicon; about 220 MB installed and a 56 MB download on Intel.

Build steps, the bridge API, release jobs and the manual test checklist are in [macapp/README.md](macapp/README.md).

### Where data lives

| Run as | Library and cache | Exports (default) | Port |
| --- | --- | --- | --- |
| Mac app | `~/Library/Application Support/Tessera` | chosen at first run | 5180, or the next free port |
| Homebrew `tessera` | `~/Library/Application Support/Tessera` (same folder) | chosen at first run | 5173, or the next free port |
| `./start.sh` | `workspace/` in the checkout | `exports/` in the checkout | 5173 |

The diagrams above use the source layout (`workspace/`, `exports/`). The diagrams above use the source layout (`workspace/`, `exports/`). The media index and settings are written atomically and locked across processes, and the LUT cache is written atomically, so the app and the `tessera` command can use the same library at the same time.

---

## Data model

```mermaid
classDiagram
    class CollageState {
        +Canvas canvas
        +Style style
        +bool keepOrder
        +map tiles
        +Node tree
        +int zTop
    }
    class Canvas {
        +string format
        +number[2] aspect
        +string bg
    }
    class Style {
        +string shape
        +number radius
        +number gap
        +number margin
    }
    class Tile {
        +string id
        +string mediaId
        +string fit
        +number zoom
        +number panX
        +number panY
        +bool floating
        +Rect rect
        +number rotation
        +int z
        +number start
        +bool audio
    }
    class Node {
        <<abstract>>
        +string t
    }
    class Leaf {
        +string id
    }
    class Split {
        +string dir
        +number[] sizes
        +Node[] children
    }
    class Media {
        +string id
        +string kind
        +int width
        +int height
        +number aspect
        +string space
        +bool wide
        +bool gainmap
        +number headroom
        +number duration
        +bool hasAudio
        +string primaries
        +string transfer
        +number peak
    }
    CollageState *-- Canvas
    CollageState *-- Style
    CollageState *-- "0..10" Tile
    CollageState *-- "0..1" Node
    Node <|-- Leaf
    Node <|-- Split
    Split *-- "2..*" Node
    Leaf ..> Tile : references
    Tile ..> Media : mediaId
```

| Field | Values |
| --- | --- |
| `Style.shape` | `sharp`, `rounded`, `circle` |
| `Style.radius`, `gap`, `margin` | fraction of the canvas short edge |
| `Tile.fit` | `cover` (fill cell) or `contain` (show whole) |
| `Tile.panX`, `panY` | −1 … 1, fraction of the available slack |
| `Tile.rect` | normalized `{x, y, w, h}`, floating tiles only |
| `Tile.start` | video in-point, seconds |
| `Split.dir` | `row` (side by side) or `col` (stacked) |
| `Media.transfer` | `sdr`, `hlg`, `pq` |

On disk, each imported file gets its own folder:

```mermaid
flowchart LR
    IDX[("workspace/media/index.json<br/>id → Media metadata")]
    subgraph Folder["workspace/media/ID/"]
        SRC["source.heic / .mov / …<br/>(original, untouched)"]
        PRE["preview.jpg<br/>2048px, P3 ICC<br/>(Ultra HDR if gain map)"]
        TH["thumb.jpg<br/>400px"]
        PX["proxy.mp4<br/>1280px H.264, videos only"]
        GM["gainmap.png<br/>aligned gain map, HDR photos only"]
    end
    IDX --> Folder
```

---

## Workflows

### App start and first run

```mermaid
sequenceDiagram
    actor U as User
    participant B as Browser (app.js)
    participant LS as localStorage
    participant S as server.py
    U->>B: tessera or ./start.sh opens http://127.0.0.1:5173/?token=…
    B->>S: GET /?token=…
    S-->>B: 302 to /, sets the tessera_5173 session cookie
    B->>LS: load saved collage state
    B->>S: GET /api/media
    S-->>B: library (public metadata)
    B->>S: GET /api/capabilities
    S-->>B: appleHdrHeic true/false
    alt no saved state (first run)
        B->>U: Start dialog (format, tile shape, padding)
        U->>B: choose 1:1 / 4:5 / 9:16, shape, color
        B->>LS: persist new state
    else saved state
        B->>B: drop tiles whose media no longer exists
    end
    B->>U: render stage, panels, templates
```

### Importing media

```mermaid
sequenceDiagram
    actor U as User
    participant B as Browser
    participant S as server.py
    participant M as media.py
    participant G as gainmap.py
    participant FF as ffprobe / ffmpeg
    U->>B: drop files / Add files
    loop 2 uploads in parallel
        B->>S: POST /api/media (multipart)
        S->>M: ingest(tmp, name)
        alt video
            M->>FF: ffprobe streams, rotation, color tags
            opt container reports no duration
                M->>FF: scan packets (last end time, else count / fps)
            end
            M->>FF: first-frame side data (MaxCLL / mastering peak)
            M->>FF: extract frame through color LUT
            M->>M: preview.jpg + thumb.jpg (P3)
            M->>FF: proxy.mp4 (BT.2446A to SDR, H.264)
        else image
            M->>M: decode (pillow-heif / Pillow), EXIF transpose
            M->>G: read_apple_gainmap(source)
            alt has gain map
                G-->>M: aligned gain map + headroom
                M->>M: save gainmap.png, write Ultra HDR preview
            else plain photo
                M->>M: P3 preview.jpg
            end
            M->>M: thumb.jpg
        end
        M->>M: append to index.json (locked)
        S-->>B: items[] and errors[]
    end
    B->>B: add to library, optionally add tiles + auto layout
```

### Editing gestures

```mermaid
sequenceDiagram
    actor U as User
    participant T as Tile / divider element
    participant A as app.js
    participant L as layout.js
    participant H as History
    U->>T: pointerdown
    A->>H: before = snapshot(state)
    loop pointermove
        U->>T: drag
        alt divider
            A->>A: sizes[i], sizes[i+1] += delta (clamped)
        else docked tile or option-drag
            A->>A: panX/panY += delta / maxShift
        else floating tile
            A->>A: rect.x/y += delta / canvas size
        end
        A->>L: computeLayout(state, W, H)
        L-->>A: rects, radius, dividers
        A->>T: update DOM in place (pointer capture kept)
    end
    U->>T: pointerup
    A->>H: push(before) if state changed
    A->>A: persist to localStorage
```

### Exporting a still

```mermaid
sequenceDiagram
    actor U as User
    participant B as Browser
    participant S as server.py
    participant R as render.py
    participant C as color.py
    participant G as gainmap.py
    U->>B: Export, choose format, size, quality
    B->>B: buildPayload() (normalized rects)
    B->>S: POST /api/export
    S-->>B: job id
    S->>R: export_still() in a thread
    loop every tile in z-order
        R->>C: decode + convert into working space (P3 / sRGB)
        R->>R: crop/scale (placement), mask, rotate, alpha-composite
    end
    alt HDR format
        R->>R: render_gain_log2() (half-res, z-order)
        alt Ultra HDR JPEG
            R->>G: write_ultrahdr_jpeg()
        else Apple HDR HEIC
            R->>G: write_apple_heic() via ImageIO
        end
    else SDR format
        R->>R: save JPEG / PNG / TIFF / HEIC with ICC
    end
    loop every 400 ms
        B->>S: GET /api/export/{id}
        S-->>B: progress, then done + file
    end
    B->>U: Download / Open, saved path
```

### Exporting a video

```mermaid
sequenceDiagram
    participant S as server.py job thread
    participant R as render.py
    participant FF as ffmpeg
    S->>R: render_video(payload, fmt)
    R->>R: walk tiles in z-order
    loop each run of photo tiles
        R->>R: composite into an RGBA layer (8-bit PNG or 16-bit HLG raw)
    end
    loop each video tile (progress 0 to 35%)
        R->>FF: pre-pass with -ss start, exact segment (capped at export length), color LUT, crop, scale, pad, mask, rotate to FFV1
        FF-->>R: clipN.mkv (lossless)
    end
    R->>R: write filter graph (layers + looped segments + audio mix)
    R->>FF: main pass with -progress pipe:1 (progress 35 to 100%)
    loop progress lines
        FF-->>R: out_time_us
        R-->>S: progress
    end
    FF-->>R: MP4 / MOV
    R->>R: delete temp folder (in finally, also when the export fails)
```

### Export job lifecycle

```mermaid
stateDiagram-v2
    [*] --> running: POST /api/export
    running --> running: progress update
    running --> done: file written
    running --> error: exception or ffmpeg failure
    done --> [*]: GET /exports/name
    error --> [*]: message shown in dialog
```

### Editor UI states

```mermaid
stateDiagram-v2
    [*] --> StartDialog: no saved state
    [*] --> Editing: saved state found
    StartDialog --> Editing: Create collage
    Editing --> StartDialog: New collage
    Editing --> ExportDialog: Export
    ExportDialog --> Rendering: Export button
    Rendering --> ExportDialog: done or error
    ExportDialog --> Editing: close
    state Editing {
        [*] --> Grid
        Grid --> Freeform: Freeform mode
        Freeform --> Grid: Grid mode (auto layout)
        Grid --> Grid: float or dock one tile
    }
```

---

## Algorithms

### 7.1 Layout tree and geometry

Docked tiles form a **guillotine tree**. A `split` divides its rectangle along one axis (`row` = side by side, `col` = stacked) in proportion to `sizes`, and every leaf is one tile. Floating tiles live outside the tree with their own normalized rect and rotation, and are drawn above it in `z` order.

```mermaid
flowchart TD
    ROOT["split col<br/>sizes [1.3, 1]"] --> A["leaf t1<br/>(hero)"]
    ROOT --> ROW["split row<br/>sizes [1, 1, 1]"]
    ROW --> B["leaf t2"]
    ROW --> C["leaf t3"]
    ROW --> D["leaf t4"]
```

`computeLayout(state, W, H)`:

```mermaid
flowchart TD
    A["S = min(W, H)<br/>gapPx = gap·S, marginPx = margin·S"] --> B["root rect = canvas inset by marginPx"]
    B --> C{"node type?"}
    C -->|leaf| D["rects[id] = rect"]
    C -->|split| E["avail = span − gapPx·(k−1)<br/>child_i = avail · sizes_i / Σsizes"]
    E --> F["record a divider between<br/>child i and i+1 (centre of gap)"]
    F --> C
    D --> G["append floating tiles<br/>(sorted by z)"]
    G --> H{"style.shape"}
    H -->|sharp| I["radius = 0"]
    H -->|rounded| J["radius = min(r·S, min(w,h)/2)"]
    H -->|circle| K["rect → centred square of side min(w,h)<br/>radius = side/2"]
```

Dragging a divider moves size between the two neighbours only (`sizes[i] + sizes[i+1]` stays constant) and keeps each side above a minimum share.

### 7.2 Template generation

For `n` tiles, `templates(n)` enumerates layouts and removes duplicates:

```mermaid
flowchart TD
    N["n tiles"] --> ONE{"n = 1?"}
    ONE -->|yes| L1["single leaf"]
    ONE -->|no| COMP["all compositions of n<br/>part size ≤ 4 (≤ n when n ≤ 5)<br/>at most 4 parts"]
    COMP --> ROWS["as rows: col split of row-lines"]
    COMP --> COLS["as columns: row split of col-lines"]
    N --> HERO{"n ≥ 3?"}
    HERO -->|yes| H1["hero left / right + stacked side panel"]
    HERO -->|yes| H2["hero top / bottom + strip"]
    HERO -->|"n−1 ≥ 4"| H3["hero + balanced grid<br/>(4→2+2, 5→2+3, 6→3+3, …)"]
    ROWS --> DEDUP["dedupe by JSON signature<br/>cache per n"]
    COLS --> DEDUP
    H1 --> DEDUP
    H2 --> DEDUP
    H3 --> DEDUP
```

| n | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| templates | 1 | 2 | 10 | 18 | 36 | 52 | 74 | 94 | 106 | 106 |

### 7.3 Auto layout

Auto layout searches **template × tile order** for the arrangement that needs the least cropping, while keeping cell sizes reasonably even.

**Natural sizes (`fitSizes`).** Each subtree gets the sizes at which every photo shows uncropped (a justified layout), and the function returns that subtree's natural aspect ratio:

```
leaf:          a = media aspect (w / h)
row split:     sizes_i = a_i            A = Σ a_i
col split:     sizes_i = 1 / a_i        A = 1 / Σ (1 / a_i)
```

**Cost** of a candidate, where `C` is the canvas aspect and `area_i` is each leaf's share of the canvas:

```
cost = 1.6 · |ln(A / C)|  +  0.45 · stddev(ln area_i)
        ↑ crop needed to fit     ↑ penalty for tiny / huge cells
```

```mermaid
flowchart TD
    A["docked tile ids"] --> K{"keep my order?"}
    K -->|yes| O1["orders = [current]"]
    K -->|"no, n ≤ 6"| O2["orders = all n! permutations"]
    K -->|"no, n > 6"| O3["orders = current, sorted by aspect,<br/>reverse-sorted, 150 random shuffles"]
    O1 --> LOOP
    O2 --> LOOP
    O3 --> LOOP
    LOOP["for each template × order"] --> R["relabel leaves with order"]
    R --> F["fitSizes → natural aspect A"]
    F --> S["cost = 1.6·|ln(A/C)| + 0.45·sd(ln areas)"]
    S --> B{"cheapest so far?"}
    B -->|yes| KEEP["best = this tree"]
    B -->|no| LOOP
    KEEP --> LOOP
    LOOP -->|done| OUT["state.tree = best<br/>(sizes already fitted)"]
```

For 10 tiles this evaluates about 106 × 153 ≈ 16k candidates in about 50 ms. The template gallery uses the same cost to rank the layouts and marks the cheapest one **BEST**. **Fit canvas to photos** sets the canvas aspect to `A`, so nothing is cropped at all.

### 7.4 Placement: crop, pan, zoom

The same function exists in `layout.js` and `render.py`, so the preview and the export match pixel for pixel:

```mermaid
flowchart TD
    I["tile tw×th, media mw×mh,<br/>fit, zoom, panX, panY"] --> F{"fit"}
    F -->|cover| C["base = max(tw/mw, th/mh)"]
    F -->|contain| D["base = min(tw/mw, th/mh)"]
    C --> S["s = base · zoom<br/>dw = mw·s, dh = mh·s"]
    D --> S
    S --> M["maxX = |dw − tw| / 2<br/>maxY = |dh − th| / 2"]
    M --> P["left = (tw − dw)/2 + clamp(panX, −1, 1)·maxX<br/>top  = (th − dh)/2 + clamp(panY, −1, 1)·maxY"]
    P --> V["visible region = tile ∩ placed image<br/>→ source crop box (÷ s) + destination rect"]
```

Pan is stored as a **fraction of the available slack** (−1 to 1), not in pixels, so it doesn't depend on resolution. Dragging by `d` pixels changes pan by `d / maxX`. For floating tiles that are rotated, the drag is first rotated into the tile's own axes.

### 7.5 Tile shapes and masks

```mermaid
flowchart LR
    R["radius r, tile w×h"] --> Q["draw a circle of diameter 2r<br/>at 4× scale"]
    Q --> D["downsample (Lanczos)<br/>→ anti-aliased circle"]
    D --> P["paste its 4 quadrants<br/>into the corners of a white mask"]
    P --> V{"video letterboxed<br/>(Show whole)?"}
    V -->|yes| X["mask ∩ visible-media rect<br/>(keeps letterbox transparent)"]
    V -->|no| OUT["mask"]
    X --> OUT
```

Only the four corners are supersampled, so even very large tiles mask quickly. Circle tiles are squares with `r = side/2`. Rotated tiles get 2 px of transparent padding before the bicubic rotation, so their edges come out anti-aliased.

### 7.6 Color management for photos

```mermaid
flowchart TD
    IN["Input file"] --> DEC{"format"}
    DEC -->|"HEIC / HEIF"| H["pillow-heif (libheif + libde265)<br/>8-bit decode, ICC or nclx"]
    DEC -->|"JPEG / PNG / TIFF / WebP …"| P["Pillow"]
    H --> EX["EXIF orientation transpose<br/>(ICC / nclx re-attached)"]
    P --> EX
    EX --> SRC{"source profile"}
    SRC -->|"embedded ICC"| ICC["use it"]
    SRC -->|"nclx primaries = 12"| NCLX["Display P3"]
    SRC -->|"none"| SR["assume sRGB"]
    ICC --> T["LittleCMS transform<br/>(perceptual intent, cached)"]
    NCLX --> T
    SR --> T
    T --> WS{"working space"}
    WS -->|"P3 exports, HDR, previews"| P3["Display P3"]
    WS -->|"sRGB exports, H.264"| S["sRGB"]
    P3 --> COMP["composite all tiles + background<br/>(CSS hex → working space)"]
    S --> COMP
    COMP --> OUT["encode once, embed matching ICC"]
```

Previews are P3 JPEGs with an embedded ICC, so color-managed browsers show the wide gamut in the editor too.

### 7.7 Video color and HDR tone mapping

This ffmpeg build has no `zscale`, so all color conversion runs through a **3D LUT that numpy generates locally** (`.cube`, 33³ for SDR and 65³ for HDR, cached per primaries/transfer/peak/target). ffmpeg applies it with `lut3d` (tetrahedral interpolation) on 16-bit RGB.

```mermaid
flowchart TD
    V["decoded Y'CbCr"] --> RGB["scale: in_color_matrix (bt709 / bt2020 / 601),<br/>in_range → rgb48le"]
    RGB --> NEED{"needs LUT?"}
    NEED -->|"no: SDR and primaries = target,<br/>or HLG 2020 → HLG target"| OUT
    NEED -->|yes| SRC{"source transfer"}
    SRC -->|SDR| SDR["sRGB EOTF → linear"]
    SRC -->|HLG| HLG["HLG inverse OETF + OOTF<br/>(Lw = 1000, γ = 1.2) → nits"]
    SRC -->|PQ| PQ["PQ EOTF → nits"]
    SDR --> TGT{"target"}
    HLG --> TGT
    PQ --> TGT
    TGT -->|"SDR (sRGB / P3)"| TM["HDR? → BT.2446 Method A<br/>(peak from metadata)"]
    TM --> MAT["primaries matrix → target"]
    MAT --> GC["gamut compress toward luma,<br/>normalize max > 1"]
    GC --> ENC["sRGB OETF"]
    TGT -->|"HLG export"| N2["SDR × 203 nits (BT.2408)<br/>or PQ / HLG nits"]
    N2 --> M2["→ BT.2020, gamut compress"]
    M2 --> PK["soft-clip above 75% of 1000 nits"]
    PK --> HO["HLG inverse EOTF → signal"]
    ENC --> OUT["lut3d output"]
    HO --> OUT
```

**HDR peak** (`L_HDR`): for PQ it's MaxCLL, else the mastering display's max luminance, read from the stream and then the first frame and clamped to 400–10000 nits. Without either it defaults to 1000. HLG always uses its nominal 1000 nits.

**ITU-R BT.2446-1 Method A** (`color.bt2446a`), applied to BT.2020 display light:

```mermaid
flowchart TD
    A["R'G'B' = (nits / L_HDR)^(1/2.4)"] --> B["Y' = 0.2627 R' + 0.6780 G' + 0.0593 B'"]
    B --> C["ρ_HDR = 1 + 32·(L_HDR/10000)^(1/2.4)<br/>Y'p = ln(1 + (ρ_HDR − 1)·Y') / ln ρ_HDR"]
    C --> D{"Y'p"}
    D -->|"≤ 0.7399"| D1["Y'c = 1.0770·Y'p"]
    D -->|"< 0.9909"| D2["Y'c = −1.1510·Y'p² + 2.7811·Y'p − 0.6302"]
    D -->|"else"| D3["Y'c = 0.5·Y'p + 0.5"]
    D1 --> E
    D2 --> E
    D3 --> E["ρ_SDR = 1 + 32·(100/10000)^(1/2.4)<br/>Y'sdr = (ρ_SDR^Y'c − 1) / (ρ_SDR − 1)"]
    E --> F["f = Y'sdr / (1.1·Y')<br/>Cb = f·(B' − Y')/1.8814,  Cr = f·(R' − Y')/1.4746"]
    F --> G["Y'tmo = Y'sdr − max(0.1·Cr, 0)"]
    G --> H["R' = Y'tmo + 1.4746 Cr<br/>B' = Y'tmo + 1.8814 Cb<br/>G' = (Y'tmo − 0.2627 R' − 0.0593 B') / 0.6780"]
    H --> I["linear SDR = clip(R'G'B')^2.4<br/>(1.0 = 100-nit SDR white)"]
```

Reference points for HLG: 0 → 0, HLG 0.75 (203 nits, reference white) → SDR signal 0.67, HLG 1.0 (1000 nits) → 1.0.

### 7.8 HDR gain maps

An iPhone HEIC stores an SDR photo plus a gray **gain map** (auxiliary image `urn:com:apple:photo:2020:aux:hdrgainmap`) and a **headroom** `H`. Apple's rendering rule, confirmed against macOS ImageIO's own HDR decode:

```
HDR_linear = SDR_linear × (1 + (H − 1) × srgb_eotf(gain / 255))
```

**Reading** (`gainmap.read_apple_gainmap`):

```mermaid
flowchart TD
    A["open_heif → info.aux"] --> B{"Apple gain map aux?"}
    B -->|no| NONE["no HDR"]
    B -->|yes| C["gain map image (gray)"]
    C --> D{"aspect vs photo"}
    D -->|same| E1["candidates: 0°, 180°"]
    D -->|swapped| E2["candidates: 90°, 270°"]
    D -->|neither| NONE
    E1 --> F["pick candidate with highest correlation<br/>to the photo's luminance (64×64)"]
    E2 --> F
    F --> G["apply the same EXIF transpose as the photo"]
    G --> HR{"headroom source"}
    HR -->|"XMP HDRGainMap:HDRGainMapHeadroom"| H1["use it"]
    HR -->|"Apple maker note tags 33 / 48"| H2["Apple formula"]
    HR -->|"neither"| NONE
```

A photo with a gain map but no headroom is imported as SDR. Some iPhone photos have maker note tag 33 and not tag 48, which Apple's page calls unusable, and ImageIO's own HDR decode applies no boost to them (measured: 0.996× to 1.006×).

Apple's maker-note formula for older files:

```
if tag33 < 1:  stops = (tag48 ≤ 0.01) ? −20·tag48 + 1.8 : −0.101·tag48 + 1.601
else:          stops = (tag48 ≤ 0.01) ? −70·tag48 + 3.0 : −0.303·tag48 + 2.303
H = 2^max(stops, 0)
```

**Compositing a collage gain map** (`render._gain_log2`). Tiles can have different headrooms, so the boost is blended as `log2(boost)`. Tiles without a gain map write `0`, so they correctly cancel HDR from photos underneath them.

```mermaid
flowchart TD
    A["half-res canvas, log2 boost = 0"] --> L["for each tile in z-order"]
    L --> S{"media has gain map?"}
    S -->|yes| G["source = gainmap.png"]
    S -->|no| Z["source = tiny black image<br/>with the media's aspect"]
    G --> C["compose_tile() — same placement,<br/>mask, rotation as the photo"]
    Z --> C
    C --> V["value = log2(1 + (H−1)·srgb_eotf(g)), or 0"]
    V --> BL["acc = acc·(1 − α) + value·α"]
    BL --> L
    L -->|done| M["max = max(acc)"]
    M --> W{"export format"}
    W -->|"Ultra HDR JPEG"| U["encode acc / max (gamma 1)<br/>GainMapMax = HDRCapacityMax = max (stops)"]
    W -->|"Apple HDR HEIC"| AP["headroom = 2^max<br/>gain = srgb_oetf((2^acc − 1)/(headroom − 1))<br/>ImageIO AddAuxiliaryDataInfo"]
    W -->|"HLG video"| HV["upsample, multiply linear P3 by 2^acc,<br/>× 203 nits → HLG"]
```

If the collage ends up with no boost anywhere (`max < 0.02` stops), a normal JPEG/HEIC is written instead.

A photo only counts as HDR when its metadata has a headroom **and** `gainmap.png` exists (`media.has_gainmap`). Files imported by older versions that only carry the flag are treated as SDR. Any error while reading a gain map also imports the photo as SDR, never as a failed upload.

### 7.9 Ultra HDR JPEG file layout

The file is a normal JPEG followed by a second JPEG holding the gain map, linked through the Multi-Picture Format (MPF) and described by Adobe/Google `hdrgm` XMP. macOS ImageIO reads it as an ISO 21496-1 gain map; Chrome and Android show it in HDR.

```mermaid
flowchart TB
    subgraph P["Primary image (SDR base, Display P3)"]
        direction TB
        P1["SOI"]
        P2["APP1 XMP<br/>hdrgm:Version=1.0<br/>Container:Directory → Primary, GainMap (Item:Length)"]
        P3["APP2 MPF<br/>MPEntry 1: primary, size, offset 0<br/>MPEntry 2: gain map, size, offset from MPF header"]
        P4["APP0 JFIF · APP2 ICC (Display P3) · DQT · SOF · DHT · SOS …"]
        P5["EOI"]
        P1 --> P2 --> P3 --> P4 --> P5
    end
    subgraph GM["Secondary image (gain map, gray)"]
        direction TB
        G1["SOI"]
        G2["APP1 XMP hdrgm<br/>GainMapMin=0 · GainMapMax=log2(H)<br/>Gamma=1 · OffsetSDR=OffsetHDR=0<br/>HDRCapacityMin=0 · HDRCapacityMax=log2(H)<br/>BaseRenditionIsHDR=False"]
        G3["DQT · SOF · DHT · SOS … EOI"]
        G1 --> G2 --> G3
    end
    P5 --> G1
```

The MPF segment's size never changes, so the writer measures it first, computes the primary's total size, and then fills in the real offsets.

### 7.10 Video export pipeline

Tiles are processed in z-order. Runs of photos become **layers**, and each video becomes a **pre-rendered segment**. Everything is then chained through `overlay`:

```mermaid
flowchart LR
    BG["layer 0<br/>background + photos<br/>below first video<br/>(converted once, loop filter)"] --> O1(("overlay"))
    V1["clip1.mkv<br/>-stream_loop -1"] --> O1
    O1 --> O2(("overlay"))
    L1["layer 2<br/>photos above clip 1<br/>(converted once, loop filter)"] --> O2
    O2 --> O3(("overlay<br/>x = cx − w/2"))
    V2["clip3.mkv<br/>rotated, -stream_loop -1"] --> O3
    O3 --> ENC["format / setparams<br/>color tags"]
    ENC --> X["libx264 / libx265<br/>-t duration"]
    A1["clip audio (pcm)"] --> MIX["amix (normalize=0)<br/>aresample 48k"]
    A2["clip audio (pcm)"] --> MIX
    MIX --> AAC["AAC 192k"]
```

Each clip's **pre-pass** (`_render_clip_segment`):

```mermaid
flowchart LR
    S["-ss start -i source"] --> T["setpts, fps"]
    T --> C["scale → rgb48<br/>lut3d (color / tone map)"]
    C --> CR["crop visible source box"]
    CR --> SC["scale (Lanczos), setsar=1"]
    SC --> PD["pad to tile (transparent)"]
    PD --> MK{"rounded / circle?"}
    MK -->|yes| MP["mergeplanes: RGB + mask → alpha<br/>(16-bit safe, unlike alphamerge)"]
    MK -->|no| RO
    MP --> RO{"rotated?"}
    RO -->|yes| R["rotate, c=none"]
    RO -->|no| E
    R --> E["-t min(duration − start, export length)<br/>FFV1 lossless + PCM audio"]
```

| | SDR (H.264 / HEVC P3) | HDR (HEVC HLG) |
|---|---|---|
| Photo layers | 8-bit RGBA PNG in sRGB or P3 | 16-bit RGBA raw: P3 → linear × 2^gain × 203 nits → BT.2020 → HLG |
| Layer reuse | decoded + converted once, repeated with `loop=-1:size=1` | same |
| Clip segments | FFV1 `bgra` | FFV1 `gbrap16le` |
| Composite space | 8-bit RGB `overlay` | 10-bit Y'CbCr 4:4:4 BT.2020 `overlay` |
| Output | `yuv420p` / `yuv420p10le`, BT.709 or P3 tags | `yuv420p10le`, BT.2020 + ARIB STD-B67 tags |

**Measured bit depth.** A 16-bit gradient was pushed through each filter and the distinct output levels counted (more than 256 means it stayed above 8-bit):

| filter | levels kept |
|---|---|
| pad, lut3d, scale | full |
| rotate | full |
| `mergeplanes` | full |
| `alphamerge` | **258 (8-bit)** — so it isn't used |

**Resource use.** Clip segments are rendered only as long as the export needs, so a 5 s export of a 3-minute clip encodes 5 s. Still layers are converted to the composite format once and repeated with the `loop` filter, rather than being re-read every frame: a 4K 16-bit layer is 66 MB, and an HLG test export dropped from 4.2 s to 3.3 s. The temp folder (FFV1 segments, raw layers, masks) is deleted in a `finally` block, so a failed export leaves nothing behind.

### 7.11 Frame-accurate looping

`-stream_loop` restarts a file from its very beginning. So instead of looping the source, each clip is cut to its **start → end segment** in the pre-pass. That cut is a re-encode, so it's exact even between keyframes (a stream copy can only cut at keyframes). The main pass then loops that segment.

```
clip_time(t) = start + (t mod (duration − start))
```

```mermaid
gantt
    title Clip with duration 4 s, start 1.5 s, in a 7 s export
    dateFormat  s
    axisFormat  %S s
    tickInterval 1second
    section Tile A (start 0)
    source 0 to 4 s              :a1, 0, 4s
    loops from 0 s               :a2, after a1, 3s
    section Tile B (start 1.5 s)
    source 1.5 to 4 s            :b1, 0, 2500ms
    loops from 1.5 s             :b2, after b1, 2500ms
    loops from 1.5 s             :b3, after b2, 2s
```

Each segment goes into MKV, whose timestamps have 1 ms resolution: a frame due at 66.7 ms is stored at 67 ms. To stop the overlay from repeating and skipping frames, the main pass resamples each segment back onto the exact frame grid with `fps=…:round=near`.

### 7.12 Preview playback sync

The editor plays 1280 px H.264 proxies. One transport clock drives every video tile with the same `clipTime()` the exporter uses:

```mermaid
sequenceDiagram
    participant U as User
    participant T as Transport (rAF loop)
    participant V as video elements
    U->>T: Play (Space)
    T->>V: currentTime = clipTime(duration, start, t), play()
    loop each animation frame
        T->>T: t = base + elapsed
        alt t reaches timeline length
            T->>V: t = 0, re-seek all
        else a video drifted before its start
            T->>V: re-seek that video
        end
    end
    V-->>T: ended
    T->>V: seek to start, keep playing
    U->>T: scrub
    T->>V: pause, seek all to clipTime(t)
```

The timeline length equals the export default: the longest `duration − start` among the clips.

### 7.13 Undo / redo history

```mermaid
flowchart TD
    A["action / gesture start"] --> B["before = JSON.stringify(state)"]
    B --> C["mutate state<br/>(live updates re-render the stage only)"]
    C --> D{"gesture ended?<br/>pointerup / slider change / wheel idle 400 ms"}
    D --> E{"state changed?"}
    E -->|yes| F["undoStack.push(before)<br/>(max 150), redoStack = []"]
    E -->|no| G["nothing recorded"]
    F --> H["persist to localStorage (debounced 150 ms)"]
    U["⌘Z"] --> U1["redoStack.push(now)<br/>state = undoStack.pop()"]
    R["⇧⌘Z"] --> R1["undoStack.push(now)<br/>state = redoStack.pop()"]
```

### 7.14 Auto post: grouping and slide shape

The constraint is **nothing is cropped** (a status is the exception, below), and every slide in the carousel is the same shape
(unless the shape is `mixed`, where the planner searches for each slide's shape on its own). A
photo placed in a cell it cannot fill leaves a bar, so the question "which photos go together"
and the question "what shape is this slide" are the same question.

**What shape an arrangement wants to be.** Side by side, aspect ratios add; stacked, their
reciprocals add. Trying every template `layout.templates()` offers, with the photos in every
order, gives every arrangement the planner can build and the shape each makes with no gaps at all
(`shape.natural_trees`). It asks the same templates the planner asks, on purpose: an earlier
version enumerated every possible split by aspect algebra, found arrangements no template offers,
and promised costs the planner could not reach:

| Set | Arrangement | Natural shape |
| --- | --- | --- |
| four 3:4 portraits | 2×2 | 0.750 — exactly 3:4 |
| two 4:3 | stacked | 0.667 |
| one 4:3 over two 3:4 | — | 0.706 |

**What a slide costs.** How far its best arrangement lands from the carousel's shape, plus a
penalty for unevenness:

```
cost = (1 − min(natural, target) / max(natural, target)) + 0.35 × unevenness(tile shares)
```

The second term is not cosmetic. Four 9:16 clips fill a 3:4 canvas *exactly* — one full-height
clip beside three slivers — which is the cheapest arrangement on fill alone and looks terrible.
The same number is used by the grouper and by the planner (`shape.UNEVEN` is `plan.UNEVEN`);
`tests/test_auto_consistency.py` fails if they drift on the groups it lists — one or two photos
of each common shape, three and four landscapes, four portraits, four 9:16 or 16:9 clips, and a
handful of mixes — because a grouper promising 6% fill and a planner delivering 40% is a bug
nothing else would catch. It was exactly that bug for four 4:3 landscapes until that case was added.
Both sides now draw on the same templates, so the list is a sample of one rule, not a hand-kept
promise.

**The order the decisions are made in** (`group.group_media`) matters more than any of the
weights:

```mermaid
flowchart TD
    A["every photo: Vision labels, aesthetics,<br/>feature print, faces, time taken"] --> B
    B["distance = looks · 0.45 + subject · 0.35 + time · 0.20<br/>(labels IDF-weighted; prints by cosine)"] --> C
    C["1. merge closest — subject decides, up to 4 per slide"] --> D
    D["2. reshape within a subject — rearrange a group<br/>that cannot make the carousel's shape"] --> E
    E["3. rescue filler — join two whole slides,<br/>only when both are near and both have bars"] --> F
    F["pin the shape, lay out every slide, write"]
```

Stage 3 joins slides **whole** and never reaches inside one. Lifting a single photo out of a
slide to patch an unrelated one is what separates two shots of the same toy car, and no gain in
fill is worth that. It only fires when the two slides are within `REACH` of each other and
joining actually reduces the total bar area.

**Everything on one slide.** `--one-slide` skips the grouping (`group.one_slide`) and gives the
planner up to 10 photos at once. Ten photos can be ordered 3.6 million ways, but swapping two of
the same shape changes nothing about the fit, so above five photos `plan._orders` varies only the
order of the shapes and tries at most 120 of them with every template. The sample has a fixed
seed, so the same folder always gives the same slide.

**The fill that is left.** Some is unavoidable: a lone 9:16 clip in a 3:4 frame is 25% bars
whatever you do, and two 16:9 stacked is 15.6%. What remains is filled with a blurred, zoomed
copy of the photo itself, padded identically into the base image *and* its HDR gain map so a
filled photo keeps its HDR.

**The fill figure is measured on the slide as rendered.** The terminal's `% fill` column and the
`fill` written to `slides.json` use `plan.fill_in_layout()`, which adds up the blurred area from
the tile rectangles that are actually drawn. (The review screen does not show a fill figure.)
`shape.fill_fraction()` answers a different question — the fill of the *best* arrangement those
shapes could have — and is only used to decide what goes on a slide. The two differ whenever the
best arrangement is one the planner cannot build, and a figure taken from the second would say 6%
for a slide that renders at 40%. For a slide you edited, the figure is read from the edited
tiles: a tile set to *cover* counts as no fill, but zoom and pan are not modelled, so an edit that
zooms in reads as more fill than it has.

**A status trims instead.** At 9:16 the share of a cell a photo leaves empty when shown whole is
also the share of the photo lost when it fills the cell, so grouping works unchanged and only the
tiles differ. `plan.frame_tile()` slides the crop along the one direction there is anything to lose:
it may not cut a face (with a quarter of a face's width to spare), and within that it takes the
position that catches the most of Vision's attention map, leaning slightly to the middle. It gives
up, and the photo is shown whole over blur, past `MAX_TRIM` (a third) or when no position keeps
every face. The terminal and `slides.json` report the largest trim on each slide.

**Near-duplicates.** Two photos count as the same shot when their Vision fingerprints are closer
than `group.DUPLICATE` (0.035). That number comes from one folder: two frames of a burst measured
0.0236 apart, and the nearest pair that were genuinely different shots sat at 0.0604. Treat it as
a starting point. Only the carousel is affected; nothing is removed from the folder.

---

## Security model

The app is a web server on your machine, so other things on the same Mac can try to talk to it:

- **DNS rebinding:** a hostile site points its own domain at `127.0.0.1`, which would let it read your library and photo previews.
- **Cross-site requests:** a page silently POSTs uploads or exports to `http://127.0.0.1:5173`.
- **Other programs and other accounts:** `127.0.0.1` is shared by every process and every user account on the Mac. A program that sends no `Origin` header isn't a browser, so the checks above don't stop it.
- **Files in the export folder:** if the export folder also receives downloads, a downloaded `.html` or `.svg` served from Tessera's own address could use the API.

**Per-launch secret.** Each time the server starts it gets a new secret: the `tessera` command and the Mac app pass one in `TESSERA_TOKEN`; otherwise (for example with `./start.sh`) the server makes one with `secrets.token_urlsafe(32)`. Every request must carry it, either in an `X-Tessera-Token` header (what the Mac app and `tessera` send) or in a `tessera_<PORT>` cookie. The port is part of the cookie name because browsers share cookies on `127.0.0.1` across ports, so a CLI on 5173 and the app on 5180 can run at once. The server compares secrets with `hmac.compare_digest`.

- **How the browser gets it:** the launcher opens `http://127.0.0.1:<PORT>/?token=<secret>`. The server answers with a 302 to `/` and sets the cookie (`HttpOnly; SameSite=Strict; Path=/`, no expiry, so it ends when the browser quits). The secret leaves the address bar at once, and page scripts can't read the cookie.
- **Bookmarks and old tabs:** without the secret, a browser page (`GET /`, or any GET that asks for `text/html`) gets a 403 page that says to open Tessera with the `tessera` command (or the Tessera app, or `./start.sh` in a source checkout). It is self-contained and loads nothing. Every other request gets 403 with `{"error": "Open Tessera with the tessera command or the Tessera app."}`.
- **Opening a server you didn't start:** while it runs, the server keeps its secret in `<library>/server-<PORT>.token` (mode 0600, so only your account can read it; the library folder is created 0700) and deletes it when it stops. That is how a second `tessera`, or `tessera` after `brew services start`, opens the editor. The file holds only the secret.
- **Is it really my server?** `GET /api/capabilities` includes `proof`, the SHA-256 of `tessera-proof:<secret>`. The Mac app and `tessera` check it before they trust whatever answers on the port, so a program that grabbed the port first can't pose as Tessera.

Every request goes through `local_only()` in `server.py`. The Host and Origin checks come first:

```mermaid
flowchart TD
    R["incoming request"] --> H{"Host header is<br/>127.0.0.1:PORT or localhost:PORT?"}
    H -->|no| D1["403<br/>(blocks DNS rebinding reads)"]
    H -->|yes| M{"method GET / HEAD?"}
    M -->|yes| B
    M -->|no| O{"Origin header present?"}
    O -->|no| B
    O -->|yes| SO{"Origin host is<br/>127.0.0.1:PORT or localhost:PORT?"}
    SO -->|no, including null| D2["403<br/>(blocks cross-site uploads, exports, deletes)"]
    SO -->|yes| B{"GET /?token= with<br/>this launch's secret?"}
    B -->|yes| C["302 to /, set the<br/>tessera_PORT session cookie"]
    B -->|no| T{"X-Tessera-Token header or<br/>tessera_PORT cookie matches?"}
    T -->|"no, browser page"| D4["403 page: open Tessera<br/>with the tessera command"]
    T -->|"no, anything else"| D5["403 JSON error"]
    T -->|yes| J{"POST /api/export?"}
    J -->|"body is not application/json"| D3["415<br/>(text/plain cannot skip the CORS preflight)"]
    J -->|"JSON / other routes"| OK["handle request"]
```

Other protections:
- `/exports/<name>` serves only Tessera's own exports, by bare name (`collage-YYYYMMDD-HHMMSS[-N]` with `.jpg`, `.jpeg`, `.heic`, `.png`, `.tif`, `.tiff`, `.mp4` or `.mov`). Other files, subfolders and symlinks get 404. These responses carry `Content-Security-Policy: sandbox; default-src 'none'`, so even a mislabeled file can't run scripts.
- Media files are served only by id from a fixed list of names (`preview.jpg`, `thumb.jpg`, `proxy.mp4`), with the same sandbox header.
- Every response has `X-Content-Type-Options: nosniff`.
- The export folder can't be an app bundle or another package, and "Show in Finder" refuses one, because `open` would launch it.
- In the Mac app, `window.tesseraNative` is injected only into the app's own page (`http://127.0.0.1:<PORT>`). Its Show in Finder and Open refuse anything outside the export folder or the data folder, which the shell reads from `settings.json` on disk, never over HTTP. Open opens only images, videos and plain folders. It refuses apps and other packages, SVG files and every other file type.
- Uploaded files are stored under generated ids, never under their original names.
- The UI inserts file names as text, never as HTML.

## HTTP API

Every request needs this launch's secret, in an `X-Tessera-Token` header or the `tessera_<PORT>` cookie (see [Security model](#security-model)). Without it the answer is 403.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/?token=<secret>` | Sets the `tessera_<PORT>` session cookie and redirects to `/`. A wrong secret gets the 403 page |
| GET | `/` | Editor page |
| GET | `/api/capabilities` | `{ app, version, install, canReveal, appleHdrHeic, autoPost, proof }`. `appleHdrHeic`: whether ImageIO HDR HEIC writing is available. `autoPost`: whether Apple's Vision framework is there. `proof`: SHA-256 hex of `tessera-proof:<secret>` |
| GET | `/api/media` | Library list (public metadata) |
| POST | `/api/media` | Multipart `files` → ingest; returns `{ items, errors }` |
| DELETE | `/api/media/<id>` | Remove from library and disk |
| GET | `/m/<id>/preview.jpg` · `thumb.jpg` · `proxy.mp4` | Derived media (immutable cache headers) |
| POST | `/api/export` | `{ format, collage, longEdge, quality, video }` → `{ id }` |
| GET | `/api/export/<id>` | Job status: `running` / `done` / `error`, `progress`, `file`, `path`, `hdr`, `headroom` |
| GET | `/exports/<name>[?dl=1]` | Exported file (download when `dl=1`). Only Tessera's own export names (`collage-YYYYMMDD-HHMMSS[-N].<ext>`), sandboxed |
| GET | `/api/settings` | Export folder, update-check choice, run mode, install type |
| POST | `/api/settings` | Save `{ exportDir?, autoUpdateCheck?, runMode?, setupDone? }` (JSON only) |
| POST | `/api/settings/pick-folder` | Show the native Finder folder picker (macOS) → `{ path, display }`, `path` is `null` when cancelled. The Mac app uses its own picker instead (`window.tesseraNative.pickFolder`) |
| POST | `/api/reveal` | `{ file? }` → show an export in Finder, or open the export folder |
| GET | `/api/update-check[?force=1]` | Latest GitHub release vs. this version (cached 6 h). Only called when the user opted in or clicked "Check now" |

### Auto post

One post is open at a time, held by the server rather than the browser, so a reload picks it up
again. Everything below is a no-op or a 404 when nothing is open.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/auto/libraries` | `{ libraries, open }` — every folder a library is kept for: `{ home, folder, name, bytes, used, missing }`, newest first |
| GET | `/api/auto/state` | `{ available, why, busy, editing, maxSlides, canPickFolder, post }`. `post` is `null` or the open post: its folder, shape, destination, slides (each with the render payload), and what was left out |
| POST | `/api/auto/pick-folder` | Native folder picker, starting at `~/Pictures` → `{ path, display }` |
| POST | `/api/auto/scan` | `{ folder, shape?, tight?, limit?, keepJunk?, keepDuplicates?, noFill?, severalPosts?, oneSlide?, rescan?, out? }` → `{ id }`. Reads the folder, works out the slides, and imports the photos so they can be looked at. Replaces whatever post was open. `shape` is a width/height number, a ratio such as `"4:5"`, `"auto"`, `"mixed"` or `"status"`; anything else is a 400 |
| GET | `/api/auto/job/<id>` | `{ status, progress, message }`, then `post` when done. One job at a time; a second gets 409 |
| GET | `/api/auto/media/<id>/thumb.jpg` · `preview.jpg` · `proxy.mp4` | A photo out of the open post's library, whichever library the editor is pointed at. This is what the review strip is drawn from |
| GET | `/api/auto/slide/<n>` | The slide as an editor document (`{ canvas, style, tiles, tree }`). **Asking for it points the editor at the post's library**, so `/api/media` and `/m/<id>/…` become the post's until `/api/auto/release` |
| PUT | `/api/auto/slide/<n>` | `{ payload, state }` — keep an edit. `payload` is rendered, `state` is what reopening gives back |
| DELETE | `/api/auto/slide/<n>` | Drop the edit; the planned arrangement comes back |
| POST | `/api/auto/release` | Point the editor back at your own library |
| POST | `/api/auto/out` | `{ out? }` — where the slides get written. With no `out`, shows the folder picker |
| POST | `/api/auto/export` | `{ out? }` → `{ id }`. Writes every slide, using the saved edits |
| POST | `/api/auto/reveal` | Show the destination folder in Finder |
| POST | `/api/auto/close` | Close the post. Written slides and the post's library stay |
| POST | `/api/auto/forget` | `{ home }` or `{ folder }` — delete a kept library → `{ freed, libraries }`. Taking `home` outright is what lets a library whose folder has since been moved or deleted still be removed; it must be inside Tessera's own `auto/` folder. The folder and any written slides stay |

A post's library lives at `<data folder>/auto/<folder name>-<8 hex of the full path>/`, separate
from the one you curated by hand. The digest is what keeps two different folders both called
`Trip` from sharing a library and overwriting each other's post. The editor is pointed at it only between `GET /api/auto/slide/<n>` and
`/api/auto/release`; the rest of the time your own library is the live one, which is why the
review strip has its own media route. A page load calls `/api/auto/release` first, since a fresh
browser has no slide open.

The export payload (`collage`), with every value normalized to the canvas:

```json
{
  "canvas": { "aspect": [4, 5], "bg": "#ffffff" },
  "time": 1.25,
  "tiles": [
    { "mediaId": "219cb69529f3", "x": 0.025, "y": 0.02, "w": 0.47, "h": 0.5,
      "radius": 0.025, "rotation": 0, "fit": "cover", "zoom": 1.2,
      "panX": 0.3, "panY": -1, "start": 0, "audio": true }
  ]
}
```

`radius` is a fraction of the canvas short edge. `time` is the playhead position, used to pick video frames for still exports.

Error codes:

| Code | When |
| --- | --- |
| 403 | Wrong `Host`, or a write from another origin. Or no valid secret: an HTML page for browser pages, `{ "error": … }` JSON for everything else (see [Security model](#security-model)) |
| 415 | `POST /api/export`, `/api/settings` or `/api/reveal` body isn't JSON |
| 400 | Unknown export format, or an export folder Tessera can't use (not a full path, an app or package, or not writable) |
| 404 | Unknown media id, file name or job id, or an `/exports/` name that isn't a Tessera export |
| 501 | Folder picker or Show in Finder asked for where they aren't available (not macOS) |

## Project layout

```
Tessera/
├── start.sh              one-command launcher (venv + deps + server)
├── server.py             Flask app, endpoints, per-launch secret, export job threads
├── requirements.txt
├── requirements-dev.txt  test dependencies
├── collage/
│   ├── __init__.py       __version__ (the release tag must match it)
│   ├── media.py          ingest, ffprobe, previews, proxies, frame extraction
│   ├── color.py          ICC transforms, LUT builders, BT.2446A, HLG math
│   ├── gainmap.py        Apple gain map reader, Ultra HDR + Apple HDR writers
│   ├── render.py         placement, masks, still + video compositor
│   ├── layout.py         templates, auto layout, geometry -- the Python twin of layout.js
│   ├── auto/             auto post: a folder in, a carousel out
│   │   ├── analyse.py    Vision: labels, aesthetics, feature prints, faces, focus; the scan cache
│   │   ├── shape.py      what shape an arrangement of photos wants to be, uncropped
│   │   ├── group.py      what belongs on a slide: subject first, then shape
│   │   ├── plan.py       one slide's arrangement, tile rects, and a status's crops
│   │   ├── build.py      blurred fill, import, and writing a slide at full quality
│   │   ├── pipeline.py   scan -> prepare -> render, and the per-post library
│   │   ├── web.py        /api/auto: review, edit a slide, write the post
│   │   └── cli.py        `tessera auto`
│   ├── cli.py            the `tessera` command: first-run setup, run modes, port handling
│   ├── settings.py       export folder, update-check choice, Finder picker
│   ├── updates.py        optional check for a newer GitHub release
│   └── assets/
│       └── DisplayP3.icc  CC0 Display P3 profile (saucecontrol/Compact-ICC-Profiles)
├── static/
│   ├── index.html
│   ├── app.css
│   └── js/
│       ├── app.js        editor UI, state, history, dialogs, transport, Mac app bridge use
│       ├── auto.js       the Auto post review strip and the edit-a-slide round trip
│       └── layout.js     templates, auto layout, geometry (shared math)
├── macapp/               Tessera.app (see macapp/README.md)
│   ├── shell/            Swift AppKit shell (main.swift), Info.plist template, build script
│   ├── launch.py         starts server.py inside the app, stops it when the shell goes away
│   ├── build_app.sh      assembles the app: Python, wheels, app code, shell, icon, licenses
│   ├── sign.sh           ad-hoc signing, inside-out
│   ├── verify.sh         checks a built app (signing, architecture, paths, smoke test)
│   ├── macho.sh          shared helper: list every Mach-O file
│   ├── python.env        pinned python-build-standalone build
│   ├── ffmpeg/           builds and checks the static FFmpeg (versions.env pins sources)
│   ├── dmg/              disk image and its first-launch background
│   ├── cask/             writes Casks/tessera-app.rb for the tap
│   └── licenses/         collects third-party licenses; texts/ holds verbatim license texts
├── packaging/homebrew/
│   ├── generate_formula.py   writes Formula/tessera.rb from requirements.lock
│   ├── tessera.rb.template
│   └── requirements.lock     pinned package versions for the formula and the app
├── tests/                pytest suite (run in CI on macOS and Ubuntu)
├── assets/               logo, demo video, animated preview, poster, photo credits
├── .github/
│   ├── workflows/        ci.yml (tests), macapp.yml (Mac app builds), release.yml, stats.yml
│   ├── scripts/stats.py  daily repo and tap numbers for stats.yml
│   └── ISSUE_TEMPLATE/, pull_request_template.md
├── CHANGELOG.md · CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md · LICENSE
├── workspace/            imported media + cache when run from source (git-ignored)
└── exports/              rendered output when run from source (git-ignored)
```

### How a release is made

Pushing a tag `vX.Y.Z` runs `.github/workflows/release.yml`:

1. Runs the tests and checks that the tag matches `collage/__init__.py`.
2. Creates the GitHub release as a draft with the source tarball and the notes from CHANGELOG.md.
3. Builds both Mac apps (`macapp.yml`, on `macos-15` for Apple Silicon and `macos-15-intel` for Intel) and attaches the two DMGs, plus the GPL/LGPL source code the app needs to ship: FFmpeg, x264, x265, dav1d, and the libheif, libde265 and x265 inside pillow-heif.
4. Publishes the release once every file is attached. Releases are immutable after that (files and tag are locked).
5. Opens **one** pull request in the Homebrew tap with `Formula/tessera.rb` and `Casks/tessera-app.rb`. It waits for both Mac builds, which can take up to about an hour when FFmpeg isn't cached.

In the tap, CI tests the formula on `macos-15` and `macos-15-intel`, builds the Apple Silicon bottle (Homebrew has no Intel bottles for `ffmpeg` and `python@3.14` any more, so the Intel bottle is skipped), and audits and installs the cask on both. The pull request merges itself when CI passes. The formula installs prebuilt PyPI wheels into its own virtualenv (no compiler needed) and depends on `python@3.14` and `ffmpeg`. Details are in [macapp/README.md](macapp/README.md#how-releases-are-produced).

## How it was verified

| Area | Check | Result |
| --- | --- | --- |
| Looping | Source frame *i* shows *i* in binary as 8 black/white stripes, keyframes every 30 frames, tile start at frame 0 and at frame 27; decode all 120 export frames (`tests/test_video.py`) | 27…59, 27…59 and 0…59, 0…59 — no mismatches |
| Display P3 profile | sRGB → P3 and P3 → sRGB through the bundled CC0 profile vs macOS's own `Display P3.icc`, 17,496 colors | Max difference 1 code value (rounding) |
| Gain map formula | ImageIO HDR decode of an Apple-format HEIC at gain 255 and 127 | 4.00× and 1.67×; the sRGB-linearized formula gives 4.00× and 1.64× (Rec.709 would give 1.77×) |
| Ultra HDR JPEG | ImageIO aux data query | Recognized as an ISO gain map, GainMapMax 2 stops |
| Apple HDR HEIC | ImageIO aux data query | Apple HDR gain map, headroom 4.0 |
| HDR stills | Pixel ratios in the exported collage | 4.00× on the highlight, 1.64–1.66× at its edge, 1.00× ±1% elsewhere |
| HLG video | Decoded HLG levels | Letterbox white 0.749 (203 nits); sky within 0.002 of expected |
| HLG math | 203 nits round trip | → 0.7499 → 203.0 nits |
| Bit depth | 16-bit gradient through each filter | see the table in [Video export pipeline](#710-video-export-pipeline) |
| Editor | Playwright + Chrome: start dialog, auto layout, dividers, circle, freeform, undo, all export types | No console errors |
| Security | curl with a foreign `Host`, a foreign / `null` `Origin`, and a `text/plain` export | 403, 403, 415; local use unaffected |
| Per-launch secret | curl with no secret, a wrong one, the header, and `/?token=`; a second `tessera` while one runs | 403 (page for `/`, JSON for the API), 403, 200, 302 + `HttpOnly; SameSite=Strict` cookie; it opens the running editor through the 0600 token file |
| Failure cleanup | Export forced to fail mid-pipeline | No temp folders left in `workspace/cache` |
| Layer reuse | 4K 16-bit layer for 5 s at 30 fps: input looping vs `loop` filter | System time 3.0 s → 0.1 s; HLG test export 4.2 s → 3.3 s |
| Missing duration | MP4, WebM, raw `.h264` | 3.00 s, 3.00 s, 3.60 s (raw H.264 has no frame rate, so ffmpeg assumes 25 fps) |
| Layout parity | `layout.js` under node vs `collage/layout.py`, over every template for 1–10 tiles and a range of aspect ratios (`tests/test_layout_parity.py`) | Identical trees and rectangles |
| Grouper vs planner | Every slide shape the grouper costs, re-measured on the arrangement the planner actually picks (`tests/test_auto_consistency.py`) | Within 0.02 on all 41 cases |
| Auto post, end to end | 48 iPhone photos and clips from one folder, through the editor in Playwright: scan, review, edit a slide, save it back, write the post | 20 slides, all exactly 3:4, 11 collages, no console errors; the edited slide written from the edit |
| Test suite | `pytest` | 367 tests pass locally; CI runs them on macOS and Ubuntu |

**Mac app**

| Area | Check | Result |
| --- | --- | --- |
| Built app | `macapp/verify.sh`, 52 checks: signatures, a single architecture, minos ≤ 13.0, no Homebrew paths, nothing loaded from outside the bundle and the system, a smoke test on a read-only copy with real still and video exports, the token protocol, clean shutdown | All pass |
| Both architectures | CI builds, verifies and mounts the Apple Silicon and Intel apps (`macapp.yml`) on every change that goes into the app | Both build, pass all `verify.sh` checks and the disk image check (Apple Silicon: 170 MB app, 47 MB DMG; Intel: 220 MB app, 56 MB DMG) |
| Gatekeeper | By hand on macOS 27.2.1 (Apple Silicon) with a quarantined DMG | The normal "can't check it" prompt (not "damaged"), **Open Anyway** worked, the app ran from /Applications |

## Known limits

- Homebrew on Intel Macs: Homebrew moved Intel to its lowest support tier in 2026 and no longer ships Intel bottles for FFmpeg and Python, so `brew install adityaseth777/tap/tessera` builds them from source there. Use the Mac app on Intel.
- HEIC gain maps were tested with Apple-format files made by macOS ImageIO, since there were no iPhone photos on the test machine. The maker-note fallback (for older iPhone files) has only been tested with synthetic data.
- Auto post needs macOS, because the grouping uses Apple's Vision framework. There is no fallback on other systems; the button is hidden and `tessera auto` says so.
- Auto post opens one post at a time, and the post lives in the server, not the browser. Two Tessera windows on the same library share it.
- While a slide of a post is open in the editor, the library panel shows the post's photos rather than your own. That is what lets you swap a photo in from the folder; your own library comes back when you save or discard.
- A carousel is capped at 20 slides, Instagram's limit. A folder with more than will fit gets the 20 best; `--several-posts` splits it instead.
- BT.2446 Method A puts HDR reference white at about 67% SDR signal, slightly darker than Apple's own SDR rendering of the same clip. That is how the standard behaves.
- Editor previews of videos are SDR proxies. HDR shows only in exports (and in HDR photo previews on HDR screens).
- Writing HDR HEIC needs macOS (ImageIO). Ultra HDR JPEG and every other format work without it.
- macOS is the only platform tested by hand. The test suite also passes on Ubuntu in CI.
- The Mac app isn't notarized, so the first launch of each version needs **Open Anyway** (see [Install](#option-1-the-mac-app)).
- The Mac app was tested by hand on macOS 27.2.1 on Apple Silicon. macOS 13 and the Intel build are covered by CI builds and checks, not by hand.
- HDR photo previews in the Mac app window depend on what WebKit shows. Exports keep HDR either way.
- Intel support lasts as long as macOS and Homebrew support Intel Macs.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers setup, tests and the few things that must stay in sync. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md), and report security problems privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 [Aditya Seth](https://adityaseth.in) · [@AdityaSeth777](https://github.com/AdityaSeth777) · [Tessera on GitHub](https://github.com/AdityaSeth777/Tessera)

The Mac app also contains open source software under its own licenses, including FFmpeg (GPL version 2 or later, built with x264, x265 and dav1d), and libheif and libde265 (LGPL-3.0) and x265 (GPL-2.0) inside pillow-heif. Their license texts are in the app under Help > **Third-party Licenses**, copied word for word from the originals. The GPL-3.0 text is there because LGPL-3.0 builds on it. Placeholders such as `<name of author>` at the end of the GPL texts are part of the original license (a template for projects that use the GPL), not missing Tessera details. Tessera's own notice (MIT, © Aditya Seth) is at the top of the licenses index. The source code for these parts is attached to every release.

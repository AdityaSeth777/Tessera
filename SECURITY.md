# Security policy

Tessera runs a small web server on your Mac, whether you start it with the Mac app, the `tessera` command or `./start.sh`. Any website open in your browser, and any other program on your Mac, can try to talk to it. So security bugs here matter even though nothing is hosted online.

## Reporting a vulnerability

**Please don't open a public issue.** Report it privately instead:

1. Go to the repository's **Security** tab.
2. Click **Report a vulnerability**.
3. Describe the problem, how to reproduce it, and what an attacker could do with it.

The maintainer aims to reply within 7 days. Once a fix is released, you'll be credited in the changelog unless you'd rather stay anonymous.

## What counts

In scope:

- A website reading your library, previews or exports (for example through DNS rebinding)
- A website triggering uploads, exports or deletes (cross-site requests)
- Using the server without this launch's secret: guessing it, getting it from a log, the address bar, another port's cookie or the token file, or tricking `tessera` or the Mac app into trusting a different server
- Path traversal, or reading files outside Tessera's data folder and export folder
- `/exports/` serving anything other than Tessera's own `collage-…` exports, or serving them in a way a browser would run
- The Mac app's native bridge (`window.tesseraNative`): reaching it from any page other than the app's own editor, or using it to reveal or open files outside the export folder and the data folder, or to open apps, scripts or other launchable files
- Crafted image or video files that make Tessera run code or write outside its folders
- Script injection through file names or metadata shown in the editor
- How the Mac app ships its bundled Python, FFmpeg and Python packages: anything that lets someone swap or load code in their place, or a bundled version with a known vulnerability that Tessera can actually reach

Out of scope:

- Attacks that need someone who already has access to your user account
- Bugs in FFmpeg, libheif, Pillow or other dependencies themselves. Report those upstream, but do tell us if Tessera uses them in an unsafe way, or if the Mac app bundles a version that needs updating.
- The Mac app not being notarized by Apple. That's a known limit: it's ad-hoc signed, and macOS asks you to confirm the first launch of each version.

## How Tessera protects you today

- **Local only.** The server listens on `127.0.0.1` only. It rejects requests with a foreign `Host` header (which stops DNS rebinding) and rejects writes from other origins.
- **A new secret every launch.** Each time the server starts, it gets a fresh random secret, and every request must carry it. Without it, the editor, the API, previews and exports all refuse to answer. So other programs, other accounts on the Mac and web pages can't use Tessera, even on the right port. `tessera`, the Mac app and `./start.sh` open the editor with the secret for you. While the server runs, the secret is also kept in `server-<port>.token` in the data folder, readable only by your account, so `tessera` can reopen a server that's already running. The file is removed when the server stops.
- **Launchers check who answered.** `tessera` and the Mac app only trust a server that proves it knows their secret, so another program that grabbed the port can't pose as Tessera.
- **Exports stay inert.** `/exports/` serves only Tessera's own `collage-…` files, never other files in the export folder, and marks them so a browser won't run anything in them.
- **Private data folder.** A new data folder is created so only your account can open it. Settings and the library index are written atomically and locked across processes, and the color lookup tables are written atomically, so the app and `tessera` can share them safely.
- **A narrow native bridge in the Mac app.** Only the app's own editor page gets `window.tesseraNative`. It can reveal or open files only inside the export folder and the data folder, and the app reads the export folder from the settings file on disk, not from the page. It opens images, videos and plain folders only, never apps or scripts.
- **A self-contained Mac app.** The app carries its own Python, Python packages and FFmpeg. At build time the Python download and the FFmpeg sources are checked against pinned checksums, and the Python packages are pinned to exact versions with their checksums recorded in the app. The app doesn't use anything from Homebrew or other Python installs on your Mac. Nothing inside the app changes while it runs, so its signature stays valid.
- **No telemetry.** Media never leaves your Mac. The only network request is the optional update check, which asks GitHub for the latest version number.

The [Security model](README.md#security-model) section of the README explains each check, and [macapp/README.md](macapp/README.md) covers the Mac app.

## Supported versions

Security fixes go into `main` and ship in the next release. Only the latest release is supported, so update to it: `brew upgrade tessera`, `brew upgrade --cask tessera-app` or a new download from the Releases page, or `git pull` when running from source.

"""The `tessera` command: first-run setup, then opens the editor (on demand or via a background service)."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__

DEFAULT_PORT = 5173
HOMEBREW_HOME = Path.home() / "Library" / "Application Support" / "Tessera"


def _say(msg=""):
    print(msg, flush=True)


def _probe(port: int) -> str:
    """'tessera' if Tessera answers on the port, 'other' if something else holds it, 'free' otherwise."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/capabilities")
        with urllib.request.urlopen(req, timeout=1.5) as r:
            return "tessera" if json.load(r).get("app") == "Tessera" else "other"
    except Exception:
        pass
    with socket.socket() as s:
        return "other" if s.connect_ex(("127.0.0.1", port)) == 0 else "free"


def _free_port(start: int) -> int | None:
    for port in range(start + 1, start + 40):
        if _probe(port) == "free":
            return port
    return None


def _brew() -> str | None:
    return shutil.which("brew")


def _service(action: str) -> bool:
    brew = _brew()
    if not brew:
        _say("  Homebrew isn't available, so Tessera can't run in the background.")
        return False
    return subprocess.run([brew, "services", action, "tessera"]).returncode == 0


def _ask(prompt: str, valid: dict[str, str], retry: str, default: str | None = None) -> str:
    while True:
        answer = input(prompt).strip().lower()
        if not answer and default is not None:
            return default
        if answer in valid:
            return valid[answer]
        _say(f"       {retry}")


def wizard(settings) -> dict:
    """Interactive setup in the terminal. Returns the saved settings."""
    current = settings.load()
    homebrew = settings.INSTALL == "homebrew"
    total = 3 if homebrew else 2
    _say(f"\n  Welcome to Tessera {__version__}. {total} quick questions; "
         "you can change them later in Settings or with `tessera setup`.\n")

    # 1. Export folder
    suggested = current["exportDir"] if current.get("setupDone") else str(settings.SUGGESTED_EXPORT_DIR)
    picker = settings.can_pick_folder()
    _say(f"  1/{total}  Where should exported collages be saved?")
    _say(f"       Press Enter for {settings.display_path(suggested)}"
         + (", type f to choose in Finder," if picker else ",") + " or type a folder path.")
    while True:
        answer = input("       > ").strip()
        if not answer:
            path = suggested
        elif picker and answer.lower() == "f":
            path = settings.pick_folder(suggested)
            if not path:
                _say("       No folder chosen. Try again.")
                continue
            _say(f"       Chosen: {settings.display_path(path)}")
        else:
            path = answer
        try:
            settings._valid_dir(path)
            break
        except ValueError as e:
            _say(f"       {e}. Try again.")

    # 2. Update checks (explicit answer, no silent default)
    _say(f"\n  2/{total}  Check for new versions each time Tessera starts?")
    _say("       It only asks GitHub for the latest version number. Your photos never leave this Mac.")
    auto = _ask("       [y/n] > ", {"y": "yes", "yes": "yes", "n": "no", "no": "no"}, "Please type y or n.") == "yes"

    changes = {"exportDir": path, "autoUpdateCheck": auto, "setupDone": True}
    if homebrew:
        _say(f"\n  3/{total}  How do you want to run Tessera?")
        _say("       1) Only when I type `tessera`. It opens the editor; Ctrl+C stops it.  (default)")
        _say("       2) Always in the background, starting at login. Open it any time at http://127.0.0.1:5173")
        changes["runMode"] = _ask("       [1/2] > ", {"1": "on-demand", "2": "background"},
                                  "Please type 1 or 2, or press Enter for 1.", default="on-demand")

    saved = settings.save(changes)
    _say(f"\n  Saved. Exports go to {settings.display_path(saved['exportDir'])}.\n")
    return saved


def _open(url: str, no_browser: bool):
    if not no_browser:
        webbrowser.open(url)


def _start_background(port: int, no_browser: bool) -> int:
    url = f"http://127.0.0.1:{port}"
    if not _service("start"):
        return 1
    for _ in range(60):
        if _probe(port) == "tessera":
            _say(f"  Tessera is running in the background at {url}")
            _say("  Stop it with `brew services stop tessera`, or switch modes with `tessera setup`.")
            _open(url, no_browser)
            return 0
        time.sleep(0.5)
    _say("  The background service didn't start. See `brew services info tessera` for details.")
    return 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tessera", description="Make photo collages that keep your iPhone's color and HDR.")
    p.add_argument("command", nargs="?", choices=["setup"], help="setup: answer the first-run questions again")
    p.add_argument("--version", action="version", version=f"Tessera {__version__}")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", DEFAULT_PORT)), help=argparse.SUPPRESS)
    p.add_argument("--no-browser", action="store_true", help="don't open the editor in a browser")
    p.add_argument("--service", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    install = os.environ.setdefault("TESSERA_INSTALL", "source")
    if install != "source":
        os.environ.setdefault("TESSERA_HOME", str(HOMEBREW_HOME))
    from . import settings  # reads TESSERA_HOME, so import only after it's set

    # stdin is None when it's closed (launchd, Homebrew's test harness), so check it exists first.
    interactive = bool(sys.stdin and sys.stdin.isatty()) and not args.service
    try:
        if args.command == "setup":
            if not interactive:
                _say("  `tessera setup` needs a terminal.")
                return 1
            before = settings.load().get("runMode")
            saved = wizard(settings)
            if install == "homebrew" and saved["runMode"] != before:
                if saved["runMode"] == "background":
                    return _start_background(args.port, args.no_browser)
                if _probe(args.port) == "tessera":
                    _service("stop")
                    _say("  Background service stopped.")
            _say("  Run `tessera` to open the editor.")
            return 0

        s = settings.load()
        if not s.get("setupDone") and interactive:
            s = wizard(settings)
    except (KeyboardInterrupt, EOFError):
        _say("\n  Setup cancelled. Nothing was changed.")
        return 130

    port = args.port
    url = f"http://127.0.0.1:{port}"
    state = _probe(port)
    if state == "tessera":
        if not args.service:
            _say(f"  Tessera is already running at {url}." + ("" if args.no_browser else " Opening it."))
            _open(url, args.no_browser)
        return 0
    if install == "homebrew" and s.get("runMode") == "background" and not args.service:
        return _start_background(port, args.no_browser)
    if state == "other":
        if args.service:
            _say(f"  Port {port} is in use by another program; the background service can't start.")
            return 0
        new = _free_port(port)
        if new is None:
            _say(f"  Port {port} and the next 40 ports are in use. Close something and try again.")
            return 1
        _say(f"  Port {port} is used by another program, so Tessera will use port {new}.")
        _say("  Your library is safe, but the collage you were editing is saved per port and won't appear here.")
        port = new

    os.environ["PORT"] = str(port)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import server  # reads PORT at import time
    try:
        server.serve(open_browser=not (args.no_browser or args.service), background=args.service)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

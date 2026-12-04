"""The `tessera` command: first-run setup, then opens the editor (on demand or via a background service)."""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__

DEFAULT_PORT = 5173
HOMEBREW_HOME = Path.home() / "Library" / "Application Support" / "Tessera"
# What a Tessera server answers without its per-launch token (server.AUTH_ERROR).
AUTH_ERROR = "Open Tessera with the tessera command or the Tessera app."


def _say(msg=""):
    print(msg, flush=True)


def _capabilities(port: int, token: str | None = None) -> tuple[int, object] | None:
    """(HTTP status, JSON body or None) from GET /api/capabilities, or None if nothing answers HTTP."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/capabilities",
                                 headers={"X-Tessera-Token": token} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=1.5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, None
    except Exception:
        return None


def _probe(port: int, token: str | None = None) -> str:
    """'tessera' if Tessera answers on the port, 'other' if something else holds it, 'free' otherwise."""
    res = _capabilities(port, token)
    if res:
        body = res[1] if isinstance(res[1], dict) else {}
        # A Tessera we have no token for still says who it is in its 403.
        return "tessera" if body.get("app") == "Tessera" or body.get("error") == AUTH_ERROR else "other"
    with socket.socket() as s:
        return "other" if s.connect_ex(("127.0.0.1", port)) == 0 else "free"


def _proof(token: str) -> str:
    return hashlib.sha256(f"tessera-proof:{token}".encode()).hexdigest()


def _token_file(port: int) -> Path:
    from . import media  # after TESSERA_HOME is set
    return media.WORKSPACE / f"server-{port}.token"


def _running_token(port: int) -> str | None:
    """The token of the Tessera running on the port, from the file it keeps while it runs (readable only by this
    user), if that server proves it knows it."""
    try:
        token = _token_file(port).read_text().strip()
    except OSError:
        return None
    res = _capabilities(port, token) if token else None
    if res and res[0] == 200 and isinstance(res[1], dict) and res[1].get("proof") == _proof(token):
        return token
    return None


def _editor_url(port: int, token: str) -> str:
    return f"http://127.0.0.1:{port}/?token={token}"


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
        _say("       2) Always in the background, starting at login. Open the editor any time with `tessera`.")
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
        token = _running_token(port)  # the service writes it when it starts
        if token:
            _say(f"  Tessera is running in the background at {url}")
            _say("  Stop it with `brew services stop tessera`, or switch modes with `tessera setup`.")
            _open(_editor_url(port, token), no_browser)
            return 0
        time.sleep(0.5)
    _say("  The background service didn't start. See `brew services info tessera` for details.")
    return 1


def _restart_hint(background: bool) -> str:
    if background:
        return "  Restart it with `brew services restart tessera`, then run `tessera` again."
    return "  Stop it (Ctrl+C in the window where it's running), then run `tessera` again."


def main(argv=None) -> int:
    # `auto` takes a folder and flags of its own, so it is split off before the editor's parser
    # rather than folded into it.
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "auto":
        from .auto.cli import main as auto_main
        return auto_main(argv[1:])

    p = argparse.ArgumentParser(prog="tessera", description="Make photo collages that keep your iPhone's color and HDR.")
    p.add_argument("command", nargs="?", choices=["setup"],
                   help="setup: answer the first-run questions again. "
                        "auto <folder>: sort a folder into a carousel (see `tessera auto --help`)")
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
        if args.service:
            return 0
        if args.no_browser:
            _say(f"  Tessera is already running at {url}.")
            return 0
        token = _running_token(port)
        if token is None:
            # Started by an older Tessera, or its token file was deleted: there's no way to open it.
            _say(f"  Tessera is already running at {url}, but its private link is missing, so it can't be opened.")
            _say(_restart_hint(install == "homebrew" and s.get("runMode") == "background"))
            return 1
        _say(f"  Tessera is already running at {url}. Opening it.")
        _open(_editor_url(port, token), args.no_browser)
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
    # This launch's secret. The server keeps it in a file only this user can read, which is how a later `tessera`
    # opens it, and opens the browser at /?token=..., which swaps it for a cookie.
    os.environ["TESSERA_TOKEN"] = secrets.token_urlsafe(32)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import server  # reads PORT and TESSERA_TOKEN at import time
    try:
        server.serve(open_browser=not (args.no_browser or args.service), background=args.service)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

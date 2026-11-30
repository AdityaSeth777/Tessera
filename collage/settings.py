"""Choices that persist between launches: where exports go, update checks and (Homebrew) run mode."""

import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from . import media, render

INSTALL = os.environ.get("TESSERA_INSTALL", "source")  # source | homebrew | app
SUGGESTED_EXPORT_DIR = Path.home() / "Pictures" / "Tessera"
RUN_MODES = ("on-demand", "background")
# Folders macOS shows as a single item (`open` launches an app bundle instead of showing its contents).
PACKAGE_SUFFIXES = {".app", ".bundle", ".framework", ".plugin", ".kext", ".pkg", ".mpkg", ".appex", ".xpc"}

_lock = threading.Lock()

try:
    import fcntl
except ImportError:  # not macOS/Linux
    fcntl = None


def _file() -> Path:
    return media.WORKSPACE / "settings.json"


def defaults() -> dict:
    if INSTALL == "source":
        # Running from a git checkout behaves exactly as before until the user changes something.
        return {"exportDir": str(media.ROOT / "exports"), "autoUpdateCheck": False, "setupDone": True, "runMode": None}
    return {"exportDir": str(SUGGESTED_EXPORT_DIR), "autoUpdateCheck": False, "setupDone": False, "runMode": "on-demand"}


def load() -> dict:
    s = defaults()
    try:
        s.update(json.loads(_file().read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return s


@contextmanager
def _settings_lock():
    """Serialise read-modify-write of settings.json across threads and processes (the Homebrew CLI and the
    Mac app can share one settings file and run at the same time)."""
    with _lock:
        media.WORKSPACE.mkdir(parents=True, exist_ok=True)
        if fcntl is None:
            yield
            return
        with open(media.WORKSPACE / "settings.lock", "a") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def _write_json(path: Path, data: dict):
    """Replace `path` atomically, through a temp file of its own (a shared temp name races across processes)."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.stem + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(data, indent=1))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save(changes: dict) -> dict:
    with _settings_lock():
        s = _update(load(), changes)
        _write_json(_file(), s)
    apply(s)
    return s


def _update(s: dict, changes: dict) -> dict:
    if "exportDir" in changes:
        s["exportDir"] = str(_valid_dir(changes["exportDir"]))
    if "autoUpdateCheck" in changes:
        s["autoUpdateCheck"] = bool(changes["autoUpdateCheck"])
    if "runMode" in changes:
        if changes["runMode"] not in RUN_MODES:
            raise ValueError("Unknown run mode")
        s["runMode"] = changes["runMode"]
    if changes.get("setupDone"):
        s["setupDone"] = True
    return s


def apply(s: dict | None = None):
    """Point exports at the saved folder. The server calls this before each use of the folder, because another
    Tessera sharing this settings file (the CLI or the Mac app) may have changed it."""
    render.EXPORT_DIR = Path((s or load())["exportDir"])


def is_package(p) -> bool:
    return any(Path(part).suffix.lower() in PACKAGE_SUFFIXES for part in Path(p).parts)


def _valid_dir(value) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Choose a folder for exports")
    p = Path(value.strip()).expanduser()
    if not p.is_absolute():
        raise ValueError("Use a full folder path, such as ~/Pictures/Tessera")
    if is_package(p):
        raise ValueError("Choose a regular folder, not an app or package")
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"Can't use that folder: {e.strerror}") from e
    if not os.access(p, os.W_OK):
        raise ValueError("Tessera can't write to that folder")
    return p


def display_path(p) -> str:
    s, home = str(p), str(Path.home())
    return "~" + s[len(home):] if s == home or s.startswith(home + os.sep) else s


def can_pick_folder() -> bool:
    return sys.platform == "darwin"


def pick_folder(initial: str | None = None) -> str | None:
    """Shows the native Finder folder picker. Returns the chosen path, or None if cancelled."""
    start = Path(initial or SUGGESTED_EXPORT_DIR).expanduser()
    while not start.exists() and start != start.parent:
        start = start.parent
    script = [
        "on run argv",
        "activate",
        'POSIX path of (choose folder with prompt "Choose where Tessera saves exported collages:" '
        "default location (POSIX file (item 1 of argv)))",
        "end run",
    ]
    args = ["osascript"] + [a for line in script for a in ("-e", line)] + [str(start)]
    res = subprocess.run(args, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    return res.stdout.strip().rstrip("/") or None


def reveal(path: Path):
    subprocess.run(["open", "-R", str(path)], check=False)

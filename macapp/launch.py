"""Starts the Tessera server inside the Mac app.

The Swift shell runs:  Resources/python/bin/python3.14 -I -B Resources/app/launch.py
with stdin as a pipe it holds open, and this launch's secret in TESSERA_TOKEN (server.py reads it from the
environment; nothing here needs to touch it). When the shell goes away (quit, crash, force quit) the pipe
reaches EOF, and this process stops itself and everything it started (ffmpeg exports too).

Layout in the bundle:   Contents/Resources/app/launch.py   (this file, next to server.py)
                        Contents/Resources/site-packages/  (wheels installed with pip --target)
Dev layout (repo):      macapp/launch.py, server.py one folder up; packages come from the running
                        interpreter's own site-packages, or from TESSERA_DEV_SITE_PACKAGES if set.
"""

import os
import signal
import site
import stat
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))


def _setup_paths():
    # -I ignores PYTHONPATH and doesn't add the script's folder, so add both folders explicitly.
    app_dir = HERE if os.path.isfile(os.path.join(HERE, "server.py")) else os.path.dirname(HERE)
    sys.path.insert(0, app_dir)
    bundled = os.path.join(os.path.dirname(HERE), "site-packages")
    for d in (bundled, os.environ.get("TESSERA_DEV_SITE_PACKAGES")):
        if d and os.path.isdir(d):
            site.addsitedir(d)  # also processes any .pth files there
    return app_dir


def _stdin_is_pipe() -> bool:
    try:
        mode = os.fstat(0).st_mode
    except OSError:
        return False
    return stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)


_stopping = threading.Lock()


def _shutdown(*_):
    """Stop the whole process group (server + ffmpeg children), then exit at once."""
    # killpg below also signals this process; the lock makes that re-entry a no-op. (signal.signal
    # can't be used here: the stdin watchdog calls this from a non-main thread.)
    if not _stopping.acquire(blocking=False):
        return
    server = sys.modules.get("server")
    if server is not None:  # os._exit skips atexit, so remove this launch's token file here
        try:
            server.remove_token_file()
        except Exception:
            pass
    if os.getpgrp() == os.getpid():  # never signal a group we don't lead (e.g. a terminal's)
        try:
            os.killpg(0, signal.SIGTERM)
        except OSError:
            pass
    os._exit(0)


def _watch_stdin():
    try:
        while os.read(0, 4096):
            pass
    except OSError:
        pass
    _shutdown()


def main():
    os.environ.setdefault("TESSERA_INSTALL", "app")
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    watch = _stdin_is_pipe()
    if watch:
        # Own process group (first, before anything can start a child), so the shutdown can stop
        # ffmpeg children without touching the parent. Skipped when run from a terminal, where a
        # background group would be stopped by the tty and Ctrl+C should keep working.
        os.setpgrp()
    _setup_paths()
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGHUP, _shutdown)
    if watch:
        threading.Thread(target=_watch_stdin, name="tessera-stdin-watchdog", daemon=True).start()

    import server
    server.serve(open_browser=False)


if __name__ == "__main__":
    main()

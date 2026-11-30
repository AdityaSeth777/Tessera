"""macapp/launch.py: the Mac app's server launcher stops itself and its children when the shell goes away."""

import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from collage import updates

ROOT = Path(__file__).resolve().parent.parent
LAUNCH = ROOT / "macapp" / "launch.py"

posix_only = pytest.mark.skipif(os.name != "posix" or not hasattr(os, "killpg"), reason="needs POSIX process groups")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def _group_gone(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


TOKEN = "test-launch-token-0123456789abcdef"


def _caps(port: int, token: str | None = TOKEN):
    """GET /api/capabilities with the shell's token header; None if the server doesn't answer 200 yet."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/capabilities",
                                 headers={"X-Tessera-Token": token} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=1) as r:
            return json.load(r)
    except OSError:
        return None


def _wait(pred, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


@pytest.fixture
def launched(tmp_path):
    """Start launch.py like the Swift shell does, plus a long-running child in its process group.

    The child comes from a .pth file in TESSERA_DEV_SITE_PACKAGES (site.addsitedir runs its import line),
    which stands in for an ffmpeg export that is still running when the app quits.
    """
    port = _free_port()
    pid_file = tmp_path / "child.pid"
    dev_site = tmp_path / "dev-site"
    dev_site.mkdir()
    (dev_site / "spawn_child.pth").write_text(
        "import os, subprocess, sys; "
        "_p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); "
        "open(os.environ['TESSERA_TEST_CHILD_PID'], 'w').write(str(_p.pid))\n")
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path / "home"),
        "TESSERA_INSTALL": "app",
        "TESSERA_HOME": str(tmp_path / "data"),
        "TESSERA_DEV_SITE_PACKAGES": str(dev_site),
        "TESSERA_TEST_CHILD_PID": str(pid_file),
        "TESSERA_TOKEN": TOKEN,
        "PORT": str(port),
        "NO_BROWSER": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    log = open(tmp_path / "server.log", "wb")
    proc = subprocess.Popen([sys.executable, "-I", "-B", str(LAUNCH)], stdin=subprocess.PIPE,
                            stdout=log, stderr=subprocess.STDOUT, env=env, cwd=str(tmp_path))

    try:
        ok = _wait(lambda: proc.poll() is not None or (_caps(port) or {}).get("install") == "app", 20)
        log.flush()
        if not ok or proc.poll() is not None:
            pytest.fail("launch.py didn't start:\n" + (tmp_path / "server.log").read_text(errors="replace"))
        assert _wait(lambda: pid_file.exists() and pid_file.read_text().strip(), 5)
        child = int(pid_file.read_text())
        yield proc, child, tmp_path, port
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            proc.wait(5)
        log.close()


@posix_only
def test_runs_in_app_mode_in_its_own_process_group(launched):
    proc, child, tmp_path, _ = launched
    assert os.getpgid(proc.pid) == proc.pid
    assert os.getpgid(child) == proc.pid
    assert os.getpgrp() != proc.pid  # the parent (the shell) is never in the group it kills
    assert (tmp_path / "data" / "media").is_dir()  # TESSERA_HOME was used for the library


@posix_only
def test_stdin_eof_stops_server_and_children(launched):
    proc, child, _, _ = launched
    proc.stdin.close()  # what happens when the shell quits or crashes
    assert proc.wait(5) == 0
    assert _wait(lambda: _gone(child), 5), "child process outlived the server"
    assert _wait(lambda: _group_gone(proc.pid), 5)


@posix_only
def test_sigterm_stops_server_and_children(launched):
    proc, child, _, _ = launched
    os.kill(proc.pid, signal.SIGTERM)
    assert proc.wait(5) == 0
    assert _wait(lambda: _gone(child), 5), "child process outlived the server"
    assert _wait(lambda: _group_gone(proc.pid), 5)


@posix_only
def test_terminal_run_keeps_parent_group(tmp_path):
    """Run from a terminal (stdin not a pipe): no new process group, so Ctrl+C and job control still work."""
    port = _free_port()
    env = {**os.environ, "HOME": str(tmp_path / "home"), "TESSERA_HOME": str(tmp_path / "data"),
           "PORT": str(port), "TESSERA_INSTALL": "app", "TESSERA_TOKEN": TOKEN}
    proc = subprocess.Popen([sys.executable, "-I", "-B", str(LAUNCH)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    try:
        def up():
            return (_caps(port) or {}).get("install") == "app"
        assert _wait(lambda: proc.poll() is not None or up(), 20) and proc.poll() is None
        assert os.getpgid(proc.pid) == os.getpgrp()
    finally:
        proc.terminate()
        proc.wait(5)


@posix_only
def test_shell_token_is_used_and_proven(launched):
    """The shell's TESSERA_TOKEN is the server's secret: the proof matches, and requests without it are refused."""
    proc, _, tmp_path, port = launched
    caps = _caps(port)
    assert caps["proof"] == hashlib.sha256(f"tessera-proof:{TOKEN}".encode()).hexdigest()
    assert _caps(port, token=None) is None and _caps(port, token="wrong") is None
    token_file = tmp_path / "data" / f"server-{port}.token"
    assert token_file.read_text() == TOKEN and (token_file.stat().st_mode & 0o777) == 0o600


@posix_only
def test_token_file_removed_when_shell_quits(launched):
    proc, _, tmp_path, port = launched
    token_file = tmp_path / "data" / f"server-{port}.token"
    assert token_file.exists()
    proc.stdin.close()
    assert proc.wait(5) == 0
    assert not token_file.exists()


@posix_only
def test_app_log_has_no_stop_line(launched):
    proc, _, tmp_path, _ = launched
    proc.stdin.close()
    proc.wait(5)
    log = (tmp_path / "server.log").read_text()
    assert "is running at" in log
    assert "Ctrl+C" not in log and "brew services" not in log and "token" not in log.lower()


def test_upgrade_hints():
    assert updates.upgrade_hint("app") == (
        "Download the new version from the Releases page, or run: brew upgrade --cask tessera-app")
    assert updates.upgrade_hint("homebrew") == "brew upgrade tessera"
    assert updates.upgrade_hint("source") == "git pull"

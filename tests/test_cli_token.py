"""`tessera` opens the editor with this launch's token, and finds the token of a Tessera that's already running."""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import server
from collage import cli

ROOT = Path(__file__).resolve().parent.parent
PORT = 5999  # never contacted: the HTTP side is mocked in the in-process tests


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(cli.webbrowser, "open", urls.append)
    monkeypatch.setattr(sys, "stdin", None)  # not interactive: no setup questions
    return urls


def _fake_server(monkeypatch, token):
    """A Tessera on PORT that knows `token` (or none: an older Tessera with no token file)."""
    def caps(port, tok=None):
        assert port == PORT
        if token and tok == token:
            return 200, {"app": "Tessera", "proof": cli._proof(token)}
        return 403, {"error": cli.AUTH_ERROR}
    monkeypatch.setattr(cli, "_capabilities", caps)


def test_auth_error_matches_server():
    assert cli.AUTH_ERROR == server.AUTH_ERROR
    assert cli._proof("abc") == server.proof("abc")


def test_reuses_token_file_of_running_server(monkeypatch, opened, isolated_workspace, capsys):
    isolated_workspace.mkdir(parents=True)
    (isolated_workspace / f"server-{PORT}.token").write_text("the-running-token")
    _fake_server(monkeypatch, "the-running-token")
    assert cli.main(["--port", str(PORT)]) == 0
    assert opened == [f"http://127.0.0.1:{PORT}/?token=the-running-token"]
    assert "already running" in capsys.readouterr().out


@pytest.mark.parametrize("file_token", [None, "stale-token"])
def test_missing_or_stale_token_file_says_restart(monkeypatch, opened, isolated_workspace, capsys, file_token):
    if file_token:
        isolated_workspace.mkdir(parents=True)
        (isolated_workspace / f"server-{PORT}.token").write_text(file_token)
    _fake_server(monkeypatch, "the-real-token")
    assert cli.main(["--port", str(PORT)]) == 1
    out = capsys.readouterr().out
    assert opened == [] and "Ctrl+C" in out and "run `tessera` again" in out


def test_impostor_without_proof_is_not_trusted(monkeypatch, opened, isolated_workspace):
    isolated_workspace.mkdir(parents=True)
    (isolated_workspace / f"server-{PORT}.token").write_text("tok")
    monkeypatch.setattr(cli, "_capabilities", lambda port, tok=None: (200, {"app": "Tessera", "proof": "nope"}))
    assert cli._running_token(PORT) is None


def test_probe_recognises_tessera_without_token(monkeypatch):
    monkeypatch.setattr(cli, "_capabilities", lambda port, tok=None: (403, {"error": cli.AUTH_ERROR}))
    assert cli._probe(PORT) == "tessera"
    monkeypatch.setattr(cli, "_capabilities", lambda port, tok=None: (403, {"error": "something else"}))
    assert cli._probe(PORT) == "other"


def test_starting_passes_a_fresh_token(monkeypatch, opened):
    seen = []
    monkeypatch.setenv("TESSERA_TOKEN", "placeholder")  # restored after the test
    monkeypatch.setattr(cli, "_probe", lambda port, token=None: "free")
    monkeypatch.setattr(server, "serve", lambda **kw: seen.append((os.environ["TESSERA_TOKEN"], kw)))
    assert cli.main(["--port", str(PORT)]) == 0
    assert cli.main(["--port", str(PORT)]) == 0
    (t1, kw), (t2, _) = seen
    assert len(t1) >= 40 and t1 != t2 and t1 != "placeholder"
    assert kw == {"open_browser": True, "background": False}


# ---------------------------------------------------------------- end to end, as Homebrew runs it

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=2) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        return None, b""  # not listening yet


@pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell script as BROWSER")
def test_homebrew_cli_end_to_end(tmp_path):
    port = _free_port()
    log = tmp_path / "opened.txt"
    browser = tmp_path / "record-url"
    browser.write_text(f'#!/bin/sh\necho "$1" >> "{log}"\n')
    browser.chmod(0o755)
    data = tmp_path / "data"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path / "home"),
           "TESSERA_INSTALL": "homebrew", "TESSERA_HOME": str(data), "BROWSER": str(browser),
           "PYTHONDONTWRITEBYTECODE": "1"}
    run = [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); from collage import cli; "
                                 "sys.exit(cli.main())", "--port", str(port)]
    proc = subprocess.Popen(run, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    token_file = data / f"server-{port}.token"
    try:
        for _ in range(200):
            if log.exists() and log.read_text().strip():
                break
            assert proc.poll() is None
            time.sleep(0.05)
        token = token_file.read_text()
        assert token_file.stat().st_mode & 0o777 == 0o600
        assert log.read_text().split() == [f"http://127.0.0.1:{port}/?token={token}"]
        assert _get(f"http://127.0.0.1:{port}/api/media")[0] == 403
        assert _get(f"http://127.0.0.1:{port}/api/media", {"X-Tessera-Token": token})[0] == 200

        # A second `tessera` finds it through the token file and opens the same link.
        again = subprocess.run(run, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=20)
        assert again.returncode == 0, again.stdout + again.stderr
        assert "already running" in again.stdout and token not in again.stdout
        for _ in range(100):
            if len(log.read_text().split()) == 2:
                break
            time.sleep(0.05)
        assert log.read_text().split() == [f"http://127.0.0.1:{port}/?token={token}"] * 2
    finally:
        proc.terminate()
        out = proc.communicate(timeout=10)[0].decode()
    assert not token_file.exists()
    assert token not in out and "Run `tessera` again if you close the tab." in out

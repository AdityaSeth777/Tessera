"""The per-launch secret: every request needs this launch's token (header or cookie), and /?token= bootstraps the cookie."""

import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

import server
from collage import render, settings

ROOT = Path(__file__).resolve().parent.parent
LOCAL = f"http://127.0.0.1:{server.PORT}"
AUTH_JSON = {"error": "Open Tessera with the tessera command or the Tessera app."}
posix_only = pytest.mark.skipif(os.name != "posix", reason="needs POSIX permissions and signals")


def _with_cookie(c, token=None, port=server.PORT):
    """Give the test client's cookie jar a tessera_<port> cookie, as the browser holds after /?token=."""
    c.set_cookie(f"tessera_{port}", token or server.TOKEN, domain="127.0.0.1")
    return c


# ---------------------------------------------------------------- no token

@pytest.mark.parametrize("path", ["/", "/static/js/app.js", "/api/media"])
def test_no_token_html_navigation_gets_friendly_page(anon, monkeypatch, path):
    monkeypatch.setattr(settings, "INSTALL", "homebrew")
    r = anon.get(path, base_url=LOCAL, headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    page = r.get_data(as_text=True)
    assert r.status_code == 403 and r.mimetype == "text/html"
    assert "<pre><code>tessera</code></pre>" in page and "Applications" in page
    # Self-contained: no scripts, stylesheets, images or links to load.
    assert not re.search(r"<(script|link|img|iframe)\b|src=|href=", page)
    assert r.headers["Content-Security-Policy"] == "default-src 'none'; style-src 'unsafe-inline'"
    assert r.headers["Cache-Control"] == "no-store"
    assert server.TOKEN not in page


def test_root_is_friendly_page_even_for_curl(anon):
    r = anon.get("/", base_url=LOCAL, headers={"Accept": "*/*"})
    assert r.status_code == 403 and r.mimetype == "text/html"
    assert "<code>./start.sh</code>" in r.get_data(as_text=True)  # tests run as a source checkout


def test_app_page_points_at_the_app(anon, monkeypatch):
    monkeypatch.setattr(settings, "INSTALL", "app")
    page = anon.get("/", base_url=LOCAL).get_data(as_text=True)
    assert "Tessera app" in page and "<code>tessera</code>" in page


@pytest.mark.parametrize("method, path", [("GET", "/api/media"), ("GET", "/api/capabilities"),
                                          ("GET", "/api/settings"), ("POST", "/api/settings"),
                                          ("POST", "/api/export"), ("DELETE", "/api/media/abc"),
                                          ("GET", "/m/abc/preview.jpg"), ("GET", "/static/app.css")])
def test_no_token_api_gets_json_403(anon, method, path):
    r = anon.open(path, method=method, base_url=LOCAL, json={} if method == "POST" else None)
    assert r.status_code == 403 and r.get_json() == AUTH_JSON


@pytest.mark.parametrize("creds", [{"X-Tessera-Token": "wrong"}, {"X-Tessera-Token": ""},
                                   {"cookie": "wrong"}, {"cookie_port": 9999},  # another port's cookie
                                   {"X-Tessera-Token": server.TOKEN[:-1]}, {"X-Tessera-Token": "töken"}])
def test_wrong_credentials_rejected(anon, creds):
    if "cookie" in creds:
        _with_cookie(anon, token=creds.pop("cookie"))
    if "cookie_port" in creds:
        _with_cookie(anon, port=creds.pop("cookie_port"))
    r = anon.get("/api/media", base_url=LOCAL, headers=creds)
    assert r.status_code == 403 and r.get_json() == AUTH_JSON


# ---------------------------------------------------------------- with the token

def test_header_works(client):
    r = client.get("/api/media", base_url=LOCAL)
    assert r.status_code == 200 and r.get_json() == []


def test_cookie_works(anon):
    _with_cookie(anon)
    assert anon.get("/api/media", base_url=LOCAL).status_code == 200
    r = anon.get("/", base_url=LOCAL)
    assert r.status_code == 200 and b"<title>Tessera</title>" in r.data


def test_token_url_sets_cookie_and_redirects(anon):
    r = anon.get(f"/?token={server.TOKEN}", base_url=LOCAL)
    assert r.status_code == 302 and r.headers["Location"] in ("/", f"{LOCAL}/")
    cookie = r.headers["Set-Cookie"]
    parts = [p.strip() for p in cookie.split(";")]
    assert parts[0] == f"tessera_{server.PORT}={server.TOKEN}"
    assert "HttpOnly" in parts and "SameSite=Strict" in parts and "Path=/" in parts
    assert not any(p.lower().startswith(("max-age", "expires")) for p in parts)  # a session cookie
    assert r.headers["Cache-Control"] == "no-store" and r.headers["Referrer-Policy"] == "no-referrer"
    # The browser follows the redirect with the cookie and gets the editor.
    r = anon.get("/", base_url=LOCAL)
    assert r.status_code == 200 and b"<title>Tessera</title>" in r.data
    assert anon.get("/api/media", base_url=LOCAL).status_code == 200


def test_wrong_token_url_is_unauthenticated(anon):
    r = anon.get("/?token=not-the-token", base_url=LOCAL)
    assert r.status_code == 403 and r.mimetype == "text/html" and "Set-Cookie" not in r.headers


def test_old_token_in_address_bar_with_current_cookie_is_cleaned(anon):
    r = _with_cookie(anon).get("/?token=old", base_url=LOCAL)
    assert r.status_code == 302 and "Set-Cookie" not in r.headers


def test_capabilities_proof(client):
    caps = client.get("/api/capabilities", base_url=LOCAL).get_json()
    assert caps["app"] == "Tessera"
    assert caps["proof"] == hashlib.sha256(("tessera-proof:" + server.TOKEN).encode()).hexdigest()
    assert server.TOKEN not in json.dumps(caps)


def test_nosniff_everywhere(client, anon):
    for r in (client.get("/", base_url=LOCAL), client.get("/api/media", base_url=LOCAL),
              anon.get("/", base_url=LOCAL), anon.get("/api/media", base_url=LOCAL),
              anon.get("/", base_url="http://evil.example")):
        assert r.headers["X-Content-Type-Options"] == "nosniff"


# ---------------------------------------------------------------- Host and Origin still come first

@pytest.mark.parametrize("host", ["http://evil.example", "http://127.0.0.1:9999"])
def test_foreign_host_blocked_before_token(anon, host):
    _with_cookie(anon)
    for headers in ({}, {"X-Tessera-Token": server.TOKEN}):
        r = anon.get("/api/media", base_url=host, headers=headers)
        assert r.status_code == 403 and r.get_json(silent=True) != AUTH_JSON
    r = anon.get(f"/?token={server.TOKEN}", base_url=host)
    assert r.status_code == 403 and "Set-Cookie" not in r.headers and b"tessera" not in r.data


def test_cross_origin_write_blocked_even_with_token(client):
    r = client.post("/api/settings", json={}, base_url=LOCAL, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.get_json(silent=True) != AUTH_JSON


# ---------------------------------------------------------------- /exports

def _write_settings(export_dir: Path):
    """Change the export folder the way another Tessera process on the same library would: in the file only."""
    f = settings._file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"exportDir": str(export_dir)}))


@pytest.mark.parametrize("name", ["collage-20261130-125656.jpg", "collage-20261130-125656-2.heic",
                                  "collage-20261130-125656.png", "collage-20261130-125656.tif",
                                  "collage-20261130-125656-12.mp4", "collage-20261130-125656.mov"])
def test_exports_serves_own_names_with_sandbox(client, tmp_path, name):
    _write_settings(tmp_path / "out")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / name).write_bytes(b"data")
    r = client.get(f"/exports/{name}", base_url=LOCAL)
    assert r.status_code == 200 and r.data == b"data"
    assert r.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    r = client.get(f"/exports/{name}?dl=1", base_url=LOCAL)
    assert r.headers["Content-Disposition"].startswith("attachment")


@pytest.mark.parametrize("name", ["evil.html", "x.svg", "sub/collage-20261130-125656.jpg", "collage-20261130.jpg",
                                  "collage-20261130-125656.html", "collage-20261130-125656.jpg.html",
                                  "COLLAGE-20261130-125656.JPG", "..%2fcollage-20261130-125656.jpg"])
def test_exports_refuses_other_files(client, tmp_path, name):
    out = tmp_path / "out"
    (out / "sub").mkdir(parents=True)
    _write_settings(out)
    for n in ("evil.html", "x.svg", "sub/collage-20261130-125656.jpg", "collage-20261130.jpg",
              "collage-20261130-125656.html", "collage-20261130-125656.jpg.html"):
        (out / n).write_text("<script>alert(1)</script>")
    assert client.get(f"/exports/{name}", base_url=LOCAL).status_code == 404


@posix_only
def test_exports_refuses_symlinks(client, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "secret").write_text("private")
    (out / "collage-20261130-125656.jpg").symlink_to(tmp_path / "secret")
    _write_settings(out)
    assert client.get("/exports/collage-20261130-125656.jpg", base_url=LOCAL).status_code == 404


def test_real_export_names_match_what_exports_serves(monkeypatch, tmp_path):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 30, 12, 56, 56)
    monkeypatch.setattr(server, "datetime", Fixed)
    monkeypatch.setattr(render, "EXPORT_DIR", tmp_path)
    exts = {v[2] for v in render.STILL_FORMATS.values()} | {v[1] for v in render.VIDEO_FORMATS.values()}
    for ext in exts:
        first, second = server._reserve_output(ext), server._reserve_output(ext)
        assert first.name == f"collage-20261130-125656{ext}" and second.name == f"collage-20261130-125656-2{ext}"
        assert server.EXPORT_NAME.fullmatch(first.name) and server.EXPORT_NAME.fullmatch(second.name)


def test_export_follows_folder_changed_by_another_process(client, tmp_path):
    """The CLI and the app share settings.json; a running server must export where the file says now."""
    settings.save({"exportDir": str(tmp_path / "a")})
    _write_settings(tmp_path / "b")  # the other process changes it
    body = {"format": "jpeg-srgb", "longEdge": 64, "collage": {"canvas": {"aspect": [1, 1]}, "tiles": []}}
    jid = client.post("/api/export", json=body, base_url=LOCAL).get_json()["id"]
    for _ in range(200):
        job = client.get(f"/api/export/{jid}", base_url=LOCAL).get_json()
        if job["status"] != "running":
            break
        time.sleep(0.02)
    assert job["status"] == "done", job
    assert Path(job["path"]).parent == tmp_path / "b" and server.EXPORT_NAME.fullmatch(job["file"])
    assert client.get(f"/exports/{job['file']}", base_url=LOCAL).status_code == 200


def test_reveal_follows_folder_and_refuses_packages(client, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(settings, "can_pick_folder", lambda: True)
    monkeypatch.setattr(server.subprocess, "run", lambda args, **k: calls.append(args))
    settings.save({"exportDir": str(tmp_path / "a")})
    _write_settings(tmp_path / "b")
    assert client.post("/api/reveal", json={}, base_url=LOCAL).status_code == 200
    assert calls == [["open", str(tmp_path / "b")]]
    _write_settings(tmp_path / "Evil.app")
    assert client.post("/api/reveal", json={}, base_url=LOCAL).status_code == 400
    assert len(calls) == 1


# ---------------------------------------------------------------- token file and startup output

def test_token_file_private_and_only_ours_removed(isolated_workspace, monkeypatch):
    monkeypatch.setattr(server, "_port_free", lambda: True)
    monkeypatch.setattr(server.atexit, "register", lambda f: None)
    path = server._write_token_file()
    assert path == isolated_workspace / f"server-{server.PORT}.token"
    assert path.read_text() == server.TOKEN
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600 and isolated_workspace.stat().st_mode & 0o777 == 0o700
    path.write_text("another server's token")  # never remove a file this server didn't write
    server.remove_token_file()
    assert path.exists()
    path.chmod(0o644)
    assert server._write_token_file() == path and path.stat().st_mode & 0o777 == 0o600
    server.remove_token_file()
    assert not path.exists()


def test_busy_port_leaves_token_file_alone(isolated_workspace, monkeypatch, capsys):
    monkeypatch.setattr(server, "_port_free", lambda: False)
    with pytest.raises(SystemExit) as e:
        server.serve(open_browser=False)
    assert e.value.code == 1 and "already in use" in capsys.readouterr().out
    assert not isolated_workspace.exists()


def test_server_skips_reverse_dns_lookup(monkeypatch):
    """http.server's bind looks up 127.0.0.1 in DNS before listening; that can hang, so Tessera skips it."""
    def boom(*a):
        raise AssertionError("reverse DNS lookup")
    monkeypatch.setattr(server.socket, "getfqdn", boom)
    srv = server._Server("127.0.0.1", 0, server.app)
    try:
        assert srv.server_name == "127.0.0.1" and srv.server_port == srv.server_address[1] > 0
        with socket.create_connection(("127.0.0.1", srv.server_port), timeout=2):
            pass  # listening already
    finally:
        srv.server_close()


def _serve_output(monkeypatch, capsys, install, **kw):
    opened = []
    monkeypatch.setattr(settings, "INSTALL", install)
    monkeypatch.setattr(server, "_port_free", lambda: True)
    monkeypatch.setattr(server.atexit, "register", lambda f: None)
    monkeypatch.setattr(server.signal, "signal", lambda *a: None)
    monkeypatch.setattr(server, "_Server", lambda *a, **k: type("S", (), {"serve_forever": lambda self: None})())
    monkeypatch.setattr(server.threading, "Timer", lambda delay, fn: type("T", (), {"start": lambda self: fn()})())
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    monkeypatch.setattr(server.logging.getLogger("werkzeug"), "level", server.logging.getLogger("werkzeug").level)
    server.serve(**kw)
    return capsys.readouterr().out, opened


def test_source_start_prints_no_token_and_opens_token_url(monkeypatch, capsys):
    out, opened = _serve_output(monkeypatch, capsys, "source", open_browser=True)
    assert f"is running at http://127.0.0.1:{server.PORT}\n" in out
    assert "Open it with the link your browser just opened." in out and "Press Ctrl+C to stop." in out
    assert server.TOKEN not in out
    assert opened == [f"http://127.0.0.1:{server.PORT}/?token={server.TOKEN}"]


def test_source_no_browser_says_where_the_key_is(monkeypatch, capsys):
    out, opened = _serve_output(monkeypatch, capsys, "source", open_browser=False)
    assert f"server-{server.PORT}.token" in out and server.TOKEN not in out and opened == []


def test_app_start_has_no_stop_line(monkeypatch, capsys):
    out, _ = _serve_output(monkeypatch, capsys, "app", open_browser=False)
    assert "is running at" in out and "Ctrl+C" not in out and "brew services" not in out


def test_service_start_says_how_to_stop(monkeypatch, capsys):
    out, opened = _serve_output(monkeypatch, capsys, "homebrew", open_browser=False, background=True)
    assert "Stop it with `brew services stop tessera`." in out and "Open it with `tessera`." in out
    assert opened == [] and server.TOKEN not in out


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=2) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        return None, None, b""  # the token file exists a moment before the port is listening


@posix_only
@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
def test_start_sh_server_end_to_end(tmp_path, sig):
    """`python server.py` (what ./start.sh runs): makes a token, keeps it in a 0600 file, removes it on exit."""
    port = _free_port()
    data = tmp_path / "data"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path / "home"), "PORT": str(port),
           "NO_BROWSER": "1", "TESSERA_HOME": str(data), "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.Popen([sys.executable, str(ROOT / "server.py")], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=str(tmp_path))
    token_file = data / f"server-{port}.token"
    try:
        for _ in range(200):
            if token_file.exists() and _get(f"http://127.0.0.1:{port}/api/capabilities")[0] == 403:
                break
            assert proc.poll() is None
            time.sleep(0.05)
        token = token_file.read_text()
        assert len(token) >= 40 and token_file.stat().st_mode & 0o777 == 0o600
        assert data.stat().st_mode & 0o777 == 0o700
        status, headers, body = _get(f"http://127.0.0.1:{port}/")
        assert status == 403 and b"./start.sh" in body
        status, _, body = _get(f"http://127.0.0.1:{port}/api/capabilities", {"X-Tessera-Token": token})
        assert status == 200
        assert json.loads(body)["proof"] == hashlib.sha256(f"tessera-proof:{token}".encode()).hexdigest()
    finally:
        proc.send_signal(sig)
        out = proc.communicate(timeout=10)[0].decode()
    assert not token_file.exists()
    assert f"is running at http://127.0.0.1:{port}" in out and token not in out

import atexit
import hashlib
import hmac
import logging
import os
import re
import secrets
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.serving import ThreadedWSGIServer

from collage import __version__, media, render, settings, updates
from collage.auto import web as auto_web

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="/static")
app.register_blueprint(auto_web.bp)

jobs: dict[str, dict] = {}
PORT = int(os.environ.get("PORT", 5173))
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

# Per-launch secret. Whoever starts the server may pass it in TESSERA_TOKEN (the `tessera` command and the Mac app
# do); otherwise the server makes one. Every request must carry it, in the X-Tessera-Token header or in the cookie
# that GET /?token=<token> sets, so other programs, other accounts on this Mac and web pages can't use the API.
# It's removed from the environment so ffmpeg and other children never see it.
TOKEN = os.environ.pop("TESSERA_TOKEN", "") or secrets.token_urlsafe(32)
COOKIE = f"tessera_{PORT}"  # cookies on 127.0.0.1 are shared by every port, so the name includes it
TOKEN_HEADER = "X-Tessera-Token"
AUTH_ERROR = "Open Tessera with the tessera command or the Tessera app."
# The only files /exports serves: Tessera's own output names (see _reserve_output).
EXPORT_NAME = re.compile(r"collage-\d{8}-\d{6}(?:-\d+)?\.(?:jpg|jpeg|heic|png|tif|tiff|mp4|mov)")


def proof(token: str) -> str:
    """What /api/capabilities reports, so a launcher can check it reached the server it started."""
    return hashlib.sha256(f"tessera-proof:{token}".encode()).hexdigest()


def _valid_token(candidate) -> bool:
    return bool(candidate) and hmac.compare_digest(candidate.encode("utf-8", "replace"), TOKEN.encode())


def _authenticated() -> bool:
    return _valid_token(request.headers.get(TOKEN_HEADER)) or _valid_token(request.cookies.get(COOKIE))


_LOCKED_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Open Tessera</title>
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#f5f5f7;color:#1d1d1f;
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}}
main{{max-width:34rem;padding:2rem}}
h1{{font-size:1.5rem;margin:0 0 .75rem}}
pre{{margin:.75rem 0;padding:.75rem 1rem;border-radius:10px;background:#e8e8ed;overflow-x:auto}}
code{{font:15px ui-monospace,SFMono-Regular,Menlo,monospace}}
p code{{background:#e8e8ed;padding:.1rem .35rem;border-radius:5px}}
.muted{{color:#6e6e73;font-size:.9rem}}
@media (prefers-color-scheme:dark){{body{{background:#1c1c1e;color:#f5f5f7}}pre,p code{{background:#2c2c2e}}
.muted{{color:#98989d}}}}
</style></head><body><main>
<h1>{title}</h1>
<p>This address only works in the window Tessera opens for you. Tessera makes a new private link each time it
starts, so bookmarks and old tabs stop working.</p>
{how}
<p class="muted">The private link keeps other programs and websites on this Mac from using Tessera.</p>
</main></body></html>
"""
_TITLE = {
    "homebrew": "Open Tessera with the <code>tessera</code> command",
    "app": "Open Tessera from the Tessera app",
    "source": "Open Tessera with <code>./start.sh</code>",
}
_HOW = {
    "homebrew": "<p>To open the editor, run this in Terminal:</p>\n<pre><code>tessera</code></pre>\n"
                "<p>Using the Mac app? Open Tessera from your Applications folder.</p>",
    "app": "<p>To open the editor, open the Tessera app from your Applications folder, or run this in Terminal "
           "if you installed the command too:</p>\n<pre><code>tessera</code></pre>",
    # A source checkout has no `tessera` command on PATH; restarting ./start.sh opens a fresh link.
    "source": "<p>To open the editor, stop Tessera with Ctrl+C in its Terminal window, then start it again from "
              "the Tessera folder:</p>\n<pre><code>./start.sh</code></pre>\n"
              "<p>Installed with Homebrew? Run <code>tessera</code> instead. Using the Mac app? Open Tessera from "
              "your Applications folder.</p>",
}


def _unauthenticated():
    if request.method in ("GET", "HEAD") and (request.path == "/" or "text/html" in request.headers.get("Accept", "")):
        install = settings.INSTALL if settings.INSTALL in _HOW else "homebrew"
        page = _LOCKED_PAGE.format(title=_TITLE[install], how=_HOW[install])
        resp = app.response_class(page, status=403, mimetype="text/html")
        resp.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        resp.headers["Cache-Control"] = "no-store"
        return resp
    return jsonify({"error": AUTH_ERROR}), 403


@app.before_request
def local_only():
    # Block DNS rebinding (foreign Host) and cross-site writes (foreign Origin) from other web pages.
    if request.host not in ALLOWED_HOSTS:
        abort(403)
    origin = request.headers.get("Origin")
    if request.method not in ("GET", "HEAD") and origin and origin.split("://", 1)[-1] not in ALLOWED_HOSTS:
        abort(403)
    # Then the per-launch secret. /?token=<token> trades it for a session cookie and drops it from the address bar.
    if request.path == "/" and request.method in ("GET", "HEAD") and _valid_token(request.args.get("token")):
        resp = redirect("/", 302)
        resp.set_cookie(COOKIE, TOKEN, httponly=True, samesite="Strict", path="/")
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp
    if not _authenticated():
        return _unauthenticated()
    if request.path == "/" and "token" in request.args:
        return redirect("/", 302)  # an old token in the address bar, but the cookie is current


@app.errorhandler(HTTPException)
def api_errors(e):
    # The editor reads every /api answer as JSON, so an abort() there must not come back as
    # Werkzeug's HTML error page. Pages keep the HTML one.
    if not request.path.startswith("/api/"):
        return e
    return jsonify({"error": e.description, "status": e.code}), e.code


@app.after_request
def no_sniff(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/capabilities")
def capabilities():
    return jsonify({"app": "Tessera", "version": __version__, "install": settings.INSTALL,
                    "canReveal": settings.can_pick_folder(),
                    "appleHdrHeic": render.gainmap.apple_writer_available(),
                    "autoPost": auto_web.analyse.available(), "proof": proof(TOKEN)})


def _settings_view(s: dict) -> dict:
    return {**s, "exportDirDisplay": settings.display_path(s["exportDir"]), "install": settings.INSTALL,
            "canPickFolder": settings.can_pick_folder(), "suggestedExportDir": str(settings.SUGGESTED_EXPORT_DIR)}


@app.get("/api/settings")
def get_settings():
    return jsonify(_settings_view(settings.load()))


@app.post("/api/settings")
def save_settings():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(415)
    try:
        return jsonify(_settings_view(settings.save(body)))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/settings/pick-folder")
def pick_folder():
    if not settings.can_pick_folder():
        abort(501)
    path = settings.pick_folder(settings.load()["exportDir"])
    return jsonify({"path": path, "display": settings.display_path(path) if path else None})


@app.get("/api/update-check")
def update_check():
    return jsonify(updates.check(force=request.args.get("force") == "1"))


@app.post("/api/reveal")
def reveal_export():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(415)
    if not settings.can_pick_folder():
        abort(501)
    settings.apply()  # another Tessera on this library may have changed the folder
    name = body.get("file")
    if name is None:
        if settings.is_package(render.EXPORT_DIR):
            abort(400)  # `open` would launch an app bundle instead of showing a folder
        render.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", str(render.EXPORT_DIR)], check=False)
        return jsonify({"ok": True})
    target = render.EXPORT_DIR / os.path.basename(str(name))
    if not target.is_file():
        abort(404)
    settings.reveal(target)
    return jsonify({"ok": True})


@app.get("/api/media")
def list_media():
    items = sorted(media.load_index().values(), key=lambda m: m.get("added", 0))
    return jsonify([media.public(m) for m in items])


@app.post("/api/media")
def upload_media():
    out, errors = [], []
    for f in request.files.getlist("files"):
        name = os.path.basename(f.filename or "upload")
        fd, tmp = tempfile.mkstemp(dir=media.CACHE_DIR, suffix=Path(name).suffix)
        os.close(fd)
        f.save(tmp)
        try:
            meta = media.ingest(Path(tmp), name)
            out.append(media.public(meta))
        except Exception as e:
            traceback.print_exc()
            Path(tmp).unlink(missing_ok=True)
            errors.append({"name": name, "error": str(e).splitlines()[0][:300] if str(e) else type(e).__name__})
    return jsonify({"items": out, "errors": errors})


@app.delete("/api/media/<mid>")
def delete_media(mid):
    media.delete(mid)
    return jsonify({"ok": True})


@app.get("/m/<mid>/<name>")
def media_file(mid, name):
    if name not in ("preview.jpg", "thumb.jpg", "proxy.mp4") or not media.get(mid):
        abort(404)
    resp = send_from_directory(media.media_dir(mid), name, conditional=True)
    resp.headers["Cache-Control"] = "max-age=31536000, immutable"
    resp.headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


@app.post("/api/export")
def start_export():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(415)
    fmt = body["format"]
    if fmt not in render.STILL_FORMATS and fmt not in render.VIDEO_FORMATS:
        abort(400, "unknown format")
    jid = uuid.uuid4().hex[:10]
    jobs[jid] = {"status": "running", "progress": 0.0, "started": time.time()}
    threading.Thread(target=_run_export, args=(jid, body), daemon=True).start()
    return jsonify({"id": jid})


def _reserve_output(ext: str) -> Path:
    """collage-YYYYMMDD-HHMMSS<ext>, or ...-2, -3 if that name is taken. Creating the file claims the name, so two
    exports in the same second (in this process or in another Tessera on the same folder) never overwrite each other."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    n = 1
    while True:
        out = render.EXPORT_DIR / (f"collage-{stamp}{ext}" if n == 1 else f"collage-{stamp}-{n}{ext}")
        try:
            os.close(os.open(out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return out
        except FileExistsError:
            n += 1


def _run_export(jid, body):
    job = jobs[jid]
    out = None

    def progress(p):
        job["progress"] = p

    try:
        settings.apply()  # another Tessera on this library may have changed the folder
        render.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        fmt, payload = body["format"], body["collage"]
        long_edge = int(body.get("longEdge", 4096))
        if fmt in render.STILL_FORMATS:
            out = _reserve_output(render.STILL_FORMATS[fmt][2])
            job.update(render.export_still(payload, fmt, long_edge, int(body.get("quality", 92)), out, progress))
        else:
            out = _reserve_output(render.VIDEO_FORMATS[fmt][1])
            info = render.render_video(payload, fmt, long_edge, body.get("video", {}), out, progress,
                                       media.CACHE_DIR / f"export-{jid}.log")
            job.update(info)
        job.update(status="done", progress=1.0, file=out.name, path=str(out), displayPath=settings.display_path(out),
                   size=out.stat().st_size, elapsed=time.time() - job["started"])
    except Exception as e:
        traceback.print_exc()
        if out is not None:
            try:
                if out.stat().st_size == 0:
                    out.unlink()  # the reserved name, never written
            except OSError:
                pass
        job.update(status="error", error=str(e)[-1500:])


@app.get("/api/export/<jid>")
def export_status(jid):
    job = jobs.get(jid)
    if not job:
        abort(404)
    return jsonify(job)


@app.get("/exports/<path:name>")
def export_file(name):
    # Only Tessera's own exports, by bare name. The export folder may also hold other files (say it's ~/Downloads);
    # an .html or .svg there must never be served from this origin, where its scripts could use the API.
    if not EXPORT_NAME.fullmatch(name):
        abort(404)
    settings.apply()  # another Tessera on this library may have changed the folder
    if (render.EXPORT_DIR / name).is_symlink():
        abort(404)
    resp = send_from_directory(render.EXPORT_DIR, name, as_attachment=request.args.get("dl") == "1")
    resp.headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


def token_path() -> Path:
    """Where this server's token is kept while it runs, so `tessera` can open a server it didn't start."""
    return media.WORKSPACE / f"server-{PORT}.token"


def _port_free() -> bool:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as Werkzeug binds
        try:
            s.bind(("127.0.0.1", PORT))
            return True
        except OSError:
            return False


class _Server(ThreadedWSGIServer):
    """Werkzeug's threaded server without http.server's reverse DNS lookup of 127.0.0.1.

    HTTPServer.server_bind() calls socket.getfqdn() between bind() and listen(). On some networks (and on
    GitHub's macOS 26 runners) that lookup hangs for many seconds, and every connection is refused meanwhile."""

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def _write_token_file() -> Path:
    # Only called once this server holds the port, so it never overwrites a running server's file.
    path = token_path()
    if not path.parent.exists():
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.unlink(missing_ok=True)  # a file left by a crash may have other permissions; start a fresh one
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(TOKEN)
    atexit.register(remove_token_file)
    return path


def remove_token_file():
    path = token_path()
    try:
        if path.read_text() == TOKEN:  # only our own: never the file of another server on this port
            path.unlink()
    except OSError:
        pass


def _exit_on_signal(*_):
    raise SystemExit(0)  # unwinds serve_forever, so the token file is removed


class _HideToken(logging.Filter):
    """Source mode keeps Werkzeug's request log; this keeps the bootstrap secret out of it."""

    def filter(self, record):
        msg = record.getMessage()
        if "token=" in msg:
            record.msg, record.args = re.sub(r"([?&]token=)[^&\s\"]+", r"\1<hidden>", msg), ()
        return True


def serve(open_browser: bool = True, background: bool = False):
    if settings.INSTALL != "source":
        # End users don't need Werkzeug's per-request log.
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
    else:
        logging.getLogger("werkzeug").addFilter(_HideToken())
    if not _port_free():
        print(f"\n  Port {PORT} is already in use by another program, so Tessera can't start on it.\n"
              f"  Close that program, or start Tessera on another port, for example: PORT={PORT + 1} ./start.sh\n",
              flush=True)
        sys.exit(1)
    srv = _Server("127.0.0.1", PORT, app)  # bound and listening from here on
    token_file = _write_token_file()  # creates a new data folder private (0700)
    settings.apply()
    media.load_index()
    url = f"http://127.0.0.1:{PORT}"
    lines = [f"Tessera {__version__} is running at {url}",
             f"Exports are saved to {settings.display_path(render.EXPORT_DIR)}"]
    if settings.INSTALL == "source":
        lines.append("Open it with the link your browser just opened." if open_browser else
                     f"Open it at {url}/?token=<the key in {settings.display_path(token_path())}>")
    elif settings.INSTALL == "homebrew":
        lines.append("Run `tessera` again if you close the tab." if open_browser else "Open it with `tessera`.")
    if settings.INSTALL != "app":  # the app's log is shown in its window, where these don't apply
        lines.append("Stop it with `brew services stop tessera`." if background else "Press Ctrl+C to stop.")
    print("\n" + "".join(f"  {line}\n" for line in lines), flush=True)
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(sig) == signal.SIG_DFL:  # launch.py installs its own
                signal.signal(sig, _exit_on_signal)
    if open_browser and token_file:
        threading.Timer(1.0, lambda: webbrowser.open(f"{url}/?token={TOKEN}")).start()
    try:
        srv.serve_forever()  # Werkzeug's version returns on Ctrl+C and closes the socket
    finally:
        remove_token_file()


if __name__ == "__main__":
    serve(open_browser=not os.environ.get("NO_BROWSER"))

import logging
import os
import subprocess
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path

import flask.cli
from flask import Flask, abort, jsonify, request, send_from_directory

from collage import __version__, media, render, settings, updates

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="/static")

jobs: dict[str, dict] = {}
PORT = int(os.environ.get("PORT", 5173))
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


@app.before_request
def local_only():
    # Block DNS rebinding (foreign Host) and cross-site writes (foreign Origin) from other web pages.
    if request.host not in ALLOWED_HOSTS:
        abort(403)
    origin = request.headers.get("Origin")
    if request.method not in ("GET", "HEAD") and origin and origin.split("://", 1)[-1] not in ALLOWED_HOSTS:
        abort(403)


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/capabilities")
def capabilities():
    return jsonify({"app": "Tessera", "version": __version__, "install": settings.INSTALL,
                    "canReveal": settings.can_pick_folder(),
                    "appleHdrHeic": render.gainmap.apple_writer_available()})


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
    name = body.get("file")
    if name is None:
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


def _run_export(jid, body):
    job = jobs[jid]

    def progress(p):
        job["progress"] = p

    try:
        render.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        fmt, payload = body["format"], body["collage"]
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        long_edge = int(body.get("longEdge", 4096))
        if fmt in render.STILL_FORMATS:
            ext = render.STILL_FORMATS[fmt][2]
            out = render.EXPORT_DIR / f"collage-{stamp}{ext}"
            job.update(render.export_still(payload, fmt, long_edge, int(body.get("quality", 92)), out, progress))
        else:
            ext = render.VIDEO_FORMATS[fmt][1]
            out = render.EXPORT_DIR / f"collage-{stamp}{ext}"
            info = render.render_video(payload, fmt, long_edge, body.get("video", {}), out, progress,
                                       media.CACHE_DIR / f"export-{jid}.log")
            job.update(info)
        job.update(status="done", progress=1.0, file=out.name, path=str(out), displayPath=settings.display_path(out),
                   size=out.stat().st_size, elapsed=time.time() - job["started"])
    except Exception as e:
        traceback.print_exc()
        job.update(status="error", error=str(e)[-1500:])


@app.get("/api/export/<jid>")
def export_status(jid):
    job = jobs.get(jid)
    if not job:
        abort(404)
    return jsonify(job)


@app.get("/exports/<path:name>")
def export_file(name):
    return send_from_directory(render.EXPORT_DIR, name, as_attachment=request.args.get("dl") == "1")


def serve(open_browser: bool = True, background: bool = False):
    if settings.INSTALL != "source":
        # End users don't need Werkzeug's per-request log or its "development server" warning.
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        flask.cli.show_server_banner = lambda *a, **k: None
    settings.apply()
    media.load_index()
    url = f"http://127.0.0.1:{PORT}"
    stop = "Stop it with `brew services stop tessera`." if background else "Press Ctrl+C to stop."
    print(f"\n  Tessera {__version__} is running at {url}\n"
          f"  Exports are saved to {settings.display_path(render.EXPORT_DIR)}\n"
          f"  {stop}\n", flush=True)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=PORT, threaded=True, debug=False)


if __name__ == "__main__":
    serve(open_browser=not os.environ.get("NO_BROWSER"))

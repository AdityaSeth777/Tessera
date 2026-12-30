"""The editor's side of `tessera auto`: scan a folder, look at the post, change it, write it.

A post keeps its own library, so nothing from the folder ever lands in the one you curated by
hand. Tessera is pointed at it only while you have one of its slides open in the editor; the
rest of the time your own library is the one on screen, and the post's slides are drawn from
/api/auto/media, which reads the post's library whichever one is active.
"""

import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path

from flask import Blueprint, abort, jsonify, request, send_from_directory

from .. import media, settings
from . import MAX_SLIDES, analyse, build, group, pipeline
from .pipeline import Options
from .shape import read_shape

bp = Blueprint("auto", __name__, url_prefix="/api/auto")

jobs: dict[str, dict] = {}
_lock = threading.Lock()
_post: dict | None = None      # the post on screen: opts, res, edits, out
_busy = False                  # a scan or a render is running; the library must not move


# ----------------------------------------------------------------- the open post

def _slide_view(i: int, slide, plan) -> dict:
    edits = _post["edits"] if _post else {}
    return {
        "index": i,
        "kind": slide["kind"],
        "about": group.describe(slide),
        "edited": i in edits,
        "payload": edits[i]["payload"] if i in edits else build.payload_for(plan),
        "members": [{"id": m.get("id"), "name": m["path"].name, "aspect": m["aspect"],
                     "filled": bool(m.get("filled")), "hdr": bool(m.get("hdr"))}
                    for m in slide["members"]],
    }


def _post_view() -> dict | None:
    if not _post:
        return None
    res, opts = _post["res"], _post["opts"]
    return {
        "folder": str(opts.folder),
        "folderName": opts.folder.name,
        "out": str(_post["out"]),
        "outDisplay": settings.display_path(_post["out"]),
        "library": str(res.library),
        "shape": res.shape,
        "mixed": res.mixed,
        "status": res.status,
        "seconds": round(res.seconds, 1),
        "skipped": [{"name": n, "why": w} for n, w in res.skipped],
        "twins": [{"name": n, "same": s} for n, s in res.twins],
        "broken": [{"name": n, "why": w} for n, w in res.broken],
        "slides": [_slide_view(i, s, p)
                   for i, (s, p) in enumerate(zip(res.slides, res.plans), 1)],
        "rendered": [{"index": r["index"], "file": r["file"].name, "bytes": r["bytes"],
                      "hdr": r["hdr"], "longEdge": r["long_edge"]} for r in res.rendered],
    }


def _state() -> dict:
    why = ""
    if not analyse.available():
        why = ("Sorting a folder automatically needs Apple's Vision framework, which is macOS "
               "only. Install it with: pip install pyobjc-framework-Vision")
    return {"available": analyse.available(), "why": why, "busy": _busy,
            "maxSlides": MAX_SLIDES, "canPickFolder": settings.can_pick_folder(),
            "editing": pipeline.ACTIVE is not None, "post": _post_view()}


@bp.get("/state")
def state():
    return jsonify(_state())


@bp.get("/media/<mid>/<name>")
def post_media(mid, name):
    """A photo out of the open post's library, whichever library the editor is pointed at.

    This is what lets the review strip be drawn while your own library is still the live one.
    """
    if not _post or name not in ("preview.jpg", "thumb.jpg", "proxy.mp4"):
        abort(404)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", mid):
        abort(404)
    folder = _post["res"].library / "media" / mid
    if not (folder / name).is_file():
        abort(404)
    resp = send_from_directory(folder, name, conditional=True)
    resp.headers["Cache-Control"] = "no-store"   # a rescan reuses ids for different photos
    resp.headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


@bp.post("/pick-folder")
def pick_folder():
    if not settings.can_pick_folder():
        abort(501)
    start = str(Path.home() / "Pictures")
    path = settings.pick_folder(start)
    return jsonify({"path": path, "display": settings.display_path(path) if path else None})


# ----------------------------------------------------------------- jobs

def _start(kind: str, work) -> str:
    """Run one background job at a time, holding the library still while it runs."""
    global _busy
    with _lock:
        if _busy:
            abort(409, "Tessera is already working on this post.")
        _busy = True
    jid = uuid.uuid4().hex[:10]
    jobs[jid] = {"id": jid, "kind": kind, "status": "running", "progress": 0.0,
                 "message": "Starting…", "started": time.time()}
    threading.Thread(target=_run, args=(jid, work), daemon=True).start()
    return jid


def _run(jid: str, work):
    global _busy
    job = jobs[jid]
    try:
        work(job)
        job.update(status="done", progress=1.0, elapsed=time.time() - job["started"],
                   post=_post_view())
    except Exception as e:
        traceback.print_exc()
        job.update(status="error", error=str(e).splitlines()[0][:500] or e.__class__.__name__)
    finally:
        _busy = False


@bp.get("/job/<jid>")
def job_status(jid):
    job = jobs.get(jid)
    if not job:
        abort(404)
    return jsonify(job)


# ----------------------------------------------------------------- scanning

def _options(body: dict) -> Options:
    folder = Path(str(body.get("folder", ""))).expanduser()
    if not folder.is_dir():
        abort(400, "That isn't a folder on this Mac.")
    try:
        shape, mixed, status = read_shape(body.get("shape", 0.75))
    except ValueError as e:
        abort(400, str(e))
    out = body.get("out")
    opts = Options(
        folder=folder.resolve(),
        out=Path(out).expanduser() if out else pipeline.default_out(folder.resolve(), status),
        shape=shape,
        mixed=mixed,
        status=status,
        one_post=not bool(body.get("severalPosts")),
        one_slide=bool(body.get("oneSlide")),
        tight=float(body.get("tight", 0.55)),
        limit=int(body["limit"]) if body.get("limit") else None,
        keep_junk=bool(body.get("keepJunk")),
        keep_duplicates=bool(body.get("keepDuplicates")),
        fill=not body.get("noFill"),
        rescan=bool(body.get("rescan")),
    )
    return opts


@bp.post("/scan")
def start_scan():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(415)
    if not analyse.available():
        abort(501, _state()["why"])
    opts = _options(body)

    def work(job):
        global _post
        read = {"n": 0, "total": 0}

        def say(**e):
            stage = e.get("stage")
            if stage == "scan":
                read["total"] = e.get("total", 0)
                job["message"] = f"Found {read['total']} files"
            elif stage == "read":
                read["n"] = e.get("n", read["n"])
                job["progress"] = 0.7 * read["n"] / max(read["total"], 1)
                job["message"] = f"Looking at {read['n']} of {read['total']} — {e.get('name', '')}"
            elif stage == "group":
                job.update(progress=0.75, message="Working out what belongs together")
            elif stage == "plan":
                job.update(progress=0.85, message="Arranging the slides")
            elif stage == "import":
                if e.get("name"):
                    job["message"] = f"Preparing {e['name']}"

        # Close whatever was open first, so a failed scan can't leave the editor pointed at a
        # library that is about to be emptied and rebuilt.
        _post = None
        pipeline.activate(None)
        res = pipeline.scan(opts, say)
        if not res.slides:
            raise RuntimeError("Nothing in that folder could be made into a post."
                               + (f" {res.skipped[0][1]}." if res.skipped else ""))
        job.update(progress=0.9, message="Preparing the photos")
        pipeline.prepare(res, opts, say)
        _post = {"opts": opts, "res": res, "edits": {}, "out": opts.out.expanduser()}

    return jsonify({"id": _start("scan", work)})


# ----------------------------------------------------------------- editing

@bp.get("/slide/<int:index>")
def slide_document(index):
    """The slide as an editor document, ready to load into the canvas.

    Asking for it is what opens the post's library: from here until /release the editor's
    library panel, and /m/<id>/..., are the post's, which is what makes the slide's photos --
    and the rest of the folder, to swap one in -- reachable while you work on it.
    """
    if not _post:
        abort(404)
    if _busy:
        abort(409, "Wait for the current job to finish.")
    res = _post["res"]
    if not 1 <= index <= len(res.slides):
        abort(404)
    pipeline.activate(res.library)
    saved = _post["edits"].get(index)
    state = saved["state"] if saved else build.editor_state(res.slides[index - 1],
                                                            res.plans[index - 1])
    return jsonify({"index": index, "state": state})


@bp.post("/release")
def release():
    """Put the editor's library back to your own, after a slide is saved or discarded."""
    if _busy:
        abort(409, "Wait for the current job to finish.")
    pipeline.activate(None)
    return jsonify(_state())


@bp.put("/slide/<int:index>")
def save_slide(index):
    """Keep an edit. Nothing is rendered until the whole post is exported."""
    if not _post:
        abort(404)
    if not 1 <= index <= len(_post["res"].slides):
        abort(404)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or "payload" not in body or "state" not in body:
        abort(415)
    payload = body["payload"]
    if not isinstance(payload, dict) or not isinstance(payload.get("tiles"), list):
        abort(400, "That doesn't look like a collage.")
    _post["edits"][index] = {"payload": payload, "state": body["state"]}
    return jsonify(_slide_view(index, _post["res"].slides[index - 1],
                               _post["res"].plans[index - 1]))


@bp.delete("/slide/<int:index>")
def revert_slide(index):
    if not _post:
        abort(404)
    _post["edits"].pop(index, None)
    return jsonify(_slide_view(index, _post["res"].slides[index - 1],
                               _post["res"].plans[index - 1]))


# ----------------------------------------------------------------- exporting

@bp.post("/out")
def set_out():
    """Where the slides get written. Asked for by name, or chosen in Finder."""
    if not _post:
        abort(404)
    body = request.get_json(silent=True) or {}
    chosen = body.get("out")
    if not chosen:
        if not settings.can_pick_folder():
            abort(501)
        chosen = settings.pick_folder(str(_post["out"]))
        if not chosen:
            return jsonify(_state())
    out = Path(str(chosen)).expanduser()
    if out.exists() and not out.is_dir():
        abort(400, "That is a file, not a folder.")
    _post["out"] = out
    return jsonify(_state())


@bp.post("/export")
def start_render():
    if not _post:
        abort(404)
    body = request.get_json(silent=True) or {}
    if body.get("out"):
        _post["out"] = Path(str(body["out"])).expanduser()
    opts, res = _post["opts"], _post["res"]
    opts.out = _post["out"]
    payloads = {i: e["payload"] for i, e in _post["edits"].items()}

    def work(job):
        def say(**e):
            if e.get("stage") == "render" and e.get("n"):
                job["progress"] = e["n"] / max(e.get("total", 1), 1)
                job["message"] = f"Writing slide {e['n']} of {e['total']}"
        job["message"] = "Writing the slides"
        pipeline.render_all(res, opts, say, payloads)
        job["folder"] = str(_post["out"])
        job["folderDisplay"] = settings.display_path(_post["out"])

    return jsonify({"id": _start("export", work)})


@bp.post("/reveal")
def reveal():
    if not _post or not settings.can_pick_folder():
        abort(501 if _post else 404)
    out = _post["out"]
    if not out.is_dir():
        abort(404)
    subprocess.run(["open", str(out)], check=False)
    return jsonify({"ok": True})


# ----------------------------------------------------------------- closing

@bp.post("/close")
def close_post():
    """Put the editor back on your own library. The post's files stay where they were written."""
    global _post
    if _busy:
        abort(409, "Wait for the current job to finish.")
    _post = None
    pipeline.activate(None)
    return jsonify(_state())


@bp.get("/libraries")
def list_libraries():
    """Every folder Tessera has kept something for, and what it is costing in disk space."""
    return jsonify({"libraries": pipeline.libraries(),
                    "open": str(_post["res"].library) if _post else None})


@bp.post("/forget")
def forget():
    """Delete what Tessera kept for a folder. The folder and any slides written stay.

    Takes the library outright, or the folder it belongs to -- a library whose folder has since
    been moved or deleted still has to be removable.
    """
    global _post
    if _busy:
        abort(409, "Wait for the current job to finish.")
    body = request.get_json(silent=True) or {}
    if body.get("home"):
        home = Path(str(body["home"]))
        if home.parent != media.WORKSPACE / "auto" or not home.is_dir():
            abort(400, "That isn't one of Tessera's libraries.")
    else:
        folder = Path(str(body.get("folder", ""))).expanduser()
        if not folder.name:
            abort(400, "Which folder?")
        # The open post knows where its library really is; only fall back to working it out
        # from the folder, which is what the command line does.
        home = pipeline.library_for(folder)
    if _post and _post["res"].library == home:
        _post = None
        pipeline.activate(None)
    freed = pipeline.library_size(home) if home.exists() else 0
    shutil.rmtree(home, ignore_errors=True)
    return jsonify({"freed": freed, "libraries": pipeline.libraries(), **_state()})


def reset_for_tests():
    global _post, _busy
    _post, _busy = None, False
    jobs.clear()
    pipeline.activate(None)


__all__ = ["bp", "reset_for_tests"]

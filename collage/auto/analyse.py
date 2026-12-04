"""Looking at a folder: what is in each file, and which files are worth posting.

Apple's Vision framework does the seeing -- it runs on the machine, so nothing is uploaded and
there is no key to buy. It gives four things per file: labels for what is in it, an aesthetics
score, a count of faces, and a feature print, which is the vector the grouping compares to decide
that two photos are of the same thing.

Vision is macOS-only. Everything here degrades to a clear error rather than an import crash, so
the rest of Tessera still runs where it is missing.
"""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .. import media

CERTAIN_JUNK = {"screenshot", "qr_code", "barcode"}
MAYBE_JUNK = {"document", "text", "paper", "receipt"}

CACHE_VERSION = 3
#   Bump when a stored field changes meaning, so stale reads are dropped rather than trusted.
#   3: clip orientation used to be read from the wrong side_data entry.


class VisionUnavailable(RuntimeError):
    pass


def available() -> bool:
    """Whether this machine can look at photos at all."""
    try:
        import Vision  # noqa: F401
        from Foundation import NSURL  # noqa: F401
        return True
    except Exception:
        return False


def require() -> None:
    if not available():
        raise VisionUnavailable(
            "Sorting a folder automatically needs Apple's Vision framework, which is macOS only. "
            "On a Mac, install it with:  pip install pyobjc-framework-Vision")


# ----------------------------------------------------------------- finding and reading files

def find_media(folder: Path, limit: int | None = None) -> list[dict]:
    items = []
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        # Skip anything inside a macOS package (a Photos Library, an .app).
        if any(part.endswith((".photoslibrary", ".app", ".bundle")) for part in p.parts):
            continue
        ext = p.suffix.lower()
        kind = "video" if ext in media.VIDEO_EXTS else "image" if ext in media.IMAGE_EXTS else None
        if kind:
            items.append({"path": p, "name": p.name, "kind": kind})
        if limit and len(items) >= limit:
            break
    return items


def taken_at(path: Path, kind: str) -> float:
    """When the shot was taken, falling back to the file's own timestamp."""
    if kind == "image":
        try:
            exif = Image.open(path).getexif()
            for tag in (36867, 36868, 306):  # DateTimeOriginal, DateTimeDigitized, DateTime
                raw = exif.get(tag)
                if raw:
                    return datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S").timestamp()
        except Exception:
            pass
    else:
        try:
            out = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format_tags=creation_time",
                 "-of", "default=nw=1:nk=1", str(path)],
                capture_output=True, text=True, timeout=30).stdout.strip()
            if out:
                return (datetime.fromisoformat(out.replace("Z", "+00:00"))
                        .astimezone(timezone.utc).timestamp())
        except Exception:
            pass
    return path.stat().st_mtime


def video_info(path: Path, tmp: Path):
    """A frame a third of the way in, the clip's length, the size it plays at, and whether it is HDR."""
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height,color_transfer:stream_side_data=rotation",
                            "-show_entries", "format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True).stdout
    try:
        info = json.loads(probe)
        stream = info["streams"][0]
        seconds = float(info["format"]["duration"])
        w, h = int(stream["width"]), int(stream["height"])
        # Scan every side_data entry, not just the first. An HDR clip lists colour side data as
        # well, and taking entry [0] read a 9:16 iPhone clip as 16:9 and laid it on its side.
        rot = next((abs(float(sd["rotation"]))
                    for sd in stream.get("side_data_list", []) or [] if "rotation" in sd), 0)
        if rot in (90, 270):
            w, h = h, w
        hlg = stream.get("color_transfer") in ("arib-std-b67", "smpte2084")
    except Exception:
        return None, 0.0, (0, 0), False
    out = tmp / f"frame-{abs(hash(str(path)))}.jpg"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{seconds / 3:.2f}", "-i", str(path),
                        "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2", str(out)],
                       capture_output=True)
    return (out if r.returncode == 0 and out.exists() else None), seconds, (w, h), hlg


def has_gain_map(path: Path) -> bool:
    """Whether a photo carries HDR, read from the header without decoding the image."""
    try:
        import Quartz
        from Foundation import NSURL
        src = Quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(str(path)), None)
        if src is None:
            return False
        for name in ("kCGImageAuxiliaryDataTypeHDRGainMap", "kCGImageAuxiliaryDataTypeISOGainMap"):
            kind = getattr(Quartz, name, None)
            if kind and Quartz.CGImageSourceCopyAuxiliaryDataInfoAtIndex(src, 0, kind):
                return True
    except Exception:
        pass
    return False


# ----------------------------------------------------------------- Apple Vision

def look_at(path: Path) -> dict:
    """What Vision makes of one image: labels, an aesthetics score, faces, and a feature print."""
    require()
    import Vision
    from Foundation import NSURL

    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
        NSURL.fileURLWithPath_(str(path)), None)
    classify = Vision.VNClassifyImageRequest.alloc().init()
    aesthetics = Vision.VNCalculateImageAestheticsScoresRequest.alloc().init()
    faces = Vision.VNDetectFaceRectanglesRequest.alloc().init()
    fingerprint = Vision.VNGenerateImageFeaturePrintRequest.alloc().init()
    ok, err = handler.performRequests_error_([classify, aesthetics, faces, fingerprint], None)
    if not ok:
        raise RuntimeError(f"Vision could not read {path.name}: {err}")
    labels = {o.identifier(): float(o.confidence())
              for o in (classify.results() or []) if o.confidence() > 0.2}
    score = (aesthetics.results() or [None])[0]
    obs = (fingerprint.results() or [None])[0]
    vec = np.frombuffer(bytes(obs.data()),
                        dtype=np.float32 if obs.elementType() == 1 else np.float64).astype(np.float32)
    return {"labels": labels,
            "aesthetics": float(score.overallScore()) if score else 0.0,
            "faces": len(faces.results() or []),
            "vector": vec / (np.linalg.norm(vec) or 1.0)}


def is_junk(item: dict) -> tuple[bool, str]:
    """True for screenshots and scans, but not for a photo that merely contains books or writing.

    A shelf of books scores 'document' highly and is a perfectly good photo, so paper-ish labels
    only count when nothing else in the frame scores higher and there is no face.
    """
    labels = item["labels"]
    for name in CERTAIN_JUNK:
        if labels.get(name, 0) > 0.45:
            return True, f"it is a {name.replace('_', ' ')}"
    paperish = max((labels.get(n, 0) for n in MAYBE_JUNK), default=0.0)
    if paperish < 0.6 or item["faces"]:
        return False, ""
    scene = max((c for lbl, c in labels.items() if lbl not in CERTAIN_JUNK | MAYBE_JUNK), default=0.0)
    return (True, "looks like a scan of a document") if scene < paperish else (False, "")


# ----------------------------------------------------------------- remembering what Vision said

def cache_key(p: Path) -> str:
    st = p.stat()
    return f"{p.name}|{st.st_size}|{int(st.st_mtime)}"


def load_cache(path: Path) -> dict:
    """Vision is the slow part and its answer only changes when the file does."""
    try:
        raw = json.loads(path.read_text())
    except Exception:
        return {}
    return raw.get("items", {}) if raw.get("version") == CACHE_VERSION else {}


def save_cache(path: Path, items: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": CACHE_VERSION, "items": items}))


def encode(it: dict) -> dict:
    d = {k: v for k, v in it.items() if k not in ("path", "vector", "px")}
    d["vector"] = [float(x) for x in it["vector"]]
    d["px"] = list(it["px"])
    return d


def decode(d: dict) -> dict:
    it = dict(d)
    it["vector"] = np.asarray(d["vector"], np.float32)
    it["px"] = tuple(d["px"])
    return it


def read_one(f: dict, tmp: Path) -> dict:
    """Everything the grouping needs to know about one file. Raises if it cannot be read."""
    if f["kind"] == "image":
        target, seconds, px, hlg = f["path"], 0.0, None, False
    else:
        target, seconds, px, hlg = video_info(f["path"], tmp)
    if target is None:
        raise ValueError("couldn't read it")
    it = {**f, **look_at(target),
          "taken_at": taken_at(f["path"], f["kind"]),
          "seconds": seconds, "hlg": hlg,
          "gainmap": f["kind"] == "image" and has_gain_map(f["path"])}
    with Image.open(target) as im:
        im = ImageOps.exif_transpose(im)
        it["px"] = px or (im.width, im.height)
    it["aspect"] = it["px"][0] / it["px"][1]
    return it

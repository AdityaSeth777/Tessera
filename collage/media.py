import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from functools import lru_cache
from fractions import Fraction
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps

from . import color, gainmap

pillow_heif.register_heif_opener()
Image.MAX_IMAGE_PIXELS = 400_000_000

ROOT = Path(__file__).resolve().parent.parent
# Installed copies (Homebrew, Mac app) keep data outside the read-only install folder.
WORKSPACE = Path(os.environ["TESSERA_HOME"]) if os.environ.get("TESSERA_HOME") else ROOT / "workspace"
MEDIA_DIR = WORKSPACE / "media"
CACHE_DIR = WORKSPACE / "cache"
INDEX = MEDIA_DIR / "index.json"

VIDEO_EXTS = {".mov", ".mp4", ".m4v", ".webm", ".mkv", ".avi", ".3gp"}
IMAGE_EXTS = {".heic", ".heif", ".hif", ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff",
              ".gif", ".bmp", ".avif"}

PREVIEW_EDGE = 2048
THUMB_EDGE = 400
PROXY_EDGE = 1280

_lock = threading.Lock()

try:
    import fcntl
except ImportError:  # not macOS/Linux
    fcntl = None


def _ensure_dirs():
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def load_index() -> dict:
    _ensure_dirs()
    if INDEX.exists():
        return json.loads(INDEX.read_text())
    return {}


def _save_index(idx: dict):
    # A temp file of its own, so a rename can't fail or clobber another writer even next to an older Tessera
    # that writes index.tmp without taking the lock.
    fd, tmp = tempfile.mkstemp(dir=MEDIA_DIR, prefix="index.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(idx, indent=1))
        os.replace(tmp, INDEX)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@contextmanager
def _index_lock():
    """Serialise index read-modify-write across threads and processes.

    The Homebrew CLI and the Mac app can share one library and run at the same time, so the
    threading lock alone isn't enough. flock is released automatically if a process dies.
    """
    with _lock:
        _ensure_dirs()
        if fcntl is None:
            yield
            return
        with open(INDEX.with_name("index.lock"), "a") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def get(media_id: str) -> dict | None:
    return load_index().get(media_id)


def media_dir(media_id: str) -> Path:
    return MEDIA_DIR / media_id


def source_path(meta: dict) -> Path:
    return media_dir(meta["id"]) / f"source{meta['ext']}"


def open_image(path: Path) -> Image.Image:
    img = Image.open(path)
    icc = img.info.get("icc_profile")
    nclx = img.info.get("nclx_profile")
    img = ImageOps.exif_transpose(img)
    if icc:
        img.info["icc_profile"] = icc
    if nclx:
        img.info["nclx_profile"] = nclx
    return img


def _preview_rgb(img: Image.Image, edge: int) -> Image.Image:
    im = color.to_target(img, "p3")
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    im.thumbnail((edge, edge), Image.LANCZOS)
    return im


def _save_preview(img: Image.Image, out: Path, edge: int, quality: int):
    _preview_rgb(img, edge).save(out, "JPEG", quality=quality, icc_profile=color.p3_icc_bytes(), optimize=True)


def _save_hdr_preview(img: Image.Image, gain: Image.Image, headroom: float, out: Path):
    """Preview as Ultra HDR JPEG so browsers on HDR screens show the highlight boost in the editor."""
    import numpy as np
    im = _preview_rgb(img, PREVIEW_EDGE)
    g = np.asarray(gain.resize((max(1, im.width // 2), max(1, im.height // 2)), Image.BILINEAR))
    gainmap.write_ultrahdr_jpeg(im, color.p3_icc_bytes(), gainmap.gain_to_log2(g, headroom), out, 90)


# ------------------------------------------------------------------ video

def ffprobe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def _rotation(stream: dict) -> int:
    for sd in stream.get("side_data_list", []) or []:
        if "rotation" in sd:
            return int(round(float(sd["rotation"])))
    rot = (stream.get("tags") or {}).get("rotate")
    return int(rot) if rot else 0


def _num(v) -> float:
    if isinstance(v, str) and "/" in v:
        n, d = v.split("/")
        return float(n) / float(d) if float(d) else 0.0
    return float(v or 0)


def _peak_from_side_data(items) -> float | None:
    cll = mdm = None
    for sd in items or []:
        kind = sd.get("side_data_type", "")
        if kind.startswith("Content light level") and _num(sd.get("max_content")) > 0:
            cll = _num(sd["max_content"])
        elif kind.startswith("Mastering display") and _num(sd.get("max_luminance")) > 0:
            mdm = _num(sd["max_luminance"])
    return cll or mdm


def _peak_luminance(path: Path, stream: dict) -> float | None:
    """HDR peak in nits from MaxCLL, else mastering-display max (stream-level, then first frame)."""
    peak = _peak_from_side_data(stream.get("side_data_list"))
    if peak:
        return peak
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+#1",
                              "-show_frames", "-print_format", "json", str(path)],
                             capture_output=True, text=True, timeout=30).stdout
        frames = json.loads(out).get("frames") or []
        return _peak_from_side_data(frames[0].get("side_data_list")) if frames else None
    except Exception:
        return None


def _scan_duration(path: Path) -> float:
    """Duration for containers that don't report one: last packet end time, else packets / frame rate."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets,avg_frame_rate,r_frame_rate:packet=pts_time,duration_time",
                          "-of", "json", str(path)], capture_output=True, text=True).stdout
    info = json.loads(out or "{}")
    end = 0.0
    for pk in info.get("packets", []):
        try:
            end = max(end, float(pk["pts_time"]) + float(pk.get("duration_time") or 0))
        except (KeyError, ValueError):
            continue
    st = (info.get("streams") or [{}])[0]
    try:
        fps = float(Fraction(st.get("avg_frame_rate") or "0/1")) or float(Fraction(st.get("r_frame_rate") or "0/1"))
        by_count = int(st.get("nb_read_packets") or 0) / fps if fps else 0.0
    except (ValueError, ZeroDivisionError):
        by_count = 0.0
    return max(end, by_count)


@lru_cache(maxsize=1)
def decodable_audio() -> frozenset:
    """Audio codecs this ffmpeg build can actually decode.

    iPhones recording Spatial Audio write two audio tracks: `apple_apac`, which ffmpeg has no
    decoder for, and a plain AAC fallback. ffmpeg picks the first one by default and fails, so
    every such video has to be told which track to read."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-decoders"], capture_output=True, text=True).stdout
    names = set()
    for line in out.splitlines():
        parts = line.split()
        # " A....D aac   AAC (Advanced Audio Coding)" -> flags start with A for audio
        if len(parts) >= 2 and parts[0].startswith("A") and parts[0].strip("A.DEFILSXZ") == "":
            names.add(parts[1])
    return frozenset(names)


def audio_track(streams) -> int | None:
    """Which audio track to read, counted among audio streams, or None if none can be decoded."""
    usable = decodable_audio()
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    for i, s in enumerate(audio):
        if not usable or s.get("codec_name") in usable:
            return i
    return None


def probe_video(path: Path) -> dict:
    info = ffprobe(path)
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    if v is None:
        raise ValueError("No video stream found")
    track = audio_track(info["streams"])
    w, h = int(v["width"]), int(v["height"])
    sar = v.get("sample_aspect_ratio")
    if sar and sar not in ("0:1", "1:1", "N/A"):
        n, d = (int(x) for x in sar.split(":"))
        if n and d:
            w = round(w * n / d)
    rot = _rotation(v)
    if abs(rot) % 180 == 90:
        w, h = h, w
    duration = float(v.get("duration") or info["format"].get("duration") or 0) or _scan_duration(path)
    try:
        fps = float(Fraction(v.get("avg_frame_rate") or "30/1"))
    except (ZeroDivisionError, ValueError):
        fps = 30.0
    matrix = (v.get("color_space") or "").lower()
    raw_prim = v.get("color_primaries") or ("bt2020" if matrix.startswith("bt2020") else None)
    prim = color.normalize_primaries(raw_prim)
    trc = color.normalize_transfer(v.get("color_transfer"))
    if matrix not in ("bt709", "bt2020nc", "bt2020c", "smpte170m", "bt470bg"):
        matrix = "bt2020" if prim == "bt2020" else "bt709"
    elif matrix.startswith("bt2020"):
        matrix = "bt2020"
    return {
        "peak": _peak_luminance(path, v) if trc != "sdr" else None,
        "width": w, "height": h, "duration": duration, "fps": fps or 30.0,
        "hasAudio": track is not None, "audioTrack": track or 0, "primaries": prim, "transfer": trc,
        "matrix": matrix, "range": "pc" if v.get("color_range") == "pc" else "tv",
        "codec": v.get("codec_name"),
    }


def video_rgb_filters(meta: dict, target: str) -> str:
    """Filter chain: decoded video -> 16-bit RGB in the target working space."""
    chain = [f"scale=in_color_matrix={meta['matrix']}:in_range={meta['range']}", "format=rgb48le"]
    if color.needs_lut(meta["primaries"], meta["transfer"], target):
        lut = color.lut_path(CACHE_DIR, meta["primaries"], meta["transfer"], target, meta.get("peak"))
        chain.append(f"lut3d=file='{lut}':interp=tetrahedral")
    return ",".join(chain)


def extract_frame(meta: dict, t: float, target: str) -> Image.Image:
    """Grab one frame as an RGB PIL image whose pixels are in the target space."""
    t = max(0.0, min(t, max(meta["duration"] - 0.05, 0)))
    cmd = [
        "ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(source_path(meta)),
        "-frames:v", "1", "-vf", video_rgb_filters(meta, target) + ",format=rgb24",
        "-f", "image2pipe", "-vcodec", "png", "-",
    ]
    data = subprocess.run(cmd, capture_output=True, check=True).stdout
    from io import BytesIO
    img = Image.open(BytesIO(data))
    img.load()
    img.info["icc_profile"] = color.icc_bytes(target)
    return img


def _make_proxy(meta: dict, out: Path):
    w, h = meta["width"], meta["height"]
    scale = min(1.0, PROXY_EDGE / max(w, h))
    pw, ph = max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)
    vf = (video_rgb_filters(meta, "srgb")
          + f",scale={pw}:{ph}:flags=bicubic:out_color_matrix=bt709:out_range=tv,format=yuv420p")
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-i", str(source_path(meta)), "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-movflags", "+faststart",
    ]
    # Map explicitly: the default pick can land on a track ffmpeg cannot decode (see decodable_audio).
    cmd += (["-map", "0:v:0", "-map", f"0:a:{meta.get('audioTrack', 0)}", "-c:a", "aac", "-b:a", "128k"]
            if meta["hasAudio"] else ["-map", "0:v:0", "-an"])
    subprocess.run(cmd + [str(out)], check=True, capture_output=True)


# ------------------------------------------------------------------ ingest

def ingest(upload_path: Path, original_name: str) -> dict:
    _ensure_dirs()
    ext = Path(original_name).suffix.lower() or ".bin"
    mid = uuid.uuid4().hex[:12]
    d = media_dir(mid)
    d.mkdir(parents=True)
    src = d / f"source{ext}"
    shutil.move(str(upload_path), src)
    meta = {"id": mid, "name": original_name, "ext": ext, "added": time.time()}
    try:
        if ext in VIDEO_EXTS:
            meta.update(kind="video", **probe_video(src))
            frame = extract_frame(meta, min(0.5, meta["duration"] / 2), "p3")
            _save_preview(frame, d / "preview.jpg", PREVIEW_EDGE, 88)
            _save_preview(frame, d / "thumb.jpg", THUMB_EDGE, 80)
            _make_proxy(meta, d / "proxy.mp4")
            meta["space"] = {"hlg": "HDR (HLG)", "pq": "HDR (PQ)"}.get(meta["transfer"]) or (
                "Display P3" if meta["primaries"] == "p3" else
                "BT.2020" if meta["primaries"] == "bt2020" else "BT.709")
            meta["wide"] = meta["primaries"] != "bt709" or meta["transfer"] != "sdr"
        else:
            img = open_image(src)
            meta.update(kind="image", width=img.width, height=img.height,
                        space=color.describe_space(img), wide=color.is_wide_gamut(img))
            # iPhones put the same gain map in "_Original.jpg" exports as in the HEIC original.
            gm = (gainmap.read_apple_gainmap(src)
                  if ext in (".heic", ".heif", ".hif", ".jpg", ".jpeg") else None)
            if gm:
                gimg, headroom = gm
                gimg.save(d / "gainmap.png")
                meta.update(gainmap=True, headroom=headroom)
                _save_hdr_preview(img, gimg, headroom, d / "preview.jpg")
            else:
                _save_preview(img, d / "preview.jpg", PREVIEW_EDGE, 90)
            _save_preview(img, d / "thumb.jpg", THUMB_EDGE, 82)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    meta["aspect"] = meta["width"] / meta["height"]
    with _index_lock():
        idx = load_index()
        idx[mid] = meta
        _save_index(idx)
    return meta


def delete(media_id: str):
    with _index_lock():
        idx = load_index()
        if idx.pop(media_id, None) is not None:
            _save_index(idx)
    shutil.rmtree(media_dir(media_id), ignore_errors=True)


def has_gainmap(meta: dict) -> bool:
    """Only trust gain maps that were extracted (older imports may carry the flag without the file)."""
    return bool(meta.get("gainmap") and meta.get("headroom")
                and (media_dir(meta["id"]) / "gainmap.png").exists())


def public(meta: dict) -> dict:
    base = f"/m/{meta['id']}"
    out = {k: meta[k] for k in ("id", "kind", "name", "ext", "width", "height", "aspect")}
    out.update(space=meta.get("space"), wide=meta.get("wide", False),
               gainmap=has_gainmap(meta), headroom=meta.get("headroom") if has_gainmap(meta) else None,
               preview=f"{base}/preview.jpg", thumb=f"{base}/thumb.jpg")
    if meta["kind"] == "video":
        out.update(duration=meta["duration"], hasAudio=meta["hasAudio"], fps=meta["fps"],
                   proxy=f"{base}/proxy.mp4")
    return out

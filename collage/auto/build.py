"""Filling, importing and rendering the slides.

Instagram crops a slide whose shape falls outside 3:4 .. 1.91:1, so a photo that cannot reach the
edges of its cell has to be padded rather than cut. The padding is a blurred, zoomed copy of the
photo itself: nothing is cropped, and the bars stop being bars.

The grouping already works hard to avoid needing this at all -- most slides come out with none.
What is left is the shapes nothing in the folder could complete.
"""

import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from .. import color, gainmap, layout, media, render
from . import IG_MAX_VIDEO_SECS, IG_WIDTH, MAX_LONG_EDGE, STATUS_LONG_EDGE
from .plan import PADDING, STYLE


def _pad_into(im: Image.Image, out_w: int, out_h: int, sigma: float) -> Image.Image:
    """Centre `im` in an out_w x out_h frame, backed by a blurred, zoomed copy of itself."""
    canvas = ImageOps.fit(im, (out_w, out_h), method=Image.LANCZOS).filter(
        ImageFilter.GaussianBlur(sigma))
    fitted = im.copy()
    fitted.thumbnail((out_w, out_h), Image.LANCZOS)
    canvas.paste(fitted, ((out_w - fitted.width) // 2, (out_h - fitted.height) // 2))
    return canvas


def pad_photo(src: Path, out_w: int, out_h: int, dest: Path) -> Path:
    """Blurred fill for a photo, carrying its HDR gain map through rather than flattening it.

    The gain map is padded with the same geometry as the photo, so the blurred surround keeps the
    brightness of the part of the shot it was zoomed from instead of going flat SDR. Tessera used
    to skip HDR photos here to protect their gain maps, which meant the best photos in a folder
    were the only ones left sitting in black bars.
    """
    with Image.open(src) as raw:
        base = ImageOps.exif_transpose(raw).convert("RGB")
        icc = raw.info.get("icc_profile")
    sigma = max(6, min(out_w, out_h) / 22)
    padded = _pad_into(base, out_w, out_h, sigma)

    gm = gainmap.read_apple_gainmap(src)
    if gm and gainmap.apple_writer_available():
        gain, headroom = gm
        gain = gain.convert("L")
        if gain.size != base.size:
            gain = gain.resize(base.size, Image.LANCZOS)   # same geometry in, same geometry out
        log2 = gainmap.gain_to_log2(
            np.asarray(_pad_into(gain, out_w, out_h, sigma), np.float32), headroom)
        out = dest.with_suffix(".heic")
        try:
            if gainmap.write_apple_heic(color.to_target(padded, "p3"), log2, out, quality=95):
                return out
        except Exception:
            pass
        out.unlink(missing_ok=True)

    out = dest.with_suffix(".jpg")
    padded.save(out, quality=97, subsampling=0, **({"icc_profile": icc} if icc else {}))
    return out


def pad_clip(src: Path, out_w: int, out_h: int, dest: Path, hlg: bool) -> Path | None:
    """The same fill for a clip, done by ffmpeg, keeping HLG so a 4K HDR recording stays HDR."""
    out_w, out_h = max(2, out_w // 2 * 2), max(2, out_h // 2 * 2)
    sigma = max(8, round(min(out_w, out_h) / 26))
    chain = (f"[0:v]split=2[a][b];"
             f"[a]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
             f"crop={out_w}:{out_h},gblur=sigma={sigma}[bg];"
             f"[b]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
    if hlg:
        chain += (",format=yuv420p10le,setparams=color_primaries=bt2020:"
                  "color_trc=arib-std-b67:colorspace=bt2020nc")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex", chain, "-an"]
    cmd += (["-c:v", "libx265", "-tag:v", "hvc1", "-crf", "20"] if hlg
            else ["-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p"])
    if subprocess.run(cmd + [str(dest)], capture_output=True).returncode != 0:
        return None
    return dest


def blurred_fill(src: Path, kind: str, out_w: int, out_h: int, dest: Path, hlg: bool) -> Path | None:
    if kind == "video":
        return pad_clip(src, out_w, out_h, dest, hlg)
    return pad_photo(src, out_w, out_h, dest)


# ----------------------------------------------------------------- sizing

def full_quality_width(plan: dict, source: dict) -> int:
    """The widest canvas at which no photo is enlarged past its own pixels.

    A status stops at STATUS_LONG_EDGE: the apps shrink it to a phone screen anyway.
    """
    longest = STATUS_LONG_EDGE if plan.get("status") else MAX_LONG_EDGE
    a = plan["aspect"][0]
    limit = float("inf")
    for tile in plan["tiles"]:
        px = source.get(tile["mediaId"])
        if not px:
            continue          # an edit brought in a photo this slide didn't start with
        sw, sh = px
        # Scale per pixel of canvas width. Filling a cell enlarges a photo more than fitting in it.
        pick = max if tile.get("fit") == "cover" else min
        k = pick(tile["w"] / sw, tile["h"] / (a * sh)) * (tile.get("zoom") or 1)
        if k > 0:
            limit = min(limit, 1.0 / k)
    return int(max(IG_WIDTH, min(longest * min(1.0, a), limit)))


# ----------------------------------------------------------------- importing

def import_slides(slides, plans, scratch: Path, video_width: int = IG_WIDTH,
                  fill: bool = True, on_file=None) -> list[tuple[str, str]]:
    """Fill each photo to the cell it will sit in, then import it into the library.

    The fill has to happen before the import, because a photo is padded to the shape of one
    particular cell: move it to another cell later and it would be matted a second time.

    Originals are copied, never moved, and never written to. Returns whatever could not be read.
    """
    broken = []
    for slide, plan in zip(slides, plans):
        ratio = plan["aspect"][0]
        width = full_quality_width(plan, {m["pid"]: m["px"] for m in slide["members"]})
        if slide["kind"] == "video":
            width = min(width, video_width)   # Instagram resizes video to 1080 anyway
        canvas_w, canvas_h = width, width / ratio
        for m in list(slide["members"]):
            tile = next(t for t in plan["tiles"] if t["mediaId"] == m["pid"])
            cell_w, cell_h = tile["w"] * canvas_w, tile["h"] * canvas_h
            use, name = m["path"], m["path"].name
            if fill and tile["fit"] == "contain" and abs(math.log(m["aspect"] / (cell_w / cell_h))) > 0.03:
                dest = scratch / f"fill-{m['pid']}{'.mov' if m['kind'] == 'video' else '.jpg'}"
                made = blurred_fill(m["path"], m["kind"], round(cell_w), round(cell_h),
                                    dest, m.get("hlg", False))
                if made:
                    use, name = made, f"{m['path'].stem}-filled{made.suffix}"
            copy = scratch / f"in-{m['pid']}{use.suffix}"
            shutil.copy2(use, copy)
            try:
                meta = media.ingest(copy, name)
            except Exception as e:
                reason = str(e).splitlines()[0][:120]
                broken.append((m["path"].name, reason))
                slide["members"].remove(m)
                plan["tiles"] = [t for t in plan["tiles"] if t["mediaId"] != m["pid"]]
                copy.unlink(missing_ok=True)
                if on_file:
                    on_file(m, None, reason)
                continue
            m["id"] = meta["id"]
            m["filled"] = use is not m["path"]
            m["hdr"] = bool(meta.get("gainmap")) or meta.get("transfer") in ("hlg", "pq")
            for t in plan["tiles"]:
                if t["mediaId"] == m["pid"]:
                    t["mediaId"] = meta["id"]
            if on_file:
                on_file(m, meta, None)
    return broken


# ----------------------------------------------------------------- rendering

def payload_for(plan: dict) -> dict:
    """The document Tessera's editor and exporter both speak."""
    return {"canvas": {"aspect": plan["aspect"], "bg": PADDING}, "time": 0, "tiles": plan["tiles"]}


def editor_state(slide: dict, plan: dict) -> dict:
    """A planned slide as an editor document, so it can be opened and changed like any collage.

    The renderer wants flat rectangles; the editor wants the tree they came from, so that moving
    one photo re-flows its neighbours instead of leaving a hole. Both come out of the same plan.
    """
    by_pid = {m["pid"]: m for m in slide["members"] if m.get("id")}
    placed = {t["mediaId"]: t for t in plan["tiles"]}

    def crop(pid):
        t = placed.get(by_pid[pid]["id"], {})
        return {"fit": t.get("fit", "contain"), "zoom": t.get("zoom", 1),
                "panX": t.get("panX", 0), "panY": t.get("panY", 0)}

    tiles = {pid: {"id": pid, "mediaId": by_pid[pid]["id"], **crop(pid), "floating": False, "rect": None, "rotation": 0,
                   "z": 0, "start": 0, "audio": False}
             for pid in layout.leaves(plan["tree"]) if pid in by_pid}
    return {"canvas": {"format": "custom", "aspect": list(plan["aspect"]), "bg": PADDING},
            "style": dict(STYLE), "keepOrder": True, "zTop": 0,
            "tiles": tiles, "tree": layout.clone(plan["tree"])}


def render_slide(slide, plan, out_dir: Path, index: int, log_dir: Path,
                 video_width: int = IG_WIDTH, payload: dict | None = None) -> dict:
    """Render one slide at the largest size that enlarges nothing, and report what came out.

    `payload` replaces the planned arrangement with one the editor saved, which may have moved,
    resized, cropped or removed tiles. The size is worked out from whichever is being rendered,
    so an edit that scales a photo up is still never enlarged past its own pixels.
    """
    payload = payload or payload_for(plan)
    ratio = payload["canvas"]["aspect"][0] / payload["canvas"]["aspect"][1]
    hdr = any(m.get("hdr") for m in slide["members"])
    width = full_quality_width({"aspect": [ratio, 1], "tiles": payload["tiles"],
                                "status": plan.get("status")},
                               {m["id"]: m["px"] for m in slide["members"]})
    if slide["kind"] == "video":
        width = min(width, video_width)
    long_edge = round(width if ratio >= 1 else width / ratio)

    render.EXPORT_DIR = out_dir
    if slide["kind"] == "video":
        # HLG keeps the HDR the iPhone recorded. Silent, because music is added when posting.
        fmt, ext = ("mov-hevc-hlg", ".mov") if hdr else ("mp4-h264", ".mp4")
        out = out_dir / f"slide-{index:02d}{ext}"
        secs = min(max(m["seconds"] for m in slide["members"]), IG_MAX_VIDEO_SECS)
        render.render_video(payload, fmt, long_edge,
                            {"fps": 30, "durationMode": "custom", "customDuration": secs,
                             "audio": False, "crf": 20},
                            out, lambda _p: None, log_dir / f"slide-{index:02d}.log")
    else:
        # Ultra HDR where a photo carries a gain map; Tessera writes a plain JPEG by itself when
        # there turns out to be no HDR boost worth keeping.
        out = out_dir / f"slide-{index:02d}.jpg"
        render.export_still(payload, "jpeg-p3-hdr" if hdr else "jpeg-p3", long_edge, 95,
                            out, lambda _p: None)
    return {"file": out, "long_edge": long_edge, "hdr": hdr, "aspect": ratio,
            "bytes": out.stat().st_size}


def clear_old_slides(out_dir: Path) -> None:
    """A shorter run, or a slide that changes from photo to clip, must not leave last time's file
    sitting in the folder looking current."""
    for old in out_dir.glob("slide-*"):
        if old.is_file():
            old.unlink()

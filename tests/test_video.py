import json
import subprocess

import numpy as np
import pytest

from collage import media, render
from conftest import needs_ffmpeg

SIZE = 64
FPS = 30


def _encode(frames: np.ndarray, out, *args):
    n, h, w = frames.shape
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}",
           "-r", str(FPS), "-i", "-", *args, str(out)]
    subprocess.run(cmd, input=frames.tobytes(), check=True)


def _ramp(n, step=3):
    assert 20 + step * (n - 1) <= 255
    return np.stack([np.full((SIZE, SIZE), 20 + step * i, np.uint8) for i in range(n)])


def _register_video(mid, src_name, frames, *enc_args):
    d = media.media_dir(mid)
    d.mkdir(parents=True)
    ext = "." + src_name.rsplit(".", 1)[1]
    src = d / f"source{ext}"
    _encode(frames, src, *enc_args)
    meta = {"id": mid, "name": src_name, "ext": ext, "kind": "video", **media.probe_video(src)}
    meta["aspect"] = meta["width"] / meta["height"]
    idx = media.load_index()
    idx[mid] = meta
    media._save_index(idx)
    return meta


BITS = 8


def _barcode(n):
    """Frame i shows i in binary as 8 vertical stripes, so color conversion can't change which frame it reads as."""
    w = SIZE // BITS
    frames = np.zeros((n, SIZE, SIZE), np.uint8)
    for i in range(n):
        for b in range(BITS):
            frames[i, :, b * w:(b + 1) * w] = 220 if (i >> b) & 1 else 30
    return frames


def _decode_barcode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, SIZE, SIZE)
    w = SIZE // BITS
    bits = np.stack([frames[:, 8:56, b * w + 2:(b + 1) * w - 2].mean(axis=(1, 2)) > 125 for b in range(BITS)], 1)
    return (bits * (1 << np.arange(BITS))).sum(1)


def _full_tile(mid, start):
    return {"mediaId": mid, "x": 0, "y": 0, "w": 1, "h": 1, "radius": 0, "rotation": 0, "fit": "cover",
            "zoom": 1, "panX": 0, "panY": 0, "start": start, "audio": False}


@needs_ffmpeg
@pytest.mark.parametrize("start_frame", [0, 27])
def test_frame_accurate_loop(tmp_path, start_frame):
    """Keyframes every 30 frames; a tile starting at frame 27 must play 27..59 and loop back to 27 exactly."""
    _register_video("code", "code.mp4", _barcode(60),
                    "-c:v", "libx264", "-g", "30", "-keyint_min", "30", "-sc_threshold", "0",
                    "-pix_fmt", "yuv420p", "-crf", "12")
    payload = {"canvas": {"aspect": [1, 1], "bg": "#000000"}, "tiles": [_full_tile("code", start_frame / FPS)]}
    out = tmp_path / "loop.mp4"
    info = render.render_video(payload, "mp4-h264", SIZE,
                               {"durationMode": "custom", "customDuration": 4, "fps": FPS, "audio": False},
                               out, lambda p: None, tmp_path / "export.log")
    assert info["duration"] == 4

    got = _decode_barcode(out)
    assert len(got) == 4 * FPS
    expected = start_frame + np.arange(len(got)) % (60 - start_frame)
    assert got.tolist() == expected.tolist()
    assert not any(p.name.startswith("collage_") for p in media.CACHE_DIR.iterdir())


@needs_ffmpeg
@pytest.mark.parametrize("name, args, expected", [
    ("clip.mp4", ("-c:v", "libx264", "-pix_fmt", "yuv420p"), 3.0),
    ("clip.h264", ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-f", "h264"), 3.6),
])
def test_duration_probe(name, args, expected):
    meta = _register_video("d" + name.replace(".", ""), name, _ramp(90, step=2), *args)
    assert meta["duration"] == pytest.approx(expected, abs=0.05)


@needs_ffmpeg
def test_duration_probe_webm():
    try:
        meta = _register_video("dwebm", "clip.webm", _ramp(90, step=2), "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p")
    except subprocess.CalledProcessError:
        pytest.skip("ffmpeg built without libvpx")
    assert meta["duration"] == pytest.approx(3.0, abs=0.05)


@needs_ffmpeg
def test_probe_reports_sdr_bt709():
    meta = _register_video("probe", "p.mp4", _ramp(30), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709")
    assert (meta["width"], meta["height"]) == (SIZE, SIZE)
    assert meta["primaries"] == "bt709" and meta["transfer"] == "sdr"
    assert meta["hasAudio"] is False and meta["fps"] == pytest.approx(FPS)


def test_failed_export_leaves_no_temp_folders(tmp_path):
    media._ensure_dirs()
    meta = {"id": "ghost", "name": "ghost.mp4", "ext": ".mp4", "kind": "video", "width": SIZE, "height": SIZE,
            "aspect": 1.0, "duration": 2.0, "fps": FPS, "hasAudio": False, "primaries": "bt709",
            "transfer": "sdr", "matrix": "bt709", "range": "tv", "peak": None}
    media._save_index({"ghost": meta})
    payload = {"canvas": {"aspect": [1, 1], "bg": "#000000"}, "tiles": [_full_tile("ghost", 0)]}
    with pytest.raises(Exception):
        render.render_video(payload, "mp4-h264", SIZE, {"durationMode": "custom", "customDuration": 1},
                            tmp_path / "fail.mp4", lambda p: None, tmp_path / "fail.log")
    assert not any(p.name.startswith("collage_") for p in media.CACHE_DIR.iterdir())


# ---------------------------------------------------------------- audio track choice

@needs_ffmpeg
def test_ffmpeg_decoder_list_is_read():
    decoders = media.decodable_audio()
    assert "aac" in decoders and "pcm_s16le" in decoders
    assert "h264" not in decoders  # video decoders must not leak into the audio list


@pytest.mark.parametrize("codecs, want", [
    (["apple_apac", "aac"], 1),   # iPhone Spatial Audio: the first track cannot be decoded
    (["aac"], 0),
    (["aac", "apple_apac"], 0),
    ([], None),
    (["apple_apac"], None),       # nothing usable: treat the video as silent rather than failing
])
def test_audio_track_skips_what_ffmpeg_cannot_decode(monkeypatch, codecs, want):
    monkeypatch.setattr(media, "decodable_audio", lambda: frozenset({"aac", "pcm_s16le", "mp3"}))
    streams = [{"codec_type": "video", "codec_name": "hevc"}]
    streams += [{"codec_type": "audio", "codec_name": c} for c in codecs]
    streams += [{"codec_type": "data", "codec_name": "unknown"}]
    assert media.audio_track(streams) == want

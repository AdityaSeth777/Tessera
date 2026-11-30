"""Files the Homebrew CLI and the Mac app share (settings.json, the media index, the LUT cache) stay intact when
both write at once."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from collage import color, media, settings

ROOT = Path(__file__).resolve().parent.parent

SAVER = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    from collage import settings
    tag, count, start_flag, out = sys.argv[2], int(sys.argv[3]), Path(sys.argv[4]), sys.argv[5]
    while not start_flag.exists():
        time.sleep(0.005)
    for i in range(count):
        # Each process owns one key; a lost update would drop another process's last value.
        settings.save({"exportDir": f"{out}/{tag}" if i % 2 else f"{out}/{tag}-alt", "autoUpdateCheck": i % 2 == 0})
    print("ok")
""")


@pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")
def test_concurrent_saves_from_several_processes(tmp_path):
    home = tmp_path / "home"
    flag = tmp_path / "go"
    env = {**os.environ, "TESSERA_HOME": str(home), "TESSERA_INSTALL": "homebrew", "HOME": str(tmp_path)}
    procs = [subprocess.Popen([sys.executable, "-c", SAVER, str(ROOT), f"p{i}", "150", str(flag), str(tmp_path / "x")],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) for i in range(3)]
    flag.touch()
    for p in procs:
        out, err = p.communicate(timeout=120)
        assert p.returncode == 0 and out.strip() == "ok", err
    json.loads((home / "settings.json").read_text())  # complete, valid JSON
    assert not list(home.glob("*.tmp"))  # no temp files left behind


def test_save_leaves_no_temp_and_keeps_other_keys(tmp_path):
    settings.save({"autoUpdateCheck": True})
    settings.save({"exportDir": str(tmp_path / "e")})
    s = settings.load()
    assert s["autoUpdateCheck"] is True and s["exportDir"] == str(tmp_path / "e")
    assert not list(media.WORKSPACE.glob("*.tmp"))


def test_save_index_ignores_old_shared_temp_name():
    """An older Tessera (0.2.0) writes media/index.tmp without the lock; the new code must not depend on that name."""
    media._ensure_dirs()
    (media.MEDIA_DIR / "index.tmp").mkdir()  # whatever is there can't break this writer
    media._save_index({"a": {"id": "a"}})
    assert json.loads(media.INDEX.read_text()) == {"a": {"id": "a"}}
    assert [p.name for p in media.MEDIA_DIR.glob("*.tmp")] == ["index.tmp"]


def test_lut_written_whole_by_rename(tmp_path, monkeypatch):
    renamed = []
    real = os.replace
    monkeypatch.setattr(color.os, "replace", lambda a, b: renamed.append((Path(a).parent, Path(b))) or real(a, b))
    p = color.lut_path(tmp_path, "p3", "sdr", "srgb")
    assert renamed == [(tmp_path, p)] and p.read_text().startswith("LUT_3D_SIZE 33\n")
    assert not list(tmp_path.glob("*.tmp"))
    assert color.lut_path(tmp_path, "p3", "sdr", "srgb") == p and len(renamed) == 1  # cached


@pytest.mark.parametrize("folder", ["Evil.app", "Thing.bundle/inside", "Kit.framework"])
def test_package_folders_rejected(tmp_path, folder):
    with pytest.raises(ValueError, match="regular folder"):
        settings.save({"exportDir": str(tmp_path / folder)})

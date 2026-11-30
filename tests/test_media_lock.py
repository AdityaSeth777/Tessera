"""The media index survives two Tessera processes (Homebrew CLI + Mac app) writing to one library at once."""

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(os.name != "posix", reason="flock is POSIX-only")

# Each worker ingests real (tiny) images and deletes every third one. load_index() is slowed down so that,
# without the cross-process lock, the read-modify-write windows overlap and entries get lost.
WORKER = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    from PIL import Image
    from collage import media

    tag, count, start_flag, scratch = sys.argv[2], int(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5])
    real_load = media.load_index
    def slow_load():
        idx = real_load()
        time.sleep(0.01)
        return idx
    media.load_index = slow_load

    while not start_flag.exists():
        time.sleep(0.005)
    kept, deleted = [], []
    for i in range(count):
        p = scratch / f"{tag}-{i}.png"
        Image.new("RGB", (8, 8), (i * 7 % 256, 0, 0)).save(p)
        meta = media.ingest(p, p.name)
        (deleted if i % 3 == 2 else kept).append(meta["id"])
        if i % 3 == 2:
            media.delete(meta["id"])
    print(" ".join(kept))
    print(" ".join(deleted))
""")


def test_concurrent_processes_never_lose_entries(tmp_path):
    home, scripts, start = tmp_path / "home", tmp_path / "scripts", tmp_path / "go"
    scripts.mkdir()
    worker = scripts / "worker.py"
    worker.write_text(WORKER)
    env = {**os.environ, "TESSERA_HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    count = 18
    procs = []
    for tag in ("cli", "app", "third"):
        scratch = tmp_path / f"in-{tag}"
        scratch.mkdir()
        procs.append(subprocess.Popen([sys.executable, str(worker), str(ROOT), tag, str(count), str(start), str(scratch)],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env))
    time.sleep(0.5)  # let all workers import and wait at the start line
    start.touch()
    kept, deleted = set(), set()
    for p in procs:
        out, err = p.communicate(timeout=120)
        assert p.returncode == 0, err
        lines = out.splitlines()
        kept.update(lines[0].split())
        deleted.update(lines[1].split())

    index = json.loads((home / "media" / "index.json").read_text())
    assert len(kept) == 3 * 12 and len(deleted) == 3 * 6
    assert set(index) == kept
    assert (home / "media" / "index.lock").exists()


def test_index_lock_blocks_other_processes_until_released():
    from collage import media
    lock = media.INDEX.with_name("index.lock")
    code = ("import fcntl, sys; f = open(sys.argv[1]); "
            "fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB); print('got it')")

    def try_lock():
        return subprocess.run([sys.executable, "-c", code, str(lock)], capture_output=True, text=True, timeout=10)

    with media._index_lock():
        assert try_lock().returncode != 0  # held: another process can't take it
    r = try_lock()
    assert r.stdout.strip() == "got it", r.stderr

"""collage/layout.py and static/js/layout.js must lay a collage out identically.

The browser uses the JS copy to show you a slide; the server and `tessera auto` use the Python
copy to render it. If they ever disagree, a slide looks one way on screen and comes out another
way in the file, which is the kind of bug nobody thinks to check for. So rather than trusting the
port, these tests run both over the same inputs and compare the numbers.

Skipped when Node is not installed; the port is still exercised by the other tests.
"""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from collage import layout

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "static" / "js" / "layout.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")

# Run the JS engine over the same inputs and print what it got.
DRIVER = r"""
import { pathToFileURL } from 'node:url';
const L = await import(pathToFileURL(process.argv[2]).href);
const jobs = JSON.parse(process.argv[3]);
const out = [];
for (const job of jobs) {
  const { n, aspects, canvas, style, W, H, pick } = job;
  const ids = aspects.map((_, i) => `t${i}`);
  const aspectOf = (id) => aspects[Number(String(id).slice(1))];
  const tpls = L.templates(n);
  const tpl = tpls[pick % tpls.length];
  const tree = L.relabel(tpl, ids);
  const natural = L.fitSizes(tree, aspectOf);
  const tiles = Object.fromEntries(ids.map((id) => [id, {
    id, mediaId: id, fit: 'contain', zoom: 1, panX: 0, panY: 0,
    floating: false, rect: null, rotation: 0, z: 0, start: 0, audio: false,
  }]));
  const laid = L.computeLayout({ canvas: { aspect: canvas }, style, tiles, tree }, W, H);
  out.push({
    templateCount: tpls.length,
    natural,
    leaves: L.leaves(tree),
    rects: laid.items.map((i) => [i.tile.id, i.rect.x, i.rect.y, i.rect.w, i.rect.h, i.radius]),
  });
}
process.stdout.write(JSON.stringify(out));
"""


def _run_js(jobs, tmp_path):
    driver = tmp_path / "driver.mjs"
    driver.write_text(DRIVER)
    r = subprocess.run(["node", str(driver), str(JS), json.dumps(jobs)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def _run_py(job):
    n, aspects = job["n"], job["aspects"]
    ids = [f"t{i}" for i in range(len(aspects))]

    def aspect_of(tile_id):
        return aspects[int(str(tile_id)[1:])]

    tpls = layout.templates(n)
    tpl = tpls[job["pick"] % len(tpls)]
    tree = layout.relabel(tpl, ids)
    natural = layout.fit_sizes(tree, aspect_of)
    tiles = {i: {"id": i, "mediaId": i, "fit": "contain", "zoom": 1, "panX": 0, "panY": 0,
                 "floating": False, "rect": None, "rotation": 0, "z": 0, "start": 0, "audio": False}
             for i in ids}
    laid = layout.compute_layout({"style": job["style"], "tiles": tiles, "tree": tree},
                                 job["W"], job["H"])
    return {
        "templateCount": len(tpls),
        "natural": natural,
        "leaves": layout.leaves(tree),
        "rects": [[i["tile"]["id"], i["rect"]["x"], i["rect"]["y"], i["rect"]["w"], i["rect"]["h"],
                   i["radius"]] for i in laid["items"]],
    }


STYLE = {"shape": "rounded", "radius": 0.025, "gap": 0.012, "margin": 0.025}


def _jobs():
    rng = random.Random(20261204)
    jobs = []
    # the shapes a phone actually produces, plus awkward ones
    pool = [0.5625, 0.75, 1.0, 1.3333, 1.7778, 1.91, 0.4, 2.4]
    for n in range(1, 9):
        for pick in range(6):
            jobs.append({
                "n": n,
                "aspects": [rng.choice(pool) for _ in range(n)],
                "canvas": [0.75, 1], "style": STYLE, "W": 1500, "H": 2000, "pick": pick,
            })
    # a square canvas and a wide one, since margin and gap scale off the short edge
    for W, H in ((1200, 1200), (2000, 1047)):
        for n in (2, 4, 6):
            jobs.append({"n": n, "aspects": [rng.choice(pool) for _ in range(n)],
                         "canvas": [W / H, 1], "style": STYLE, "W": W, "H": H, "pick": 1})
    return jobs


def test_template_sets_are_the_same_size(tmp_path):
    """templates() de-duplicates by serialising trees; the two must not keep different sets."""
    jobs = [{"n": n, "aspects": [1.0] * n, "canvas": [0.75, 1], "style": STYLE,
             "W": 1500, "H": 2000, "pick": 0} for n in range(1, 11)]
    for job, js in zip(jobs, _run_js(jobs, tmp_path)):
        assert _run_py(job)["templateCount"] == js["templateCount"], f"n={job['n']}"


def test_natural_aspect_and_rects_match(tmp_path):
    jobs = _jobs()
    for job, js in zip(jobs, _run_js(jobs, tmp_path)):
        py = _run_py(job)
        where = f"n={job['n']} pick={job['pick']} aspects={job['aspects']}"
        assert py["leaves"] == js["leaves"], where
        assert py["natural"] == pytest.approx(js["natural"], rel=1e-12), where
        assert len(py["rects"]) == len(js["rects"]) == job["n"], where
        for a, b in zip(py["rects"], js["rects"]):
            assert a[0] == b[0], where
            for x, y in zip(a[1:], b[1:]):
                assert x == pytest.approx(y, rel=1e-9, abs=1e-9), where


def test_circle_and_rect_shapes_match(tmp_path):
    jobs = []
    for shape in ("rect", "circle", "rounded"):
        style = {**STYLE, "shape": shape}
        jobs.append({"n": 4, "aspects": [0.75, 1.3333, 0.5625, 1.0], "canvas": [0.75, 1],
                     "style": style, "W": 900, "H": 1200, "pick": 2})
    for job, js in zip(jobs, _run_js(jobs, tmp_path)):
        py = _run_py(job)
        for a, b in zip(py["rects"], js["rects"]):
            for x, y in zip(a[1:], b[1:]):
                assert x == pytest.approx(y, rel=1e-9, abs=1e-9), job["style"]["shape"]

"""The editor's side of an auto post: reviewing it, editing a slide, writing it out.

The sorting itself needs Apple's Vision framework and a folder of real photos, so these tests
build the post the way `scan` would have left it and exercise everything after that -- which is
where the editor, the library switch and the saved edits live.
"""

import json

import pytest
from PIL import Image

from collage import media
from collage.auto import build, pipeline, plan, web
from collage.auto.pipeline import Options, Result


@pytest.fixture
def api(client):
    """The test client, always speaking to the host the server will answer on."""
    import server
    base = f"http://127.0.0.1:{server.PORT}"

    class Local:
        def __getattr__(self, name):
            def call(url, **kw):
                kw.setdefault("base_url", base)
                return getattr(client, name)(url, **kw)
            return call
    return Local()


@pytest.fixture(autouse=True)
def fresh(tmp_path):
    web.reset_for_tests()
    yield
    web.reset_for_tests()


def _import(tmp_path, name, size) -> dict:
    src = tmp_path / name
    Image.new("RGB", size, (90, 140, 200)).save(src)
    return media.ingest(src, name)


def _post(tmp_path, shapes=((900, 1200), (900, 1200))) -> dict:
    """A post of two slides, the first a collage of `shapes`, the second a single photo."""
    folder = tmp_path / "Trip"
    folder.mkdir()
    home = pipeline.library_for(folder)
    pipeline.remember_folder(home, folder)
    with pipeline._Library(home):
        metas = [_import(tmp_path, f"p{i}.png", s) for i, s in enumerate(shapes)]
        lone = _import(tmp_path, "lone.png", (1200, 900))

    def member(pid, meta):
        return {"pid": pid, "id": meta["id"], "path": tmp_path / meta["name"],
                "aspect": meta["width"] / meta["height"],
                "px": (meta["width"], meta["height"]), "hdr": False, "seconds": 0}

    slides = [
        {"kind": "image", "aesthetics": 0.5, "taken_at": 0, "labels": {"sea": 1.0},
         "members": [member(f"m{i}", m) for i, m in enumerate(metas)]},
        {"kind": "image", "aesthetics": 0.4, "taken_at": 1, "labels": {"hill": 1.0},
         "members": [member("m9", lone)]},
    ]
    plans = plan.plan_slides(slides, 0.75)
    res = Result(slides=slides, plans=plans, shape=0.75, library=home)
    web._post = {"opts": Options(folder=folder, out=tmp_path / "out"), "res": res,
                 "edits": {}, "out": tmp_path / "out"}
    return web._post


def _json(resp):
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


# ----------------------------------------------------------------- the post

def test_with_no_post_open_the_state_is_empty(api):
    body = _json(api.get("/api/auto/state"))
    assert body["post"] is None and body["editing"] is False


def test_the_post_describes_every_slide_with_something_to_draw(tmp_path, api):
    _post(tmp_path)
    body = _json(api.get("/api/auto/state"))["post"]
    assert len(body["slides"]) == 2
    first = body["slides"][0]
    assert len(first["payload"]["tiles"]) == 2
    assert first["payload"]["canvas"]["aspect"] == [0.75, 1]
    assert all(t["mediaId"] for t in first["payload"]["tiles"])
    assert first["edited"] is False


def test_slide_photos_are_served_while_your_own_library_is_still_the_live_one(tmp_path, api):
    post = _post(tmp_path)
    mid = post["res"].slides[0]["members"][0]["id"]
    assert api.get(f"/api/auto/media/{mid}/thumb.jpg").status_code == 200
    # ...and the editor has not been moved off your library to do it
    assert pipeline.ACTIVE is None
    assert _json(api.get("/api/media")) == []


@pytest.mark.parametrize("name", ["index.json", "../../index.json", "original.heic"])
def test_only_previews_come_out_of_a_posts_library(tmp_path, api, name):
    post = _post(tmp_path)
    mid = post["res"].slides[0]["members"][0]["id"]
    assert api.get(f"/api/auto/media/{mid}/{name}").status_code in (308, 404)


def test_a_posts_media_is_not_served_once_the_post_is_closed(tmp_path, api):
    post = _post(tmp_path)
    mid = post["res"].slides[0]["members"][0]["id"]
    api.post("/api/auto/close")
    assert api.get(f"/api/auto/media/{mid}/thumb.jpg").status_code == 404


# ----------------------------------------------------------------- editing

def test_opening_a_slide_hands_over_an_editor_document(tmp_path, api):
    post = _post(tmp_path)
    doc = _json(api.get("/api/auto/slide/1"))["state"]
    assert set(doc) >= {"canvas", "style", "tiles", "tree"}
    ids = {t["mediaId"] for t in doc["tiles"].values()}
    assert ids == {m["id"] for m in post["res"].slides[0]["members"]}
    # every tile in the document has a cell in the tree, or the editor would drop it
    assert set(doc["tiles"]) == set(_leaves(doc["tree"]))


def _leaves(node):
    if node.get("t") == "leaf" or "children" not in node:
        return [node["id"]]
    return [i for c in node["children"] for i in _leaves(c)]


def test_opening_a_slide_points_the_editor_at_the_posts_library(tmp_path, api):
    post = _post(tmp_path)
    api.get("/api/auto/slide/1")
    assert pipeline.ACTIVE == post["res"].library
    assert {m["id"] for m in _json(api.get("/api/media"))} >= \
        {m["id"] for m in post["res"].slides[0]["members"]}
    # and releasing puts your own library back
    assert _json(api.post("/api/auto/release"))["editing"] is False
    assert pipeline.ACTIVE is None
    assert _json(api.get("/api/media")) == []


def test_a_saved_edit_comes_back_instead_of_the_planned_arrangement(tmp_path, api):
    _post(tmp_path)
    doc = _json(api.get("/api/auto/slide/1"))["state"]
    payload = {"canvas": {"aspect": [1, 1], "bg": "#000000"}, "time": 0,
               "tiles": [{"mediaId": t["mediaId"], "x": 0, "y": 0, "w": 1, "h": 1,
                          "radius": 0, "rotation": 0, "fit": "cover", "zoom": 1,
                          "panX": 0, "panY": 0, "start": 0, "audio": False}
                         for t in doc["tiles"].values()][:1]}
    saved = _json(api.put("/api/auto/slide/1", json={"payload": payload, "state": doc}))
    assert saved["edited"] is True
    assert saved["payload"]["canvas"]["aspect"] == [1, 1]
    # reopening gives back what was saved, not a fresh plan
    assert _json(api.get("/api/auto/slide/1"))["state"] == doc
    reverted = _json(api.delete("/api/auto/slide/1"))
    assert reverted["edited"] is False
    assert reverted["payload"]["canvas"]["aspect"] == [0.75, 1]


def test_an_edit_has_to_look_like_a_collage(tmp_path, api):
    _post(tmp_path)
    assert api.put("/api/auto/slide/1", json={"payload": {}, "state": {}}).status_code == 400
    assert api.put("/api/auto/slide/1", json={"state": {}}).status_code == 415


def test_there_is_no_slide_zero_or_twenty(tmp_path, api):
    _post(tmp_path)
    assert api.get("/api/auto/slide/0").status_code == 404
    assert api.get("/api/auto/slide/3").status_code == 404


# ----------------------------------------------------------------- writing

def test_writing_uses_the_edit_and_records_it(tmp_path, api):
    post = _post(tmp_path)
    doc = _json(api.get("/api/auto/slide/1"))["state"]
    api.post("/api/auto/release")
    one = next(iter(doc["tiles"].values()))
    payload = {"canvas": {"aspect": [1, 1], "bg": "#000000"}, "time": 0,
               "tiles": [{"mediaId": one["mediaId"], "x": 0, "y": 0, "w": 1, "h": 1,
                          "radius": 0, "rotation": 0, "fit": "contain", "zoom": 1,
                          "panX": 0, "panY": 0, "start": 0, "audio": False}]}
    api.put("/api/auto/slide/1", json={"payload": payload, "state": doc})

    jid = _json(api.post("/api/auto/export", json={"out": str(tmp_path / "written")}))["id"]
    job = _wait(api, jid)
    assert job["status"] == "done", job.get("error")

    out = tmp_path / "written"
    assert sorted(p.name for p in out.glob("slide-*")) == ["slide-01.jpg", "slide-02.jpg"]
    doc_on_disk = json.loads((out / "slides.json").read_text())
    assert doc_on_disk["slides"][0]["edited"] is True
    assert doc_on_disk["slides"][0]["payload"]["canvas"]["aspect"] == [1, 1]
    assert doc_on_disk["slides"][1]["edited"] is False
    # the edit asked for a square, so that is the shape that came out
    with Image.open(out / "slide-01.jpg") as im:
        assert im.width == im.height
    # ...and writing did not leave the editor pointed at the post's library
    assert pipeline.ACTIVE is None


def test_writing_clears_the_slides_a_longer_run_left_behind(tmp_path, api):
    _post(tmp_path)
    out = tmp_path / "written"
    out.mkdir()
    (out / "slide-07.jpg").write_bytes(b"old")
    (out / "holiday.jpg").write_bytes(b"not ours")
    _wait(api, _json(api.post("/api/auto/export", json={"out": str(out)}))["id"])
    assert not (out / "slide-07.jpg").exists()
    assert (out / "holiday.jpg").exists(), "only Tessera's own slides are cleared"


def _wait(api, jid, tries=600):
    import time
    for _ in range(tries):
        job = _json(api.get("/api/auto/job/" + jid))
        if job["status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("job never finished")


# ----------------------------------------------------------------- where it goes

def test_the_destination_can_be_changed_and_is_shown_back(tmp_path, api):
    _post(tmp_path)
    body = _json(api.post("/api/auto/out", json={"out": str(tmp_path / "elsewhere")}))
    assert body["post"]["out"] == str(tmp_path / "elsewhere")


def test_a_file_is_not_a_destination(tmp_path, api):
    _post(tmp_path)
    f = tmp_path / "a-file.jpg"
    f.write_bytes(b"x")
    assert api.post("/api/auto/out", json={"out": str(f)}).status_code == 400


# ----------------------------------------------------------------- housekeeping

def test_closing_a_post_leaves_the_written_slides_alone(tmp_path, api):
    _post(tmp_path)
    out = tmp_path / "written"
    _wait(api, _json(api.post("/api/auto/export", json={"out": str(out)}))["id"])
    assert _json(api.post("/api/auto/close"))["post"] is None
    assert len(list(out.glob("slide-*"))) == 2


def test_forgetting_a_folder_removes_its_library_and_nothing_else(tmp_path, api):
    post = _post(tmp_path)
    home = post["res"].library
    folder = post["opts"].folder
    (folder / "a-photo.jpg").write_bytes(b"the original")
    assert home.exists()
    body = _json(api.post("/api/auto/forget", json={"folder": str(folder)}))
    assert body["freed"] > 0 and body["post"] is None
    assert not home.exists()
    assert (folder / "a-photo.jpg").read_bytes() == b"the original"


def test_two_folders_with_the_same_name_do_not_share_a_library(tmp_path):
    """Named after the folder so it can be recognised, but keyed on the whole path -- sharing
    would have one folder's post quietly overwriting the other's."""
    a = pipeline.library_for(tmp_path / "one" / "Trip")
    b = pipeline.library_for(tmp_path / "two" / "Trip")
    assert a != b
    assert a.name.startswith("trip-") and b.name.startswith("trip-")


def test_the_kept_libraries_are_listed_with_what_they_cost(tmp_path, api):
    post = _post(tmp_path)
    libs = _json(api.get("/api/auto/libraries"))
    assert libs["open"] == str(post["res"].library)
    mine = [lib for lib in libs["libraries"] if lib["home"] == str(post["res"].library)]
    assert len(mine) == 1
    assert mine[0]["folder"] == str(post["opts"].folder)
    assert mine[0]["name"] == "Trip"
    assert mine[0]["bytes"] > 0 and mine[0]["missing"] is False


def test_a_library_whose_folder_is_gone_is_listed_and_can_still_be_deleted(tmp_path, api):
    post = _post(tmp_path)
    home = post["res"].library
    api.post("/api/auto/close")
    post["opts"].folder.rmdir()
    listed = _json(api.get("/api/auto/libraries"))["libraries"]
    assert [lib["missing"] for lib in listed if lib["home"] == str(home)] == [True]
    assert _json(api.post("/api/auto/forget", json={"home": str(home)}))["freed"] > 0
    assert not home.exists()


def test_forget_only_deletes_inside_tesseras_own_auto_folder(tmp_path, api):
    _post(tmp_path)
    outsider = tmp_path / "precious"
    outsider.mkdir()
    assert api.post("/api/auto/forget", json={"home": str(outsider)}).status_code == 400
    assert outsider.exists()


def test_forgetting_the_open_post_closes_it(tmp_path, api):
    post = _post(tmp_path)
    _json(api.post("/api/auto/forget", json={"home": str(post["res"].library)}))
    assert _json(api.get("/api/auto/state"))["post"] is None
    assert pipeline.ACTIVE is None


def test_the_api_answers_in_json_not_html(api):
    body = api.get("/api/auto/job/nope")
    assert body.status_code == 404
    assert body.get_json()["status"] == 404


# ----------------------------------------------------------------- the document itself

def test_an_edited_slide_is_never_enlarged_past_its_own_pixels(tmp_path):
    """The size comes from whatever is being rendered, so an edit that scales a photo up is
    still capped by the photo rather than by the arrangement it replaced."""
    slide = {"kind": "image", "members": [
        {"pid": "m0", "id": "a", "aspect": 0.75, "px": (900, 1200), "hdr": False},
        {"pid": "m1", "id": "b", "aspect": 0.75, "px": (900, 1200), "hdr": False}]}
    planned = plan.plan_slides([slide], 0.75)[0]
    two_up = build.full_quality_width(
        {"aspect": [0.75, 1], "tiles": build.payload_for(planned)["tiles"]},
        {"a": (900, 1200), "b": (900, 1200)})
    one_full = build.full_quality_width(
        {"aspect": [0.75, 1], "tiles": [{"mediaId": "a", "x": 0, "y": 0, "w": 1, "h": 1}]},
        {"a": (900, 1200), "b": (900, 1200)})
    assert one_full < two_up, "one photo filling the slide must be capped tighter than two"
    assert one_full == build.IG_WIDTH, "and bottoms out at the width Instagram shows anyway"


def test_a_tile_an_edit_brought_in_does_not_break_the_sizing():
    """A photo the slide did not start with has no recorded size; it must be stepped over
    rather than raising a KeyError in the middle of a render."""
    known = [{"mediaId": "a", "x": 0, "y": 0, "w": 0.5, "h": 0.5}]
    stranger = known + [{"mediaId": "elsewhere", "x": 0.5, "y": 0, "w": 0.5, "h": 0.5}]
    sizes = {"a": (900, 1200)}
    assert (build.full_quality_width({"aspect": [0.75, 1], "tiles": stranger}, sizes)
            == build.full_quality_width({"aspect": [0.75, 1], "tiles": known}, sizes))

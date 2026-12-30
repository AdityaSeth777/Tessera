"""Slides for a WhatsApp status or an Instagram story: 9:16, trimmed to fill the phone."""

import argparse
import json

import pytest
from PIL import Image

from collage.auto import STATUS_LONG_EDGE, build, cli, pipeline, web
from collage.auto import plan as planner
from collage.auto.pipeline import Options, Result
from collage.auto.shape import STATUS_ASPECT, read_shape


def _slide(*aspects, **extra):
    return {"kind": "image",
            "members": [{"pid": f"m{i}", "aspect": a, **extra} for i, a in enumerate(aspects)]}


def _status(*aspects, **extra):
    return planner.plan_slides([_slide(*aspects, **extra)], None, status=True)[0]


def _window(tile, aspect, cell):
    """The part of the photo left showing, along the way it was cropped."""
    seen = min(aspect, cell) / max(aspect, cell)
    start = (1 - (tile["panX"] or tile["panY"])) / 2 * (1 - seen)
    return start, start + seen


# ----------------------------------------------------------------- asking for it

@pytest.mark.parametrize("asked", ["status", "story", "Status", "9:16", "0.5625", 0.5625, "0.56"])
def test_every_way_of_asking_for_a_status(asked):
    assert read_shape(asked) == (STATUS_ASPECT, False, True)


@pytest.mark.parametrize("asked, want", [
    ("3:4", 0.75), ("0.8", 0.8), (1, 1.0), ("16:9", 16 / 9)])
def test_other_shapes_are_not_a_status(asked, want):
    assert read_shape(asked) == (pytest.approx(want), False, False)


@pytest.mark.parametrize("asked", ["", "tall", "9:", ":16", "0", "-1", "3:0", "nan", "inf", "9:16x"])
def test_a_shape_that_makes_no_sense_is_refused_with_a_sentence(tmp_path, asked, capsys):
    with pytest.raises(ValueError, match="isn't a slide shape"):
        read_shape(asked)
    with pytest.raises(SystemExit):
        cli.add_arguments(argparse.ArgumentParser()).parse_args([str(tmp_path), f"--shape={asked}"])
    assert "isn't a slide shape" in capsys.readouterr().err


def test_the_command_and_the_dialog_agree_and_keep_the_feed_post_safe(tmp_path):
    def command(*flags):
        p = cli.add_arguments(argparse.ArgumentParser())
        return cli._options(p.parse_args([str(tmp_path), *flags]))
    made = [command("--shape", "status"), command("--shape", "story", "--one-slide"),
            web._options({"folder": str(tmp_path), "shape": "status"}),
            web._options({"folder": str(tmp_path), "shape": "status", "oneSlide": True})]
    assert all((o.shape, o.mixed, o.status) == (STATUS_ASPECT, False, True) for o in made)
    assert [o.one_slide for o in made] == [False, True, False, True]
    # Writing clears the slides already in the folder, so the two must never share one.
    assert len({o.out for o in made}) == 1
    assert made[0].out != command().out
    assert command("--shape", "status", "--out", str(tmp_path / "x")).out == tmp_path / "x"


# ----------------------------------------------------------------- filling the screen

@pytest.mark.parametrize("aspects", [[0.75], [0.75] * 3, [0.75] * 4, [4 / 3] * 2, [16 / 9] * 3])
def test_photos_that_nearly_fit_fill_their_cells(aspects):
    p = _status(*aspects)
    assert p["aspect"] == [STATUS_ASPECT, 1]
    assert {t["fit"] for t in p["tiles"]} == {"cover"}
    assert planner.fill_in_layout(p, _slide(*aspects)["members"]) == 0
    assert 0 < planner.trim_in_layout(p, _slide(*aspects)["members"]) <= planner.MAX_TRIM


@pytest.mark.parametrize("aspect", [4 / 3, 16 / 9, 3.0, 1.0, 0.2])
def test_a_photo_that_would_lose_too_much_is_shown_whole(aspect):
    p = _status(aspect)
    assert p["tiles"][0]["fit"] == "contain" and p["matted"]
    assert planner.trim_in_layout(p, _slide(aspect)["members"]) == 0


def test_a_feed_post_still_crops_nothing():
    p = planner.plan_slides([_slide(0.5625, 0.75, 1.5)], 0.75)[0]
    assert {t["fit"] for t in p["tiles"]} == {"contain"} and "status" not in p


# ----------------------------------------------------------------- where the crop goes

@pytest.mark.parametrize("focus", [None, {}, {"x": [], "y": []}, {"x": [0] * 8}, {"x": [1] * 8}])
def test_with_nothing_to_go_on_the_crop_stays_in_the_middle(focus):
    assert planner.frame_tile(0.75, 0.55, focus) == {"fit": "cover", "panX": 0, "panY": 0}


@pytest.mark.parametrize("peak", [0, 3, 8, 14, 19])
def test_the_crop_follows_what_the_eye_goes_to(peak):
    heat = [0.01] * 20
    heat[peak] = 5
    start, end = _window(planner.frame_tile(0.75, 0.55, {"x": heat}), 0.75, 0.55)
    assert start <= peak / 20 + 1e-3 and (peak + 1) / 20 <= end + 1e-3


def test_a_tall_photo_slides_up_and_down_instead():
    t = planner.frame_tile(0.5, 0.7, {"y": [5] + [0] * 19, "x": [0] * 19 + [5]})
    assert t["panY"] == 1 and t["panX"] == 0


def test_a_face_wins_over_whatever_else_draws_the_eye():
    heat = [0] * 19 + [9]
    t = planner.frame_tile(0.75, 0.55, {"x": heat, "faces": [[0.05, 0.2, 0.2, 0.4]]})
    start, _ = _window(t, 0.75, 0.55)
    assert start <= 0.05


def test_faces_that_do_not_all_fit_keep_the_photo_whole():
    apart = [[0.02, 0.3, 0.12, 0.4], [0.88, 0.3, 0.98, 0.4]]
    assert planner.frame_tile(0.75, 0.55, {"faces": apart}) is None
    tiles = _status(0.75, focus={"faces": apart})["tiles"]
    assert tiles[0]["fit"] == "contain"


@pytest.mark.parametrize("edge", [[0, 0, 0.1, 0.1], [0.9, 0.9, 1, 1], [-0.02, 0, 0.1, 0.1]])
def test_a_face_already_at_the_edge_does_not_stop_the_crop(edge):
    start, end = _window(planner.frame_tile(0.75, 0.55, {"faces": [edge]}), 0.75, 0.55)
    assert start <= max(0, edge[0]) + 1e-3 and edge[2] <= end + 1e-3


# ----------------------------------------------------------------- all the way to a file

def _stripes(path):
    """Red on the left tenth, blue on the right, grey between."""
    im = Image.new("RGB", (900, 1200), (128, 128, 128))
    im.paste((230, 20, 20), (0, 0, 90, 1200))
    im.paste((20, 20, 230), (810, 0, 900, 1200))
    im.save(path)
    return path


def _made(tmp_path, focus):
    folder = tmp_path / "Trip"
    folder.mkdir()
    src = _stripes(folder / "a.png")
    slide = {"kind": "image", "aesthetics": 0, "taken_at": 0, "labels": {}, "members": [
        {"pid": "m0", "path": src, "kind": "image", "aspect": 0.75, "px": (900, 1200),
         "seconds": 0, "focus": focus}]}
    opts = Options(folder=folder, out=tmp_path / "out", status=True)
    res = Result(slides=[slide], plans=planner.plan_slides([slide], None, status=True),
                 shape=STATUS_ASPECT, status=True, library=pipeline.library_for(folder))
    return pipeline.prepare(res, opts), opts


@pytest.mark.parametrize("peak, keeps, loses", [(0, "red", "blue"), (9, "blue", "red")])
def test_the_written_slide_keeps_the_side_that_matters(tmp_path, peak, keeps, loses):
    heat = [0.0] * 10
    heat[peak] = 1.0
    res, opts = _made(tmp_path, {"x": heat})
    pipeline.render_all(res, opts)
    with Image.open(tmp_path / "out" / "slide-01.jpg") as im:
        assert im.width / im.height == pytest.approx(STATUS_ASPECT, abs=0.002)
        row = [im.convert("RGB").getpixel((x, im.height // 2)) for x in range(0, im.width, 4)]
    seen = {"red": any(r > 180 and b < 90 for r, _g, b in row),
            "blue": any(b > 180 and r < 90 for r, _g, b in row)}
    assert seen[keeps] and not seen[loses]
    saved = json.loads((tmp_path / "out" / "slides.json").read_text())
    assert saved["status"] is True and 0.2 < saved["slides"][0]["trim"] < planner.MAX_TRIM


def test_opening_a_status_in_the_editor_keeps_its_crop(tmp_path):
    res, _opts = _made(tmp_path, {"x": [1.0] + [0.0] * 9})
    tile = next(iter(build.editor_state(res.slides[0], res.plans[0])["tiles"].values()))
    assert (tile["fit"], tile["panX"]) == ("cover", res.plans[0]["tiles"][0]["panX"])
    assert tile["panX"] != 0


def test_a_status_is_sized_for_a_phone_and_a_feed_post_is_not():
    p = _status(0.75)
    huge = {"m0": (12000, 16000)}
    assert build.full_quality_width(p, huge) == STATUS_LONG_EDGE * 9 // 16
    assert build.full_quality_width({**p, "status": False}, huge) > 4000


def test_filling_a_cell_never_enlarges_the_photo():
    p = _status(0.75)
    t = p["tiles"][0]
    width = build.full_quality_width(p, {"m0": (1500, 2000)})
    assert t["h"] * width / STATUS_ASPECT <= 2000 + 1


def test_the_dialog_is_told_off_for_a_bad_shape(tmp_path):
    import werkzeug.exceptions as wz
    with pytest.raises(wz.BadRequest):
        web._options({"folder": str(tmp_path), "shape": "tall"})


def test_a_scan_from_before_crops_were_aimed_is_not_trusted(tmp_path):
    from collage.auto import analyse
    old = tmp_path / "analysis.json"
    old.write_text(json.dumps({"version": 3, "items": {"a": {}}}))
    assert analyse.load_cache(old) == {}

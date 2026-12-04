"""Turning a group of photos into tile rects on a slide."""

import pytest

from collage.auto import plan as planner
from collage.auto import shape

T = 0.75


def _slide(*aspects):
    return {"kind": "image", "members": [{"pid": f"m{i}", "aspect": a} for i, a in enumerate(aspects)]}


def _plan(*aspects, target=T):
    return planner.plan_slides([_slide(*aspects)], target)[0]


def test_every_slide_gets_the_shape_it_was_pinned_to():
    plans = planner.plan_slides([_slide(0.75, 0.75), _slide(4 / 3), _slide(0.5625)], T)
    assert [p["aspect"] for p in plans] == [[T, 1]] * 3


def test_tiles_stay_inside_the_canvas_and_do_not_overlap():
    p = _plan(0.75, 0.75, 0.75, 0.75)
    for t in p["tiles"]:
        assert 0 <= t["x"] and 0 <= t["y"]
        assert t["x"] + t["w"] <= 1.0 + 1e-9
        assert t["y"] + t["h"] <= 1.0 + 1e-9
    for i, a in enumerate(p["tiles"]):
        for b in p["tiles"][i + 1:]:
            apart = (a["x"] + a["w"] <= b["x"] + 1e-9 or b["x"] + b["w"] <= a["x"] + 1e-9
                     or a["y"] + a["h"] <= b["y"] + 1e-9 or b["y"] + b["h"] <= a["y"] + 1e-9)
            assert apart, "tiles overlap"


def test_every_photo_gets_exactly_one_tile():
    p = _plan(0.75, 4 / 3, 0.5625)
    assert sorted(t["mediaId"] for t in p["tiles"]) == ["m0", "m1", "m2"]


def test_four_portraits_come_out_as_a_two_by_two():
    p = _plan(0.75, 0.75, 0.75, 0.75)
    assert p["matted"] is False
    xs = sorted({round(t["x"], 3) for t in p["tiles"]})
    ys = sorted({round(t["y"], 3) for t in p["tiles"]})
    assert len(xs) == 2 and len(ys) == 2        # two columns, two rows
    areas = {round(t["w"] * t["h"], 4) for t in p["tiles"]}
    assert len(areas) == 1                      # all the same size


def test_a_landscape_over_two_portraits_nearly_fills_a_three_four_slide():
    """The arrangement that rescued a cafe-at-night next to a pair of toy cars."""
    p = _plan(4 / 3, 0.75, 0.75)
    assert p["natural"] == pytest.approx(0.706, abs=0.005)
    assert shape.fill_fraction([4 / 3, 0.75, 0.75], T) < 0.07
    top = min(p["tiles"], key=lambda t: t["y"])
    assert top["w"] > 0.9                        # the landscape spans the full width


def test_nothing_is_cropped_so_tiles_are_always_contain():
    for t in _plan(0.5625, 1.91, 0.75)["tiles"]:
        assert t["fit"] == "contain" and t["zoom"] == 1


def test_a_searched_shape_stays_within_what_instagram_accepts():
    slides = [_slide(16 / 9, 16 / 9), _slide(16 / 9)]
    plans = planner.plan_slides(slides, None)
    shared = {p["aspect"][0] for p in plans}
    assert len(shared) == 1                      # one shape for the whole carousel
    a = shared.pop()
    assert shape.MIN_ASPECT - 1e-9 <= a <= shape.MAX_ASPECT + 1e-9
    assert a > T                                 # widescreen clips want a wider post than 3:4


def test_matted_says_whether_fill_will_show():
    assert _plan(0.75)["matted"] is False
    assert _plan(0.5625)["matted"] is True

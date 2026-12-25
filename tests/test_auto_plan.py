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


def test_reported_fill_is_what_the_tiles_actually_leave_not_the_best_possible():
    """An edited slide can be laid out far worse than the best arrangement of its photos.

    Two landscapes could share a 3:4 slide at about 10% fill, stacked. Put each in its own tall
    half-width column and most of each column is fill. The figure has to say so, which it can
    only do by reading the tiles; the best arrangement of these shapes is still 10%.
    """
    s = _slide(4 / 3, 4 / 3)
    columns = {"canvas": {"aspect": [T, 1]},
               "tiles": [{"mediaId": "m0", "x": 0.0, "y": 0.0, "w": 0.5, "h": 1.0},
                         {"mediaId": "m1", "x": 0.5, "y": 0.0, "w": 0.5, "h": 1.0}]}
    assert shape.fill_fraction([4 / 3, 4 / 3], T) < 0.12
    assert planner.fill_in_layout(columns, s["members"]) > 0.5


def test_fill_in_layout_is_zero_when_every_tile_matches_its_photo():
    s = _slide(*[0.75] * 4)                      # four portraits tile a 3:4 slide exactly
    p = planner.plan_slides([s], T)[0]
    assert planner.fill_in_layout(p, s["members"]) == pytest.approx(0.0, abs=0.02)


def test_fill_in_layout_reads_an_edited_payload_too():
    """After an edit the figure has to come from the payload, not the original plan."""
    s = _slide(4 / 3)
    p = planner.plan_slides([s], T)[0]
    payload = {"canvas": {"aspect": [T, 1]}, "tiles": p["tiles"]}
    assert planner.fill_in_layout(payload, s["members"]) == pytest.approx(
        planner.fill_in_layout(p, s["members"]), abs=1e-9)


def test_a_tile_edited_to_cover_adds_no_blurred_fill():
    """Cover crops rather than fills, so measuring it as contain would invent 40% of fill."""
    s = _slide(4 / 3)
    p = planner.plan_slides([s], T)[0]
    assert planner.fill_in_layout(p, s["members"]) > 0.35
    covered = {"canvas": {"aspect": [T, 1]},
               "tiles": [dict(t, fit="cover") for t in p["tiles"]]}
    assert planner.fill_in_layout(covered, s["members"]) == 0.0


def test_mixed_gives_each_slide_the_shape_its_own_photos_want():
    slides = [_slide(0.75, 0.75, 0.75, 0.75), _slide(4 / 3, 0.75, 4 / 3, 4 / 3), _slide(0.5625, 16 / 9)]
    plans = planner.plan_slides(slides, None, mixed=True)
    shapes = [p["aspect"][0] for p in plans]
    assert shapes[0] == pytest.approx(0.75, abs=0.01)
    assert len({round(s, 2) for s in shapes}) == 3
    assert all(shape.MIN_ASPECT - 1e-9 <= s <= shape.MAX_ASPECT + 1e-9 for s in shapes)
    for s, mixed, pinned in zip(slides, plans, planner.plan_slides(slides, T)):
        assert (planner.fill_in_layout(mixed, s["members"])
                <= planner.fill_in_layout(pinned, s["members"]) + 0.01)


def test_without_mixed_a_searched_shape_is_still_shared():
    plans = planner.plan_slides([_slide(0.75, 0.75), _slide(4 / 3)], None)
    assert plans[0]["aspect"] == plans[1]["aspect"]


@pytest.mark.parametrize("asked, shape_, mixed", [
    ("mixed", None, True), ("auto", None, False), ("0.8", 0.8, False)])
def test_the_command_and_the_dialog_read_the_shape_the_same_way(tmp_path, asked, shape_, mixed):
    import argparse
    from collage.auto import cli, web
    args = cli.add_arguments(argparse.ArgumentParser()).parse_args([str(tmp_path), "--shape", asked])
    for opts in (cli._options(args), web._options({"folder": str(tmp_path), "shape": asked})):
        assert (opts.shape, opts.mixed) == (shape_, mixed)


@pytest.mark.parametrize("aspects", [
    [4 / 3] * 3 + [0.75] * 5,                     # the flight that asked for this
    [0.75] * 10,
    [0.5, 0.56, 0.67, 0.75, 0.8, 1, 1.25, 1.33, 1.5, 1.78],
])
def test_a_slide_of_many_photos_shows_each_once_with_little_fill(aspects):
    s = _slide(*aspects)
    first, again = (planner.plan_slides([s], None)[0] for _ in range(2))
    assert first == again
    assert sorted(t["mediaId"] for t in first["tiles"]) == sorted(m["pid"] for m in s["members"])
    assert planner.fill_in_layout(first, s["members"]) < 0.05


def _item(n, kind="image", looks=0.5):
    return {"name": f"{n}.jpg", "kind": kind, "aspect": 0.75, "aesthetics": looks,
            "taken_at": n, "vector": [1.0, 0.0], "labels": {}}


def test_one_slide_keeps_the_best_photos_in_the_order_taken_and_says_what_it_left():
    from collage.auto import group
    items = [_item(n, looks=n / 20) for n in range(12)] + [_item(99, "video", 1.0)]
    slides, left = group.one_slide(items[::-1], 10)
    assert [m["taken_at"] for m in slides[0]["members"]] == list(range(2, 12))
    assert sorted(n for n, _ in left) == ["0.jpg", "1.jpg", "99.jpg"]


def test_one_slide_of_only_clips_is_a_slide_of_clips():
    from collage.auto import group
    slides, left = group.one_slide([_item(1, "video"), _item(2, "video")], 10)
    assert slides[0]["kind"] == "video" and len(slides[0]["members"]) == 2 and not left


def test_one_slide_picks_its_own_shape_unless_given_one(tmp_path):
    import argparse
    from collage.auto import cli
    def opts(*flags):
        p = cli.add_arguments(argparse.ArgumentParser())
        return cli._options(p.parse_args([str(tmp_path), *flags]))
    assert opts().shape == 0.75 and not opts().one_slide
    assert opts("--one-slide").shape is None and opts("--one-slide").one_slide
    assert opts("--one-slide", "--shape", "1").shape == 1.0

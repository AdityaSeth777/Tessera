"""The rules that decide what shares a slide.

These are written against aspect ratios and made-up fingerprints, so none of them needs a photo
library or Apple's Vision framework, and they run everywhere.
"""

import numpy as np
import pytest

from collage.auto import group, shape

T = 0.75   # 3:4, the shape the carousel is pinned to

PORTRAIT = 0.75      # iPhone still, upright
LANDSCAPE = 4 / 3    # iPhone still, on its side
TALL_CLIP = 0.5625   # 9:16
WIDE_CLIP = 16 / 9


# ----------------------------------------------------------------- shapes that complete each other

@pytest.mark.parametrize("aspects, want_fill", [
    ([PORTRAIT], 0.0),                      # a 3:4 photo is already the slide
    ([PORTRAIT] * 4, 0.0),                  # four of them in a 2x2 are exactly 3:4
    ([LANDSCAPE] * 2, 0.11),                # two stacked come to 2:3, close enough
    ([LANDSCAPE], 0.44),                    # one alone cannot reach the sides
    ([TALL_CLIP], 0.25),
])
def test_fill_of_common_shapes(aspects, want_fill):
    assert shape.fill_fraction(aspects, T) == pytest.approx(want_fill, abs=0.01)


def test_four_portraits_tile_a_three_four_slide_exactly():
    fill, uneven = shape.best_arrangement([PORTRAIT] * 4, T)
    assert fill == pytest.approx(0.0, abs=1e-9)
    assert uneven == pytest.approx(0.0, abs=1e-9)   # a real 2x2, not one big and three slivers


def test_slivers_are_refused_even_though_they_fill_the_canvas():
    """One 9:16 clip at full height with three stacked beside it fills 3:4 exactly, and is ugly.

    The even 2x2 wastes a quarter of the slide and is still the right answer, so unevenness has
    to be weighed against fill rather than fill being minimised on its own."""
    sliver = next(t for t in shape.natural_trees((TALL_CLIP,) * 4)
                  if abs(t[0] - T) < 1e-6 and shape.unevenness(t[1]) > 0.5)
    assert sliver, "the sliver arrangement should exist"
    fill, uneven = shape.best_arrangement([TALL_CLIP] * 4, T)
    assert uneven == pytest.approx(0.0, abs=1e-9)
    assert fill == pytest.approx(0.25, abs=0.01)


def test_one_big_plus_two_beats_three_in_a_row():
    """Three landscapes: evenly stacked is 41% fill, one big with two beside it is 16%."""
    fill, uneven = shape.best_arrangement([LANDSCAPE] * 3, T)
    assert fill == pytest.approx(0.16, abs=0.02)
    assert uneven > 0.5


def test_four_landscapes_are_not_put_on_one_slide():
    """Four 4:3 photos on a 3:4 slide render at about 40% blurred fill; two pairs are 10% each.

    The grouper used to count a split of the four that the planner cannot build, so it promised
    a cost it could not deliver and kept them together. Counting only what can be built makes
    the pairs the cheaper answer."""
    items = _items([(f"p{i}", LANDSCAPE, "table") for i in range(4)])
    slides = group.group_media(items, 0.55, 24.0, (0.45, 0.35, 0.20), T, 1.2, 0.85)
    assert sorted(len(s["members"]) for s in slides) == [2, 2]


# ----------------------------------------------------------------- subject comes first

def _items(specs, apart=0.9):
    """specs: (name, aspect, subject). Photos of one subject are near, others far."""
    subjects = sorted({s for _, _, s in specs})
    items = []
    for i, (name, aspect, subj) in enumerate(specs):
        v = np.zeros(len(subjects) + 1, np.float32)
        v[subjects.index(subj)] = 1.0
        v[-1] = 0.02 * i                      # so no two are exact duplicates
        v /= np.linalg.norm(v)
        items.append({"name": name, "kind": "image", "aspect": aspect, "vector": v,
                      "labels": {subj: 1.0}, "aesthetics": 0.5 - 0.01 * i, "taken_at": 1000.0 * i})
    assert apart
    return items


def _slide_names(slides):
    return sorted(tuple(sorted(m["name"] for m in s["members"])) for s in slides)


def test_a_subject_group_is_never_broken_to_fix_another_slide():
    """Two shots of one toy car, and a lone landscape that would love a companion.

    The landscape can have the pair, both of them, or neither -- but it may not take one car and
    leave the other stranded. That is the bug this whole ordering exists to prevent."""
    items = _items([("car-a", PORTRAIT, "toy"), ("car-b", PORTRAIT, "toy"),
                    ("cafe", LANDSCAPE, "cafe")])
    slides = group.group_media(items, 0.55, 24.0, (0.45, 0.35, 0.20), T, 1.2)
    for s in slides:
        names = {m["name"] for m in s["members"]}
        assert names != {"car-a"} and names != {"car-b"}, "the pair was split"


def test_whole_slides_may_join_when_one_would_otherwise_be_mostly_fill():
    items = _items([("car-a", PORTRAIT, "toy"), ("car-b", PORTRAIT, "toy"),
                    ("cafe", LANDSCAPE, "cafe")])
    slides = group.group_media(items, 0.55, 24.0, (0.45, 0.35, 0.20), T, 1.2)
    assert _slide_names(slides) == [("cafe", "car-a", "car-b")]
    assert shape.fill_fraction([m["aspect"] for m in slides[0]["members"]], T) < 0.1


def test_two_slides_that_already_work_are_left_alone():
    """Four portraits of one subject and four of another: both are perfect 2x2s already."""
    items = _items([(f"a{i}", PORTRAIT, "alpha") for i in range(4)]
                   + [(f"b{i}", PORTRAIT, "beta") for i in range(4)])
    slides = group.group_media(items, 0.55, 24.0, (0.45, 0.35, 0.20), T, 1.2)
    assert _slide_names(slides) == [("a0", "a1", "a2", "a3"), ("b0", "b1", "b2", "b3")]


def test_clips_never_share_a_slide_with_photos():
    items = _items([("still", PORTRAIT, "street"), ("clip", TALL_CLIP, "street")])
    items[1]["kind"] = "video"
    slides = group.group_media(items, 0.95, 24.0, (0.45, 0.35, 0.20), T, 1.2)
    for s in slides:
        assert len({m["kind"] for m in s["members"]}) == 1


def test_a_slide_never_holds_more_than_four():
    items = _items([(f"p{i}", PORTRAIT, "one") for i in range(11)])
    slides = group.group_media(items, 0.99, 24.0, (0.45, 0.35, 0.20), T, 1.2)
    assert slides and all(len(s["members"]) <= shape.MAX_TILES for s in slides)


def test_raising_the_slide_cost_shortens_the_carousel():
    items = _items([(f"p{i}", PORTRAIT, "one") for i in range(8)]
                   + [(f"q{i}", LANDSCAPE, "two") for i in range(4)])
    loose = group.group_media(items, 0.55, 24.0, (0.45, 0.35, 0.20), T, 1.2)
    tight = group.fit_one_post(items, 0.55, 24.0, (0.45, 0.35, 0.20), 3, T)[0]
    assert len(tight) <= max(3, 1)
    assert len(tight) <= len(loose)


# ----------------------------------------------------------------- duplicates

def test_a_duplicate_is_left_out_of_the_post_not_deleted():
    items = _items([("keep", PORTRAIT, "one"), ("twin", PORTRAIT, "one")])
    items[1]["vector"] = items[0]["vector"].copy()      # the same shot twice
    items[0]["aesthetics"], items[1]["aesthetics"] = 0.8, 0.2
    kept, twins = group.drop_duplicates(items)
    assert [k["name"] for k in kept] == ["keep"]
    assert twins == [("twin", "keep")]


def test_near_duplicates_of_different_kinds_are_both_kept():
    items = _items([("still", PORTRAIT, "one"), ("clip", PORTRAIT, "one")])
    items[1]["vector"] = items[0]["vector"].copy()
    items[1]["kind"] = "video"
    kept, twins = group.drop_duplicates(items)
    assert len(kept) == 2 and twins == []


def test_a_burst_frame_just_over_the_old_cutoff_is_still_a_duplicate():
    """Two frames of one burst measured 0.0236 apart and both reached the post."""
    items = _items([("keep", PORTRAIT, "one"), ("burst", PORTRAIT, "one")])
    v = items[0]["vector"]
    off = np.zeros_like(v)
    off[1] = 1.0
    off -= v * (v @ off)                                   # a direction square to the first
    off /= np.linalg.norm(off)
    items[1]["vector"] = v * np.cos(0.2187) + off * np.sin(0.2187)
    items[0]["aesthetics"], items[1]["aesthetics"] = 0.8, 0.2
    assert float(1.0 - items[0]["vector"] @ items[1]["vector"]) == pytest.approx(0.0236, abs=5e-4)
    kept, twins = group.drop_duplicates(items)
    assert [k["name"] for k in kept] == ["keep"]
    assert twins == [("burst", "keep")]


def test_genuinely_different_shots_of_one_scene_both_survive():
    """The nearest non-duplicate pair in the same folder sat at 0.0604."""
    items = _items([("a", PORTRAIT, "one"), ("b", PORTRAIT, "one")])
    v = items[0]["vector"]
    off = np.zeros_like(v)
    off[1] = 1.0
    off -= v * (v @ off)
    off /= np.linalg.norm(off)
    items[1]["vector"] = v * np.cos(0.3506) + off * np.sin(0.3506)
    assert float(1.0 - items[0]["vector"] @ items[1]["vector"]) == pytest.approx(0.0604, abs=5e-4)
    kept, twins = group.drop_duplicates(items)
    assert len(kept) == 2 and twins == []

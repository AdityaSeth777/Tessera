"""The grouper and the planner have to agree about what a slide costs.

shape.shape_cost() decides *what* goes on a slide; plan.misfit() decides *how* those photos are
arranged once they are there. They are separate functions because they work on different things
-- a set of aspect ratios versus a concrete tree -- but they encode the same judgement, and if
they drift the grouper will put photos together expecting one arrangement and the planner will
pick another. The symptom is a slide that was promised 6% fill and renders at 40%.
"""

import pytest

from collage.auto import plan as planner
from collage.auto import shape

T = 0.75
SHAPES = [0.5625, 0.75, 1.0, 4 / 3, 16 / 9, 1.91]


def _groups():
    out = []
    for a in SHAPES:
        out.append([a])
        out.append([a, a])
    out += [[0.75, 0.75, 0.75, 0.75], [4 / 3, 0.75, 0.75], [4 / 3] * 3, [0.5625] * 4,
            [16 / 9, 16 / 9], [0.75, 4 / 3], [0.5625, 16 / 9], [1.91, 0.75, 0.75],
            # four landscapes used to disagree: the grouper counted a split the planner cannot build
            [4 / 3] * 4, [4 / 3, 4 / 3, 0.75, 0.75], [16 / 9] * 4]
    return out


@pytest.mark.parametrize("aspects", _groups())
def test_the_planner_achieves_the_fill_the_grouper_promised(aspects):
    """Whatever the grouper costed a slide at, the planner must actually reach it."""
    promised = shape.shape_cost(aspects, T)
    slide = {"kind": "image",
             "members": [{"pid": f"m{i}", "aspect": a} for i, a in enumerate(aspects)]}
    options = planner._options([m["pid"] for m in slide["members"]],
                               lambda i: next(m["aspect"] for m in slide["members"]
                                              if m["pid"] == i))
    achieved = min(planner.misfit(o, T) for o in options)
    assert achieved == pytest.approx(promised, abs=0.02), (
        f"grouper costed {promised:.3f}, planner reached {achieved:.3f}")


@pytest.mark.parametrize("aspects", _groups())
def test_the_rendered_natural_shape_is_one_the_grouper_knew_about(aspects):
    """The planner may only choose arrangements the grouper's shape maths enumerated."""
    slide = {"kind": "image",
             "members": [{"pid": f"m{i}", "aspect": a} for i, a in enumerate(aspects)]}
    p = planner.plan_slides([slide], T)[0]
    known = shape.natural_shapes(tuple(round(float(a), 4) for a in aspects))
    assert any(abs(p["natural"] - k) < 0.01 for k in known), (
        f"planner picked {p['natural']}, not among {sorted(known)[:8]}")


def test_both_use_the_same_unevenness_weight():
    """Written once and imported, so this is really a guard against someone re-declaring it."""
    assert planner.UNEVEN is shape.UNEVEN

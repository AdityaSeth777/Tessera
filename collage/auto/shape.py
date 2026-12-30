"""What a slide of given shapes costs, and which arrangement it should use.

Instagram shows a carousel at one shape, and anything outside 3:4 .. 1.91:1 it crops. Tessera will
not crop, so a photo that cannot reach the edges of its cell gets a blurred copy of itself behind
it instead. That fill is the thing to minimise: a collage is photos whose shapes complete each
other, not one photo with the gap around it painted in.

Everything here works in aspect ratios alone -- no files, no pixels -- so it is cheap enough to
call from inside a search, and testable without a photo library.
"""

import math
from functools import lru_cache
from itertools import permutations

import numpy as np

from .. import layout

MAX_TILES = 4      # most photos on one collage slide
FREE_FILL = 0.10   # fill this small reads as a deliberate margin, not as a mistake

UNEVEN = 0.35
#   How much a lopsided arrangement counts against one that merely needs more fill.
#   Low enough to allow the classic one-big-plus-two look, which is often the tidiest answer for
#   three landscapes (41% fill -> 16%); high enough to refuse a photo at full height with a column
#   of slivers beside it, which fills a 3:4 canvas exactly and looks terrible.


@lru_cache(maxsize=4096)
def natural_trees(aspects: tuple) -> frozenset:
    """Every arrangement these photos fill with nothing cropped, as (canvas shape, tile shares).

    Only arrangements the planner can actually build: layout.templates(n), in every order the
    photos can take, with sizes set the same way the planner sets them. Tessera lays a collage
    out as a tree -- photos side by side add their aspects, photos stacked add their reciprocals
    -- and four 3:4 portraits in a 2x2, for instance, come out at exactly 3:4. The shares say how
    much of the slide each photo gets, which is what separates a tidy 2x2 from one big photo with
    three slivers beside it: both can hit the same canvas shape.

    This used to enumerate every guillotine split by aspect algebra alone. That finds
    arrangements no template offers -- for four 4:3 landscapes, one beside a column of two
    stacked with the fourth -- so the grouper promised a cost the planner could not reach, and
    put four landscapes on a slide that rendered at about 40% blurred fill. Asking the same
    templates the planner asks keeps the promise honest.
    """
    n = len(aspects)
    if n == 1:
        return frozenset({(aspects[0], (1.0,))})
    orders = list(permutations(range(n))) if n <= 5 else [tuple(range(n))]
    out = set()
    for tpl in layout.templates(n):
        for order in orders:
            tree = layout.relabel(tpl, list(order))
            nat = layout.fit_sizes(tree, lambda i: aspects[i])
            if not (nat and nat > 0 and nat == nat and nat != float("inf")):
                continue
            out.add((round(nat, 9), tuple(round(a, 9) for a in sorted(layout.leaf_areas(tree)))))
    return frozenset(out)


def natural_shapes(aspects: tuple) -> frozenset:
    """The canvas shapes these photos can fill with nothing cropped."""
    return frozenset(shape for shape, _ in natural_trees(aspects))


def unevenness(shares) -> float:
    """0 when every photo on the slide gets the same room; grows as one starts to dwarf the rest."""
    if len(shares) < 2:
        return 0.0
    return float(np.log(np.asarray(shares, np.float64)).std())


def best_arrangement(aspects, target: float) -> tuple[float, float]:
    """(fill fraction, unevenness) of the arrangement this slide would actually get.

    A block of shape `nat` centred in a canvas of shape `target` covers min/max of it, whatever
    the two are; the rest is fill. Measured on the true shape and not a clamped one, because a
    9:16 photo really cannot fill a 3:4 canvas however the canvas is labelled.
    """
    def scored(tree):
        nat, shares = tree
        return 1.0 - min(nat, target) / max(nat, target), unevenness(shares)

    options = [scored(t) for t in natural_trees(tuple(round(float(x), 4) for x in aspects))]
    return min(options, key=lambda fu: fu[0] + UNEVEN * fu[1])


@lru_cache(maxsize=1 << 16)
def _cost(aspects: tuple, target: float) -> float:
    fill, uneven = best_arrangement(aspects, target)
    return fill + UNEVEN * uneven


def shape_cost(aspects, target: float) -> float:
    """What a slide of these photos wastes: fill plus lopsidedness.

    The regrouping search calls this tens of thousands of times and only the multiset of shapes
    matters, so it is cached on the sorted, rounded shapes.
    """
    return _cost(tuple(sorted(round(float(x), 4) for x in aspects)), float(target))


def waste_of(members, aspects, target: float) -> float:
    """What a slide wastes beyond a margin nobody would notice. Zero means it is already fine."""
    return max(0.0, shape_cost([aspects[i] for i in members], target) - FREE_FILL)


def fill_fraction(aspects, target: float) -> float:
    """Just the share of the slide that ends up blurred backdrop, for reporting."""
    return best_arrangement(aspects, target)[0]


def partitions(items: list):
    """Every way to split a handful of photos into separate slides."""
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for part in partitions(rest):
        for i in range(len(part)):
            yield part[:i] + [[first] + part[i]] + part[i + 1:]
        yield [[first]] + part


def clamp_to_instagram(aspect: float) -> float:
    """Instagram crops a carousel slide outside 3:4 .. 1.91:1, so never hand it one."""
    return min(MAX_ASPECT, max(MIN_ASPECT, aspect))


MIN_ASPECT = 3 / 4     # Instagram's tallest carousel slide, and the one that fills the most feed
MAX_ASPECT = 1.91      # and its widest
IDEAL_ASPECT = 0.8     # 4:5; only ever a tiebreak when the shape is left open
STATUS_ASPECT = 9 / 16 # a WhatsApp status or an Instagram story: the whole phone screen


def read_shape(asked) -> tuple[float | None, bool, bool]:
    """What someone asked for as a slide shape, as (shape, mixed, status).

    Takes a number, a ratio such as 4:5, or auto, mixed, status or story. 9:16 is a status
    however it is written, because a carousel cannot be that tall.
    """
    text = str("auto" if asked is None else asked).strip().lower()
    if text in ("auto", "mixed"):
        return None, text == "mixed", False
    if text in ("status", "story"):
        return STATUS_ASPECT, False, True
    try:
        w, colon, h = text.partition(":")
        value = float(w) / float(h if colon else 1)
        if not 0 < value < math.inf:
            raise ValueError
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"{asked!r} isn't a slide shape. Use a ratio such as 3:4 or 0.75, "
                         "or auto, mixed or status.") from None
    status = abs(value - STATUS_ASPECT) < 0.005
    return (STATUS_ASPECT if status else value), False, status


def shared_shape(groups, aspects, steps: int = 120) -> float:
    """One shape for the whole carousel, chosen to suit the set.

    Instagram is reported to drop HDR when slides differ in shape, so every slide lands on the
    same one. Only used when the shape is left open; normally it is pinned to 3:4.
    """
    best, best_total = None, math.inf
    for i in range(steps + 1):
        a = MIN_ASPECT * (MAX_ASPECT / MIN_ASPECT) ** (i / steps)
        total = 0.05 * abs(math.log(a / IDEAL_ASPECT))
        for g in groups:
            total += shape_cost([aspects[i] for i in g], a)
        if total < best_total:
            best, best_total = a, total
    return best

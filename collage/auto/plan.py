"""Turning a group of photos into an actual arrangement on a slide.

For each slide this picks the arrangement, and with it the canvas shape, that crops nothing.
Tessera's fit_sizes() reports the aspect at which every photo in an arrangement shows uncropped,
so instead of fixing a canvas and cropping photos into it, this fixes the photos and derives the
canvas from them -- then clamps that to what Instagram will accept.

Every tile is 'contain', so even where gaps and rounding shift things by a pixel nothing is ever
cut; the fill behind it shows instead.

A status is the exception. It fills a phone screen, which almost no set of photos does by itself,
and strips of blur between the photos look worse there than a trim. So its tiles are 'cover',
placed by frame_tile() to keep faces and whatever the eye goes to.
"""

import random

from .. import layout
from .shape import (MAX_ASPECT, MIN_ASPECT, STATUS_ASPECT, UNEVEN, clamp_to_instagram,
                    shared_shape)

STYLE = {"shape": "rounded", "radius": 0.025, "gap": 0.012, "margin": 0.025}
PADDING = "#000000"   # matting reads better than white, especially next to HDR


def _spread(values) -> float:
    """How uneven the tiles are; 0 means all the same size."""
    if len(values) < 2:
        return 0.0
    import math
    logs = [math.log(v) for v in values]
    mean = sum(logs) / len(logs)
    return (sum((v - mean) ** 2 for v in logs) / len(logs)) ** 0.5


def _permutations(xs):
    if len(xs) <= 1:
        return [list(xs)]
    out = []
    for i, x in enumerate(xs):
        for rest in _permutations(list(xs[:i]) + list(xs[i + 1:])):
            out.append([x] + rest)
    return out


MAX_ORDERS = 120   # enough to find a near-perfect fit for ten photos in a few seconds


def _orders(ids, aspect_of):
    """The orders worth trying for a slide's photos.

    Up to five, all of them. Beyond that there are far too many (ten photos have 3.6 million), but
    swapping two photos of the same shape changes nothing about the fit, so only the order of the
    shapes is varied, and photos of one shape keep the order they came in. Where even that is too
    many, a fixed-seed sample is tried, so the same folder always gives the same slide.
    """
    if len(ids) <= 5:
        return _permutations(ids)
    shapes = [round(aspect_of(i), 2) for i in ids]
    rng = random.Random(0)
    patterns = {tuple(shapes): None}       # a dict, to keep the order they were found in
    for _ in range(MAX_ORDERS * 5):
        if len(patterns) >= MAX_ORDERS:
            break
        patterns[tuple(rng.sample(shapes, len(shapes)))] = None
    out = []
    for pattern in patterns:
        queues = {}
        for i, s in zip(ids, shapes):
            queues.setdefault(s, []).append(i)
        out.append([queues[s].pop(0) for s in pattern])
    return out


def _lay_out(tree, aspect: float):
    k = 1000.0 / max(aspect, 1.0)
    W, H = aspect * k, 1.0 * k
    ids = layout.leaves(tree)
    tiles = {i: {"id": i, "mediaId": i, "fit": "contain", "zoom": 1, "panX": 0, "panY": 0,
                 "floating": False, "rect": None, "rotation": 0, "z": 0, "start": 0, "audio": False}
             for i in ids}
    laid = layout.compute_layout({"style": STYLE, "tiles": tiles, "tree": tree}, W, H)
    return W, H, laid["items"]


def _options(ids, aspect_of):
    """Every arrangement of one slide, each with the canvas shape it implies uncropped."""
    out = []
    orders = _orders(ids, aspect_of)
    for tpl in layout.templates(len(ids)):
        for order in orders:
            tree = layout.relabel(tpl, order)
            natural = layout.fit_sizes(tree, aspect_of)   # also sets the tree's uncropped sizes
            if not (natural and natural > 0 and natural == natural and natural != float("inf")):
                continue
            _W, _H, items = _lay_out(tree, clamp_to_instagram(natural))
            out.append({
                "tree": layout.clone(tree),
                "natural": natural,
                "evenness": _spread([i["rect"]["w"] * i["rect"]["h"] for i in items]),
            })
    return out


def misfit(option, aspect: float) -> float:
    """How badly an arrangement suits a canvas shape.

    The first term is the share of the slide left over as fill once the arrangement is centred in
    the canvas; the second stops it buying a snug fit with one big photo and a row of slivers.
    Must match shape_cost() in shape.py, which uses the same numbers to decide what goes on a
    slide in the first place.
    """
    nat = option["natural"]
    return (1 - min(nat, aspect) / max(nat, aspect)) + UNEVEN * option["evenness"]


def fill_in_layout(doc: dict, members) -> float:
    """The share of the canvas that really ends up as blurred fill, in the arrangement rendered.

    shape.fill_fraction() answers a different question: the fill of the best arrangement these
    shapes could have. It searches every guillotine split by aspect algebra, while the planner
    can only build what layout.templates() offers, so the two disagree whenever the best split
    is not one of those templates -- four landscapes on a 3:4 slide report 6% and render 40%.
    Anything shown to a person has to come from here instead.

    `doc` is a plan or the editor payload built from one; both carry the canvas shape and the
    tile rectangles, under different keys.

    A tile edited to `cover` crops instead of filling, so it adds no blurred area. Zoom and pan
    are not modelled: a zoomed tile is measured as if shown whole, so an edit that zooms in
    reads as more fill than it has.
    """
    canvas = doc["canvas"]["aspect"] if "canvas" in doc else doc["aspect"]
    ratio = canvas[0] / canvas[1]
    if ratio <= 0:
        return 0.0
    aspect_of = {}
    for m in members:                      # tiles carry pids before the import, media ids after
        for key in (m.get("pid"), m.get("id")):
            if key:
                aspect_of[key] = m["aspect"]

    W, H = 1.0, 1.0 / ratio
    waste = 0.0
    for tile in doc["tiles"]:
        a = aspect_of.get(tile["mediaId"])
        tw, th = tile["w"] * W, tile["h"] * H
        if not a or tw <= 0 or th <= 0 or tile.get("fit") == "cover":
            continue
        pw, ph = (tw, tw / a) if a > tw / th else (th * a, th)
        waste += tw * th - pw * ph
    return waste / (W * H)


MAX_TRIM = 1 / 3   # most of a photo a status may cut; past this it is shown whole, over blur
FACE_ROOM = 0.25   # space kept round a face, in face widths: the box stops short of the hair


def frame_tile(aspect: float, cell: float, focus: dict | None = None) -> dict | None:
    """How to fill a cell with a photo of another shape, or None if it should be shown whole.

    The crop slides along the one direction there is anything to lose. It never cuts a face: if
    they do not all fit, the photo is shown whole. Within that it goes where the eye does,
    leaning to the middle so that a photo of nothing in particular is not cropped oddly.
    """
    focus = focus or {}
    seen = min(aspect, cell) / max(aspect, cell)
    if 1 - seen > MAX_TRIM:
        return None
    sideways = aspect > cell
    lowest, highest = 0.0, 1 - seen
    for left, top, right, bottom in focus.get("faces") or []:
        a, b = (left, right) if sideways else (top, bottom)
        room = FACE_ROOM * (b - a)
        lowest = max(lowest, min(1.0, b + room) - seen)
        highest = min(highest, max(0.0, a - room))
    if lowest > highest + 1e-9:
        return None

    heat = focus.get("x" if sideways else "y") or [1.0]
    total = sum(heat) or 1.0

    def caught(start):
        end, n = start + seen, len(heat)
        return sum(v * max(0.0, min(end, (i + 1) / n) - max(start, i / n)) * n
                   for i, v in enumerate(heat)) / total

    steps = 60
    middle = (1 - seen) / 2
    start = max((lowest + (highest - lowest) * i / steps for i in range(steps + 1)),
                key=lambda s: (round(caught(s) - 0.1 * abs(s - middle), 6), -abs(s - middle)))
    pan = 1 - 2 * start / (1 - seen) if seen < 1 - 1e-6 else 0.0
    pan = round(max(-1.0, min(1.0, pan)), 4)
    return {"fit": "cover", "panX": pan if sideways else 0, "panY": 0 if sideways else pan}


def trim_in_layout(doc: dict, members) -> float:
    """The most any one photo on the slide loses to its crop. `doc` is a plan or a payload."""
    canvas = doc["canvas"]["aspect"] if "canvas" in doc else doc["aspect"]
    aspect_of = {m[key]: m["aspect"] for m in members for key in ("pid", "id") if m.get(key)}
    most = 0.0
    for t in doc["tiles"]:
        a = aspect_of.get(t["mediaId"])
        if a and t.get("fit") == "cover" and t["w"] > 0 and t["h"] > 0:
            cell = t["w"] * canvas[0] / (t["h"] * canvas[1])
            most = max(most, 1 - min(a, cell) / max(a, cell))
    return most


def plan_slides(slides, target: float | None, mixed: bool = False,
                status: bool = False) -> list[dict]:
    """One plan per slide: canvas shape, and every tile's rect as a fraction of the canvas.

    `target` pins the shape for the whole carousel; None searches for the shape that suits the
    set. One shared shape matters because Instagram is reported to drop HDR when slides differ.

    `mixed` gives that up on purpose: every slide gets the shape that suits its own photos, and
    `target` is ignored.

    `status` makes every slide 9:16 and trims photos to fill it; `target` is ignored there too.
    """
    per_slide = [_options([m["pid"] for m in s["members"]],
                          lambda i, s=s: next(m["aspect"] for m in s["members"] if m["pid"] == i))
                 for s in slides]

    if status:
        shapes = [STATUS_ASPECT] * len(per_slide)
    elif mixed:
        shapes = [_search_shape([options]) for options in per_slide]
    else:
        shared = clamp_to_instagram(target) if target is not None else _search_shape(per_slide)
        shapes = [shared] * len(per_slide)

    plans = []
    for options, shape in zip(per_slide, shapes):
        pick = min(options, key=lambda o: misfit(o, shape))
        W, H, items = _lay_out(pick["tree"], shape)
        plans.append({
            "aspect": [shape, 1],
            # Kept so the slide can be reopened in the editor, which works on the tree rather
            # than on the flat rectangles the renderer wants.
            "tree": pick["tree"],
            "natural": round(pick["natural"], 4),
            # Fill appears wherever the canvas shape differs from what the photos wanted.
            "matted": abs(pick["natural"] / shape - 1) > 0.02,
            "tiles": [{
                "mediaId": it["tile"]["mediaId"],
                "x": it["rect"]["x"] / W, "y": it["rect"]["y"] / H,
                "w": it["rect"]["w"] / W, "h": it["rect"]["h"] / H,
                "radius": it["radius"] / min(W, H), "rotation": 0,
                "fit": "contain", "zoom": 1, "panX": 0, "panY": 0, "start": 0, "audio": False,
            } for it in items],
        })
    if status:
        for s, p in zip(slides, plans):
            by_pid = {m["pid"]: m for m in s["members"]}
            p["status"] = True
            for t in p["tiles"]:
                m = by_pid[t["mediaId"]]
                t.update(frame_tile(m["aspect"], t["w"] * STATUS_ASPECT / t["h"], m.get("focus"))
                         or {})
            p["matted"] = any(t["fit"] == "contain" for t in p["tiles"])
    return plans


def _search_shape(per_slide) -> float:
    import math
    best, best_total = None, math.inf
    for i in range(121):
        a = MIN_ASPECT * (MAX_ASPECT / MIN_ASPECT) ** (i / 120)
        total = 0.05 * abs(math.log(a / 0.8))
        for options in per_slide:
            total += min(misfit(o, a) for o in options)
        if total < best_total:
            best, best_total = a, total
    return best


__all__ = ["plan_slides", "misfit", "fill_in_layout", "frame_tile", "trim_in_layout", "STYLE", "PADDING", "shared_shape"]

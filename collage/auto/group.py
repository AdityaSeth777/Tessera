"""Deciding which photos share a slide.

Three passes, in this order, and the order is the whole design:

  1. Subject.  Photos that look alike, are of alike things, and were taken near each other in time
     are grouped. Nothing about shape is considered.
  2. Shape, inside one subject.  A group is split into the slides whose shapes work best. Subject
     is already settled here, so only shape has a say.
  3. Shape, across subjects, and only as a repair.  A slide that would still be mostly blurred
     fill may join with another slide whole. It may never reach inside one and take a photo out:
     that is what separates two shots of the same toy car to go and fix an unrelated slide, and
     it gets the shapes right and the subjects wrong.
"""

import numpy as np

from .shape import MAX_TILES, partitions, shape_cost, waste_of

REACH = 0.85       # how far from a slide's subject to look when only fill would fix its shape
DUPLICATE = 0.035
#   Fingerprint distance below which two files are the same shot. 0.02 was too tight: two frames
#   of one burst, a hair apart in zoom and sharing a capture second, measured 0.0236 and both
#   went into the post. In that folder the nearest genuinely different pair sat at 0.0604, so
#   this leaves roughly as much room below as above. Measured on one folder, so treat it as a
#   starting point rather than a settled number.


def label_distance(items: list[dict]) -> np.ndarray:
    vocab = sorted({label for it in items for label in it["labels"]})
    if not vocab:
        return np.zeros((len(items), len(items)), np.float32)
    index = {label: i for i, label in enumerate(vocab)}
    m = np.zeros((len(items), len(vocab)), np.float32)
    for row, it in enumerate(items):
        for label, conf in it["labels"].items():
            m[row, index[label]] = conf
    # A label on every photo (outdoor, sky) says nothing about grouping; weight it down.
    m *= np.log(len(items) / np.maximum((m > 0).sum(0), 1)) + 1.0
    m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-6)
    return np.clip(1.0 - m @ m.T, 0, 2)


def distances(items, window_hours: float, weights) -> np.ndarray:
    """How unalike every pair is: how they look, what is in them, and how far apart in time."""
    vectors = np.stack([it["vector"] for it in items])
    look = np.clip(1.0 - vectors @ vectors.T, 0, 2)
    content = label_distance(items)
    times = np.array([it["taken_at"] for it in items], np.float64)
    when = np.clip(np.abs(times[:, None] - times[None, :]) / 3600.0 / max(window_hours, 1e-6), 0, 1)
    w_look, w_content, w_when = weights
    total = w_look * look + w_content * content + w_when * when.astype(np.float32)
    np.fill_diagonal(total, 0.0)
    return total / (w_look + w_content + w_when)


def merge_closest(dist: np.ndarray, cap: int, cutoff: float) -> list[list[int]]:
    """Join the two closest clusters over and over, never past `cap` members or `cutoff` apart."""
    clusters = {i: [i] for i in range(dist.shape[0])}
    while True:
        best, best_d = None, cutoff
        keys = list(clusters)
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if len(clusters[a]) + len(clusters[b]) > cap:
                    continue
                d = float(dist[np.ix_(clusters[a], clusters[b])].mean())
                if d < best_d:
                    best, best_d = (a, b), d
        if best is None:
            return list(clusters.values())
        a, b = best
        clusters[a] += clusters.pop(b)


def drop_duplicates(items: list[dict]) -> tuple[list[dict], list[tuple[str, str]]]:
    """Two shots of the same thing a second apart: keep the better one, mention the other.

    Only ever drops it from the carousel. Nothing is deleted from the folder.
    """
    kept, twins = [], []
    for it in sorted(items, key=lambda x: -x["aesthetics"]):
        same = next((k for k in kept
                     if k["kind"] == it["kind"]
                     and float(1.0 - k["vector"] @ it["vector"]) < DUPLICATE), None)
        if same is None:
            kept.append(it)
        else:
            twins.append((it["name"], same["name"]))
    kept.sort(key=lambda x: x["taken_at"])
    return kept, twins


def reshape_groups(groups, aspects, target: float, per_slide: float) -> list[list[int]]:
    """Split one subject's photos into the slides whose shapes work best.

    Two 3:4 portraits side by side are 3:2 and stacked they are 3:8, neither of which fits a 3:4
    slide; four of them in a 2x2 are exactly 3:4, and one alone is too.
    """
    def cost(part):
        return (sum(waste_of(sub, aspects, target) * len(sub) for sub in part)
                + per_slide * len(part))

    out = []
    for g in groups:
        options = [p for p in partitions(list(g)) if all(len(s) <= MAX_TILES for s in p)]
        out += min(options, key=cost)
    return out


def rescue_filler(slides, dist, aspects, target: float, reach: float = REACH) -> list[list[int]]:
    """A last resort for slides that would otherwise be mostly blur.

    Joins slides whole and never reaches inside one. Pulling a single photo across is what
    separates two shots of the same toy car to go and fix an unrelated slide: the shapes come out
    right and the subjects come out wrong. Joining whole slides cannot do that -- a cafe at night
    and a pair of toy cars become one slide of three, and the pair stays a pair.

    Fires only where at least one of the two would otherwise need real fill, only when joining
    actually reduces it, and of the slides that qualify it takes the most related.
    """
    slides = [list(s) for s in slides]

    def waste(g):
        return waste_of(g, aspects, target) * len(g)

    while True:
        best, best_near = None, None
        for i in range(len(slides)):
            for j in range(i + 1, len(slides)):
                a, b = slides[i], slides[j]
                if len(a) + len(b) > MAX_TILES:
                    continue
                # Two slides that both already work are left exactly as the subject left them.
                if waste_of(a, aspects, target) <= 0 and waste_of(b, aspects, target) <= 0:
                    continue
                if waste(a) + waste(b) - waste(a + b) <= 1e-9:
                    continue
                near = float(np.mean([dist[x][y] for x in a for y in b]))
                if near > reach or (best_near is not None and near >= best_near):
                    continue
                best, best_near = (i, j), near
        if best is None:
            return slides
        i, j = best
        slides[i] = slides[i] + slides[j]
        slides.pop(j)


def group_media(items, tight: float, window_hours: float, weights,
                target: float, per_slide: float, reach: float = REACH) -> list[dict]:
    """Slides of up to four, plus a single-photo slide for anything that matches nothing.

    Clips only ever share a slide with clips: a collage of stills and moving tiles reads badly,
    and the export formats differ.
    """
    slides = []
    for kind in ("image", "video"):
        group = [it for it in items if it["kind"] == kind]
        if not group:
            continue
        if len(group) == 1:
            slides.append({"kind": kind, "members": group})
            continue
        dist = distances(group, window_hours, weights)
        shapes = [it["aspect"] for it in group]
        idxs = merge_closest(dist, MAX_TILES, tight)                  # subject decides first
        if target:
            idxs = reshape_groups(idxs, shapes, target, per_slide)    # then shape, within a subject
            idxs = rescue_filler(idxs, dist, shapes, target, reach)   # and only then, across
        for idx in idxs:
            members = sorted((group[i] for i in idx), key=lambda m: -m["aesthetics"])
            slides.append({"kind": kind, "members": members})
    return summarise(slides)


def summarise(slides: list[dict]) -> list[dict]:
    """What each slide is of, how good it is and when it was taken, oldest first."""
    for s in slides:
        s["aesthetics"] = max(m["aesthetics"] for m in s["members"])
        s["taken_at"] = min(m["taken_at"] for m in s["members"])
        v = np.mean([m["vector"] for m in s["members"]], axis=0)
        s["vector"] = v / (np.linalg.norm(v) or 1.0)
        s["labels"] = {}
        for m in s["members"]:
            for label, conf in m["labels"].items():
                s["labels"][label] = max(s["labels"].get(label, 0), conf)
    slides.sort(key=lambda s: s["taken_at"])
    return slides


def one_slide(items, most: int) -> tuple[list[dict], list[tuple[str, str]]]:
    """Everything on a single slide, in the order it was taken, and what had to stay off it.

    Photos only, unless the folder has nothing but clips: a clip would turn the whole slide into
    a video and cost the photos their HDR. Past `most`, the best-looking ones are kept.
    """
    kind = "image" if any(it["kind"] == "image" for it in items) else "video"
    left = [(it["name"], "a clip, and one slide holds photos") for it in items if it["kind"] != kind]
    ranked = sorted((it for it in items if it["kind"] == kind), key=lambda m: -m["aesthetics"])
    left += [(it["name"], f"one slide holds {most}, and others looked better") for it in ranked[most:]]
    members = sorted(ranked[:most], key=lambda m: m["taken_at"])
    return summarise([{"kind": kind, "members": members}]), left


# A slide costs something to look at, so a carousel nobody will swipe through is not free.
# Raising this is what shortens an over-long post.
SLIDE_COSTS = (1.2, 1.8, 2.6)


def fit_one_post(items, tight: float, window_hours: float, weights, limit: int,
                 target: float, reach: float = REACH):
    """The kindest grouping that still fits a single carousel.

    Subject tightness is the honest lever on length: if the post is too long, the answer is that
    photos have to count as alike more readily, not that slides get crammed.
    """
    attempts = []
    for per_slide in SLIDE_COSTS:
        for t in (tight, *[round(tight + 0.05 * i, 2) for i in range(1, 13)]):
            made = group_media(items, t, window_hours, weights, target, per_slide, reach)
            attempts.append((len(made), t, per_slide, made))
            if len(made) <= limit:
                return made, t, per_slide
    fewest = min(attempts, key=lambda x: x[0])
    return fewest[3], fewest[1], fewest[2]


SKIP_IN_SUMMARY = {"outdoor", "indoor", "structure", "land", "sky", "material", "plant", "liquid"}


def describe(slide: dict, how_many: int = 3) -> str:
    """A few words for what a slide is of, for the terminal and the review screen."""
    ranked = sorted(((c, label) for label, c in slide["labels"].items()
                     if label not in SKIP_IN_SUMMARY), reverse=True)
    return ", ".join(label for _, label in ranked[:how_many]) or "mixed"

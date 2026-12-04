"""The layout engine, in Python.

A docked layout is a guillotine tree, exactly as in static/js/layout.js:

    leaf:  {"t": "leaf", "id": ...}
    split: {"t": "split", "dir": "row" | "col", "sizes": [...], "children": [...]}

'row' places children side by side, 'col' stacks them.

The browser owns the interactive copy of this engine; this one exists so the server and the
`tessera auto` command can work out a layout without a browser or a Node install. The two have to
agree exactly, or a slide would be arranged one way in the review screen and another way in the
file: tests/test_layout_parity.py runs both over the same inputs and compares them.

Port notes, for anyone changing either copy:
  * templates() de-duplicates by serialising each tree. The exact text differs between the two
    languages; only consistency within one of them matters, so the surviving set is the same.
  * fit_sizes() writes into the tree it is given, like its JS counterpart.
"""

import json
from functools import lru_cache

MAX_TILES = 10


def leaf(tile_id) -> dict:
    return {"t": "leaf", "id": tile_id}


def split(direction: str, children: list) -> dict:
    if len(children) == 1:
        return children[0]
    return {"t": "split", "dir": direction, "sizes": [1] * len(children), "children": children}


def other(direction: str) -> str:
    return "col" if direction == "row" else "row"


def leaves(node, out=None) -> list:
    out = [] if out is None else out
    if not node:
        return out
    if node["t"] == "leaf":
        out.append(node["id"])
    else:
        for child in node["children"]:
            leaves(child, out)
    return out


def clone(node):
    return json.loads(json.dumps(node)) if node else None


def remove_leaf(node, tile_id):
    if not node:
        return None
    if node["t"] == "leaf":
        return None if node["id"] == tile_id else node
    kids, sizes = [], []
    for i, child in enumerate(node["children"]):
        kept = remove_leaf(child, tile_id)
        if kept:
            kids.append(kept)
            sizes.append(node["sizes"][i])
    if not kids:
        return None
    if len(kids) == 1:
        return kids[0]
    return {**node, "children": kids, "sizes": sizes}


def relabel(node, ids: list) -> dict:
    counter = [0]

    def walk(n):
        if n["t"] == "leaf":
            tile_id = ids[counter[0]]
            counter[0] += 1
            return leaf(tile_id)
        return {**n, "sizes": list(n["sizes"]), "children": [walk(c) for c in n["children"]]}

    return walk(node)


# ------------------------------------------------------------ templates

def _compositions(n: int, max_part: int, max_parts: int) -> list:
    out = []

    def rec(left, acc):
        if left == 0:
            out.append(list(acc))
            return
        if len(acc) >= max_parts:
            return
        for p in range(1, min(max_part, left) + 1):
            rec(left - p, acc + [p])

    rec(n, [])
    return out


def _groups(comp, outer: str, start: int = 0) -> dict:
    k = start
    parts = []
    for count in comp:
        kids = []
        for _ in range(count):
            kids.append(leaf(k))
            k += 1
        parts.append(split(other(outer), kids))
    return split(outer, parts)


def _side_comp(m: int) -> list:
    if m <= 3:
        return [1] * m
    out, left = [], m
    while left > 0:
        out.append(min(2, left))
        left -= 2
    return out


def _balanced_comp(m: int) -> list:
    table = {1: [1], 2: [2], 3: [3], 4: [2, 2], 5: [2, 3], 6: [3, 3], 7: [3, 4], 8: [4, 4], 9: [3, 3, 3]}
    return table.get(m) or _side_comp(m)


def _heroes(n: int) -> list:
    if n < 3:
        return []
    m = n - 1
    out = []

    def side(start):
        return _groups(_side_comp(m), "col", start)

    def strip(start):
        return _groups([1] * m if m <= 4 else _side_comp(m), "row", start)

    # one big photo with the rest stacked beside it, then the mirror of that
    out.append({**split("row", [leaf(0), side(1)]), "sizes": [1.3, 1]})
    out.append({**split("row", [side(0), leaf(m)]), "sizes": [1, 1.3]})
    # one big photo above the rest in a strip, then the mirror
    out.append({**split("col", [leaf(0), strip(1)]), "sizes": [1.3, 1]})
    out.append({**split("col", [strip(0), leaf(m)]), "sizes": [1, 1.3]})
    if m >= 4:
        out.append({**split("row", [leaf(0), _groups(_balanced_comp(m), "col", 1)]), "sizes": [1, 1]})
        out.append({**split("col", [leaf(0), _groups(_balanced_comp(m), "row", 1)]), "sizes": [1, 1]})
    return out


@lru_cache(maxsize=64)
def _templates_cached(n: int) -> tuple:
    if n <= 0:
        return ()
    if n == 1:
        return (json.dumps(leaf(0)),)
    found = []
    max_part = n if n <= 5 else 4
    for comp in _compositions(n, max_part, 4):
        found.append(_groups(comp, "col"))
        found.append(_groups(comp, "row"))
    found += _heroes(n)
    seen, uniq = set(), []
    for tree in found:
        key = json.dumps(tree)
        if key not in seen:
            seen.add(key)
            uniq.append(key)
    return tuple(uniq)


def templates(n: int) -> list:
    """Every arrangement worth trying for n tiles. Fresh copies: callers write into them."""
    return [json.loads(t) for t in _templates_cached(n)]


# ------------------------------------------------------------ auto fit

def fit_sizes(node, aspect_of) -> float:
    """Set split sizes so every leaf keeps its media aspect, and return the tree's natural aspect.

    Side by side, aspects add; stacked, their reciprocals add. Writes into `node`, as in JS."""
    if node["t"] == "leaf":
        return aspect_of(node["id"])
    kids = [fit_sizes(c, aspect_of) for c in node["children"]]
    if node["dir"] == "row":
        node["sizes"] = kids
        return sum(kids)
    node["sizes"] = [1.0 / a for a in kids]
    return 1.0 / sum(node["sizes"])


def leaf_areas(node, area: float = 1.0, out=None) -> list:
    out = [] if out is None else out
    if node["t"] == "leaf":
        out.append(area)
        return out
    total = sum(node["sizes"])
    for i, child in enumerate(node["children"]):
        leaf_areas(child, area * node["sizes"][i] / total, out)
    return out


def score(tree, natural: float, canvas_aspect: float) -> float:
    import math
    logs = [math.log(a) for a in leaf_areas(tree)]
    mean = sum(logs) / len(logs)
    sd = (sum((v - mean) ** 2 for v in logs) / len(logs)) ** 0.5
    return abs(math.log(natural / canvas_aspect)) * 1.6 + sd * 0.45


def evaluate(tpl, ids, aspect_of, canvas_aspect) -> dict:
    tree = relabel(tpl, ids)
    natural = fit_sizes(tree, aspect_of)
    return {"tree": tree, "natural": natural, "cost": score(tree, natural, canvas_aspect)}


# ------------------------------------------------------------ geometry

def placement(tw, th, mw, mh, fit, zoom, pan_x, pan_y) -> dict:
    base = max(tw / mw, th / mh) if fit == "cover" else min(tw / mw, th / mh)
    s = base * zoom
    dw, dh = mw * s, mh * s
    max_x, max_y = abs(dw - tw) / 2, abs(dh - th) / 2

    def cl(v):
        return max(-1.0, min(1.0, v))

    return {"left": (tw - dw) / 2 + cl(pan_x) * max_x, "top": (th - dh) / 2 + cl(pan_y) * max_y,
            "dw": dw, "dh": dh, "maxX": max_x, "maxY": max_y}


def _layout_tree(node, r, gap, rects):
    if node["t"] == "leaf":
        rects[node["id"]] = r
        return
    k = len(node["children"])
    horiz = node["dir"] == "row"
    span = r["w"] if horiz else r["h"]
    avail = max(1e-6, span - gap * (k - 1))
    total = sum(node["sizes"])
    pos = r["x"] if horiz else r["y"]
    for i, child in enumerate(node["children"]):
        length = avail * node["sizes"][i] / total
        cr = ({"x": pos, "y": r["y"], "w": length, "h": r["h"]} if horiz
              else {"x": r["x"], "y": pos, "w": r["w"], "h": length})
        _layout_tree(child, cr, gap, rects)
        pos += length
        if i < k - 1:
            pos += gap


def compute_layout(state: dict, W: float, H: float) -> dict:
    """Resolve every tile to its final rect in a W x H canvas."""
    S = min(W, H)
    style = state["style"]
    gap, margin = style["gap"], style["margin"]
    shape, radius = style.get("shape", "rect"), style.get("radius", 0)
    rects = {}
    m = margin * S
    if state.get("tree"):
        _layout_tree(state["tree"], {"x": m, "y": m, "w": W - 2 * m, "h": H - 2 * m}, gap * S, rects)

    out = []

    def push(tile, r):
        rect, rad = r, 0.0
        if shape == "circle":
            side = min(r["w"], r["h"])
            rect = {"x": r["x"] + (r["w"] - side) / 2, "y": r["y"] + (r["h"] - side) / 2,
                    "w": side, "h": side}
            rad = side / 2
        elif shape == "rounded":
            rad = min(radius * S, min(r["w"], r["h"]) / 2)
        out.append({"tile": tile, "rect": rect, "radius": rad, "cell": r})

    tiles = state["tiles"]
    for tile_id in leaves(state.get("tree")):
        if tile_id in tiles and tile_id in rects:
            push(tiles[tile_id], rects[tile_id])
    for tile in sorted((t for t in tiles.values() if t.get("floating")), key=lambda t: t.get("z", 0)):
        r = tile["rect"]
        push(tile, {"x": r["x"] * W, "y": r["y"] * H, "w": r["w"] * W, "h": r["h"] * H})
    return {"items": out, "rects": rects}


def clip_time(duration: float, start: float, t: float) -> float:
    """A clip plays start..end and then loops back to start (matches the exporter)."""
    seg = duration - start
    return start + (t % seg) if seg > 0 else max(0.0, start)

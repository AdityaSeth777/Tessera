"""Folder in, carousel out.

Each run keeps its own photo library, under the Tessera data folder, so the library you curated
by hand never fills up with everything in a scan. The library is kept after the run rather than
thrown away: it is what lets you open a finished slide in the editor and change it.
"""

import hashlib
import json
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import media, render
from . import DEFAULT_OUT, MAX_SLIDES, ONE_SLIDE_MAX, analyse, build, group
from .plan import fill_in_layout, plan_slides, trim_in_layout
from .shape import STATUS_ASPECT


@dataclass
class Options:
    folder: Path
    out: Path
    shape: float | None = 0.75     # None searches for the shape that suits the set
    mixed: bool = False            # each slide its own shape; `shape` should then be None
    status: bool = False           # 9:16, trimmed to fill a phone screen; fixes the shape
    one_post: bool = True
    one_slide: bool = False        # every photo on a single slide, up to ONE_SLIDE_MAX
    tight: float = 0.55
    window_hours: float = 24.0
    weights: tuple = (0.45, 0.35, 0.20)
    reach: float = group.REACH
    limit: int | None = None
    keep_junk: bool = False
    keep_duplicates: bool = False
    fill: bool = True
    video_width: int = 1080
    rescan: bool = False

    def __post_init__(self):
        if self.status:
            self.shape, self.mixed = STATUS_ASPECT, False


def default_out(folder: Path, status: bool = False) -> Path:
    """Where a folder's slides go. Writing clears the slides already there, so a status has a
    folder of its own instead of replacing the feed post made from the same photos."""
    return DEFAULT_OUT.expanduser() / (f"{folder.name} status" if status else folder.name)


@dataclass
class Result:
    slides: list = field(default_factory=list)
    plans: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    twins: list = field(default_factory=list)
    broken: list = field(default_factory=list)
    rendered: list = field(default_factory=list)
    shape: float = 0.75            # the first slide's; with `mixed`, the others may differ
    mixed: bool = False
    status: bool = False
    library: Path | None = None
    seconds: float = 0.0


def library_for(folder: Path) -> Path:
    """A library per source folder, beside Tessera's own, not inside your pictures.

    Named after the folder so it can be recognised, but ending in a digest of the whole path:
    two folders both called "Trip" are not the same folder, and sharing a library would have
    one quietly overwriting the other's post.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-") or "folder"
    digest = hashlib.sha256(str(folder).encode()).hexdigest()[:8]
    return media.WORKSPACE / "auto" / f"{slug}-{digest}"


def remember_folder(home: Path, folder: Path) -> None:
    """Record which folder a library belongs to, so it can be listed by name and deleted."""
    home.mkdir(parents=True, exist_ok=True)
    (home / "source.json").write_text(json.dumps({"folder": str(folder), "used": time.time()}))


def libraries() -> list[dict]:
    """Every folder Tessera has kept something for, newest first."""
    root = media.WORKSPACE / "auto"
    out = []
    for home in sorted(root.glob("*")) if root.is_dir() else []:
        if not home.is_dir():
            continue
        try:
            said = json.loads((home / "source.json").read_text())
        except (OSError, ValueError):
            said = {}
        folder = said.get("folder") or ""
        out.append({"home": str(home), "folder": folder,
                    "name": Path(folder).name if folder else home.name,
                    "missing": bool(folder) and not Path(folder).is_dir(),
                    "bytes": library_size(home), "used": said.get("used", 0)})
    return sorted(out, key=lambda lib: -lib["used"])


def forget_media(home: Path) -> None:
    """Drop a run's imported copies, keeping what Vision said about the originals.

    The analysis cache is the expensive part and stays valid as long as the files do; the media
    is just copies, and re-importing them is quick.
    """
    shutil.rmtree(home / "media", ignore_errors=True)
    shutil.rmtree(home / "cache", ignore_errors=True)
    (home / "cache").mkdir(parents=True, exist_ok=True)


def forget_folder(folder: Path) -> Path:
    """Remove everything remembered about a folder, analysis included."""
    home = library_for(folder)
    shutil.rmtree(home, ignore_errors=True)
    return home


def library_size(home: Path) -> int:
    return sum(p.stat().st_size for p in home.rglob("*") if p.is_file())


class _Library:
    """Point the media and render modules at one library for the duration of a run."""

    FIELDS = (("WORKSPACE", lambda h: h), ("MEDIA_DIR", lambda h: h / "media"),
              ("CACHE_DIR", lambda h: h / "cache"), ("INDEX", lambda h: h / "media" / "index.json"))

    def __init__(self, home: Path):
        self.home = home
        self.saved = {}

    def __enter__(self):
        for name, make in self.FIELDS:
            self.saved[name] = getattr(media, name)
            setattr(media, name, make(self.home))
        self.saved["EXPORT_DIR"] = render.EXPORT_DIR
        (self.home / "cache").mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *exc):
        for name, _ in self.FIELDS:
            setattr(media, name, self.saved[name])
        render.EXPORT_DIR = self.saved["EXPORT_DIR"]
        return False


_OWN: dict | None = None
ACTIVE: Path | None = None


def activate(home: Path | None) -> None:
    """Point Tessera at an auto library, or back at the library you curated by hand.

    One person, one Mac, one window: which library is in use is the same question as which post
    is on screen, so it is held here rather than threaded through every request. The server only
    switches between posts, and refuses to while a render is running.
    """
    global _OWN, ACTIVE
    if ACTIVE is None:      # remembered on the way out, so it is always the current one
        _OWN = {name: getattr(media, name) for name, _ in _Library.FIELDS}
    for name, make in _Library.FIELDS:
        setattr(media, name, _OWN[name] if home is None else make(home))
    if home is not None:
        (home / "cache").mkdir(parents=True, exist_ok=True)
    ACTIVE = home


def scan(opts: Options, progress=None) -> Result:
    """Read the folder and work out the slides. Renders nothing."""
    analyse.require()
    say = progress or (lambda **_: None)
    started = time.time()
    res = Result(library=library_for(opts.folder))
    remember_folder(res.library, opts.folder)

    found = analyse.find_media(opts.folder, opts.limit)
    say(stage="scan", total=len(found))
    if not found:
        return res

    cache_path = res.library / "analysis.json"
    cached = {} if opts.rescan else analyse.load_cache(cache_path)
    fresh, items = {}, []
    tmp = Path(tempfile.mkdtemp(prefix="tessera-auto-"))
    try:
        for n, f in enumerate(found, 1):
            key = analyse.cache_key(f["path"])
            if key in cached:
                it = {**analyse.decode(cached[key]), **f}
                fresh[key] = cached[key]
            else:
                try:
                    it = analyse.read_one(f, tmp)
                except Exception as e:
                    res.skipped.append((f["name"], str(e).splitlines()[0][:80]))
                    say(stage="read", n=n, name=f["name"], status="skipped")
                    continue
                fresh[key] = analyse.encode(it)
            junk, why = (False, "") if opts.keep_junk else analyse.is_junk(it)
            say(stage="read", n=n, name=f["name"], kind=it["kind"],
                aesthetics=round(it["aesthetics"], 2), status="skipped" if junk else "ok", why=why)
            if junk:
                res.skipped.append((f["name"], why))
                continue
            items.append(it)
        analyse.save_cache(cache_path, fresh)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if not items:
        return res
    if not opts.keep_duplicates:
        items, res.twins = group.drop_duplicates(items)

    say(stage="group", total=len(items))
    if opts.one_slide:
        res.slides, left = group.one_slide(items, ONE_SLIDE_MAX)
        res.skipped += left
    elif opts.one_post:
        res.slides, _tight, _cost = group.fit_one_post(
            items, opts.tight, opts.window_hours, opts.weights, MAX_SLIDES, opts.shape, opts.reach)
    else:
        res.slides = group.group_media(items, opts.tight, opts.window_hours, opts.weights,
                                       opts.shape, 1.2, opts.reach)

    lead = max(res.slides, key=lambda s: s["aesthetics"])
    res.slides = [lead] + sorted((s for s in res.slides if s is not lead),
                                 key=lambda s: s["taken_at"])
    for n, m in enumerate(m for s in res.slides for m in s["members"]):
        m["pid"] = f"m{n}"

    say(stage="plan", total=len(res.slides))
    res.plans = plan_slides(res.slides, opts.shape, opts.mixed, opts.status)
    res.mixed, res.status = opts.mixed, opts.status
    res.shape = res.plans[0]["aspect"][0] if res.plans else (opts.shape or 0.75)
    res.seconds = time.time() - started
    return res


def prepare(res: Result, opts: Options, progress=None) -> Result:
    """Fill and import the slides' photos, so they have ids and previews.

    Split from the rendering so the slides can be looked at, and changed, before anything is
    written: once this has run every member has a media id the editor can open.
    """
    say = progress or (lambda **_: None)
    scratch = Path(tempfile.mkdtemp(prefix="tessera-auto-"))
    try:
        with _Library(res.library):
            # Each import gets a fresh id, so without this a folder run twice would keep both
            # copies of everything and the library would grow without bound. The previous run's
            # slides are superseded anyway: the grouping has just been worked out again.
            forget_media(res.library)
            say(stage="import", total=sum(len(s["members"]) for s in res.slides))
            res.broken = build.import_slides(
                res.slides, res.plans, scratch, opts.video_width, opts.fill,
                on_file=lambda m, meta, err: say(stage="import", name=m["path"].name,
                                                 filled=bool(meta and m.get("filled")), why=err))
            keep = [(s, p) for s, p in zip(res.slides, res.plans) if s["members"]]
            res.slides, res.plans = [s for s, _ in keep], [p for _, p in keep]
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return res


def render_all(res: Result, opts: Options, progress=None, payloads=None) -> Result:
    """Write the slides. `payloads` overrides what a slide looks like, by index, after an edit."""
    say = progress or (lambda **_: None)
    out_dir = opts.out.expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    res.rendered = []
    with _Library(res.library):
        build.clear_old_slides(out_dir)
        say(stage="render", total=len(res.slides))
        for i, (slide, plan) in enumerate(zip(res.slides, res.plans), 1):
            payload = (payloads or {}).get(i)
            info = build.render_slide(slide, plan, out_dir, i, res.library / "cache",
                                      opts.video_width, payload)
            info["fill"] = fill_in_layout(payload or plan, slide["members"])
            info["index"] = i
            res.rendered.append(info)
            say(stage="render", n=i, total=len(res.slides), file=info["file"].name,
                long_edge=info["long_edge"], hdr=info["hdr"])
        save_plans(res, out_dir, payloads)
    return res


def finish(res: Result, opts: Options, progress=None) -> Result:
    """Fill, import and render the slides that `scan` worked out."""
    return render_all(prepare(res, opts, progress), opts, progress)


def save_plans(res: Result, out_dir: Path, payloads=None) -> Path:
    """Write what each slide is made of, so it can be reopened and changed later."""
    doc = {
        "version": 1,
        "library": str(res.library),
        "shape": res.shape,
        "mixed": res.mixed,
        "status": res.status,
        "slides": [{
            "index": i,
            "kind": s["kind"],
            "about": group.describe(s),
            "fill": round(fill_in_layout((payloads or {}).get(i) or p, s["members"]), 4),
            "trim": round(trim_in_layout((payloads or {}).get(i) or p, s["members"]), 4),
            "members": [{"id": m.get("id"), "name": m["path"].name, "aspect": m["aspect"]}
                        for m in s["members"]],
            "payload": (payloads or {}).get(i) or build.payload_for(p),
            "edited": bool((payloads or {}).get(i)),
        } for i, (s, p) in enumerate(zip(res.slides, res.plans), 1)],
    }
    path = out_dir / "slides.json"
    path.write_text(json.dumps(doc, indent=1))
    return path


def run(opts: Options, progress=None) -> Result:
    return finish(scan(opts, progress), opts, progress)

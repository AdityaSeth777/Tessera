"""`tessera auto` -- point Tessera at a folder and get a carousel out of it."""

import argparse
import sys
from pathlib import Path

from . import DEFAULT_OUT, MAX_SLIDES, ONE_SLIDE_MAX, analyse, group
from .pipeline import Options, default_out, finish, forget_folder, library_for, library_size, scan
from .shape import read_shape

HELP = """\
Sort a folder of photos and clips into one Instagram carousel.

  tessera auto ~/Pictures/Trip            make the post
  tessera auto ~/Pictures/Trip --plan     show what it would make, render nothing
  tessera auto ~/Pictures/Trip --shape status   for a WhatsApp status or an Instagram story

Photos that belong together share a slide, and a slide's shape is worked out so nothing has to be
cropped; a status is the exception, and trims them to fill the phone. The folder is only read: files are copied, never moved, and nothing in it is changed.
"""


def _shape(text: str) -> str:
    """Check --shape while argparse can still answer with a sentence instead of a traceback."""
    try:
        read_shape(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return text


def add_arguments(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
    p.add_argument("folder", type=Path, help="the folder to sort")
    # A post per folder, because writing the slides clears the ones already in the folder: a flat
    # default would mean a second folder quietly replacing the first folder's post.
    p.add_argument("--out", type=Path, default=None,
                   help=f"where to write (default {DEFAULT_OUT}/<folder name>, plus ' status' for a status)")
    p.add_argument("--plan", action="store_true", help="show the slides and render nothing")
    p.add_argument("--limit", type=int, help="only look at the first N files")
    p.add_argument("--tight", type=float, default=0.55,
                   help="how alike photos must be to share a slide, 0.3 strict .. 0.8 loose")
    p.add_argument("--window-hours", type=float, default=24.0,
                   help="how far apart in time photos can be and still belong together")
    p.add_argument("--weights", default="0.45,0.35,0.20",
                   help="how much looks, subject and time each count")
    p.add_argument("--reach", type=float, default=group.REACH,
                   help="how far outside a slide's subject to look when only fill would fix its shape")
    p.add_argument("--shape", default=None, type=_shape,
                   help="slide shape, as 3:4 or 0.75 (the most feed); 'status' or 'story' fills a "
                        "phone screen at 9:16, trimming each photo by up to a third; "
                        "'auto' picks whatever suits the folder; 'mixed' shapes each slide to its "
                        "own photos, for posting them separately (default 0.75, or auto with --one-slide)")
    p.add_argument("--video-width", type=int, default=1080,
                   help="widest a clip is rendered; Instagram resizes to 1080 anyway")
    p.add_argument("--no-fill", action="store_true",
                   help="leave bars instead of filling them with a blurred copy")
    p.add_argument("--keep-junk", action="store_true", help="keep screenshots and scans")
    p.add_argument("--keep-duplicates", action="store_true", help="keep the same shot twice")
    split = p.add_mutually_exclusive_group()
    split.add_argument("--one-slide", action="store_true",
                       help=f"put every photo on one slide, up to {ONE_SLIDE_MAX}; clips are left out")
    split.add_argument("--several-posts", action="store_true",
                       help=f"split into more than one post instead of fitting {MAX_SLIDES} slides")
    p.add_argument("--rescan", action="store_true", help="look at every file again")
    p.add_argument("--forget", action="store_true",
                   help="delete what Tessera kept for this folder and stop "
                        "(the folder itself and any finished slides are untouched)")
    return p


def _options(a) -> Options:
    folder = a.folder.expanduser().resolve()
    shape, mixed, status = read_shape(a.shape or ("auto" if a.one_slide else 0.75))
    return Options(
        folder=folder,
        out=a.out.expanduser() if a.out else default_out(folder, status),
        shape=shape,
        mixed=mixed,
        status=status,
        one_post=not a.several_posts,
        one_slide=a.one_slide,
        tight=a.tight,
        window_hours=a.window_hours,
        weights=tuple(float(x) for x in a.weights.split(",")),
        reach=a.reach,
        limit=a.limit,
        keep_junk=a.keep_junk,
        keep_duplicates=a.keep_duplicates,
        fill=not a.no_fill,
        video_width=a.video_width,
        rescan=a.rescan,
    )


def _progress(**e):
    stage = e.get("stage")
    if stage == "read" and e.get("n"):
        print(f"\r  looked at {e['n']}", end="", flush=True)
    elif stage == "render" and e.get("file"):
        print(f"\r  rendered {e['n']}/{e['total']}  {e['file']} at {e['long_edge']}px"
              f"{' HDR' if e.get('hdr') else ''}        ", end="", flush=True)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tessera auto", description=HELP,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(p)
    a = p.parse_args(argv)

    if not analyse.available():
        print("  Sorting a folder automatically needs Apple's Vision framework, which is macOS "
              "only.\n  On a Mac:  pip install pyobjc-framework-Vision", file=sys.stderr)
        return 1
    opts = _options(a)
    if not opts.folder.is_dir():
        print(f"  Not a folder: {opts.folder}", file=sys.stderr)
        return 1

    if a.forget:
        home = library_for(opts.folder)
        if not home.exists():
            print(f"  Nothing kept for {opts.folder.name}.")
            return 0
        freed = library_size(home) / 1048576
        forget_folder(opts.folder)
        print(f"  Forgot {opts.folder.name}, freeing {freed:.0f} MB.")
        print("  Your photos and any slides already written are untouched.")
        return 0

    print(f"  Reading {opts.folder}")
    res = scan(opts, _progress)
    if not res.slides:
        print("\r  Nothing usable in that folder." + " " * 20)
        for name, why in res.skipped[:8]:
            print(f"    skipped {name}: {why}")
        return 1

    print(f"\r  Looked at {len(res.slides)} slides' worth in {res.seconds:.0f}s" + " " * 20)
    for name, why in res.skipped[:8]:
        print(f"    skipped {name}: {why}")
    for name, same in res.twins[:8]:
        print(f"    {name} is the same shot as {same}, keeping one")

    collages = sum(1 for s in res.slides if len(s["members"]) > 1)
    print(f"\n  {len(res.slides)} slides ({collages} collages, {len(res.slides) - collages} single)"
          + (", each its own shape" if res.mixed
             else " at 9:16, for a status or story" if res.status else f" at {res.shape:.3f}:1"))
    from .plan import fill_in_layout, trim_in_layout
    for i, (s, p) in enumerate(zip(res.slides, res.plans), 1):
        fill = fill_in_layout(p, s["members"])
        what = f"{len(s['members'])} {s['kind']}{'s' if len(s['members']) > 1 else ''}"
        ratio = f"{p['aspect'][0]:.3f}:1  " if res.mixed else ""
        trim = f"  {trim_in_layout(p, s['members']) * 100:2.0f}% trimmed" if res.status else ""
        print(f"   {i:2}. {what:10} {ratio}{fill * 100:3.0f}% fill{trim}  {group.describe(s)}")
        for m in s["members"]:
            print(f"         {m['name']}")

    if a.plan:
        print("\n  Nothing rendered (--plan). Drop --plan to make the post.")
        return 0

    print()
    res = finish(res, opts, _progress)
    if res.broken:
        print(f"\r  {len(res.broken)} file(s) could not be imported:" + " " * 30)
        for name, why in res.broken[:5]:
            print(f"    {name}: {why}")
    filled = sum(1 for s in res.slides for m in s["members"] if m.get("filled"))
    total_mb = sum(r["bytes"] for r in res.rendered) / 1048576
    print(f"\r  Rendered {len(res.rendered)} slides, {total_mb:.0f} MB" + " " * 30)
    if filled:
        print(f"  {filled} photo(s) got a blurred fill rather than being cropped")
    home = library_for(opts.folder)
    print(f"  Library: {home}  ({library_size(home) / 1048576:.0f} MB, "
          f"delete with --forget)")
    print(f"\n  Open them:  open '{opts.out.expanduser()}'")
    return 0

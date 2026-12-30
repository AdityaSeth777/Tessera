"""Point Tessera at a folder and get a carousel out of it.

The folder is only ever read. Photos are copied, never moved, and nothing in it is changed or
deleted -- including the near-duplicates the grouping decides to leave out of the post.
"""

from pathlib import Path

from .group import describe, distances, drop_duplicates, fit_one_post, group_media
from .plan import PADDING, STYLE, plan_slides
from .shape import MAX_TILES, best_arrangement, fill_fraction, shape_cost

ONE_SLIDE_MAX = 10       # most photos when everything goes on one slide: Tessera's largest layouts
MAX_SLIDES = 20          # Instagram's limit for one carousel
# A post per source folder: writing one clears the slides already in its folder, so a flat
# default would mean a second folder quietly replacing the first folder's post.
DEFAULT_OUT = Path("~/Pictures/Tessera Auto")
IG_WIDTH = 1080          # Instagram re-compresses anything wider
IG_MAX_VIDEO_SECS = 60   # carousel video limit
MAX_LONG_EDGE = 8192     # Tessera's largest offered export
STATUS_LONG_EDGE = 3840  # 2160x3840: twice what a phone status is shown at, and a few MB, not 20

__all__ = [
    "DEFAULT_OUT", "MAX_SLIDES", "MAX_TILES", "ONE_SLIDE_MAX", "IG_WIDTH", "IG_MAX_VIDEO_SECS", "MAX_LONG_EDGE",
    "STATUS_LONG_EDGE",
    "PADDING", "STYLE",
    "best_arrangement", "describe", "distances", "drop_duplicates", "fill_fraction",
    "fit_one_post", "group_media", "plan_slides", "shape_cost",
]

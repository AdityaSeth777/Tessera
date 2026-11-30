"""Asks GitHub for the latest release. Only runs when the user opted in or clicked "Check now"."""

import json
import re
import time
import urllib.error
import urllib.request

from . import __version__, settings

LATEST_API = "https://api.github.com/repos/AdityaSeth777/Tessera/releases/latest"
RELEASES_PAGE = "https://github.com/AdityaSeth777/Tessera/releases"
CACHE_SECONDS = 6 * 3600

_cache: dict = {}


def parse(version: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", version or "")[:3])


def upgrade_hint(install: str) -> str:
    return {
        "homebrew": "brew upgrade tessera",
        "app": "Download the new version from the Releases page, or run: brew upgrade --cask tessera-app",
        "source": "git pull",
    }.get(install, "git pull")


def _fetch() -> dict:
    req = urllib.request.Request(LATEST_API, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"Tessera/{__version__}",
    })
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise


def check(force: bool = False) -> dict:
    if not force and _cache.get("at", 0) > time.time() - CACHE_SECONDS:
        return _cache["result"]
    base = {"current": __version__, "upgrade": upgrade_hint(settings.INSTALL), "page": RELEASES_PAGE}
    try:
        rel = _fetch()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {**base, "error": f"Couldn't reach GitHub ({getattr(e, 'reason', e)})"}
    latest = (rel.get("tag_name") or "").lstrip("v") or None
    result = {**base, "latest": latest, "newer": bool(latest) and parse(latest) > parse(__version__),
              "url": rel.get("html_url") or RELEASES_PAGE}
    _cache.update(at=time.time(), result=result)
    return result

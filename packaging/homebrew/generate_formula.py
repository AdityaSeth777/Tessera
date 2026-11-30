"""Writes the Homebrew formula for Tessera from requirements.lock, using prebuilt PyPI wheels.

Usage: python3 generate_formula.py --version 0.2.0 --url <tarball url> --sha256 <hex> [--out Formula/tessera.rb]

Wheels mean nothing is compiled during `brew install` and Tessera's Python packages live in their own
virtualenv, so it never pulls in gcc or clashes with packages installed into Homebrew's Python.
"""

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

PYTHON = "3.14"
CP = "cp" + PYTHON.replace(".", "")
HERE = Path(__file__).resolve().parent


def pins(lock: Path) -> list[tuple[str, str]]:
    out = []
    for line in lock.read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            name, version = line.split("==")
            out.append((name.strip(), version.strip()))
    return out


def wheels_for(name: str, version: str) -> dict:
    """Returns {'any': w} for pure-Python packages, else {'arm': w, 'intel': w}, where w = (url, sha256)."""
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as r:
        files = [u for u in json.load(r)["urls"] if u["packagetype"] == "bdist_wheel"]
    pick = lambda u: (u["url"], u["digests"]["sha256"])
    pure = [u for u in files if u["filename"].endswith("-none-any.whl")]
    if pure:
        return {"any": pick(pure[0])}

    def best(arch: str):
        ok = [u for u in files if "macosx" in u["filename"] and f"{CP}t" not in u["filename"]
              and (f"-{CP}-{CP}-" in u["filename"] or "-abi3-" in u["filename"])
              and (arch in u["filename"] or "universal2" in u["filename"])]
        # Prefer the single-arch wheel (smaller) over universal2, then the lowest macOS floor.
        ok.sort(key=lambda u: ("universal2" in u["filename"], u["filename"]))
        if not ok:
            sys.exit(f"No {CP} macOS {arch} wheel for {name}=={version}")
        return pick(ok[0])

    return {"arm": best("arm64"), "intel": best("x86_64")}


def resource(name: str, wheel: tuple[str, str], indent: str) -> str:
    url, sha = wheel
    return (f'{indent}resource "{name}" do\n{indent}  url "{url}"\n'
            f'{indent}  sha256 "{sha}"\n{indent}end\n')


def render(version: str, url: str, sha256: str, lock: Path) -> str:
    common, arm, intel = [], [], []
    for name, ver in pins(lock):
        w = wheels_for(name, ver)
        if "any" in w:
            common.append(resource(name, w["any"], "  "))
        else:
            arm.append(resource(name, w["arm"], "    "))
            intel.append(resource(name, w["intel"], "    "))
    template = (HERE / "tessera.rb.template").read_text()
    body = template.replace("@VERSION@", version).replace("@URL@", url).replace("@SHA256@", sha256)
    body = body.replace("@PYTHON@", PYTHON)
    body = body.replace("@COMMON_RESOURCES@\n", "\n".join(common))
    body = body.replace("@ARM_RESOURCES@\n", "\n".join(arm))
    body = body.replace("@INTEL_RESOURCES@\n", "\n".join(intel))
    if re.search(r"@[A-Z_]+@", body):
        sys.exit("Unfilled placeholder in formula template")
    return body


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--version", required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--lock", type=Path, default=HERE / "requirements.lock")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if not re.fullmatch(r"[0-9a-f]{64}", a.sha256):
        sys.exit("--sha256 must be 64 hex characters")
    text = render(a.version, a.url, a.sha256, a.lock)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()

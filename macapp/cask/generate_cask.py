"""Writes the Homebrew cask for Tessera.app (token tessera-app) from the release DMG checksums.

Usage:
    python3 generate_cask.py --version 0.3.0 --sha256-arm <hex> --sha256-intel <hex> [--out Casks/tessera-app.rb]
    python3 generate_cask.py --version 0.3.0 --from-dir <folder with the two .dmg.sha256 files> [--out ...]

The DMGs must be the release assets Tessera-<version>-AppleSilicon.dmg and Tessera-<version>-Intel.dmg
of https://github.com/AdityaSeth777/Tessera/releases/tag/v<version>. The cask keeps Homebrew's
quarantine (no xattr removal), so Gatekeeper asks once and the caveat explains Open Anyway.
"""

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEX = re.compile(r"[0-9a-f]{64}")
LABELS = {"arm": "AppleSilicon", "intel": "Intel"}


def sha_from_file(folder: Path, version: str, label: str) -> str:
    name = f"Tessera-{version}-{label}.dmg"
    path = folder / f"{name}.sha256"
    if not path.is_file():
        sys.exit(f"missing {path}")
    parts = path.read_text().split()
    if len(parts) < 2 or parts[1].lstrip("*") != name:
        sys.exit(f"{path} is not a checksum for {name}")
    return parts[0]


def render(version: str, arm: str, intel: str) -> str:
    body = (HERE / "tessera-app.rb.template").read_text()
    body = body.replace("@VERSION@", version).replace("@SHA256_ARM@", arm).replace("@SHA256_INTEL@", intel)
    if re.search(r"@[A-Z0-9_]+@", body):
        sys.exit("Unfilled placeholder in cask template")
    return body


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--version", required=True)
    p.add_argument("--sha256-arm")
    p.add_argument("--sha256-intel")
    p.add_argument("--from-dir", type=Path, help="read Tessera-<version>-{AppleSilicon,Intel}.dmg.sha256 from here")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+(\.[0-9]+)?([.-]?[A-Za-z0-9]+)*", a.version):
        sys.exit(f"bad version {a.version!r}")
    if a.from_dir:
        arm = sha_from_file(a.from_dir, a.version, LABELS["arm"])
        intel = sha_from_file(a.from_dir, a.version, LABELS["intel"])
    else:
        arm, intel = a.sha256_arm, a.sha256_intel
    for label, value in (("arm", arm), ("intel", intel)):
        if not value or not HEX.fullmatch(value):
            sys.exit(f"--sha256-{label} must be 64 lowercase hex characters")
    text = render(a.version, arm, intel)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()

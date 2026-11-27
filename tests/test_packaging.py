import io
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ["server.py", "requirements.txt", "collage/assets/DisplayP3.icc", "collage/cli.py", "static/index.html",
           "static/js/app.js", "static/js/layout.js", "LICENSE"]
EXCLUDED_PREFIXES = ["assets/", "tests/", ".github/"]


@pytest.mark.skipif(not (shutil.which("git") and (ROOT / ".git").exists()), reason="needs a git checkout")
def test_release_tarball_contents():
    """Homebrew installs from `git archive`: runtime files must be in it, the demo video and tests must not."""
    tar_bytes = subprocess.run(["git", "archive", "--worktree-attributes", "--format=tar", "HEAD"], cwd=ROOT,
                               capture_output=True, check=True).stdout
    names = set(tarfile.open(fileobj=io.BytesIO(tar_bytes)).getnames())
    assert [p for p in RUNTIME if p not in names] == []
    assert [n for n in names if any(n.startswith(p) for p in EXCLUDED_PREFIXES)] == []

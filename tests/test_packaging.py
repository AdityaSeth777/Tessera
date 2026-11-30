import io
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ["server.py", "requirements.txt", "collage/assets/DisplayP3.icc", "collage/cli.py", "static/index.html",
           "static/js/app.js", "static/js/layout.js", "LICENSE"]
EXCLUDED_PREFIXES = ["assets/", "tests/", ".github/", "packaging/"]


@pytest.mark.skipif(not (shutil.which("git") and (ROOT / ".git").exists()), reason="needs a git checkout")
def test_release_tarball_contents():
    """Homebrew installs from `git archive`: runtime files must be in it, the demo video and tests must not."""
    tar_bytes = subprocess.run(["git", "archive", "--worktree-attributes", "--format=tar", "HEAD"], cwd=ROOT,
                               capture_output=True, check=True).stdout
    names = set(tarfile.open(fileobj=io.BytesIO(tar_bytes)).getnames())
    assert [p for p in RUNTIME if p not in names] == []
    assert [n for n in names if any(n.startswith(p) for p in EXCLUDED_PREFIXES)] == []


# ---------------------------------------------------------------- Homebrew formula generator

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("generate_formula", ROOT / "packaging/homebrew/generate_formula.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)

FAKE_SHA = "a" * 64


def _fake_wheels(name, version):
    if name in ("numpy", "pillow"):
        return {"arm": (f"https://x/{name}-{version}-cp314-cp314-macosx_11_0_arm64.whl", "b" * 64),
                "intel": (f"https://x/{name}-{version}-cp314-cp314-macosx_10_15_x86_64.whl", "c" * 64)}
    return {"any": (f"https://x/{name}-{version}-py3-none-any.whl", "d" * 64)}


def test_formula_renders_per_arch_resources(monkeypatch, tmp_path):
    lock = tmp_path / "requirements.lock"
    lock.write_text("flask==3.1.3\nnumpy==2.5.5\npillow==13.0.0  # comment\n\n")
    monkeypatch.setattr(gen, "wheels_for", _fake_wheels)
    text = gen.render("9.9.9", "https://example/tessera-9.9.9.tar.gz", FAKE_SHA, lock)
    assert 'url "https://example/tessera-9.9.9.tar.gz"' in text and f'sha256 "{FAKE_SHA}"' in text
    assert 'depends_on "python@3.14"' in text and "python3.14" in text
    arm = text.split("on_arm do")[1].split("on_intel do")[0]
    intel = text.split("on_intel do")[1].split("def install")[0]
    assert "arm64.whl" in arm and "x86_64" not in arm
    assert "x86_64.whl" in intel and "arm64" not in intel
    assert text.count('resource "flask"') == 1 and text.count('resource "numpy"') == 2
    import re
    assert not re.search(r"@[A-Z_]+@", text)


def test_lock_pins_every_requirement():
    """requirements.lock must pin every package requirements.txt asks for (refresh it with uv, see CONTRIBUTING)."""
    import re
    wanted = {re.split(r"[<>=;\s]", line.strip(), maxsplit=1)[0].lower()
              for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip() and not line.startswith("#")}
    pinned = {name.lower() for name, _ in gen.pins(ROOT / "packaging/homebrew/requirements.lock")}
    assert wanted <= pinned

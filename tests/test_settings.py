import sys
import urllib.error

import pytest

import server
from collage import cli, media, render, settings, updates

LOCAL = f"http://127.0.0.1:{server.PORT}"


@pytest.fixture
def client():
    server.app.config["TESTING"] = True
    return server.app.test_client()


@pytest.fixture
def installed(monkeypatch, tmp_path):
    """Behave like a Homebrew install, with the suggested export folder inside tmp_path."""
    monkeypatch.setattr(settings, "INSTALL", "homebrew")
    monkeypatch.setattr(settings, "SUGGESTED_EXPORT_DIR", tmp_path / "Pictures" / "Tessera")
    return tmp_path


def test_source_mode_keeps_old_defaults():
    s = settings.load()
    assert s["exportDir"] == str(media.ROOT / "exports")
    assert s["setupDone"] is True and s["autoUpdateCheck"] is False


def test_installed_mode_needs_setup(installed):
    s = settings.load()
    assert s["setupDone"] is False and s["autoUpdateCheck"] is False
    assert s["exportDir"] == str(installed / "Pictures" / "Tessera")


def test_save_applies_export_dir(tmp_path):
    target = tmp_path / "out"
    s = settings.save({"exportDir": str(target), "autoUpdateCheck": True})
    assert target.is_dir() and render.EXPORT_DIR == target
    assert settings.load() == s


@pytest.mark.parametrize("bad", ["relative/folder", "", 42])
def test_api_rejects_bad_folder(client, bad):
    r = client.post("/api/settings", json={"exportDir": bad}, base_url=LOCAL)
    assert r.status_code == 400 and r.get_json()["error"]


def test_api_settings_round_trip(client, tmp_path):
    r = client.post("/api/settings", json={"exportDir": str(tmp_path / "x"), "autoUpdateCheck": True}, base_url=LOCAL)
    assert r.status_code == 200
    got = client.get("/api/settings", base_url=LOCAL).get_json()
    assert got["autoUpdateCheck"] is True and got["exportDir"] == str(tmp_path / "x")


def test_api_settings_requires_json_and_same_origin(client):
    assert client.post("/api/settings", data="x", content_type="text/plain", base_url=LOCAL).status_code == 415
    r = client.post("/api/settings", json={}, base_url=LOCAL, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_display_path_uses_tilde():
    assert settings.display_path(settings.Path.home() / "Pictures" / "Tessera") == "~/Pictures/Tessera"
    assert settings.display_path("/tmp/x") == "/tmp/x"


def test_reveal_missing_file(client):
    r = client.post("/api/reveal", json={"file": "nope.jpg"}, base_url=LOCAL)
    assert r.status_code == (404 if sys.platform == "darwin" else 501)


# ---------------------------------------------------------------- updates

@pytest.fixture(autouse=True)
def fresh_update_cache():
    updates._cache.clear()


def test_update_newer(monkeypatch):
    monkeypatch.setattr(updates, "_fetch", lambda: {"tag_name": "v9.0.0", "html_url": "https://example/rel"})
    r = updates.check()
    assert r["newer"] is True and r["latest"] == "9.0.0" and r["url"] == "https://example/rel"
    assert r["upgrade"] == "git pull"


def test_update_same_version(monkeypatch, installed):
    monkeypatch.setattr(updates, "_fetch", lambda: {"tag_name": "v" + updates.__version__})
    r = updates.check()
    assert r["newer"] is False and r["upgrade"] == "brew upgrade tessera"


def test_update_no_releases(monkeypatch):
    monkeypatch.setattr(updates, "_fetch", lambda: {})
    assert updates.check()["latest"] is None


def test_update_offline(monkeypatch):
    def boom():
        raise urllib.error.URLError("offline")
    monkeypatch.setattr(updates, "_fetch", boom)
    assert "error" in updates.check()


def test_update_cache_and_force(monkeypatch):
    calls = []
    monkeypatch.setattr(updates, "_fetch", lambda: calls.append(1) or {"tag_name": "v0.0.1"})
    updates.check(); updates.check()
    assert len(calls) == 1
    updates.check(force=True)
    assert len(calls) == 2


@pytest.mark.parametrize("a, b", [("0.10.0", "0.9.9"), ("1.0.0", "0.99.0"), ("v0.2.1", "0.2.0")])
def test_version_order(a, b):
    assert updates.parse(a) > updates.parse(b)


# ---------------------------------------------------------------- terminal setup

def _answers(monkeypatch, *answers):
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it))


def test_wizard_defaults_and_background(monkeypatch, installed):
    _answers(monkeypatch, "", "y", "2")
    s = cli.wizard(settings)
    assert s["exportDir"] == str(installed / "Pictures" / "Tessera")
    assert s["autoUpdateCheck"] is True and s["runMode"] == "background" and s["setupDone"] is True


def test_wizard_reprompts_bad_input(monkeypatch, installed):
    custom = installed / "elsewhere"
    _answers(monkeypatch, "not/absolute", str(custom), "maybe", "n", "")
    s = cli.wizard(settings)
    assert s["exportDir"] == str(custom) and s["autoUpdateCheck"] is False and s["runMode"] == "on-demand"


def test_wizard_source_mode_skips_run_mode(monkeypatch, tmp_path):
    _answers(monkeypatch, str(tmp_path / "e"), "n")
    s = cli.wizard(settings)
    assert s["exportDir"] == str(tmp_path / "e") and s["runMode"] is None


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0 and "Tessera" in capsys.readouterr().out


def test_cli_survives_closed_stdin(monkeypatch):
    """launchd and Homebrew's test harness can start `tessera` with no stdin at all."""
    monkeypatch.setattr(sys, "stdin", None)
    monkeypatch.setattr(cli, "_probe", lambda port: "tessera")  # pretend it's already running, so main() returns
    assert cli.main(["--no-browser"]) == 0


def test_probe_free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert cli._probe(port) == "free"

"""5.1.1: a Mac no longer offers Medium (a Mac benchmark: less accurate and slower than Fast & accurate there), and a
Mac set to it moves to Fast & accurate once, said on Home. Made-up data only, in the test's own folder."""

import json
import sys

import pytest

from test_examroom_page import node
from test_v502_mac_page import run


@pytest.fixture(autouse=True)
def medium_hidden_on_a_mac(monkeypatch):
    """These tests are about a Mac hiding Medium: on a real Mac the suite's no_real_mac_gpu (conftest) empties
    MAC_HIDDEN for the tests written for Windows, so it is put back here (it runs after conftest's)."""
    from studia.engine import models

    monkeypatch.setattr(models, "MAC_HIDDEN", ("medium",))


def test_a_mac_on_medium_moves_to_fast_and_accurate_once_and_says_so(monkeypatch, tmp_path):
    from studia import config

    path = tmp_path / "settings.json"
    monkeypatch.setattr(config, "settings_path", lambda: path)
    monkeypatch.setattr(sys, "platform", "darwin")
    path.write_text(json.dumps({"model": "medium", "output_dir": str(tmp_path)}), encoding="utf-8")
    s = config.load_settings()
    assert (s.model, s.mac_medium_moved) == ("large-v3-turbo", "new")
    assert config.replaced_model() == ""                                       # (not "a model it doesn't know")
    config.save_settings(s)
    assert config.load_settings().mac_medium_moved == "new"                    # said until the page's "Got it"
    s = config.apply_patch(s, {"mac_medium_moved": "done"})
    config.save_settings(s)
    assert (config.load_settings().model, config.load_settings().mac_medium_moved) == ("large-v3-turbo", "done")
    # Medium written in again by hand: never kept on a Mac, nothing said again
    path.write_text(json.dumps({"model": "medium", "mac_medium_moved": "done", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_medium_moved) == ("large-v3-turbo", "done")
    # "Processor only" moves too (Medium is the slower one there as well)
    path.write_text(json.dumps({"model": "medium", "device": "cpu", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_medium_moved) == ("large-v3-turbo", "new")
    # a Mac on another model: nothing moves, nothing to say
    path.write_text(json.dumps({"model": "large-v3", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_medium_moved) == ("large-v3", "done")
    # Windows (and Linux) keep Medium, no mark
    monkeypatch.setattr(sys, "platform", "win32")
    path.write_text(json.dumps({"model": "medium", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_medium_moved) == ("medium", "")


def test_a_note_not_yet_seen_is_still_said_when_the_file_names_medium_again(monkeypatch):
    """A "new" mark (Home hasn't had its Got it yet) and a file that still names Medium: it stays "new", so the note is
    not skipped; only a "done" mark moves Medium without a word."""
    from studia import config

    monkeypatch.setattr(sys, "platform", "darwin")
    assert config.move_mac_hidden({"model": "medium", "mac_medium_moved": "new"}) == ("large-v3-turbo", "new")
    assert config.move_mac_hidden({"model": "medium", "mac_medium_moved": "done"}) == ("large-v3-turbo", "done")
    assert config.move_mac_hidden({"model": "medium", "mac_medium_moved": "odd"}) == ("large-v3-turbo", "new")
    assert config.move_mac_hidden({"model": "medium"}) == ("large-v3-turbo", "new")
    assert config.move_mac_hidden({"model": "large-v3-turbo", "mac_medium_moved": "new"}) == ("", "new")


def test_no_mac_path_offers_or_downloads_medium(monkeypatch):
    from studia import components, hardware
    from studia.engine import models

    monkeypatch.setattr(sys, "platform", "darwin")
    assert models.hidden_models() == ("medium",) and not models.offered("medium") and models.offered("small")
    assert "medium" not in models.offered_presets() and list(models.offered_presets())[0] == "large-v3-turbo"
    with pytest.raises(ValueError, match="isn't offered on a Mac"):
        models.download_model("medium", lambda done, total: None)
    assert components.plan("medium") == [] and components.describe("speech:medium") is None
    assert components.ready("speech:medium")                                  # (a setup's old note: nothing to get)
    assert "medium" not in {m["id"] for m in components.catalog()["speech"]}
    # a copy downloaded before 5.1.1: listed only for Settings → Storage to remove it, marked hidden
    monkeypatch.setattr(components, "own_speech_model", lambda k: k == "medium")
    row = next(m for m in components.catalog()["speech"] if m["id"] == "medium")
    assert row["hidden"] is True
    facts = {"windows": {"name": "macOS", "version": "15.1", "build": 0, "linux": True, "mac": True, "x64": True},
             "cpu": {"name": "Apple M3", "cores": 8, "avx": True, "avx2": True}, "ram_gb": 16.0, "ram_free_gb": 9.0,
             "ram_installed_gb": 0.0, "gpu": {"present": False, "name": "", "vram_mb": 0, "driver": "", "compute_cap": ""},
             "webview2": "", "disk": {"data_dir": "/Users/x/Library/Application Support/IEUStudia", "data_free_gb": 100.0}}
    monkeypatch.setattr(hardware, "apple_gpu", lambda: True)
    got = hardware.assess(facts)["models"]
    assert "medium" not in got and got["large-v3-turbo"]["ok"]
    monkeypatch.setattr(sys, "platform", "win32")
    assert models.offered("medium") and "medium" in models.offered_presets() and components.describe("speech:medium")


def test_settings_refuses_medium_on_a_mac(monkeypatch):
    from studia.api import Api

    monkeypatch.setattr(sys, "platform", "darwin")
    r = Api.update_settings.__wrapped__(object.__new__(Api), {"model": "medium"})
    assert r["ok"] is False and "isn't offered on a Mac" in r["error"] and "Fast & accurate" in r["error"]


@node
def test_home_says_once_that_a_mac_s_medium_became_fast_and_accurate(tmp_path):
    out = run(tmp_path, """
  St.Mock.update_settings = (patch) => { calls.push(["update_settings", patch]); return { ok: true, settings: { ...S.settings, ...patch } }; };
  S.settings = { mac_medium_moved: "new" };
  St.go({ name: "home" }); await tick();
  out.before = view();
  const btn = { dataset: { key: "mac_medium_moved" } };
  await A["mac-raised-ok"](btn); await tick();
  out.sent = called("update_settings"); out.after = view();
""")
    said = "Medium is no longer offered on a Mac: Fast &amp; accurate is quicker and more accurate there"
    assert said in out["before"] and 'data-key="mac_medium_moved"' in out["before"]
    assert said not in out["after"]
    assert out["sent"] == [[{"mac_medium_moved": "done"}]]

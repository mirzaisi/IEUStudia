"""scripts/wordcount.py: every screen's visible words, in English and Turkish, stay under their targets (the page with
its browser preview's made-up data, in Edge or Chrome without a window; a few seconds, no network)."""

import importlib.util
from pathlib import Path

from edge_page import browser

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "wordcount.py"


def load():
    spec = importlib.util.spec_from_file_location("wordcount", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@browser
def test_every_screen_stays_under_its_word_target():
    wc = load()
    got = {lang: wc.count(lang) for lang in ("en", "tr")}
    for lang, screens in got.items():
        missing = sorted(set(wc.TARGETS) - set(screens))
        assert not missing, f"{lang}: screens the tour did not reach: {missing}"
        errors = {k: v["error"] for k, v in screens.items() if v.get("error")}
        assert not errors, f"{lang}: {errors}"
        over = {k: (v["words"], wc.TARGETS.get(k)) for k, v in screens.items() if wc.TARGETS.get(k) is None or v["words"] > wc.TARGETS[k]}
        assert not over, f"{lang}: over the target (words, target): {over}"
        assert all(v["words"] > 0 for v in screens.values()), f"{lang}: a screen with no words: {screens}"


def test_the_script_fails_when_a_screen_is_over(monkeypatch, capsys):
    """main() returns 1 and names the screen (made-up counts, no browser)."""
    wc = load()
    counts = {"home": {"words": wc.TARGETS["home"] + 1, "text": ""}}
    monkeypatch.setattr(wc, "count", lambda lang: counts)
    monkeypatch.setattr(wc, "TARGETS", {"home": wc.TARGETS["home"]})
    assert wc.main([]) == 1
    assert "home" in capsys.readouterr().err
    counts["home"]["words"] -= 1
    assert wc.main([]) == 0


def test_the_script_reads_nothing_of_the_app_and_no_network():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "import studia" not in text and "from studia" not in text
    assert "urllib" not in text and "requests" not in text and "http" not in text.replace("https://", "")

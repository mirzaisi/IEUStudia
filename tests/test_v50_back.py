"""4.3 things brought back in sight for 5.0 (owner, 16 Dec): a video plan's covered line, the chat box's "/" hint and
the time of the last check in the top bar."""
from __future__ import annotations

from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "studia" / "web"


def test_a_plan_says_how_much_of_its_goal_it_covers():
    js = (WEB / "plans.js").read_text(encoding="utf-8")
    assert "${coveredHTML(r.completeness)}" in js and "function coveredHTML(cp)" in js
    assert '"Covers all {n} points {goal} needs."' in js and '"Covers {k} of the {n} points {goal} needs."' in js


def test_the_chat_box_says_slash_opens_more():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    assert 't("{ask} (type / for more)", { ask: composerAsk() })' in js


def test_the_top_bar_shows_when_it_last_checked():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    # (5.0.1: the time in its own span, with its dot, so a narrow top bar drops it whole)
    assert '${t("Up to date")}<span class="dim"> · ${esc(rel(S.lastSync))}</span>' in js

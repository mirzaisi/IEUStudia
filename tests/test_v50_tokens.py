"""The AI's tokens, for whoever wants to look: an answer's hover text, a chat's ⋯ menu, Settings → AI → Advanced."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from studia import ai, aiuse

WEB = Path(__file__).resolve().parents[1] / "src" / "studia" / "web"
DAY = dt.date(2026, 12, 16)


def test_a_request_is_counted_per_day_and_per_ai():
    aiuse.note("claude", {"input_tokens": 100, "cache_creation_input_tokens": 50, "cache_read_input_tokens": 1000,
                          "output_tokens": 40}, today=DAY)
    aiuse.note("chatgpt", {"input_tokens": 10, "output_tokens": 5}, today=DAY - dt.timedelta(days=3))
    aiuse.note("claude", {}, today=DAY)                       # nothing read or written: nothing noted
    s = aiuse.summary(today=DAY)
    assert s["since"] == DAY.isoformat()                      # (the day the count began)
    assert s["today"]["read"] == 1150 and s["today"]["again"] == 1000 and s["today"]["wrote"] == 40
    assert s["week"]["read"] == 1160 and s["week"]["by"]["chatgpt"]["wrote"] == 5
    assert s["all"]["wrote"] == 45


def test_a_broken_file_or_odd_usage_never_breaks_an_answer():
    aiuse._file().write_text("not json", encoding="utf-8")
    aiuse.note("claude", {"input_tokens": "x", "output_tokens": None}, today=DAY)
    aiuse.note("claude", None, today=DAY)
    assert aiuse.summary(today=DAY)["all"]["read"] == 0


def test_old_days_fold_into_before_so_the_total_stays():
    for i in range(aiuse.KEEP_DAYS + 5):
        aiuse.note("local", {"input_tokens": 1, "output_tokens": 1}, today=DAY - dt.timedelta(days=i))
    st = aiuse._load()
    assert len(st["days"]) == aiuse.KEEP_DAYS and st["before"]["local"]["read"] == 5
    assert aiuse.summary(today=DAY)["all"]["read"] == aiuse.KEEP_DAYS + 5


def test_a_chats_total_has_its_answers_and_the_reading_of_its_pages():
    msgs = [{"usage": {}}, {"usage": {"input_tokens": 9, "cache_read_input_tokens": 100, "output_tokens": 7,
                                      "read": {"usage": {"input_tokens": 500, "output_tokens": 60}}}},
            {"usage": "broken"}]
    assert aiuse.chat_total(msgs) == {"read": 609, "again": 100, "wrote": 67}


def test_one_shot_counts_what_it_used(monkeypatch):
    monkeypatch.setattr(ai, "provider", lambda: "codex")
    monkeypatch.setattr(ai, "_one_shot", lambda *a, **k: {"text": "hi", "usage": {"input_tokens": 3, "output_tokens": 2}})
    ai.one_shot("sys", [{"type": "text", "text": "q"}])
    assert aiuse.summary()["today"]["by"]["codex"] == {"read": 3, "again": 0, "wrote": 2}


def test_the_page_shows_them_where_one_looks():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'data-act="ai-use-show"' in app and '"ai-use-show":' in app      # Settings → AI → Advanced
    assert 'label: t("Tokens in this chat")' in app                         # the chat's ⋯ menu
    assert "tokLine(tokSplit(u))" in app                                    # an answer's hover text
    assert "St.pagesTok" in (WEB / "chatauto.js").read_text(encoding="utf-8")   # a chat's size, on its reading line
    assert "St.pagesTok" in (WEB / "create.js").read_text(encoding="utf-8")     # what a Make costs

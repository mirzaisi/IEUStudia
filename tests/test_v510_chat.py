"""5.1.0's chat package (the owner's finals list): Teach me this guides with hints before it gives an answer (F7), the
chat's memory never labels the student by a learning style and calls those notes Preferences (item 12), and Copy under
an answer gives clean plain text (D4's first step). The drawings' side is in test_chat_draw_page.py. A made-up course
and fake Claude (test_teach's env) for the Teach chat; a library in the test's own folder for the rest."""

import json
import types
from pathlib import Path

import pytest
from test_teach import DAY1, DAY2, env  # noqa: F401 - env is a fixture

from studia import i18n, memory, teach
from studia import chat as chat_mod
from studia import exports
from studia.api import Api
from studia.library import Library

SRC = Path(i18n.__file__).parent


# ------------------------------------------------------------------ F7: hint first, the answer when asked
def test_the_check_question_no_longer_comes_with_its_answer():
    assert teach.CHECK_RULE in teach.SYSTEM and teach.OLD_CHECK_RULE not in teach.SYSTEM
    assert "Don't give its answer" in teach.CHECK_RULE and "a hint or for the answer" in teach.CHECK_RULE
    teach.SYSTEM.format(screens="", cite="[P1 00:10]")                      # (still only its two placeholders)


def test_every_teach_chat_gets_the_hint_ladder_the_offline_model_too():
    line = chat_mod.TEACH_GUIDE_LINE
    for rung in ("1) a hint", "2) a bigger hint", "3) a worked step", "4) the whole worked answer, only when they ask"):
        assert rung in line
    assert "answered in full at once" in line                     # explaining and lookups: never held back
    for local in (False, True):
        s = chat_mod.teach_system(teach.SYSTEM.format(screens="", cite="[P1 00:10]") + "\n\nMATERIAL", local=local)
        assert line in s and s.index(chat_mod.TEACH_RULES_END) < s.index(line) < s.index("MATERIAL")


def test_a_teach_chat_kept_before_gets_the_new_check_rule():
    """A Teach chat started before 5.1.0 keeps its instructions with it, with the old rule (the check question's answer
    right after it): it is put right each time the chat goes on."""
    old = ("You are a patient tutor.\n\nHow to teach:\n" + teach.OLD_CHECK_RULE + "\n" + chat_mod.TEACH_RULES_END +
           "\n\nMATERIAL")
    s = chat_mod.teach_system(old, local=False)
    assert teach.OLD_CHECK_RULE not in s and teach.CHECK_RULE in s and chat_mod.TEACH_GUIDE_LINE in s
    assert s.endswith("MATERIAL")


def test_a_new_teach_chat_asks_with_the_ladder(env):  # noqa: F811
    big = env.svc.create("c", [DAY1, DAY2], model="sonnet")
    r = env.svc.teach_start({"text": "KVL [L2 P1 06:40] [Week01.pdf p.3]", "chat_id": big["id"]}, title="KVL")
    c = env.lib.get_chat(r["chat"]["id"])
    kept = c["scope"]["teach"]["system"]
    assert teach.CHECK_RULE in kept and "with its answer after it" not in kept
    system = env.svc._teach_ctx(c["scope"]["teach"], "sonnet", "c")["system"]
    assert chat_mod.TEACH_GUIDE_LINE in system and teach.CHECK_RULE in system


# ------------------------------------------------------------------ item 12: Preferences, no learning styles
@pytest.mark.parametrize("text", [
    "Visual learner", "Is a kinesthetic learner who likes to move", "Prefers the auditory learning style",
    "Learns best by seeing", "VARK: visual", "Görsel öğrenen biri", "İşitsel öğreniyor", "Öğrenme stili: görsel",
    "Has a hands-on learning type"])
def test_a_learning_style_label_is_told_apart(text):
    assert memory.learning_style(text)


@pytest.mark.parametrize("text", [
    "Likes a labelled diagram with each explanation", "Wants visual examples of phasors", "Wants short answers in Turkish",
    "Şekilli anlatımı seviyor", "Learns formulas by writing them out", "Struggles with learning the Laplace table"])
def test_a_concrete_wish_is_not_a_learning_style(text):
    assert not memory.learning_style(text)


def test_the_chat_never_keeps_a_learning_style_note_but_the_students_own_words_stay(tmp_path):
    lib = Library(tmp_path / "lib.db")
    assert memory.add(lib, "Visual learner: explain with pictures", "preference") is None
    assert memory.add(lib, "Görsel öğrenen biri", "preference") is None
    kept = memory.add(lib, "Likes a labelled diagram with each explanation", "preference")
    assert kept and kept["kind"] == "preference"                 # (the kind kept is the same as before)
    mine = memory.add(lib, "I'm a visual learner", source="student")
    assert mine and mine["source"] == "student"
    assert sorted(x["text"] for x in memory.state(lib)["items"]) == ["I'm a visual learner",
                                                                      "Likes a labelled diagram with each explanation"]


def test_the_chat_is_told_to_write_the_concrete_wish_and_its_block_is_not_kept(env):  # noqa: F811
    line = memory.REMEMBER_LINE
    assert "never a learning-style label" in line and "visual learner" in line and "Likes a labelled diagram" in line
    assert "how they want to be taught" not in line
    assert "Never a learning-style label" in memory.TIDY_SYSTEM
    chat = {"id": "c1", "course_id": "c"}
    block = '```ieustudia {"action": "remember", "text": "Kinesthetic learner", "kind": "preference"}```'
    assert env.svc._remember(chat, "Sure.\n\n" + block) == []
    assert memory.state(env.lib)["items"] == []
    block = '```ieustudia {"action": "remember", "text": "Wants a worked example first", "kind": "preference"}```'
    assert [x["text"] for x in env.svc._remember(chat, "Sure.\n\n" + block)] == ["Wants a worked example first"]


def test_settings_calls_those_notes_preferences():
    js = (SRC / "web" / "memory.js").read_text(encoding="utf-8")
    assert 'preference: t("Preferences")' in js and 't("How you learn")' not in js
    assert "how you like to learn" not in js
    tr = json.loads((SRC / "locales" / "tr" / "w-chat.json").read_text(encoding="utf-8"))
    assert tr["Preferences"] == "Tercihler" and "How you learn" not in tr


# ------------------------------------------------------------------ D4: Copy gives clean plain text
ANSWER = """## Ohm's law

The current is **proportional** to the voltage:

$$V = IR$$

- for $R = 2\\,\\Omega$ and $I = 3$ A, $V = 6$ V
- *watch* the units

```svg
<svg viewBox="0 0 10 10"><rect width="5" height="5"/></svg>
```

| R | V |
|---|---|
| 2 | 6 |

```ieustudia
{"action": "make", "kind": "quiz"}
```"""


def test_an_answer_copies_as_plain_text_without_marks_drawing_code_or_the_apps_blocks():
    text = exports.answer_plain(ANSWER)
    assert text.startswith("Ohm's law\n---------\n\nThe current is proportional to the voltage:\n\n    V = IR\n\n")
    for mark in ("**", "##", "$", "```", "<svg", "ieustudia", '"action"', "*watch*"):
        assert mark not in text, mark
    assert "V = IR" in text and "• for R = 2" in text and "• watch the units" in text
    assert "[Drawing]" in text and "R | V" in text and "2 | 6" in text
    assert not text.endswith("\n") and "\n\n\n" not in text


def test_a_drawing_says_so_in_the_language_shown():
    i18n.set_language("tr")
    try:
        assert "[Çizim]" in exports.answer_plain("Bak:\n\n```html\n<b>x</b>\n```\n\nBitti.")
    finally:
        i18n.set_language("en")


def test_a_saved_quiz_copies_as_its_sentence():
    usage = {"quiz": {"title": "Ohm", "questions": 3}}
    text = exports.answer_plain('Here is your quiz.\n\n```ieustudia-quiz\n{"questions": []}\n```', usage)
    assert text.startswith("Here is your quiz.") and 'Practice quiz "Ohm" (3 questions)' in text and "{" not in text


def test_the_copy_button_puts_the_plain_text_on_the_clipboard(tmp_path, monkeypatch):
    lib = Library(tmp_path / "lib.db")
    lib.create_chat("c1", "", {}, "sonnet")
    lib.add_chat_message("c1", "user", "What is Ohm's law?")
    seq = lib.add_chat_message("c1", "assistant", ANSWER)
    clip = []
    monkeypatch.setattr("studia.api.set_clipboard", lambda s: clip.append(s) or True)
    me = types.SimpleNamespace(_s=types.SimpleNamespace(lib=lib))
    r = Api.chat_copy_answer(me, "c1", seq)
    assert r["ok"] is True and clip == [r["text"]] and r["text"] == exports.answer_plain(ANSWER)
    monkeypatch.setattr("studia.api.set_clipboard", lambda s: False)       # the clipboard refuses: the text comes back
    r = Api.chat_copy_answer(me, "c1", seq)
    assert r["ok"] is False and r["text"].startswith("Ohm's law") and r["error"] == "Could not access the clipboard."
    r = Api.chat_copy_answer(me, "c1", 99)                                 # (gone: the page copies it as written)
    assert r == {"ok": False, "error": "This answer is no longer in the chat."}

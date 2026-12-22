"""A model's stray tool-call markup is never shown in a chat answer or kept with it (fake Claude CLI, fake ChatGPT).

A real Claude answer began with a line <invoke name="ieustudia"></invoke>: the model wrote the markup of a tool call
of its own as text, and only the app's ```ieustudia blocks were taken out, so the student saw it above the answer. Now
that markup (the shapes models write: a whole <function_calls> block with its parameters, an empty or self-closing
<invoke>, one cut off at the end, a namespace prefix or none) is taken out of what streams in, of the answer kept and
of the conversation ChatGPT gets again; code (fenced, `inline`, the app's blocks) and other HTML or XML stay as written.
"""

import json
import re

from test_chat import DAY1, ask, env, final, wait_for  # noqa: F401 - env is a fixture

from studia import ai, appconfig, chat as chat_mod, quickvideos

P = "antml" + ":"                     # (the namespace prefix models also write)


def block(a):
    return "\n```ieustudia\n" + json.dumps(a) + "\n```"


MAKE = block({"action": "make", "kind": "quiz"})
HTML = '```html\n<invoke name="x"><parameter name="a">1</parameter></invoke>\n<p>kept</p>\n```'
ANSWER = ('<invoke name="ieustudia"></invoke>\n'
          "Bayes' theorem turns P(B|A) into P(A|B).\n\n"
          f'<{P}function_calls>\n<{P}invoke name="ieustudia">\n<{P}parameter name="action">find_video</{P}parameter>\n'
          f"</{P}invoke>\n</{P}function_calls>\n\n"
          f"As HTML:\n\n{HTML}\n\n"
          'And `<parameter name="a">` inline, with <b>bold</b> as written.\n' + MAKE
          + '\n<invoke name="find_video">')
SHOWN = ("Bayes' theorem turns P(B|A) into P(A|B).\n\n"
         f"As HTML:\n\n{HTML}\n\n"
         'And `<parameter name="a">` inline, with <b>bold</b> as written.\n' + MAKE)
MARKUP = re.compile(r"</?(?:antml:)?(?:function_calls|function_results|invoke|parameter)\b|antml")


def outside_code(text):
    """What a text shows outside its code (fenced blocks, `inline code`, one still being written)."""
    return re.sub(r"`[^`\n]*`?", "", re.sub(r"```[\s\S]*?(?:```|\Z)", "", text))


def streamed(env, chat_id, seq):
    return [e["text"] for e in env.events if e.get("type") == "chat" and e["chat_id"] == chat_id
            and e["seq"] == seq and e["state"] == "streaming"]


def saving(env):
    """Every text the chat's answer is kept with (while it streams too)."""
    kept, real = [], env.lib.update_chat_message
    env.mp.setattr(env.lib, "update_chat_message", lambda cid, seq, text, *a, **k: kept.append(text)
                   or real(cid, seq, text, *a, **k))
    return kept


def test_the_forms_models_write_are_taken_out():
    w = chat_mod.without_call_markup
    assert w('<invoke name="ieustudia"></invoke>\nBayes says…') == "Bayes says…"          # the one a student saw
    for p in ("", P):                                                                    # a whole call, with its input
        call = (f'<{p}function_calls>\n<{p}invoke name="search">\n<{p}parameter name="query">Bayes</{p}parameter>\n'
                f'<{p}parameter name="week">3</{p}parameter>\n</{p}invoke>\n</{p}function_calls>')
        assert w(f"Let me look.\n\n{call}\n\nHere it is.") == "Let me look.\n\nHere it is."
        assert w(f"{call}\nAnswer.") == "Answer."
    assert w('Answer first.\n\n<invoke name="find_video">') == "Answer first."            # cut off at the end
    assert w('Answer.\n<invoke name="x">\n<parameter name="topic">Bayes</parameter>') == "Answer."
    assert w(f'<{P}invoke name="x"/>Sure, <invoke name="ieustudia" />here.') == "Sure, here."      # self-closing
    assert w(f"Text\n</invoke>\n</{P}parameter>\n</function_calls>\n<function_results>\nMore") == "Text\nMore"
    assert w(f"<{P}invoke>bare</{P}invoke> ok") == "bare ok"                    # (with the prefix: any of them)
    # a parameter that reads as the answer itself (a blank line in it, or long) keeps its text; only the tags go
    assert w('<invoke name="reply">\n<parameter name="text">Para one.\n\nPara two.</parameter>\n</invoke>') == \
        "Para one.\n\nPara two."
    long = "Bayes " * 100
    assert w(f'<parameter name="text">{long}</parameter>') == long


def test_code_and_ordinary_html_or_xml_stay_as_written():
    w = chat_mod.without_call_markup
    for kept in ("In XML:\n" + HTML + '\nand `<parameter name="a">` inline, `<invoke name="b">` too.',
                 '~~~xml\n<function_calls><invoke name="x"/></function_calls>\n~~~',
                 '  ```\n<invoke name="x">\n  ```\nafter',
                 '```xml\n<invoke name="x">\n<parameter name="a">still being written',       # a fence not closed yet
                 'HTML: <div class="x"><p>hi</p></div>, <b>bold</b>, <br/>; the <parameter> element, </parameter> '
                 "and <invoke> in a sentence stay, and so does x < y.",
                 "Done." + MAKE, "Plain text with no tags at all."):
        assert w(kept) == kept and w(kept, live=True) == kept
    # the app's own block inside a call is code: it stays (and is still read as a block), the call's tags go
    inside = f'<invoke name="ieustudia">\n<parameter name="block">{MAKE}\n</parameter>\n</invoke>\nNow.'
    out = w(inside)
    assert MARKUP.search(out) is None and chat_mod._blocks(out) == [{"action": "make", "kind": "quiz"}]
    assert out.endswith("```\nNow.")
    mixed = w('```html\n<invoke name="x">\n```\n<invoke name="ieustudia"></invoke>\nand `</invoke>`')
    assert mixed == '```html\n<invoke name="x">\n```\nand `</invoke>`'


def test_what_streams_in_never_shows_a_piece_of_it():
    w = chat_mod.without_call_markup
    assert w(ANSWER) == SHOWN
    for i in range(1, len(ANSWER) + 1):                 # every piece as it comes: no markup outside code, ever
        assert MARKUP.search(outside_code(w(ANSWER[:i], live=True))) is None, ANSWER[:i]
    for partial, shown in (("x <", "x "), ("x <inv", "x "), ('x <invoke name="a', "x "), (f"x <{P[:3]}", "x "),
                           ('Bayes.\n<parameter name="t">Bay', "Bayes."), ("a < b", "a < b"), ("ok <b", "ok <b"),
                           ("<b>bold</b> <", "<b>bold</b> ")):
        assert w(partial, live=True) == shown, partial
    assert w('Bayes.\n<parameter name="t">Bay') == "Bayes.\nBay"      # (an answer ended like that keeps its words)


def test_claude_shows_and_keeps_the_answer_without_it(env):  # noqa: F811
    said = env.tmp / "answer.txt"
    said.write_text(ANSWER, encoding="utf-8", newline="\n")
    env.mp.setenv("FAKE_CLAUDE_ANSWER", str(said))
    env.mp.setattr(chat_mod, "EMIT_EVERY_S", 0.0)       # every piece shown, and kept, as it streams in
    env.mp.setattr(chat_mod, "SAVE_EVERY_S", 0.0)
    kept = saving(env)
    chat = env.svc.create("c", [DAY1])
    e = ask(env, chat["id"], "Explain Bayes")
    assert e["state"] == "done" and e["text"] == SHOWN
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == SHOWN
    live = streamed(env, chat["id"], e["seq"])
    assert len(live) > 20 and live[-1] == SHOWN
    assert len(kept) > 20 and kept[-1] == SHOWN
    for text in live + kept:
        assert MARKUP.search(outside_code(text)) is None, text


def test_chatgpt_shows_keeps_and_is_sent_the_answer_without_it(env):  # noqa: F811
    appconfig.update({"ai_provider": "chatgpt"})
    env.mp.setattr(chat_mod, "EMIT_EVERY_S", 0.0)
    env.mp.setattr(chat_mod, "SAVE_EVERY_S", 0.0)
    sent = []

    def request(system, content, model, effort, stop, on_text, timeout_s, **k):
        sent.append(content[-1]["text"])
        text = ANSWER if len(sent) == 1 else "Second answer."
        for i in range(7, len(text), 7):
            on_text(text[:i])
        on_text(text)
        return {"text": text, "usage": {}}
    env.mp.setattr(ai, "_chatgpt_one_shot", request)
    kept = saving(env)
    chat = env.svc.create("c", [DAY1])
    e = ask(env, chat["id"], "Explain Bayes")
    assert e["state"] == "done" and e["text"] == SHOWN
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == SHOWN
    live = streamed(env, chat["id"], e["seq"])
    assert len(live) > 20 and len(kept) > 20
    for text in live + kept:
        assert MARKUP.search(outside_code(text)) is None, text
    assert ask(env, chat["id"], "And the second?")["text"] == "Second answer."
    assert "[You]\n" + SHOWN in sent[1]                  # the conversation it gets again: as the student saw it
    assert '<invoke name="ieustudia">' not in sent[1] and "function_calls" not in sent[1]


class Turns:
    """A chat's AI that answers each turn with the next of ``replies``, streamed in pieces."""

    def __init__(self, replies):
        self.replies, self.got = list(replies), []

    def alive(self):
        return True

    def ask(self, content, on_text, stop):
        self.got.append(content)
        text = self.replies.pop(0)
        for i in range(5, len(text), 5):
            on_text(text[:i])
        on_text(text)
        return {"text": text, "usage": {}, "stopped": False}


def test_markup_around_a_lookup_is_never_shown_or_kept(env):  # noqa: F811
    env.mp.setattr(quickvideos, "_found", lambda *a, **k: {"topics": [{"cards": [], "search_url": "https://y/s"}],
                                                          "inspected": 2})
    env.mp.setattr(chat_mod, "EMIT_EVERY_S", 0.0)
    kept = saving(env)
    chat = env.svc.create("c", [DAY1])
    fake = Turns(['<invoke name="ieustudia"></invoke>\nLet me find one.'
                  + block({"action": "find_video", "topic": "Bayes theorem"}) + '\n<invoke name="find_video">',
                  '<function_calls>\n<invoke name="find_video">\n<parameter name="topic">Bayes</parameter>\n</invoke>\n'
                  "</function_calls>\nNone fits; search here."])
    env.mp.setattr(env.svc, "_session", lambda c: (fake, None))
    seq = env.svc.send(chat["id"], "A video on Bayes?")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert wait_for(lambda: chat["id"] not in env.svc._running)
    e = final(env.events, chat["id"], seq)
    assert len(fake.got) == 2 and "none fits" in fake.got[1][0]["text"]       # the lookup was made all the same
    assert e["text"] == "Let me find one.\n\nNone fits; search here."
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == e["text"]
    live = streamed(env, chat["id"], seq)
    assert len(live) > 10
    for text in live + kept:
        assert MARKUP.search(outside_code(text)) is None, text

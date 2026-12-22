"""A model's stray tool-call markup is never shown in a chat answer or kept with it (fake Claude CLI, fake ChatGPT).

A real Claude answer began with a line <invoke name="ieustudia"></invoke>: the model wrote the markup of a tool call
of its own as text, and only the app's ```ieustudia blocks were taken out, so the student saw it above the answer. Now
that markup (the shapes models write: a whole <function_calls> block with its parameters, an empty or self-closing
<invoke>, one cut off at the end, a namespace prefix or none) is taken out of what streams in, of the answer kept and
of the conversation ChatGPT gets again; code (fenced, also in a quote, `inline`, the app's blocks) and other HTML or
XML (the same tags in a sentence, with other attributes, an XML element) stay as written. As it streams in, only the
end of the answer is gone through again with each piece, and an answer that was only such a call is a failed one.
"""

import json
import random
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
    assert w('Let me look. <invoke name="find_video">') == "Let me look. "        # (at a line's end, after words)
    assert w('<invoke name="ieustudia"></invoke>Bayes says…') == "Bayes says…"      # (no line break after it)
    assert w(f'<{P}invoke name="x"/>Sure, here.\n<invoke name="ieustudia" />\nNow.') == "Sure, here.\nNow."
    # the closing tags of a call that went go too, alone on their line (with the prefix: any of them, anywhere)
    assert w(f'<invoke name="x">\nText\n</invoke>\n</{P}parameter>\n</function_calls>\n<function_results>\nMore') \
        == "Text\nMore"
    assert w(f"<{P}invoke>bare</{P}invoke> ok") == "bare ok"
    # a parameter that reads as the answer itself (a blank line in it, or long) keeps its text; only the tags go
    assert w('<invoke name="reply">\n<parameter name="text">Para one.\n\nPara two.</parameter>\n</invoke>') == \
        "Para one.\n\nPara two."
    long = "Bayes " * 100
    assert w(f'<parameter name="text">{long}</parameter>') == long
    assert w(f'<invoke name="reply">\n<parameter name="text">{long}Last words.</parameter>\n</invoke>') == \
        long + "Last words."
    # a list's or a quote's line it was on goes with it (no empty bullet); Windows line breaks: no empty first line
    assert w('Steps:\n- <invoke name="find_video"></invoke>\n- a real step\n> <invoke name="x"/>\n> quoted') == \
        "Steps:\n- a real step\n> quoted"
    assert w('<invoke name="ieustudia"></invoke>\r\nAnswer.\r\n\r\n\r\nMore.\r\n') == "Answer.\r\n\r\nMore."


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
    # the same tags written about in a sentence, with other attributes, or in XML: the page shows them as written
    for kept in ('Claude puts calls in a <function_calls> block; each <invoke name="get_weather"> holds '
                 '<parameter name="city">Paris</parameter> lines, and </function_calls> ends it.',
                 "The results come back in <function_results>.\n<function_calls> is the block's tag.",
                 'In BPEL: <invoke name="callBank" partnerLink="bank" operation="check"/>.\n'
                 '<invoke name="callBank" partnerLink="bank"/>',
                 'Declare <parameter name="Title" class="java.lang.String"/> first.',
                 "In XML:\n<parameter>\n  <name>x</name>\n</parameter>\n<invoke>\n</invoke>"):
        assert w(kept) == kept and w(kept, live=True) == kept, kept
    # code the page shows as code: a fenced block in a quote (to the quote's end), after a line break of the page's
    for code in ('> Example:\n> ```xml\n> <invoke name="x">\n> <parameter name="a">1</parameter>\n> </invoke>\n> ```',
                 '> > ```xml\n> > <invoke name="x"/>\n> > ```', '> ```xml\n> <invoke name="x">\n> </invoke>',
                 'text\u2028```xml\n<invoke name="x"></invoke>\n```', 'text\r```xml\r<invoke name="x"/>\r```'):
        for after in ("", '\n<invoke name="ieustudia"></invoke>\nAfter.'):
            assert w('<invoke name="ieustudia"></invoke>\n' + code + after) == code + ("\nAfter." if after else "")
            assert w(code + after, live=True) == code + ("\nAfter." if after else "")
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
    live = Kept()
    for i in range(1, len(ANSWER) + 1):                 # every piece as it comes: no markup outside code, ever
        shown = w(ANSWER[:i], live=True)
        assert MARKUP.search(outside_code(shown)) is None, ANSWER[:i]
        assert live(ANSWER[:i]) == shown, ANSWER[:i]
    for partial, shown in (("x <", "x "), ("x <inv", "x "), ('x <invoke name="a', "x "), (f"x <{P[:3]}", "x "),
                           ('Bayes.\n<parameter name="t">Bay', "Bayes."), ("a < b", "a < b"), ("ok <b", "ok <b"),
                           ("<b>bold</b> <", "<b>bold</b> ")):
        assert w(partial, live=True) == shown, partial
    assert w('Bayes.\n<parameter name="t">Bay') == "Bayes.\nBay"      # (an answer ended like that keeps its words)


class Kept(chat_mod.LiveWithoutCallMarkup):
    KEEP_FROM = 120               # (its beginning kept often: what is kept must never change what is shown)


PIECES = ['<invoke name="ieustudia"></invoke>\n', "Intro with x < y and $p<i$.\n\n",
          "| a | b |\n|---|---|\n| 1 < 2 | 3 |\n\n", '```xml\n<invoke name="q"><parameter name="p">v</parameter></invoke>\n```\n',
          "Türkçe: ğ ş ı İ, <parametre>.\n",
          '<function_calls>\n<invoke name="x">\n<parameter name="t">short</parameter>\n</invoke>\n</function_calls>\n',
          '> a quote\n> ```py\n> <invoke name="z">\n> ```\n\n', '- one\n- <invoke name="x"></invoke>\n', "\n\n\n\n",
          'And `<parameter name="a">` inline, <b>bold</b>.\n', '<invoke name="find_video">\n', "\r\n", "Ends <b>\n",
          '<parameter name="text">Para one.\n\nPara two.</parameter>\n</invoke>\n',
          "<parameter>\n  <x/>\n</parameter>\n", "```svg\n<svg>" + "<rect x='1'/>" * 30 + "</svg>\n```\n",
          '<parameter name="long">' + "Bayes " * 100 + "</parameter>\n", '```ieustudia\n{"action": "make"}\n```\n',
          '~~~\n```\n<invoke name="x"/>\n~~~\n', "A plain sentence. " * 8 + "\n",
          "<function_results>\nresult\n</function_results>\n", f'<{P}invoke name="x"/>Sure.\n', 'Last <invoke name="y">']


def test_an_answer_streaming_in_is_shown_the_same_without_going_through_all_of_it_again(monkeypatch):
    w = chat_mod.without_call_markup
    rnd = random.Random(5)
    for n in range(16):           # mixed answers, piece by piece: just what without_call_markup shows for them
        text = "".join(rnd.choice(PIECES) for _ in range(rnd.randint(3, 24)))
        live, step = Kept(), (1, 5, 17, 41)[n % 4]
        for i in list(range(step, len(text), step)) + [len(text)]:
            assert live(text[:i]) == w(text[:i], live=True), (n, text[:i])
        assert live(text[:5]) == w(text[:5], live=True)          # (another text: afresh)
    # a long answer with a stray line on top, in 12-character pieces: each goes through a few lines again, not all
    # of it (that grew with the square of its length: about a minute in all for 100 KB)
    para = "Bayes' theorem `P(A|B)` turns x < y around, " * 6 + "\n\n"
    text = PIECES[0] + "".join(para if k % 9 else "```python\nprint(1 < 2)\n```\n\n" for k in range(240))
    want, seen, real = w(text, live=True), [], chat_mod._call_markup_out
    monkeypatch.setattr(chat_mod, "_call_markup_out", lambda t, *a: seen.append(len(t)) or real(t, *a))
    live = chat_mod.LiveWithoutCallMarkup()
    for i in range(12, len(text) + 12, 12):
        shown = live(text[:i])
    assert len(text) > 50_000 and shown == want and not want.startswith("<invoke")
    assert max(seen) < 2 * live.KEEP_FROM + len(para) and sum(seen) < 400 * len(text)


def test_an_answer_that_is_only_a_stray_call_fails_and_can_be_tried_again(env):  # noqa: F811
    said = env.tmp / "answer.txt"
    said.write_text(f'<{P}function_calls>\n<{P}invoke name="find_video">\n<{P}parameter name="topic">Bayes'
                    f'</{P}parameter>\n</{P}invoke>\n</{P}function_calls>', encoding="utf-8", newline="\n")
    env.mp.setenv("FAKE_CLAUDE_ANSWER", str(said))
    chat = env.svc.create("c", [DAY1])
    e = ask(env, chat["id"], "A video on Bayes?")
    assert e["state"] == "error" and e["text"] == "" and e["error"] == chat_mod.t("{ai} could not answer.",
                                                                                  ai=ai.ai_name())
    kept = env.lib.chat_messages(chat["id"])[-1]
    assert kept["status"] == "error" and kept["text"] == "" and kept["usage"]["error"] == e["error"]
    said.write_text("Here is one.", encoding="utf-8", newline="\n")       # Try again: asked once more
    seq = env.svc.retry(chat["id"], e["seq"])["seq"]          # (the answer it replaces may have had its number)
    assert wait_for(lambda: (final(env.events, chat["id"], seq) or {}).get("state") == "done")
    assert wait_for(lambda: chat["id"] not in env.svc._running)
    assert [m["text"] for m in env.lib.chat_messages(chat["id"])] == ["A video on Bayes?", "Here is one."]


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
